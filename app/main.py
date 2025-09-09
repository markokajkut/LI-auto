from contextlib import asynccontextmanager
from fastapi import FastAPI
from redis.asyncio import Redis
from app.api import auth, profiles, admin
from app import redis
from app.init_admin import create_default_admin
from app.settings import logger, REDIS_URL


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    
    # Initialize database tables
    from app.database import Base, async_engine, get_db_context
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    # Create default admin user
    async with get_db_context() as db:
        await create_default_admin(db)
    
    #global redis_client
    redis.redis_client = Redis.from_url(REDIS_URL)
    try:
        await redis.redis_client.ping()
        logger.info("Connected to Redis successfully.")
    except Exception as e:
        logger.error(f"Redis connection failed: {e}")
        raise

    yield  # Hand control back to FastAPI (app runs here)

    # Shutdown
    if redis.redis_client:
        await redis.redis_client.close()
        logger.info("Redis connection closed.")


app = FastAPI(title="LinkedIn Automation API", lifespan=lifespan)

# Routers
app.include_router(auth.router)
app.include_router(profiles.router)
app.include_router(admin.router)


@app.get("/")
async def root():
    return {"message": "LinkedIn Automation API"}