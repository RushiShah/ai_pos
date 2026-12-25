import logging

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details


def not_found() -> AppError:
    return AppError(404, "not_found", "Not found")


def _response(status: int, code: str, message: str, details=None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message, "details": details}}, status_code=status)


def install(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    def app_error(_: Request, e: AppError):
        return _response(e.status, e.code, e.message, e.details)

    @app.exception_handler(HTTPException)
    def http_error(_: Request, e: HTTPException):
        code = {404: "not_found", 405: "method_not_allowed"}.get(e.status_code, "http_error")
        return _response(e.status_code, code, str(e.detail))

    @app.exception_handler(RequestValidationError)
    def invalid(_: Request, e: RequestValidationError):
        # never echo submitted values back: they may hold passwords
        fields = [{"field": ".".join(map(str, x["loc"][1:])), "message": x["msg"]} for x in e.errors()]
        return _response(422, "validation_error", "Some fields are invalid", jsonable_encoder({"fields": fields}))

    @app.exception_handler(IntegrityError)
    def conflict(_: Request, e: IntegrityError):
        logging.warning("conflict: %s", e.orig)
        return _response(409, "conflict", "This conflicts with an existing record")
