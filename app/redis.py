from redis.asyncio import Redis as RedisAsync
from redis import Redis as RedisSync
from app.settings import REDIS_URL, logger

redis_client_async: RedisAsync | None = None  # global reference
redis_client_sync: RedisSync | None = None  # global reference


async def get_redis_async() -> RedisAsync:
    """Lazy initialization of a asynchronous Redis client."""
    global redis_client_async
    if redis_client_async is None:
        #redis_client = Redis.from_url("redis://:your_redis_password@localhost:6380/0")
        redis_client_async = RedisAsync.from_url(REDIS_URL)
        try:
            await redis_client_async.ping()
            logger.info("Lazy init: Redis connected.")
        except Exception as e:
            logger.error(f"Redis lazy connection failed: {e}")
            raise
    return redis_client_async

def get_redis_sync() -> RedisSync:
    """Lazy initialization of a synchronous Redis client."""
    global redis_client_sync
    if redis_client_sync is None:
        redis_client_sync = RedisSync.from_url(REDIS_URL)
        try:
            redis_client_sync.ping()
            logger.info("Lazy init: Redis connected.")
        except Exception as e:
            logger.error(f"Redis lazy connection failed: {e}")
            raise
    return redis_client_sync