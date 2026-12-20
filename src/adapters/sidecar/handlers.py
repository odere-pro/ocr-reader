from __future__ import annotations

import json
import threading
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from adapters.sidecar.wire import (
    EVENT,
    HELLO,
    LANGUAGE_MODEL,
    LOOKUP_RUN,
    OP_KEY,
    PING,
    READY,
    RECORD_RUN,
    VISION_OCR,
    answer,
    body_of,
    refusal,
)
from application.ports import (
    EventSink,
    LanguageModel,
    PageImage,
    ReadinessCheck,
    RepairContext,
    RunLookup,
    RunRecorder,
    VisionOCR,
)
from domain.kernel.errors import Code, InvalidRequest, OcrReaderError
from ops.frames import Frame, FrameError
from ops.gateway import Completion, Gateway, GatewayConfig, GatewayError, ModelCall, RouteConfig
from ops.secure import SecureError

MODEL_ROUTE = "app"
_CODED = (OcrReaderError, GatewayError, FrameError, SecureError)


class PortModelClient:
    def __init__(self) -> None:
        self._pending: dict[str, Callable[[], str]] = {}
        self._lock = threading.Lock()

    def hold(self, work: Callable[[], str]) -> str:
        key = uuid.uuid4().hex
        with self._lock:
            self._pending[key] = work
        return key

    def drop(self, key: str) -> Callable[[], str] | None:
        with self._lock:
            return self._pending.pop(key, None)

    def complete(self, call: ModelCall, timeout_s: float) -> Completion:
        work = self.drop(call.prompt)
        if work is None:
            raise GatewayError(Code.INTERNAL)
        try:
            return Completion(work())
        except OcrReaderError as exc:
            raise GatewayError(str(exc.code)) from exc


class ModelDoor:
    def __init__(self, gateway_config: GatewayConfig, client: PortModelClient, keys: Mapping[str, str]) -> None:
        self.gateway, self.client = Gateway(gateway_config, client, keys=keys), client

    def run(self, model: str, work: Callable[[], str]) -> str:
        key = self.client.hold(work)
        try:
            return self.gateway.call(MODEL_ROUTE, model=model, prompt=key, input_sha256="").text
        finally:
            self.client.drop(key)


def model_door(
    base_url: str,
    *,
    time_limit_s: float,
    max_concurrent_calls: int = 1,
    keys: Mapping[str, str] | None = None,
) -> ModelDoor:
    config = GatewayConfig(
        routes={MODEL_ROUTE: RouteConfig(base_url=base_url)},
        time_limit_s=time_limit_s,
        max_concurrent_calls=max_concurrent_calls,
    )
    return ModelDoor(config, PortModelClient(), keys or {})


def _page(body: dict[str, Any], payload: bytes) -> PageImage:
    page = body.get("page")
    if not isinstance(page, dict):
        raise InvalidRequest("vision_ocr needs a page")
    return PageImage(
        number=int(page.get("number", 0)),
        image_png=payload,
        text_layer=str(page.get("text_layer", "")),
        capture="photo" if page.get("capture") == "photo" else "scan",
        tag=str(page.get("tag", "page")),
    )


def _repair(body: dict[str, Any]) -> RepairContext | None:
    found = body.get("repair")
    if not isinstance(found, dict):
        return None
    return RepairContext(
        page=int(found.get("page", 0)),
        expected_opening_balance=found.get("expected_opening_balance"),
        break_details=tuple(str(item) for item in found.get("break_details", ())),
    )


@dataclass
class Handlers:
    door: ModelDoor
    ocr: VisionOCR
    llm: LanguageModel
    events: EventSink
    recorder: RunRecorder
    lookup: RunLookup
    checks: Sequence[ReadinessCheck] = field(default_factory=list)

    def answer(self, frame: Frame) -> Frame:
        op = frame.header.get(OP_KEY)
        handler = self._handlers().get(op) if isinstance(op, str) else None
        if handler is None:
            return refusal(Code.INVALID_REQUEST)
        try:
            return answer(handler(body_of(frame), frame.payload))
        except _CODED as exc:
            return refusal(str(exc.code))
        except Exception:
            return refusal(Code.INTERNAL)

    def _handlers(self) -> dict[str, Callable[[dict[str, Any], bytes], dict[str, Any]]]:
        return {
            HELLO: lambda body, payload: {},
            PING: lambda body, payload: {"pong": True},
            VISION_OCR: self._vision,
            LANGUAGE_MODEL: self._language,
            EVENT: self._event,
            RECORD_RUN: self._record,
            LOOKUP_RUN: self._lookup,
            READY: self._ready,
        }

    def _vision(self, body: dict[str, Any], payload: bytes) -> dict[str, Any]:
        model, page, repair = str(body.get("model", "")), _page(body, payload), _repair(body)

        def work() -> str:
            return json.dumps(asdict(self.ocr.transcribe(page, model=model, repair_context=repair)))

        return {"result": json.loads(self.door.run(model, work))}

    def _language(self, body: dict[str, Any], payload: bytes) -> dict[str, Any]:
        model, schema = str(body.get("model", "")), body.get("schema")
        if not isinstance(schema, dict):
            raise InvalidRequest("language_model needs a schema")
        system, prompt = str(body.get("system", "")), str(body.get("prompt", ""))

        def work() -> str:
            return json.dumps(self.llm.complete_json(model=model, system=system, prompt=prompt, schema=schema))

        return {"answer": json.loads(self.door.run(model, work))}

    def _event(self, body: dict[str, Any], payload: bytes) -> dict[str, Any]:
        name, fields = body.get("event"), body.get("fields", {})
        if not isinstance(name, str) or not isinstance(fields, dict):
            raise InvalidRequest("event needs a name and fields")
        self.events.emit(name, **fields)
        return {}

    def _record(self, body: dict[str, Any], payload: bytes) -> dict[str, Any]:
        meta = body.get("meta")
        if not isinstance(meta, dict):
            raise InvalidRequest("record_run needs metadata")
        self.recorder.record_run(meta)
        return {}

    def _lookup(self, body: dict[str, Any], payload: bytes) -> dict[str, Any]:
        return {"run": self.lookup.get_run(str(body.get("run_id", "")))}

    def _ready(self, body: dict[str, Any], payload: bytes) -> dict[str, Any]:
        return {"detail": "; ".join(f"{check.name}: {check.check()}" for check in self.checks)}
