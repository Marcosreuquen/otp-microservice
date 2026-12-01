from collections.abc import Awaitable, Callable
from functools import wraps
from inspect import iscoroutinefunction
from typing import Any

from fastapi import Request
from starlette.concurrency import run_in_threadpool

from app.lib.oauth import get_token, verify_access_token
from app.utils.errors import Unauthorized


def require_authentication(func: Callable[..., Any]) -> Callable[..., Awaitable[Any]]:
    @wraps(func)
    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        request: Request | None = kwargs.get("request")
        if request is None:
            raise Unauthorized("Request missing")
        auth_header = request.headers.get("Authorization")
        if not auth_header:
            raise Unauthorized("Authorization header missing")
        request.state.user_id = verify_access_token(get_token(auth_header)).id
        if iscoroutinefunction(func):
            return await func(*args, **kwargs)
        return await run_in_threadpool(func, *args, **kwargs)

    return wrapper
