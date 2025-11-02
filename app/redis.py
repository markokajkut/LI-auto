from redis.asyncio import Redis as RedisAsync
from redis import Redis as RedisSync
from contextvars import ContextVar
from app.settings import REDIS_URL, logger

redis_client_async_var: ContextVar[RedisAsync | None] = ContextVar("redis_client_async_var", default=None)
redis_client_sync: RedisSync | None = None  # keep sync global for Celery locking

async def get_redis_async() -> RedisAsync:
    client = redis_client_async_var.get()
    if client is None:
        client = RedisAsync.from_url(REDIS_URL)
        try:
            await client.ping()
            logger.info("Lazy init: Redis (async) connected.")
        except Exception as e:
            logger.error(f"Redis async lazy connection failed: {e}")
            raise
        redis_client_async_var.set(client)
    return client

def get_redis_sync() -> RedisSync:
    global redis_client_sync
    if redis_client_sync is None:
        redis_client_sync = RedisSync.from_url(REDIS_URL)
        try:
            redis_client_sync.ping()
            logger.info("Lazy init: Redis (sync) connected.")
        except Exception as e:
            logger.error(f"Redis sync lazy connection failed: {e}")
            raise
    return redis_client_sync