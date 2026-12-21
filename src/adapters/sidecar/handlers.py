from __future__ import annotations

import hashlib
import json
import math
import threading
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from adapters.sidecar.routes import EvalSetup
from adapters.sidecar.wire import (
    ACTIVE_RUNS,
    ADD_RUN,
    CANCEL_REQUESTED,
    CANCEL_RUN,
    DEADLINE_KEY,
    EVENT,
    HELLO,
    INPUT_BYTES_KEY,
    LANGUAGE_MODEL,
    LOOKUP_RUN,
    OP_KEY,
    PING,
    READY,
    RECORD_RUN,
    RESET_LOG,
    VISION_OCR,
    answer,
    body_of,
    refusal,
)
from application.ports import (
    EventSink,
    LanguageModel,
    LogResetter,
    PageImage,
    ReadinessCheck,
    RepairContext,
    RunCancelStore,
    RunLookup,
    RunRecorder,
    VisionOCR,
)
from domain.kernel.errors import Code, InvalidRequest, ModelUnavailable, OcrReaderError, StorageFailed
from ops.frames import Frame, FrameError
from ops.gateway import Completion, Gateway, GatewayConfig, GatewayError, ModelCall, RouteConfig
from ops.gateway.config import APP, EVAL
from ops.secure import SecureError

MODEL_ROUTE = "app"
SCOPES = ("events", "all")
_CODED = (OcrReaderError, GatewayError, FrameError, SecureError)


class PortModelClient:
    def __init__(self) -> None:
        self._pending: dict[str, Callable[[], Completion]] = {}
        self._lock = threading.Lock()

    def hold(self, work: Callable[[], Completion]) -> str:
        key = uuid.uuid4().hex
        with self._lock:
            self._pending[key] = work
        return key

    def drop(self, key: str) -> Callable[[], Completion] | None:
        with self._lock:
            return self._pending.pop(key, None)

    def complete(self, call: ModelCall, timeout_s: float) -> Completion:
        work = self.drop(call.prompt)
        if work is None:
            raise GatewayError(Code.INTERNAL)
        try:
            return work()
        except OcrReaderError as exc:
            raise GatewayError(str(exc.code)) from exc


class ModelDoor:
    def __init__(
        self,
        gateway_config: GatewayConfig,
        client: PortModelClient,
        keys: Mapping[str, str],
        routes: Mapping[str, str] | None = None,
    ) -> None:
        self.gateway, self.client = Gateway(gateway_config, client, keys=keys), client
        self.routes = dict(routes or {})

    def route_of(self, model: str) -> str:
        return self.routes.get(model, MODEL_ROUTE)

    def run(
        self, model: str, work: Callable[[], Completion], *, input_sha256: str = "", left_s: float | None = None
    ) -> str:
        key = self.client.hold(work)
        try:
            route = self.route_of(model)
            return self.gateway.call(
                route, model=model, prompt=key, input_sha256=input_sha256, time_limit_s=left_s
            ).text
        finally:
            self.client.drop(key)


def left_of(body: dict[str, Any]) -> float | None:
    left = body.get(DEADLINE_KEY)
    if left is None:
        return None
    if type(left) not in (int, float) or not math.isfinite(left) or left < 0:
        raise InvalidRequest("deadline_s is not a time")
    return float(left)


def model_door(
    base_url: str,
    *,
    time_limit_s: float,
    max_concurrent_calls: int = 1,
    keys: Mapping[str, str] | None = None,
    profile: str = APP,
    setup: EvalSetup | None = None,
) -> ModelDoor:
    chosen = setup or EvalSetup()
    routes = {MODEL_ROUTE: RouteConfig(base_url=base_url)}
    routes |= {r.name: RouteConfig(base_url=r.base_url, use=EVAL, key_env=r.key_env) for r in chosen.routes}
    config = GatewayConfig(
        routes=routes,
        profile=profile,
        eval_hosts=frozenset(r.host for r in chosen.routes),
        eval_digests=chosen.digests,
        time_limit_s=time_limit_s,
        max_concurrent_calls=max_concurrent_calls,
    )
    models = {model: r.name for r in chosen.routes for model in r.models}
    return ModelDoor(config, PortModelClient(), keys or {}, models)


@dataclass(frozen=True)
class ModelPorts:
    ocr: VisionOCR
    llm: LanguageModel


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


def _split(body: dict[str, Any], payload: bytes) -> tuple[str, bytes]:
    size = body.get(INPUT_BYTES_KEY, 0)
    if type(size) is not int or not 0 <= size <= len(payload):
        raise InvalidRequest("input_bytes is off the payload")
    return (hashlib.sha256(payload[:size]).hexdigest() if size else ""), payload[size:]


def _run_id(body: dict[str, Any]) -> str:
    found = body.get("run_id")
    if not isinstance(found, str):
        raise InvalidRequest("the call needs a run_id")
    return found


@dataclass
class Handlers:
    door: ModelDoor
    ocr: VisionOCR
    llm: LanguageModel
    events: EventSink
    recorder: RunRecorder
    lookup: RunLookup
    cancels: RunCancelStore
    resetter: LogResetter
    checks: Sequence[ReadinessCheck] = field(default_factory=list)
    routed: Mapping[str, ModelPorts] = field(default_factory=dict)
    extra: Mapping[str, Callable[[dict[str, Any], bytes], dict[str, Any] | Frame]] = field(default_factory=dict)

    def answer(self, frame: Frame) -> Frame:
        op = frame.header.get(OP_KEY)
        handler = self._handlers().get(op) if isinstance(op, str) else None
        if handler is None:
            return refusal(Code.INVALID_REQUEST)
        try:
            found = handler(body_of(frame), frame.payload)
            return found if isinstance(found, Frame) else answer(found)
        except _CODED as exc:
            return refusal(str(exc.code))
        except Exception:
            return refusal(Code.INTERNAL)

    def _handlers(self) -> dict[str, Callable[[dict[str, Any], bytes], dict[str, Any] | Frame]]:
        return {
            **self.extra,
            HELLO: lambda body, payload: {},
            PING: lambda body, payload: {"pong": True},
            VISION_OCR: self._vision,
            LANGUAGE_MODEL: self._language,
            EVENT: self._event,
            RECORD_RUN: self._record,
            ADD_RUN: self._add,
            LOOKUP_RUN: self._lookup,
            READY: self._ready,
            ACTIVE_RUNS: lambda body, payload: {"runs": self.cancels.active()},
            CANCEL_RUN: lambda body, payload: {"found": self.cancels.request(_run_id(body))},
            CANCEL_REQUESTED: lambda body, payload: {"found": self.cancels.requested(_run_id(body))},
            RESET_LOG: self._reset,
        }

    def _ports(self, model: str) -> ModelPorts:
        return self.routed.get(self.door.route_of(model)) or ModelPorts(self.ocr, self.llm)

    def _vision(self, body: dict[str, Any], payload: bytes) -> dict[str, Any]:
        digest, image = _split(body, payload)
        model, page, repair = str(body.get("model", "")), _page(body, image), _repair(body)
        ocr = self._ports(model).ocr

        def work() -> Completion:
            found = ocr.transcribe(page, model=model, repair_context=repair)
            return Completion(json.dumps(asdict(found)), found.prompt_tokens, found.completion_tokens)

        found = digest or hashlib.sha256(image).hexdigest()
        return {"result": json.loads(self.door.run(model, work, input_sha256=found, left_s=left_of(body)))}

    def _language(self, body: dict[str, Any], payload: bytes) -> dict[str, Any]:
        model, schema = str(body.get("model", "")), body.get("schema")
        if not isinstance(schema, dict):
            raise InvalidRequest("language_model needs a schema")
        digest, _ = _split(body, payload)
        system, prompt = str(body.get("system", "")), str(body.get("prompt", ""))
        llm = self._ports(model).llm

        def work() -> Completion:
            found = llm.complete_json(model=model, system=system, prompt=prompt, schema=schema)
            return Completion(json.dumps(found), *getattr(llm, "last_usage", (0, 0)))

        return {"answer": json.loads(self.door.run(model, work, input_sha256=digest, left_s=left_of(body)))}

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

    def _add(self, body: dict[str, Any], payload: bytes) -> dict[str, Any]:
        meta = body.get("meta")
        if not isinstance(meta, dict):
            raise InvalidRequest("add_run needs metadata")
        return {"added": bool(self.recorder.add_run(meta))}

    def _lookup(self, body: dict[str, Any], payload: bytes) -> dict[str, Any]:
        return {"run": self.lookup.get_run(str(body.get("run_id", "")))}

    def _ready(self, body: dict[str, Any], payload: bytes) -> dict[str, Any]:
        details, failing = [], []
        for check in self.checks:
            try:
                details.append(f"{check.name}: {check.check()}")
            except Exception:
                failing.append(check.name)
        if failing:
            error = StorageFailed if "run_db" in failing else ModelUnavailable
            raise error(f"sidecar checks failed: {', '.join(failing)}")
        return {"detail": "; ".join(details)}

    def _reset(self, body: dict[str, Any], payload: bytes) -> dict[str, Any]:
        scope = body.get("scope")
        if scope not in SCOPES:
            raise InvalidRequest("reset_log needs a scope")
        return {"reset": asdict(self.resetter.reset(scope))}
