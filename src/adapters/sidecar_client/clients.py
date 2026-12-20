from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any

from adapters.sidecar.wire import (
    EVENT,
    INPUT_SHA256_KEY,
    LANGUAGE_MODEL,
    LOOKUP_RUN,
    READY,
    RECORD_RUN,
    VISION_OCR,
    body_of,
)
from adapters.sidecar_client.link import SidecarLink
from application.ports import OCRResult, PageImage, RepairContext
from domain.kernel.errors import ModelCallFailed, ModelUnavailable, StorageFailed

READINESS_NAME = "sidecar"


def _plain(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


class SidecarVisionOCR:
    def __init__(self, link: SidecarLink, *, input_sha256: str = "") -> None:
        self.link, self.input_sha256 = link, input_sha256

    def transcribe(self, page: PageImage, *, model: str, repair_context: RepairContext | None = None) -> OCRResult:
        body = {
            "model": model,
            "page": {"number": page.number, "text_layer": page.text_layer, "capture": page.capture, "tag": page.tag},
            "repair": asdict(repair_context) if repair_context is not None else None,
            INPUT_SHA256_KEY: self.input_sha256,
        }
        found = body_of(self.link.call(VISION_OCR, body, page.image_png, down=ModelUnavailable))
        try:
            return OCRResult(**found["result"])
        except (KeyError, TypeError) as exc:
            raise ModelCallFailed("the sidecar sent an unusable page result") from exc


class SidecarLanguageModel:
    def __init__(self, link: SidecarLink, *, input_sha256: str = "") -> None:
        self.link, self.input_sha256 = link, input_sha256

    def complete_json(self, *, model: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        body = {"model": model, "system": system, "prompt": prompt, "schema": schema}
        body[INPUT_SHA256_KEY] = self.input_sha256
        found = body_of(self.link.call(LANGUAGE_MODEL, body, down=ModelUnavailable)).get("answer")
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
