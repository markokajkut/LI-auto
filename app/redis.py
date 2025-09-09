from redis.asyncio import Redis
from app.settings import REDIS_URL, logger

redis_client: Redis | None = None  # global reference


async def get_redis() -> Redis:
    global redis_client
    if redis_client is None:
        redis_client = Redis.from_url(REDIS_URL)
        try:
            await redis_client.ping()
            logger.info("Lazy init: Redis connected.")
        except Exception as e:
            logger.error(f"Redis lazy connection failed: {e}")
            raise
    return redis_client