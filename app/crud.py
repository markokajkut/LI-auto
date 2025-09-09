import uuid
import os
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session
from sqlalchemy.future import select
from sqlalchemy import update
from typing import List, Optional, Dict
from datetime import datetime, timezone, timedelta
from cryptography.fernet import Fernet
from jose import jwt
from app import models, schemas
from app.errors import ProfileNotFoundError, DecryptionError
from app.settings import logger, FERNET, PWD_CONTEXT


# --------------------------
# Admin
# --------------------------
async def create_registration_key(db: AsyncSession, issued_to: int = None, expires_at=None) -> models.RegistrationKey:
    key = str(uuid.uuid4())
    reg_key = models.RegistrationKey(
        key=key,
        issued_to=issued_to,
        expires_at=expires_at
    )
    db.add(reg_key)
    await db.commit()
    await db.refresh(reg_key)
    return reg_key

async def get_registration_key_by_user_id(db: AsyncSession, user_id: int) -> Optional[models.RegistrationKey]:
    result = await db.execute(select(models.RegistrationKey).filter(models.RegistrationKey.issued_to == user_id))
    return result.scalars().first()

async def delete_registration_key(db: AsyncSession, issued_to: int):
    key = await get_registration_key_by_user_id(db, issued_to)
    if not key:
        return False
    await db.delete(key)
    await db.commit()
    return True



# --------------------------
# User
# --------------------------
async def create_user(db: AsyncSession, email: str, password: str) -> models.User:
    hashed_password = PWD_CONTEXT.hash(password)
    now = datetime.now(timezone.utc)
    user = models.User(
        email=email,
        password=hashed_password,
        created_at=now,
        modified_at=now
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user

# async def update_user(db: AsyncSession, user: models.User, email: str = None, password: str = None) -> models.User:
#     updated = False
#     if email:
#         user.email = email
#         updated = True
#     if password:
#         user.password = PWD_CONTEXT.hash(password)
#         updated = True
    
#     if updated:
#         user.modified_at = datetime.now(timezone.utc)
#         db.add(user)
#         await db.commit()
#         await db.refresh(user)
    
#     return user

async def update_user_password(db: AsyncSession, user: models.User, password: str = None) -> models.User:
    updated = False
    if password:
        user.password = PWD_CONTEXT.hash(password)
        updated = True
    if updated:
        user.modified_at = datetime.now(timezone.utc)
        db.add(user)
        await db.commit()
        await db.refresh(user)
    return user

async def delete_user(db: AsyncSession, user_id: int) -> bool:
    user = await get_user_by_id(db, user_id)
    if not user:
        return False
    await db.delete(user)
    await db.commit()
    return True

async def get_user_by_id(db: AsyncSession, user_id: int) -> Optional[models.User]:
    result = await db.execute(select(models.User).filter(models.User.id == user_id))
    return result.scalars().first()

async def get_user_by_email(db: AsyncSession, email: str) -> Optional[models.User]:
    result = await db.execute(select(models.User).filter(models.User.email == email))
    return result.scalars().first()

# --------------------------
# Outreach LinkedIn Profile
# --------------------------
async def create_outreach_profile(
    db: AsyncSession,
    user_id: int,
    linkedin_email: str,
    linkedin_password: str,
    linkedin_url: str
) -> models.OutreachLinkedInProfile:
    encrypted_password = FERNET.encrypt(linkedin_password.encode()).decode()
    db_profile = models.OutreachLinkedInProfile(
        user_id=user_id,
        linkedin_email=linkedin_email,
        linkedin_password=encrypted_password,
        linkedin_url=linkedin_url
    )
    db.add(db_profile)
    await db.commit()
    await db.refresh(db_profile)
    return db_profile

async def update_outreach_profile(
    db: AsyncSession,
    profile_id: int,
    linkedin_email: str,
    linkedin_password: str,
    linkedin_url: str
) -> Optional[models.OutreachLinkedInProfile]:
    profile = await get_outreach_profile_by_id(db, profile_id)
    if not profile:
        raise ProfileNotFoundError("Outreach profile not found")
    profile.linkedin_email = linkedin_email
    profile.linkedin_password = FERNET.encrypt(linkedin_password.encode()).decode()
    profile.linkedin_url = linkedin_url
    await db.commit()
    await db.refresh(profile)
    #profile.linkedin_password = linkedin_password
    return profile

async def update_outreach_profile_url_only(db: AsyncSession, profile_id: int, new_url: str):
    profile = await get_outreach_profile_by_id(db, profile_id)
    if not profile:
        raise ProfileNotFoundError("Outreach profile not found")
    profile.linkedin_url = new_url
    await db.commit()
    await db.refresh(profile)
    return profile

async def update_outreach_profile_email_only(db: AsyncSession, profile_id: int, new_email: str):
    profile = await get_outreach_profile_by_id(db, profile_id)
    if not profile:
        raise ProfileNotFoundError("Outreach profile not found")
    profile.linkedin_email = new_email
    await db.commit()
    await db.refresh(profile)
    return profile

async def update_outreach_profile_password_only(
    db: AsyncSession,
    profile_id: int,
    #old_password: str,
    new_password: str
) -> models.OutreachLinkedInProfile:
    profile = await get_outreach_profile_by_id(db, profile_id)
    if not profile:
        raise ProfileNotFoundError("Outreach profile not found")

    # try:
    #     decrypted_password = FERNET.decrypt(profile.linkedin_password.encode()).decode()
    # except Exception:
    #     raise DecryptionError("Failed to decrypt stored password")

    # if decrypted_password != old_password:
    #     raise ValueError("Old password does not match")

    # Encrypt and save the new password
    profile.linkedin_password = FERNET.encrypt(new_password.encode()).decode()
    await db.commit()
    await db.refresh(profile)

    return profile

async def get_outreach_profiles_by_user(db: AsyncSession, user_id: int):
    result = await db.execute(
        select(models.OutreachLinkedInProfile).filter(models.OutreachLinkedInProfile.user_id == user_id)
    )
    return result.scalars().all()

async def get_outreach_profile_by_id(db: AsyncSession, profile_id: int):
    result = await db.execute(
        select(models.OutreachLinkedInProfile)
        .where(
            models.OutreachLinkedInProfile.id == profile_id
        )
    )
    return result.scalars().first()

async def get_outreach_profile_by_email(db: AsyncSession, email: str, user_id: int):
    result = await db.execute(
        select(models.OutreachLinkedInProfile)
        .where(
            models.OutreachLinkedInProfile.linkedin_email == email,
            models.OutreachLinkedInProfile.user_id == user_id
        )
    )
    return result.scalar_one_or_none()

async def get_outreach_profile_by_url(db: AsyncSession, url: str, user_id: int):
    result = await db.execute(
        select(models.OutreachLinkedInProfile)
        .where(
            models.OutreachLinkedInProfile.linkedin_url == url,
            models.OutreachLinkedInProfile.user_id == user_id
        )
    )
    return result.scalar_one_or_none()


# --------------------------
# LinkedIn Session
# --------------------------
async def get_linkedin_session(db: AsyncSession, outreach_profile_id: int):
    result = await db.execute(
        select(models.LinkedInSession).filter(models.LinkedInSession.outreach_profile_id == outreach_profile_id)
    )
    return result.scalars().first()

async def save_linkedin_session(db: AsyncSession, outreach_profile_id: int, cookies: str, user_agent: str):
    session = await get_linkedin_session(db, outreach_profile_id)
    encrypted_cookies = FERNET.encrypt(cookies.encode())

    if session:
        session.cookies = encrypted_cookies.decode()
        session.user_agent = user_agent
    else:
        session = models.LinkedInSession(
            outreach_profile_id=outreach_profile_id,
            cookies=encrypted_cookies.decode(),
            user_agent=user_agent,
        )
        db.add(session)

    await db.commit()
    await db.refresh(session)
    return session

# async def get_outreach_profile_by_url(db: AsyncSession, url: str) -> Optional[models.OutreachLinkedInProfile]:
#     result = await db.execute(select(models.OutreachLinkedInProfile).filter(models.OutreachLinkedInProfile.profile_url == url))
#     return result.scalars().first()

# async def list_outreach_profiles(db: AsyncSession) -> List[models.OutreachLinkedInProfile]:
#     result = await db.execute(select(models.OutreachLinkedInProfile))
#     return result.scalars().all()

# async def get_outreach_profile_by_id(db: AsyncSession, profile_id: int) -> Optional[models.OutreachLinkedInProfile]:
#     return await db.get(models.OutreachLinkedInProfile, profile_id)

# async def get_outreach_profile_by_email(db: AsyncSession, email: str) -> Optional[models.OutreachLinkedInProfile]:
#     result = await db.execute(select(models.OutreachLinkedInProfile).filter(models.OutreachLinkedInProfile.email == email))
#     return result.scalars().first()


# --------------------------
# Target LinkedIn Profile
# --------------------------

async def get_target_profile_by_url(db: AsyncSession, profile_url: str):
    result = await db.execute(
        select(models.TargetLinkedInProfile).filter(models.TargetLinkedInProfile.profile_url == profile_url)
    )
    return result.scalars().first()


def get_target_profile_by_url_sync(db: Session, profile_url: str):
    result = db.execute(
        select(models.TargetLinkedInProfile).filter(models.TargetLinkedInProfile.profile_url == profile_url)
    )
    return result.scalars().first()

async def create_target_profile(
    db: AsyncSession,
    url: str,
    user_ids: List[int]
):
    db_profile = models.TargetLinkedInProfile(profile_url=url)
    if user_ids:
        result = await db.execute(select(models.User).filter(models.User.id.in_(user_ids)))
        db_profile.users = result.scalars().all()
    db.add(db_profile)
    await db.commit()
    await db.refresh(db_profile)
    return db_profile

def create_target_profile_sync(
    db: Session,
    profile_url: str,
    user_ids: List[int],
    profile_data: Optional[Dict] = None
):
    db_profile = models.TargetLinkedInProfile(profile_url=profile_url)
    if user_ids:
        result = db.execute(select(models.User).filter(models.User.id.in_(user_ids)))
        db_profile.users = result.scalars().all()

    if profile_data:
        for key, value in profile_data.items():
            if hasattr(db_profile, key) and key not in ["id", "profile_url", "first_fetched_at", "modified_at"]:
                setattr(db_profile, key, value)
        db_profile.modified_at = datetime.now(timezone.utc)

    db.add(db_profile)
    db.commit()
    db.refresh(db_profile)
    return db_profile

# async def update_target_profile(
#     db: AsyncSession,
#     profile_url: str,
#     profile_data: Optional[Dict] = None,
#     user_ids: Optional[List[int]] = None,
#     create_if_not_exists: bool = True
# ):
#     result = await db.execute(
#         select(models.TargetLinkedInProfile).filter(models.TargetLinkedInProfile.profile_url == profile_url)
#     )
#     db_profile = result.scalars().first()

#     if not db_profile and create_if_not_exists:
#         return await create_target_profile(db, profile_url, user_ids)
#     elif not db_profile:
#         raise ValueError(f"Profile with URL {profile_url} not found")

#     if profile_data:
#         for key, value in profile_data.items():
#             if hasattr(db_profile, key) and key not in ["id", "profile_url", "first_fetched_at", "modified_at"]:
#                 setattr(db_profile, key, value)
#         db_profile.modified_at = datetime.now(timezone.utc)

#     if user_ids is not None:
#         result = await db.execute(select(models.User).filter(models.User.id.in_(user_ids)))
#         db_profile.users = result.scalars().all()

#     await db.commit()
#     await db.refresh(db_profile)
#     return db_profile

def update_target_profile(
    db: Session,
    profile_url: str,
    user_ids: Optional[List[int]],
    profile_data: Optional[Dict] = None,
    create_if_not_exists: bool = True
):
    stmt = select(models.TargetLinkedInProfile).filter(
        models.TargetLinkedInProfile.profile_url == profile_url
    )
    db_profile = db.execute(stmt).scalars().first()

    if not db_profile and create_if_not_exists:
        # Need a sync version of `create_target_profile`
        return create_target_profile_sync(
            db=db,
            profile_url=profile_url,
            user_ids=user_ids,
            profile_data=profile_data
        )
    elif not db_profile:
        raise ValueError(f"Profile with URL {profile_url} not found")

    if profile_data:
        for key, value in profile_data.items():
            if hasattr(db_profile, key) and key not in ["id", "profile_url", "first_fetched_at", "modified_at"]:
                if value is not None:
                    setattr(db_profile, key, value)
        db_profile.modified_at = datetime.now(timezone.utc)

    if user_ids is not None:
        stmt = select(models.User).filter(models.User.id.in_(user_ids))
        db_profile.users = db.execute(stmt).scalars().all()

    db.commit()
    db.refresh(db_profile)
    return db_profile

async def get_target_profiles_by_user(db: AsyncSession, user_id: int):
    result = await db.execute(
        select(models.TargetLinkedInProfile)
        .join(models.user_target_profiles)
        .filter(models.user_target_profiles.c.user_id == user_id)
    )
    return result.scalars().all()



# async def create_target_profile(
#     db: AsyncSession, 
#     user_id: int,
#     profile_url: str,
#     profile_data: Optional[dict] = None
# ) -> models.TargetLinkedInProfile:
#     if profile_data:
#         db_profile = models.TargetLinkedInProfile(profile_url=profile_url, profile_data=profile_data)
#     else:
#         db_profile = models.TargetLinkedInProfile(profile_url=profile_url)
    
#     user = await get_user_by_id(db, user_id)
#     if user:
#         db_profile.user = user
#         db.add(db_profile)
#         await db.commit()
#         await db.refresh(db_profile)
#         return db_profile

# async def update_target_profile(
#     db: AsyncSession,
#     user_id: int,
#     profile_url: str,
#     profile_data: Optional[dict] = None,
#     create_if_not_exists: bool = True
# ) -> models.TargetLinkedInProfile:
#     # Check if profile exists
#     result = await db.execute(
#         select(models.TargetLinkedInProfile).filter(models.TargetLinkedInProfile.profile_url == profile_url)
#     )
#     db_profile = result.scalars().first()

#     if not db_profile and create_if_not_exists:
#         # Create new profile if it doesn't exist
#         return await create_target_profile(db, user_id, profile_url)
#     elif not db_profile:
#         # Raise error if profile doesn't exist and create_if_not_exists is False
#         raise ValueError(f"Profile with URL {profile_url} not found")

#     # Update profile attributes
#     if profile_data:
#         for key, value in profile_data.items():
#             if hasattr(db_profile, key) and key not in ["id", "profile_url", "first_fetched_at", "modified_at"]:
#                 setattr(db_profile, key, value)
#         db_profile.modified_at = datetime.now(timezone.utc)

#     # Update users relationship
#     user = await get_user_by_id(db, user_id)
#     if user:
#         db_profile.user = user
#         db.add(db_profile)
#         await db.commit()
#         await db.refresh(db_profile)
#         return db_profile

# async def get_target_profile_by_url(db: AsyncSession, url: str) -> Optional[models.TargetLinkedInProfile]:
#     result = await db.execute(select(models.TargetLinkedInProfile).filter(models.TargetLinkedInProfile.profile_url == url))
#     return result.scalars().first()


# async def list_target_profiles(db: AsyncSession) -> List[models.TargetLinkedInProfile]:
#     result = await db.execute(select(models.TargetLinkedInProfile))
#     return result.scalars().all()


# async def link_user_to_target_profile(db: AsyncSession, user_id: int, profile_id: int) -> Optional[models.TargetLinkedInProfile]:
#     user = await get_user_by_id(db, user_id)
#     profile = await db.get(models.TargetLinkedInProfile, profile_id)
#     if user and profile:
#         user.target_profiles.append(profile)
#         await db.commit()
#         await db.refresh(profile)
#         return profile
#     return None





# --------------------------
# Actions
# --------------------------
# async def create_action_async(
#     db: AsyncSession,
#     user_id: int,
#     outreach_profile_id: int,
#     target_profile_id: int,
#     action_type: str,
#     status: str,
#     details: Optional[dict] = None,
# ) -> models.Action:
#     action = models.Action(
#         user_id=user_id,
#         outreach_profile_id=outreach_profile_id,
#         target_profile_id=target_profile_id,
#         action_type=action_type,
#         status=status,
#         details=details,
#     )
#     db.add(action)
#     await db.commit()
#     await db.refresh(action)
#     return action

def create_action(
    db: Session,
    user_id: int,
    outreach_profile_id: int,
    target_profile_id: int,
    action_type: str,
    status: str,
    details: Optional[dict] = None,
    chat_history_id: Optional[int] = None
) -> models.Action:
    action = models.Action(
        user_id=user_id,
        outreach_profile_id=outreach_profile_id,
        target_profile_id=target_profile_id,
        action_type=action_type,
        status=status,
        details=details,
        chat_history_id=chat_history_id
    )
    db.add(action)
    db.commit()
    db.refresh(action)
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

# --------------------------
# Celery tasks
# --------------------------
async def get_task_result(db: AsyncSession, task_id: str):
    result = await db.execute(
        select(models.Action).filter(models.Action.details["task_id"].astext == task_id)
    )
    return result.scalars().first()

# --------------------------
# Chat History
# --------------------------

async def list_chat_history_for_user(db: AsyncSession, user_id: int) -> List[models.ChatHistory]:
    result = await db.execute(select(models.ChatHistory).filter(models.ChatHistory.user_id == user_id))
    return result.scalars().all()

# async def list_chat_history_for_outreach_profile(db: AsyncSession, outreach_profile_id: int) -> List[models.ChatHistory]:
#     result = await db.execute(select(models.ChatHistory).filter(models.ChatHistory.outreach_profile_id == outreach_profile_id))
#     return result.scalars().all()

# async def list_chat_history_for_target_profile(db: AsyncSession, target_profile_id: int) -> List[models.ChatHistory]:
#     result = await db.execute(select(models.ChatHistory).filter(models.ChatHistory.target_profile_id == target_profile_id))
#     return result.scalars().all()

async def list_one_chat_history(db: AsyncSession, outreach_profile_id: int, target_profile_id: int) -> List[models.ChatHistory]:
    result = await db.execute(
        select(models.ChatHistory).filter(
            models.ChatHistory.outreach_profile_id == outreach_profile_id,
            models.ChatHistory.target_profile_id == target_profile_id
        )
    )
    return result.scalars().all()

# async def create_chat_history(
#     db: AsyncSession,
#     user_id: int,
#     outreach_profile_id: int,
#     target_profile_id: int,
#     message_role: str,
#     message: str,
# ) -> models.ChatHistory:
#     chat_entry = models.ChatHistory(
#         user_id=user_id,
#         outreach_profile_id=outreach_profile_id,
#         target_profile_id=target_profile_id,
#         message_role=message_role,
#         content=message
#     )
#     db.add(chat_entry)
#     await db.commit()
#     await db.refresh(chat_entry)
#     return chat_entry

def create_chat_history(
    db: Session,
    user_id: int,
    outreach_profile_id: int,
    target_profile_id: int,
    message_role: str,
    message: str,
) -> models.ChatHistory:
    chat_entry = models.ChatHistory(
        user_id=user_id,
        outreach_profile_id=outreach_profile_id,
        target_profile_id=target_profile_id,
        message_role=message_role,
        content=message
    )
    db.add(chat_entry)
    db.commit()
    db.refresh(chat_entry)
    return chat_entry


