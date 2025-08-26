from fastapi import Depends, HTTPException, status
from fastapi.security import APIKeyHeader
from sqlalchemy.orm import Session
from .database import get_db
from .services.linkedin_service import LinkedInService
from .crud import get_user_by_api_key
from .schemas import UserResponse
from .redis_client import redis
from .models import User
import json

API_KEY_NAME = "X-API-Key"
api_key_header = APIKeyHeader(name=API_KEY_NAME, auto_error=False)
CACHE_EXPIRE = 60 * 5  # 5 minutes

async def get_current_user(
        api_key: str = Depends(api_key_header), 
        db: Session = Depends(get_db)
) -> User:
    if not api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API key missing")
    
    # Try cache first
    cached = await redis.get(f"user:{api_key}")
    if cached:
        # Deserialize JSON to dict, then convert to SQLAlchemy object if needed
        user_data = json.loads(cached)
        # Reconstruct a User object with minimal attributes for service usage
        user = User(
            id=user_data["id"], 
            email=user_data["email"], 
            api_key=user_data["api_key"]
        )
        # Add any additional fields your services need
        return UserResponse.model_validate(user)
    
    # Fetch from DB if not cached
    user = get_user_by_api_key(db, api_key)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")
    
    # Store in Redis cache
    await redis.set(
        f"user:{api_key}",
        json.dumps({
            "id": user.id, 
            "email": user.email, 
            "api_key": user.api_key
        }),
        ex=CACHE_EXPIRE
    )

    return UserResponse.model_validate(user)

async def get_linkedin_service(user: UserResponse = Depends(get_current_user)) -> LinkedInService:
    service = LinkedInService(
        email=user.linkedin_email,
        password=user.linkedin_password
    )
    return service