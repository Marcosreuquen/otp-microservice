from typing import Any

from app.utils.exception_handler import ApiException


class BadRequest(ApiException):
    def __init__(self, detail: str = "Bad Request", extra: dict[str, Any] | None = None):
        super().__init__(status_code=400, detail=detail, extra=extra)


class Unauthorized(ApiException):
    def __init__(self, detail: str = "Unauthorized", extra: dict[str, Any] | None = None):
        super().__init__(status_code=401, detail=detail, extra=extra)


class Forbidden(ApiException):
    def __init__(self, detail: str = "Forbidden", extra: dict[str, Any] | None = None):
        super().__init__(status_code=403, detail=detail, extra=extra)


class NotFound(ApiException):
    def __init__(self, detail: str = "Not Found", extra: dict[str, Any] | None = None):
        super().__init__(status_code=404, detail=detail, extra=extra)


class Conflict(ApiException):
    def __init__(self, detail: str = "Conflict", extra: dict[str, Any] | None = None):
        super().__init__(status_code=409, detail=detail, extra=extra)


class InternalError(ApiException):
    def __init__(self, detail: str = "Internal Server Error", extra: dict[str, Any] | None = None):
        super().__init__(status_code=500, detail=detail, extra=extra)


def require(condition: object, exc: Exception) -> None:
    """Helper: raise given exception if condition is False.

    Usage: require(user, NotFound("User not found"))
    """
    if not condition:
        raise exc
