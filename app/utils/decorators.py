from functools import wraps
from inspect import iscoroutinefunction

from fastapi import Request
from starlette.concurrency import run_in_threadpool

from app.lib.oauth import get_token, verify_access_token
from app.utils.errors import require, Unauthorized


def RequiresAuthentication(func):
    @wraps(func)
    async def wrapper(*args, **kwargs):
        request: Request = kwargs.get('request')
        require(request is not None, Unauthorized('Request missing'))
        auth_header = request.headers.get('Authorization')
        require(auth_header, Unauthorized('Authorization header missing'))
        request.state.user_id = verify_access_token(get_token(auth_header)).id
        if iscoroutinefunction(func):
            return await func(*args, **kwargs)
        return await run_in_threadpool(func, *args, **kwargs)
    return wrapper
