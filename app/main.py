from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from app.lib.cache import close_redis, redis_client
from app.utils.exception_handler import ApiException, fastapi_exception_handler
from app.utils.middlewares import CreateStateMiddleware
from config import settings

from .models.db import db
from .routes import app_router, auth_router, health_router, integration_router
from .utils.logger import Logger, configure_logging

ENV = settings.ENV


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    try:
        Logger.warning("You are running in " + ENV + " mode.")

        await run_in_threadpool(db.init_db)

        # try pinging redis at startup (optional)
        try:
            await redis_client.ping()
            Logger.info("Redis is available")
        except Exception as e:
            Logger.warning(f"Redis not available at startup: {e}")
    except Exception as e:
        Logger.error(e)
        raise
    yield
    # Shutdown/cleanup
    try:
        await close_redis()
    except Exception as exc:
        Logger.warning("Failed to close Redis:", exc)


app = FastAPI(lifespan=lifespan)

# Register exception handlers
app.add_exception_handler(Exception, fastapi_exception_handler)
app.add_exception_handler(ApiException, fastapi_exception_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip() for origin in settings.CORS_ALLOWED_ORIGINS.split(",") if origin.strip()
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(CreateStateMiddleware)


routes = [integration_router, auth_router, app_router]
for route in routes:
    app.include_router(route.router, prefix="/api")

# health router (it already defines its own prefix)
app.include_router(health_router.router)
