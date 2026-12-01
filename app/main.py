from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from app.utils.middlewares import CreateStateMiddleware
from config import settings
from .routes import integrationRouter, authRouter, appRouter
from .routes import healthRouter
from .models.db import db
from .utils.logger import Logger
from app.utils.exceptionHandler import fastapi_exception_handler, ApiException
from app.lib.cache import redis_client, close_redis

ENV = settings.ENV

@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        Logger.warning("You are running in " + ENV + " mode.")

        db.init_db()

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
    except Exception:
        pass

app = FastAPI(lifespan=lifespan)

# Register exception handlers
app.add_exception_handler(Exception, fastapi_exception_handler)
app.add_exception_handler(ApiException, fastapi_exception_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.CORS_ALLOWED_ORIGINS.split(",") if origin.strip()],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(CreateStateMiddleware)


routes = [integrationRouter, authRouter, appRouter]
for route in routes:
    app.include_router(route.router, prefix="/api")

# health router (it already defines its own prefix)
app.include_router(healthRouter.router)