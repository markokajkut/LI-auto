import uuid
from sqlalchemy import select, desc, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session
from typing import List, Optional, Dict
from datetime import datetime, timezone
from app import models
from app.utils.helpers import extract_template_variables, normalize_timedelta_to_standard_format
from app.errors import ProfileNotFoundError
from app.settings import FERNET, PWD_CONTEXT, logger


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
    db.flush()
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



# async def create_target_profile(
#     db: AsyncSession,
#     url: str,
#     user_ids: List[int]
# ):
#     db_profile = models.TargetLinkedInProfile(profile_url=url)
#     if user_ids:
#         result = await db.execute(select(models.User).filter(models.User.id.in_(user_ids)))
#         db_profile.users = result.scalars().all()
#     db.add(db_profile)
#     await db.commit()
#     await db.refresh(db_profile)
#     return db_profile

async def create_target_profile(
    db: AsyncSession,
    outreach_profile_id: int,
    target_url: str
):
    db_profile = models.TargetLinkedInProfile(outreach_profile_id=outreach_profile_id, profile_url=target_url)
    # if user_ids:
    #     result = await db.execute(select(models.User).filter(models.User.id.in_(user_ids)))
    #     db_profile.users = result.scalars().all()
    db.add(db_profile)
    await db.commit()
    await db.refresh(db_profile)
    return db_profile

async def bulk_create_target_profiles(
    db: AsyncSession,
    outreach_profile_id: int,
    target_urls: list[str],
) -> list[models.TargetLinkedInProfile]:
    """
    Create multiple TargetLinkedInProfile records for a given outreach profile.
    Returns existing profiles if they already exist, creates new ones for new URLs.
    Returns the complete list of ORM objects (both existing and newly created).
    """
    # Remove duplicates within the provided list
    unique_urls = list(set(target_urls))

    # Get existing profiles for this outreach_profile
    existing_profiles_result = await db.execute(
        select(models.TargetLinkedInProfile)
        .where(
            models.TargetLinkedInProfile.outreach_profile_id == outreach_profile_id,
            models.TargetLinkedInProfile.profile_url.in_(unique_urls)
        )
    )
    existing_profiles = existing_profiles_result.scalars().all()
    existing_urls = {profile.profile_url for profile in existing_profiles}

    # Filter out existing URLs to find new ones
    new_urls = [url for url in unique_urls if url not in existing_urls]

    # Prepare ORM objects for new profiles
    new_profiles = []
    if new_urls:
        new_profiles = [
            models.TargetLinkedInProfile(
                outreach_profile_id=outreach_profile_id,
                profile_url=url
            )
            for url in new_urls
        ]

        # Add and commit all new profiles at once
        db.add_all(new_profiles)
        await db.commit()

        # Refresh only newly added objects
        for obj in new_profiles:
            await db.refresh(obj)

    # Combine existing and new profiles, maintaining the order of input URLs
    all_profiles = []
    url_to_profile = {profile.profile_url: profile for profile in existing_profiles + new_profiles}
    
    for url in unique_urls:
        if url in url_to_profile:
            all_profiles.append(url_to_profile[url])

    logger.info(f"Bulk create target profiles: {len(existing_profiles)} existing, {len(new_profiles)} new, {len(all_profiles)} total")
    
    return all_profiles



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



# --------------------------
# Campaign Templates
# --------------------------
async def create_campaign_template_record(
    db: AsyncSession,
    user_id: int,
    #number_of_steps: int,
    payload_steps: List[dict],
    name: Optional[str],
    description: Optional[str],
) -> dict:
    
    # Create the campaign template
    new_campaign_template = models.CampaignTemplate(
        user_id=user_id,
        name=name,
        description=description,
        number_of_steps=len(payload_steps),
        created_at=datetime.now(timezone.utc),
    )
    db.add(new_campaign_template)
    await db.flush()  # make new_campaign.id available before commit

    step_templates = []
    all_variables = []
    # Create the steps
    for step in payload_steps:
        # Extract variables from both message_template and additional_note_template
        all_step_variables = set()
        
        # Extract from message template
        if step.message_template:
            try:
                message_vars = extract_template_variables(step.message_template)
                all_step_variables.update(message_vars)
                logger.info(f"Extracted variables from message template: {message_vars}")
            except Exception as e:
                logger.error(f"Error extracting variables from message template '{step.message_template}': {e}")

        # Extract from additional note template
        if step.additional_note_template:
            try:
                note_vars = extract_template_variables(step.additional_note_template)
                all_step_variables.update(note_vars)
                logger.info(f"Extracted variables from additional note template: {note_vars}")
            except Exception as e:
                logger.error(f"Error extracting variables from additional note template '{step.additional_note_template}': {e}")

        # Convert to list for database storage (PostgreSQL ARRAY)
        variables_list = list(all_step_variables)
        logger.info(f"Final variables list for step {step.step_number}: {variables_list}")

        # Normalize delay_timestamp to ensure consistent database storage format
        normalized_delay = normalize_timedelta_to_standard_format(step.delay_timestamp)
        logger.info(f"Normalized delay_timestamp for step {step.step_number}: {normalized_delay}")

        step_templates.append(
            models.CampaignStepTemplate(
                campaign_template_id=new_campaign_template.id,
                step_number=step.step_number,
                action=step.action,
                additional_note_template=step.additional_note_template,
                delay_timestamp=normalized_delay,  # Use normalized timedelta
                message_template=step.message_template,
                variables=variables_list  # Use the properly formatted list
            )
        )
        
    db.add_all(step_templates)
    await db.commit()
    await db.refresh(new_campaign_template)

    all_variables.extend(variables_list)

    return {
        "template": new_campaign_template,
        "required_variables": all_variables
    }

async def get_required_variables_for_template(db: AsyncSession, template_id: int) -> list[str]:
    result = await db.execute(
        select(models.CampaignStepTemplate).where(models.CampaignStepTemplate.campaign_template_id == template_id)
    )

    steps = result.scalars().all()  # ✅ returns list of ORM objects

    # Collect all step.variables lists, skipping None
    all_vars = [set(step.variables or []) for step in steps]

    # Flatten and deduplicate
    variables = sorted(set().union(*all_vars)) if all_vars else []
    return variables

async def get_template_by_id(db: AsyncSession, campaign_template_id: int):
    campaign_template = await db.execute(
        select(models.CampaignTemplate).where(models.CampaignTemplate.id == campaign_template_id)
    )
    return campaign_template.scalars().first()

async def get_step_templates_by_id(db: AsyncSession, campaign_template_id: int):
    step_templates = await db.execute(
        select(models.CampaignStepTemplate)
        .where(models.CampaignStepTemplate.campaign_template_id == campaign_template_id)
        .order_by(models.CampaignStepTemplate.step_number)
    )
    return step_templates.scalars().all()

# --------------------------
# Campaign History
# --------------------------
async def bulk_create_campaign_histories_with_steps(
    db: AsyncSession,
    user_id: int,
    outreach_profile_id: int,
    campaign_template_id: int,
    target_profile_ids: list[int],
    step_templates: list,
) -> tuple[list[models.CampaignHistory], list[models.CampaignStepHistory], list[models.Action]]:
    """
    Create campaign histories, their step histories, and corresponding action records in bulk.
    Every campaign step creates an action record for tracking purposes.
    """
    # --- 1️⃣ Create CampaignHistory rows ---
    histories = [
        models.CampaignHistory(
            user_id=user_id,
            outreach_profile_id=outreach_profile_id,
            target_profile_id=target_profile_id,
            campaign_template_id=campaign_template_id,
            number_of_steps=len(step_templates),
            status="active",
            details={"message": "campaign_started_successfully"}
        )
        for target_profile_id in target_profile_ids
    ]

    db.add_all(histories)
    await db.flush()  # flush to get `id` for each history

    # --- 2️⃣ Create CampaignStepHistory and Action rows ---
    step_histories = []
    actions = []
    
    for history in histories:
        for step in step_templates:
            # Create step history record
            step_history = models.CampaignStepHistory(
                campaign_history_id=history.id,
                campaign_runtime_id=history.runtime_id,
                step_number=step.step_number,
                action=step.action,
                status="pending",
                details={"message": "step_created_successfully"}
            )
            step_histories.append(step_history)
            
            # Create corresponding action record for tracking
            action = models.Action(
                user_id=user_id,
                target_profile_id=history.target_profile_id,
                outreach_profile_id=history.outreach_profile_id,
                action_type=step.action,
                status="pending",
                details={"message": "action_created_for_campaign_step"}
            )
            actions.append(action)

    db.add_all(step_histories)
    db.add_all(actions)
    await db.commit()

    return (histories, step_histories, actions)


async def get_campaign_history_by_id(db: AsyncSession, campaign_history_id: int):
    history = await db.execute(
        select(models.CampaignHistory)
        .where(
            models.CampaignHistory.id == campaign_history_id
        )
    )
    return history.scalars().first()

async def get_campaign_steps_history_by_history_id(db: AsyncSession, campaign_history_id: int):
    steps = await db.execute(
        select(models.CampaignStepHistory)
        .where(models.CampaignStepHistory.campaign_history_id == campaign_history_id)
        .order_by(models.CampaignStepHistory.step_number)
    )
    return steps.scalars().all()

async def get_latest_campaign_step_by_history_id(db: AsyncSession, campaign_history_id: int) -> int|None:
    result = await db.execute(
        select(models.CampaignStepHistory)
        .where(models.CampaignStepHistory.campaign_history_id == campaign_history_id)
        .order_by(desc(models.CampaignStepHistory.step_number))
        .limit(1)
    )
    return result.scalar_one_or_none()

async def get_target_profile_count_for_campaign(db: AsyncSession, campaign_history_id: int) -> int|None:
    """
    Return number of unique target profiles associated with a campaign run.
    """
    result = await db.execute(
        select(func.count(func.distinct(models.CampaignHistory.target_profile_id)))
        .where(models.CampaignHistory.campaign_history_id == campaign_history_id)
    )
    return result.scalar_one_or_none()




# async def create_campaign_history_record(
#         db: AsyncSession,
#         user_id: int,
#         outreach_profile_id: int,
#         target_profile_id: int,
#         campaign_template_id: int,
#         campaign_step: int,
#         number_of_steps: int,
#         step_templates: List[models.CampaignStepTemplate]
# ):
#     history_entry = models.CampaignHistory(
#         user_id=user_id,
#         outreach_profile_id=outreach_profile_id,
#         target_profile_id=target_profile_id,
#         campaign_template_id=campaign_template_id,
#         number_of_steps=number_of_steps,
#         status="active",
#     )
#     db.add(history_entry)
#     history_obj = await db.flush()

#         # Initialize step history entries
#         for step in step_templates:
#             db.add(
#                 models.CampaignStepHistory(
#                     campaign_history_id=history.id,
#                     step_number=step.step_number,
#                     action=step.action,
#                     status="pending",
#                 )
#             )
#         campaign_histories.append(history)

#     await db.commit()
