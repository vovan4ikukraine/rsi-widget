"""Local Pattern Lab API. Bind it to 127.0.0.1 and keep the token private."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ml.lab.auth import password_ok, session_ok, sign_session
from ml.lab.service import FILTERS, LabError, LabService

STATIC_DIR = Path(__file__).resolve().parent / "static"
COOKIE = "lab_session"


class LoginBody(BaseModel):
    password: str


class LabelBody(BaseModel):
    symbol: str
    timeframe: str
    signal_ts: int
    label: str
    filter: str = "unlabeled"
    before: int = 100


class RevealBody(BaseModel):
    symbol: str
    timeframe: str
    signal_ts: int
    filter: str = "unlabeled"
    before: int = 100


class JumpBody(BaseModel):
    symbol: str
    timeframe: str
    timestamp: int
    filter: str = "all"
    before: int = Field(default=100, ge=1, le=20000)


def create_app(service: LabService, token: str) -> FastAPI:
    app = FastAPI(title="Historical Pattern Lab", docs_url=None, redoc_url=None)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.middleware("http")
    async def require_login(request: Request, call_next):
        path = request.url.path
        if path == "/api/login" or path == "/" or path.startswith("/static/"):
            return await call_next(request)
        if not session_ok(request.cookies.get(COOKIE), token):
            return JSONResponse({"detail": "unauthorized"}, status_code=401)
        return await call_next(request)

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.post("/api/login")
    def login(body: LoginBody) -> Response:
        if not password_ok(body.password, token):
            return JSONResponse({"detail": "unauthorized"}, status_code=401)
        response = JSONResponse({"ok": True})
        response.set_cookie(COOKIE, sign_session(token), httponly=True, samesite="lax")
        return response

    @app.post("/api/logout")
    def logout() -> Response:
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE)
        return response

    @app.get("/api/bootstrap")
    def bootstrap() -> dict:
        return {"symbols": service.available(), "filters": list(FILTERS), "resume": service.initial()}

    @app.get("/api/candidates")
    def candidates(symbol: str, timeframe: str, filter: str = "all") -> dict:
        try:
            return {
                "candidates": service.points(symbol, timeframe, filter),
                "stats": service.stats(symbol, timeframe),
            }
        except LabError as exc:
            return _error(exc)

    @app.get("/api/chart")
    def chart(
        symbol: str,
        timeframe: str,
        signal_ts: int,
        reveal: int = 0,
        before: int = 100,
        filter: str = "all",
    ):
        try:
            return service.chart(
                symbol,
                timeframe,
                signal_ts,
                reveal=bool(reveal),
                before=before,
                filter_name=filter,
            )
        except LabError as exc:
            return _error(exc)

    @app.post("/api/jump")
    def jump(body: JumpBody):
        try:
            return service.jump(
                body.symbol,
                body.timeframe,
                body.timestamp,
                before=body.before,
                filter_name=body.filter,
            )
        except LabError as exc:
            return _error(exc)

    @app.post("/api/preliminary")
    def preliminary(body: LabelBody):
        try:
            return service.save_preliminary(
                body.symbol, body.timeframe, body.signal_ts, body.label, body.filter
            )
        except LabError as exc:
            return _error(exc)

    @app.post("/api/reveal")
    def reveal(body: RevealBody):
        try:
            return service.reveal(
                body.symbol, body.timeframe, body.signal_ts, body.filter, body.before
            )
        except LabError as exc:
            return _error(exc)

    @app.post("/api/final")
    def final(body: LabelBody):
        try:
            return service.save_final(
                body.symbol, body.timeframe, body.signal_ts, body.label, body.filter, body.before
            )
        except LabError as exc:
            return _error(exc)

    return app


def _error(exc: LabError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)
