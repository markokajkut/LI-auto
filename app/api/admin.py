import re
from fastapi import APIRouter, Depends, HTTPException, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from redis.asyncio import Redis
from jose import jwt, JWTError
from datetime import datetime, timedelta, timezone
from app import schemas, crud, database
from app.models import RegistrationKey
from app.dependencies import get_redis, get_current_user, get_current_admin
from app.settings import SECRET_KEY, ALGORITHM, PWD_CONTEXT

router = APIRouter(prefix="/admin", tags=["admin"])

async def validate_registration_key(db: AsyncSession, key: str):
    result = await db.execute(select(RegistrationKey).filter(RegistrationKey.key == key))
    reg_key = result.scalars().first()
    if not reg_key or reg_key.used:
        raise HTTPException(status_code=403, detail="Invalid or used registration key")
    if reg_key.expires_at and reg_key.expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=403, detail="Expired registration key")
    return reg_key

@router.post("/registration-keys", response_model=dict)
async def generate_registration_key(
    db: AsyncSession = Depends(database.get_db),
    admin=Depends(get_current_admin),
):
    """
    Generate a new registration key.
    """
    reg_key = await crud.create_registration_key(db)
    if reg_key.expires_at:
        return {"registration_key": reg_key.key, "expires_at": reg_key.expires_at}
    return {"registration_key": reg_key.key}

@router.delete("/users/{user_id}", response_model=dict)
async def delete_user_account(
    user_id: int,
    db: AsyncSession = Depends(database.get_db),
    admin=Depends(get_current_admin),
):
    """
    Delete a specific user by ID (admin only).
    """
    deleted = await crud.delete_user(db, user_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="User not found")
    delete_registration_key = await crud.delete_registration_key(db, user_id)
    if not delete_registration_key:
        raise HTTPException(status_code=404, detail="User's registration key not found")
    return {"status": "user_deleted", "user_id": user_id}