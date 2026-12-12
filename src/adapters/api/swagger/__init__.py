"""Swagger UI, shipped with the package so ``/docs`` loads nothing from another host.

Source: npm ``swagger-ui-dist`` 5.35.0, Apache-2.0 (``LICENSE``, ``NOTICE``). ``tests/test_swagger.py`` pins the hashes.

Swagger UI draws dark text. ``LIGHT`` forces a white page, because the browser page is black in dark mode.
"""

from __future__ import annotations

from importlib import resources

from fastapi import APIRouter
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse, Response

ASSETS = {"swagger-ui-bundle.js": "text/javascript", "swagger-ui.css": "text/css"}
CSP = (
    "default-src 'none'; connect-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
    "script-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)
LIGHT = b"<style>html{color-scheme:light;background:#fff}</style></head>"
HEADERS = {"Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff"}
router = APIRouter(include_in_schema=False)


@router.get("/docs")
async def docs() -> HTMLResponse:
    page = get_swagger_ui_html(
        openapi_url="/openapi.json",
        title="ocr-reader API",
        swagger_js_url="/docs/swagger-ui-bundle.js",
        swagger_css_url="/docs/swagger-ui.css",
        swagger_favicon_url="data:,",
    )
    return HTMLResponse(bytes(page.body).replace(b"</head>", LIGHT, 1), headers=HEADERS)


@router.get("/docs/{name}")
async def asset(name: str) -> Response:
    if name not in ASSETS:
        return Response(status_code=404)
    body = resources.files(__name__).joinpath(name).read_bytes()
    return Response(body, media_type=ASSETS[name], headers=HEADERS | {"Cache-Control": "max-age=86400"})
