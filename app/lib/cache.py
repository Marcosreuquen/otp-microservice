from redis.asyncio import Redis

from config import settings

redis_client: Redis = Redis.from_url(settings.REDIS_URL, decode_responses=True)


async def get_redis() -> Redis:
    """FastAPI dependency returning the application Redis client."""
    return redis_client


async def close_redis() -> None:
    await redis_client.aclose()
