import secrets
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import update
from typing import List, Optional
from datetime import datetime, timezone
from passlib.context import CryptContext
from . import models, schemas

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# --------------------------
# User
# --------------------------
async def create_user(db: AsyncSession, user: schemas.UserCreate) -> models.User:
    hashed_password = pwd_context.hash(user.password)
    api_key = secrets.token_urlsafe(32)  # Generate secure random API key
    db_user = models.User(
        email=user.email,
        password=hashed_password,
        api_key=user.api_key,
    )
    db.add(db_user)
    await db.commit()
    await db.refresh(db_user)
    return db_user


async def get_user_by_id(db: AsyncSession, user_id: int) -> Optional[models.User]:
    result = await db.execute(select(models.User).filter(models.User.id == user_id))
    return result.scalars().first()


async def get_user_by_email(db: AsyncSession, email: str) -> Optional[models.User]:
    result = await db.execute(select(models.User).filter(models.User.email == email))
    return result.scalars().first()


async def get_user_by_api_key(db: AsyncSession, api_key: str) -> Optional[models.User]:
    result = await db.execute(select(models.User).filter(models.User.api_key == api_key))
    return result.scalars().first()


async def list_users(db: AsyncSession) -> List[models.User]:
    result = await db.execute(select(models.User))
    return result.scalars().all()


# --------------------------
# Target LinkedIn Profile
# --------------------------
async def create_target_profile(
    db: AsyncSession, url: str, user_ids: List[int] = None
) -> models.TargetLinkedInProfile:
    db_profile = models.TargetLinkedInProfile(profile_url=url)
    if user_ids:
        result = await db.execute(select(models.User).filter(models.User.id.in_(user_ids)))
        db_profile.users = result.scalars().all()
    db.add(db_profile)
    await db.commit()
    await db.refresh(db_profile)
    return db_profile


async def get_target_profile_by_url(db: AsyncSession, url: str) -> Optional[models.TargetLinkedInProfile]:
    result = await db.execute(select(models.TargetLinkedInProfile).filter(models.TargetLinkedInProfile.profile_url == url))
    return result.scalars().first()


async def list_target_profiles(db: AsyncSession) -> List[models.TargetLinkedInProfile]:
    result = await db.execute(select(models.TargetLinkedInProfile))
    return result.scalars().all()


async def link_user_to_target_profile(db: AsyncSession, user_id: int, profile_id: int) -> Optional[models.TargetLinkedInProfile]:
    user = await get_user_by_id(db, user_id)
    profile = await db.get(models.TargetLinkedInProfile, profile_id)
    if user and profile:
        user.target_profiles.append(profile)
        await db.commit()
        await db.refresh(profile)
        return profile
    return None


# --------------------------
# Outreach LinkedIn Profile
# --------------------------
async def create_outreach_profile(
    db: AsyncSession, url: str, target_ids: List[int] = None
) -> models.OutreachLinkedInProfile:
    db_profile = models.OutreachLinkedInProfile(profile_url=url)
    if target_ids:
        result = await db.execute(select(models.TargetLinkedInProfile).filter(models.TargetLinkedInProfile.id.in_(target_ids)))
        db_profile.target_profiles = result.scalars().all()
    db.add(db_profile)
    await db.commit()
    await db.refresh(db_profile)
    return db_profile


async def get_outreach_profile_by_url(db: AsyncSession, url: str) -> Optional[models.OutreachLinkedInProfile]:
    result = await db.execute(select(models.OutreachLinkedInProfile).filter(models.OutreachLinkedInProfile.profile_url == url))
    return result.scalars().first()


async def list_outreach_profiles(db: AsyncSession) -> List[models.OutreachLinkedInProfile]:
    result = await db.execute(select(models.OutreachLinkedInProfile))
    return result.scalars().all()


# --------------------------
# Actions
# --------------------------
async def create_action(
    db: AsyncSession,
    user_id: int,
    target_profile_id: int,
    action_type: str,
    status: str,
    details: Optional[dict] = None,
) -> models.Action:
    action = models.Action(
        user_id=user_id,
        target_profile_id=target_profile_id,
        action_type=action_type,
        status=status,
        details=details,
    )
    db.add(action)
    await db.commit()
    await db.refresh(action)
    return action


async def list_actions_for_user(db: AsyncSession, user_id: int) -> List[models.Action]:
    result = await db.execute(select(models.Action).filter(models.Action.user_id == user_id))
    return result.scalars().all()


async def list_actions_for_target_profile(db: AsyncSession, target_profile_id: int) -> List[models.Action]:
    result = await db.execute(select(models.Action).filter(models.Action.target_profile_id == target_profile_id))
    return result.scalars().all()


async def list_actions_for_outreach_profile(db: AsyncSession, outreach_profile_id: int) -> List[models.Action]:
    result = await db.execute(select(models.Action).filter(models.Action.outreach_profile_id == outreach_profile_id))
    return result.scalars().all()


async def list_actions_for_status(db: AsyncSession, status: str) -> List[models.Action]:
    result = await db.execute(select(models.Action).filter(models.Action.status == status))
    return result.scalars().all()


async def update_action_status(db: AsyncSession, action_id: int, status: str) -> Optional[models.Action]:
    action = await db.get(models.Action, action_id)
    if not action:
        return None
    action.status = status
    action.modified_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(action)
    return action
