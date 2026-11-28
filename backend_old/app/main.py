"""Точка входа FastAPI-приложения Vondic.

Здесь только сборка приложения: CORS, middleware, обработчики ошибок и роутеры.
Маршруты — app/api/router.py, middleware — app/middleware/, DDL при старте — app/bootstrap/.
"""
import logging
import os

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.bootstrap.startup import run_startup_ddl
from app.core.error_handlers import register_error_handlers
from app.middleware import register_middleware
from app.middleware.security import trusted_origins

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Vondic API",
    description="API платформы Vondic: сервисный /api/v1, публичный /api/public, OAuth 2.0",
    version="2.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(trusted_origins()),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"],
    allow_headers=[
        "Accept",
        "Authorization",
        "Content-Type",
        "Origin",
        "X-CSRF-Token",
        "X-Requested-With",
        "X-Vondic-Proxy-Secret",
        "X-Vondic-Secret",
        "X-API-Key",
        "X-Bot-Token",
        "X-Total-Count",
    ],
    expose_headers=["X-Total-Count"],
)
register_middleware(app)
register_error_handlers(app)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    errors = exc.errors()
    first_error = errors[0]["msg"] if errors else "Некорректные данные запроса"
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"error": first_error, "details": jsonable_errors(errors)},
    )


def jsonable_errors(errors):
    from fastapi.encoders import jsonable_encoder

    return jsonable_encoder(errors, custom_encoder={Exception: str})


@app.on_event("startup")
async def on_startup():
    await run_startup_ddl()


app.include_router(api_router)

static_dir = os.path.join(os.path.dirname(__file__), "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")
