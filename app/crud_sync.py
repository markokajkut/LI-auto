import uuid
from sqlalchemy import select, desc, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session
from typing import List, Optional, Dict
from datetime import datetime, timezone
from app.celery_app import celery_app
from app import models
from app.utils.helpers import extract_template_variables, normalize_timedelta_to_standard_format
from app.errors import ProfileNotFoundError
from app.settings import FERNET, PWD_CONTEXT, logger

# --------------------------
# User
# --------------------------
def get_user_by_id(db: Session, user_id: int) -> Optional[models.User]:
    result = db.execute(select(models.User).filter(models.User.id == user_id))
    return result.scalars().first()

# --------------------------
# Outreach LinkedIn Profile
# --------------------------
def get_outreach_profile_by_id(db: Session, profile_id: int):
    result = db.execute(
        select(models.OutreachLinkedInProfile)
        .where(
            models.OutreachLinkedInProfile.id == profile_id
        )
    )
    return result.scalars().first()

# --------------------------
# Target LinkedIn Profile
# --------------------------
def get_target_profile_by_url(db: Session, profile_url: str):
    result = db.execute(
        select(models.TargetLinkedInProfile).filter(models.TargetLinkedInProfile.profile_url == profile_url)
    )
    return result.scalars().first()

def create_target_profile(
    db: Session,
    profile_url: str,
    # user_ids: List[int],
    profile_data: Optional[Dict] = None
):
    db_profile = models.TargetLinkedInProfile(profile_url=profile_url)
    # if user_ids:
    #     result = db.execute(select(models.User).filter(models.User.id.in_(user_ids)))
    #     db_profile.users = result.scalars().all()

    if profile_data:
        for key, value in profile_data.items():
            if hasattr(db_profile, key) and key not in ["id", "profile_url", "first_fetched_at", "modified_at"]:
                setattr(db_profile, key, value)
        db_profile.modified_at = datetime.now(timezone.utc)

    db.add(db_profile)
    db.commit()
    db.refresh(db_profile)
    return db_profile

def update_target_profile(
    db: Session,
    profile_url: str,
    # user_ids: Optional[List[int]],
    profile_data: Optional[Dict] = None,
    create_if_not_exists: bool = True
):
    stmt = select(models.TargetLinkedInProfile).filter(
        models.TargetLinkedInProfile.profile_url == profile_url
    )
    db_profile = db.execute(stmt).scalars().first()

    if not db_profile and create_if_not_exists:
        # Need a sync version of `create_target_profile`
        return create_target_profile(
            db=db,
            profile_url=profile_url,
            #user_ids=user_ids,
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

    # if user_ids is not None:
    #     stmt = select(models.User).filter(models.User.id.in_(user_ids))
    #     db_profile.users = db.execute(stmt).scalars().all()

    db.commit()
    db.refresh(db_profile)
    return db_profile

# --------------------------
# LinkedIn Session
# --------------------------
def get_linkedin_session(db: Session, outreach_profile_id: int):
    result = db.execute(
        select(models.LinkedInSession).filter(models.LinkedInSession.outreach_profile_id == outreach_profile_id)
    )
    return result.scalars().first()

def save_linkedin_session(db: Session, outreach_profile_id: int, cookies: str, user_agent: str):
    session = get_linkedin_session(db, outreach_profile_id)
    encrypted_cookies = FERNET.encrypt(cookies.encode())

    if session:
        session.cookies = encrypted_cookies.decode()
        session.user_agent = user_agent
    else:
        # Get user_id from outreach_profile_id
        outreach_profile = get_outreach_profile_by_id(db, outreach_profile_id)
        if not outreach_profile:
            raise ValueError(f"Outreach profile with ID {outreach_profile_id} not found")
        
        session = models.LinkedInSession(
            outreach_profile_id=outreach_profile_id,
            user_id=outreach_profile.user_id,  # Add the required user_id
            cookies=encrypted_cookies.decode(),
            user_agent=user_agent,
        )
        db.add(session)

    db.commit()
    db.refresh(session)
    return session

# --------------------------
# Action
# --------------------------
# def create_action(
#     db: Session,
#     user_id: int,
#     outreach_profile_id: int,
#     target_profile_id: int,
#     action_type: str,
#     status: str,
#     details: Optional[dict] = None,
#     chat_history_id: Optional[int] = None
# ) -> models.Action:
#     action = models.Action(
#         user_id=user_id,
#         outreach_profile_id=outreach_profile_id,
#         target_profile_id=target_profile_id,
#         action_type=action_type,
#         status=status,
#         details=details,
#         chat_history_id=chat_history_id
#     )
#     db.add(action)
#     db.commit()
#     db.refresh(action)
#     return action

# --------------------------
# Chat History
# --------------------------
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

# --------------------------
# Campaign Tracking (Sync - for Celery tasks)
# --------------------------
def create_campaign_history(
    db: Session,
    user_id: int,
    campaign_runtime_id: uuid.UUID,
    outreach_profile_id: int,
    target_profile_id: int,
    campaign_template_id: int,
    number_of_steps: int,
    status: str = "active"
) -> models.CampaignHistory:
    campaign_history = models.CampaignHistory(
        user_id=user_id,
        runtime_id=campaign_runtime_id,
        outreach_profile_id=outreach_profile_id,
        target_profile_id=target_profile_id,
        campaign_template_id=campaign_template_id,
        number_of_steps=number_of_steps,
        status=status
    )
    db.add(campaign_history)
    db.commit()
    db.refresh(campaign_history)
    return campaign_history

def get_campaign_history_by_id(db: Session, campaign_history_id: int) -> Optional[models.CampaignHistory]:
    """Get campaign history by ID."""
    return db.query(models.CampaignHistory).filter(
        models.CampaignHistory.id == campaign_history_id
    ).first()

def create_campaign_step_history(
    db: Session,
    campaign_history_id: int,
    campaign_runtime_id: uuid.UUID,
    step_number: int,
    action: str,
    status: str,
    details: Optional[Dict] = None
) -> models.CampaignStepHistory:

    campaign_step_history = models.CampaignStepHistory(
        campaign_history_id=campaign_history_id,
        campaign_runtime_id=campaign_runtime_id,
        step_number=step_number,
        action=action,
        status=status,
        details=details
    )
    db.add(campaign_step_history)
    db.commit()
    db.refresh(campaign_step_history)
    return campaign_step_history

def get_campaign_history_by_runtime_id(db: Session, runtime_id: uuid.UUID) -> Optional[models.CampaignHistory]:
    """
    Get campaign history by runtime_id (UUID).
    Used in Celery tasks to track campaign progress.
    """
    return db.query(models.CampaignHistory).filter(
        models.CampaignHistory.runtime_id == runtime_id
    ).first()


def update_campaign_history_status(
    db: Session, 
    campaign_history_id: int, 
    status: str,
    finished_on_step_number: Optional[int] = None,
    details: Optional[Dict] = None
) -> models.CampaignHistory:
    """
    Update campaign history status and details.
    Used when campaign completes, fails, or is paused.
    """
    campaign_history = db.query(models.CampaignHistory).filter(
        models.CampaignHistory.id == campaign_history_id
    ).first()
    
    if not campaign_history:
        raise ValueError(f"Campaign history {campaign_history_id} not found")
    
    campaign_history.status = status
    campaign_history.modified_at = datetime.now(timezone.utc)
    
    if finished_on_step_number is not None:
        campaign_history.finished_on_step_number = finished_on_step_number
    
    if details:
        campaign_history.details = details
    
    db.commit()
    db.refresh(campaign_history)
    return campaign_history


def get_campaign_step_history(
    db: Session,
    campaign_history_id: int,
    step_number: int
) -> Optional[models.CampaignStepHistory]:
    """
    Get a specific step history record.
    """
    return db.query(models.CampaignStepHistory).filter(
        models.CampaignStepHistory.campaign_history_id == campaign_history_id,
        models.CampaignStepHistory.step_number == step_number
    ).first()


def update_campaign_step_history_status(
    db: Session,
    campaign_history_id: int,
    step_number: int,
    status: str,
    details: Optional[Dict] = None
) -> models.CampaignStepHistory:
    """
    Update a campaign step status.
    Used to track step progress: pending -> in_progress -> completed/failed
    """
    step_history = get_campaign_step_history(db, campaign_history_id, step_number)
    
    if not step_history:
        raise ValueError(f"Step history not found for campaign {campaign_history_id}, step {step_number}")
    
    step_history.status = status
    step_history.modified_at = datetime.now(timezone.utc)
    
    if details:
        step_history.details = details
    
    db.commit()
    db.refresh(step_history)
    return step_history


def create_action(
    db: Session,
    user_id: int,
    outreach_profile_id: int,
    target_profile_id: int,
    action_type: str,
    status: str,
    chat_history_id: Optional[int] = None,
    details: Optional[Dict] = None
) -> models.Action:
    """
    Create an action record for campaign tracking.
    Actions: connection_request, send_message, profile_view, etc.
    """
    action = models.Action(
        user_id=user_id,
        outreach_profile_id=outreach_profile_id,
        target_profile_id=target_profile_id,
        action_type=action_type,
        status=status,
        chat_history_id=chat_history_id,
        details=details or {}
    )
    db.add(action)
    db.commit()
    db.refresh(action)
    logger.info(f"Action created: {action_type} for target {target_profile_id} - status: {status}")
    return action


def get_target_profile_by_id(db: Session, target_profile_id: int) -> Optional[models.TargetLinkedInProfile]:
    """
    Get target profile by ID (sync version for Celery tasks).
    """
    return db.query(models.TargetLinkedInProfile).filter(
        models.TargetLinkedInProfile.id == target_profile_id
    ).first()


def get_campaign_history_by_target_and_template(
    db: Session,
    target_profile_id: int,
    campaign_template_id: int,
    outreach_profile_id: int
) -> Optional[models.CampaignHistory]:
    """
    Get campaign history for a specific target, template, and outreach profile.
    Used to check if a campaign is already running for this target.
    """
    return db.query(models.CampaignHistory).filter(
        models.CampaignHistory.target_profile_id == target_profile_id,
        models.CampaignHistory.campaign_template_id == campaign_template_id,
        models.CampaignHistory.outreach_profile_id == outreach_profile_id,
        models.CampaignHistory.status == "active"
    ).first()


# def create_chat_history(
#     db: Session,
#     user_id: int,
#     outreach_profile_id: int,
#     target_profile_id: int,
#     message_role: str,
#     content: str
# ) -> models.ChatHistory:
#     """
#     Create a chat history record (sync version for Celery tasks).
#     message_role: 'outbound' or 'inbound'
#     """
#     chat = models.ChatHistory(
#         user_id=user_id,
#         outreach_profile_id=outreach_profile_id,
#         target_profile_id=target_profile_id,
#         message_role=message_role,
#         content=content
#     )
#     db.add(chat)
#     db.commit()
#     db.refresh(chat)
#     logger.info(f"Chat history created: {message_role} message for target {target_profile_id}")
#     return chat


def get_user_id_by_outreach_profile(db: Session, outreach_profile_id: int) -> Optional[int]:
    """
    Get user_id from outreach_profile_id.
    Helper function for Celery tasks.
    """
    outreach_profile = db.query(models.OutreachLinkedInProfile).filter(
        models.OutreachLinkedInProfile.id == outreach_profile_id
    ).first()
    
    if outreach_profile:
        return outreach_profile.user_id
    return None


def get_all_active_campaign_histories_for_target(
    db: Session,
    target_profile_id: int
) -> List[models.CampaignHistory]:
    """
    Get all active campaigns for a target profile.
    Used to check what campaigns are currently running.
    """
    return db.query(models.CampaignHistory).filter(
        models.CampaignHistory.target_profile_id == target_profile_id,
        models.CampaignHistory.status == "active"
    ).all()


def pause_all_campaigns_for_target(
    db: Session,
    target_profile_id: int,
    reason: str = "Target responded"
) -> List[models.CampaignHistory]:
    """
    Pause all active campaigns for a target.
    Used when target responds or other conditions require pausing.
    """
    active_campaigns = get_all_active_campaign_histories_for_target(db, target_profile_id)
    
    for campaign in active_campaigns:
        campaign.status = "paused"
        campaign.details = campaign.details or {}
        campaign.details["pause_reason"] = reason
        campaign.modified_at = datetime.now(timezone.utc)
    
    db.commit()
    logger.info(f"Paused {len(active_campaigns)} campaigns for target {target_profile_id}")
    return active_campaigns


# --------------------------
# Scheduled Campaign Tasks
# --------------------------

def create_scheduled_campaign_task(
    db: Session,
    target_profile_id: int,
    step_number: int,
    celery_task_id: str,
    task_name: str,
    scheduled_at: datetime,
    campaign_history_id: Optional[int] = None,
    campaign_step_history_id: Optional[int] = None,
    details: Optional[Dict] = None
) -> models.ScheduledCampaignTask:
    """
    Create a record of a scheduled Celery task for campaign step.
    """
    scheduled_task = models.ScheduledCampaignTask(
        campaign_history_id=campaign_history_id,
        campaign_step_history_id=campaign_step_history_id,
        target_profile_id=target_profile_id,
        step_number=step_number,
        celery_task_id=celery_task_id,
        task_name=task_name,
        scheduled_at=scheduled_at,
        status="scheduled",
        details=details or {}
    )
    db.add(scheduled_task)
    db.commit()
    db.refresh(scheduled_task)
    logger.info(f"Scheduled task {celery_task_id} for step {step_number} at {scheduled_at}")
    return scheduled_task


def get_scheduled_tasks_for_campaign(
    db: Session,
    campaign_history_id: int
) -> List[models.ScheduledCampaignTask]:
    """
    Get all scheduled tasks for a campaign.
    """
    return db.query(models.ScheduledCampaignTask).filter(
        models.ScheduledCampaignTask.campaign_history_id == campaign_history_id
    ).all()


def update_scheduled_task_status(
    db: Session,
    celery_task_id: str,
    status: str,
    executed_at: Optional[datetime] = None
) -> Optional[models.ScheduledCampaignTask]:
    """
    Update the status of a scheduled task.
    """
    scheduled_task = db.query(models.ScheduledCampaignTask).filter(
        models.ScheduledCampaignTask.celery_task_id == celery_task_id
    ).first()
    
    if not scheduled_task:
        return None
    
    scheduled_task.status = status
    if executed_at:
        scheduled_task.executed_at = executed_at
    
    db.commit()
    db.refresh(scheduled_task)
    return scheduled_task


def cancel_scheduled_tasks_for_campaign(
    db: Session,
    campaign_history_id: int
) -> int:
    """
    Cancel all pending scheduled tasks for a campaign.
    Returns number of tasks cancelled.
    """
    scheduled_tasks = db.query(models.ScheduledCampaignTask).filter(
        models.ScheduledCampaignTask.campaign_history_id == campaign_history_id,
        models.ScheduledCampaignTask.status == "scheduled"
    ).all()
    
    cancelled_count = 0
    for task in scheduled_tasks:
        try:
            # Revoke the Celery task
            celery_app.control.revoke(task.celery_task_id, terminate=True)
            task.status = "cancelled"
            cancelled_count += 1
        except Exception as e:
            logger.error(f"Failed to cancel task {task.celery_task_id}: {e}")
    
    db.commit()
    logger.info(f"Cancelled {cancelled_count} scheduled tasks for campaign {campaign_history_id}")
    return cancelled_count
