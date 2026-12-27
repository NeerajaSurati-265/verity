"""Website widget and sample site.

GET /api/widget/{widget_id}   public config for widget.js; a browser Origin must be in the character's
                              allowed_origins (403 otherwise, and no CORS header)
GET /embed/{widget_id}        the conversation page for the widget's iframe, served with
                              `Content-Security-Policy: frame-ancestors <allowed_origins>` so the browser
                              refuses to show it inside any other site
GET /widget.js                the embed script (web/public/widget.js)
GET /demo/glow-dental         a fictional clinic website with the widget on it
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from verity import characters

router = APIRouter()


def by_widget(widget_id: str):
    for ch in characters.load_all().values():
        if ch.widget_id and ch.widget_id == widget_id:
            return ch
    raise HTTPException(404, "unknown widget")


def _origin_ok(request: Request, allowed: list[str]) -> bool:
    origin = request.headers.get("origin")
    if origin is None:          # same-origin GETs carry no Origin header
        return True
    own = f"{request.url.scheme}://{request.url.netloc}"
    return origin == own or origin in allowed


@router.get("/api/widget/{widget_id}")
def widget_config(widget_id: str, request: Request):
    ch = by_widget(widget_id)
    if not _origin_ok(request, ch.allowed_origins):
        raise HTTPException(403, "this site is not allowed to embed this receptionist")
    body = {"character": ch.id, "name": ch.display_name, "business": ch.business.name,
            "theme": ch.theme.model_dump(), "embed_url": f"/embed/{widget_id}",
            "note": "Fictional business, fake data."}
    headers = {}
    if request.headers.get("origin"):
        headers = {"Access-Control-Allow-Origin": request.headers["origin"], "Vary": "Origin"}
    return JSONResponse(body, headers=headers)


@router.get("/embed/{widget_id}", include_in_schema=False)
def embed(widget_id: str):
    from verity.app import _spa
    ch = by_widget(widget_id)
    return _spa(" ".join(["'self'", *ch.allowed_origins]))


def _public(name: str):
    from verity.app import WEB_DIST
    f = WEB_DIST / name
    if not f.exists():
        raise HTTPException(503, "run npm run build in web/")
    return f


@router.get("/widget.js", include_in_schema=False)
def widget_js():
    return FileResponse(_public("widget.js"), media_type="text/javascript")


@router.get("/demo/glow-dental", include_in_schema=False)
def demo_glow():
    return FileResponse(_public("demo/glow-dental.html"), media_type="text/html",
                        headers={"Content-Security-Policy": "frame-ancestors 'self'"})
