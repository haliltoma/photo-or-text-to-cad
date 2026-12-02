"""The API error type and its JSON body (API.md, "Errors")."""

from __future__ import annotations

from typing import Any

from starlette.responses import JSONResponse


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, hint: str | None = None) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.hint = status, code, message, hint


def invalid_request(message: str, hint: str | None = None) -> ApiError:
    return ApiError(400, "invalid_request", message, hint)


def not_found(message: str, hint: str | None = None) -> ApiError:
    return ApiError(404, "not_found", message, hint)


def conflict(message: str, hint: str | None = None) -> ApiError:
    return ApiError(409, "conflict", message, hint)


def error_body(code: str, message: str, hint: str | None = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "hint": hint}}


def error_response(
    status: int,
    code: str,
    message: str,
    hint: str | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(error_body(code, message, hint), status_code=status, headers=headers)
