from fastapi import Depends, HTTPException, Header
from jose import JWTError, jwt
from sqlalchemy.ext.asyncio import AsyncSession
from redis.asyncio import Redis
from app import crud, database
from app import redis
from app.settings import logger, REDIS_URL, SECRET_KEY, ALGORITHM
import os


async def get_current_user(
    token: str = Header(..., alias="Authorization"),
    db: AsyncSession = Depends(database.get_db)
):
    """
    Extract and validate JWT from the Authorization header.
    """
    if not token.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Invalid authorization header")
    token = token.replace("Bearer ", "")
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = int(payload.get("sub"))
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid token")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")
        
    user = await crud.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user
    
async def get_current_admin(user=Depends(get_current_user)):
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Admin privileges required")
    return user

# async def get_redis():
#     redis = Redis.from_url(REDIS_URL)
#     try:
#         yield redis
#     finally:
#         await redis.close()

# Dependency for FastAPI
async def get_redis() -> Redis:
    if not redis.redis_client:
        raise RuntimeError("Redis client is not initialized")
    return redis.redis_client