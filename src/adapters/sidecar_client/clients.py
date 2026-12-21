from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any

from adapters.sidecar.wire import (
    ACTIVE_RUNS,
    ADD_RUN,
    CANCEL_REQUESTED,
    CANCEL_RUN,
    EVENT,
    INPUT_BYTES_KEY,
    LANGUAGE_MODEL,
    LOOKUP_RUN,
    READY,
    RECORD_RUN,
    RESET_LOG,
    VISION_OCR,
    body_of,
)
from adapters.sidecar_client.link import SidecarLink
from application.ports import LogReset, OCRResult, PageImage, RepairContext, Scope
from domain.kernel.errors import ModelCallFailed, ModelUnavailable, OcrReaderError, StorageFailed

READINESS_NAME = "sidecar"


def _plain(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


class SidecarVisionOCR:
    def __init__(self, link: SidecarLink, *, input_file: bytes = b"") -> None:
        self.link, self.input_file = link, input_file

    def transcribe(self, page: PageImage, *, model: str, repair_context: RepairContext | None = None) -> OCRResult:
        body = {
            "model": model,
            "page": {"number": page.number, "text_layer": page.text_layer, "capture": page.capture, "tag": page.tag},
            "repair": asdict(repair_context) if repair_context is not None else None,
            INPUT_BYTES_KEY: len(self.input_file),
        }
        payload = self.input_file + page.image_png
        found = body_of(self.link.call(VISION_OCR, body, payload, down=ModelUnavailable, timed=True))
        try:
            return OCRResult(**found["result"])
        except (KeyError, TypeError) as exc:
            raise ModelCallFailed("the sidecar sent an unusable page result") from exc


class SidecarLanguageModel:
    def __init__(self, link: SidecarLink, *, input_file: bytes = b"") -> None:
        self.link, self.input_file = link, input_file

    def complete_json(self, *, model: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        body = {"model": model, "system": system, "prompt": prompt, "schema": schema}
        body[INPUT_BYTES_KEY] = len(self.input_file)
        sent = self.link.call(LANGUAGE_MODEL, body, self.input_file, down=ModelUnavailable, timed=True)
        found = body_of(sent).get("answer")
        if not isinstance(found, dict):
            raise ModelCallFailed("the sidecar sent an unusable answer")
        return found


class SidecarEventSink:
    def __init__(self, link: SidecarLink) -> None:
        self.link = link

    def emit(self, event: str, **fields: Any) -> None:
        self.link.call(EVENT, {"event": event, "fields": _plain(fields)}, down=StorageFailed)


class SidecarRunRecorder:
    def __init__(self, link: SidecarLink) -> None:
        self.link = link

    def record_run(self, meta: dict[str, Any]) -> None:
        self.link.call(RECORD_RUN, {"meta": _plain(meta)}, down=StorageFailed)

    def add_run(self, meta: dict[str, Any]) -> bool:
        return body_of(self.link.call(ADD_RUN, {"meta": _plain(meta)}, down=StorageFailed)).get("added") is True


class SidecarRunLookup:
    def __init__(self, link: SidecarLink) -> None:
        self.link = link

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        found = body_of(self.link.call(LOOKUP_RUN, {"run_id": run_id}, down=StorageFailed)).get("run")
        return found if isinstance(found, dict) else None


class SidecarReadinessCheck:
    name = READINESS_NAME

    def __init__(self, link: SidecarLink) -> None:
        self.link = link

    def check(self) -> str:
        return str(body_of(self.link.call(READY, down=ModelUnavailable)).get("detail", ""))


class SidecarRunCancels:
    def __init__(self, link: SidecarLink) -> None:
        self.link = link

    def active(self) -> list[dict[str, Any]]:
        found = body_of(self.link.call(ACTIVE_RUNS, down=StorageFailed)).get("runs")
        return [run for run in found if isinstance(run, dict)] if isinstance(found, list) else []

    def request(self, run_id: str) -> bool:
        return body_of(self.link.call(CANCEL_RUN, {"run_id": run_id}, down=StorageFailed)).get("found") is True

    def requested(self, run_id: str) -> bool:
        try:
            found = body_of(self.link.call(CANCEL_REQUESTED, {"run_id": run_id}, down=StorageFailed))
        except OcrReaderError:
            return False
        return found.get("found") is True


class SidecarLogResetter:
    def __init__(self, link: SidecarLink) -> None:
        self.link = link

    def reset(self, scope: Scope) -> LogReset:
        found = body_of(self.link.call(RESET_LOG, {"scope": scope}, down=StorageFailed)).get("reset")
        fields = {str(name): value for name, value in found.items()} if isinstance(found, dict) else {}
        try:
            return LogReset(**fields)
        except TypeError as exc:
            raise StorageFailed("the sidecar sent an unusable reset result") from exc
