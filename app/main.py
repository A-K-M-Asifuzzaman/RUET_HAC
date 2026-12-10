"""Night Watch's two HTTP endpoints."""

from contextlib import asynccontextmanager
from decimal import Decimal, InvalidOperation
import json

from fastapi import FastAPI, Request, Response

from .compiler import Compiler
from .session import Coordinator
from .translator import RuleCompiler
from .validation import InvalidEvent, validate


def json_response(status: int, body: dict) -> Response:
    return Response(json.dumps(body, separators=(",", ":")), status, media_type="application/json")


def reject_constant(value: str) -> None:
    raise ValueError("Non-JSON numeric literal")


def create_app(compiler: Compiler | None = None) -> FastAPI:
    coordinator = Coordinator(compiler if compiler is not None else RuleCompiler())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        await coordinator.stop()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/decide")
    async def decide(request: Request) -> Response:
        try:
            payload = json.loads(
                (await request.body()).decode("utf-8"),
                parse_float=Decimal, parse_constant=reject_constant,
            )
            if type(payload) is not dict:
                raise ValueError("Expected an object")
        except (ValueError, InvalidOperation, RecursionError):
            return json_response(400, {"error": "MALFORMED_JSON"})
        try:
            event = validate(payload)
        except InvalidEvent as exc:
            return json_response(400, {"error": str(exc)})
        status, body = await coordinator.submit(event, payload)
        return json_response(status, body)

    return app


app = create_app()
