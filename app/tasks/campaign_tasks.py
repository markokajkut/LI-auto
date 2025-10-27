import time
from datetime import datetime, timezone, timedelta
from app import models
from app.utils import render_message
from app.celery_app import celery_app
from typing import Optional
from app.crud_sync import (
    get_user_by_id,
    get_outreach_profile_by_id,
    create_action, 
    update_target_profile,
    create_chat_history,
    get_target_profile_by_url,
    get_target_profile_by_id,
    get_user_id_by_outreach_profile,
    update_campaign_history_status,
    update_campaign_step_history_status,
    create_action,
    create_chat_history,
    pause_all_campaigns_for_target
)
from app.database import SyncSessionLocal
from app.settings import logger, CELERY_WORKER_CHECK_INTERVAL, FERNET
from app.services.session_manager_service import LinkedInSessionManager


@celery_app.task(name="app.tasks.campaign_tasks.run_campaign", bind=True)
def run_campaign_task(
    self,
    campaign_payload_dict,
    campaign_step_templates_list
):
    """
    Main orchestration Celery task for running a multi-step campaign.
    """
    logger.info(f"{self.request.id}: Running campaign task started...")
    campaign_template_id = campaign_payload_dict.get("campaign_template_id")
    outreach_profile_id = campaign_payload_dict.get("outreach_profile_id")
    target_profiles = campaign_payload_dict.get("target_profiles")

    for target in target_profiles:
        run_campaign_for_one_target.delay(
            profile_url=target["url"],
            variables=target["variables"],
            campaign_step_templates_list=campaign_step_templates_list,
            outreach_profile_id=outreach_profile_id,
            campaign_template_id=campaign_template_id
        )
    return {"status": "success"}

@celery_app.task(name="app.tasks.campaign_tasks.run_campaign_for_one_target", bind=True)
def run_campaign_for_one_target(
    self,
    profile_url: str,
    variables: dict,
    campaign_step_templates_list: list,
    outreach_profile_id: int,
    campaign_template_id: int,
):
    celery_task_id = self.request.id
    logger.info(f"{celery_task_id}: Running campaign for target {profile_url}...")
    
    # Get user_id and target_profile_id
    with SyncSessionLocal() as db:
        user_id = get_user_id_by_outreach_profile(db, outreach_profile_id)
        if not user_id:
            logger.error(f"{celery_task_id}: Could not find user_id for outreach_profile {outreach_profile_id}")
            return {"status": "failed", "error": "user_not_found"}
        
        target_profile = get_target_profile_by_url(db, profile_url)
        if not target_profile:
            logger.error(f"{celery_task_id}: Could not find target_profile for {profile_url}")
            return {"status": "failed", "error": "target_profile_not_found"}
        target_profile_id = target_profile.id

    for step in sorted(campaign_step_templates_list, key=lambda s: s["step_number"]):
        action = step["action"]
        step_number = step["step_number"]
        delay_seconds = step["delay_timestamp"]  # Now it's already in seconds
        logger.info(f"{celery_task_id}: Step {step_number} - Action: {action}, Delay: {delay_seconds} seconds")
        
        if action == "send_connection":
            if step["additional_note_template"]:
                additional_note_rendered = render_message(step["additional_note_template"], variables)
            else:
                additional_note_rendered = None

            # Execute connection request synchronously within this task (no subtask)
            logger.info(f"{celery_task_id}: Sending connection request to {profile_url}...")
            
            # Create LinkedIn service
            session_manager = LinkedInSessionManager()
            linkedin_service = session_manager.get_service(outreach_profile_id)

            # Initial profile fetch
            profile_data = linkedin_service.fetch_profile_info(profile_url)
            if not profile_data:
                logger.error(f"{celery_task_id}: Couldn't fetch data for {profile_url}")
                session_manager.close_service(outreach_profile_id)
                
                with SyncSessionLocal() as db:
                    create_action(
                        db, user_id, outreach_profile_id, target_profile_id,
                        "fetch_profile", "failed",
                        details={
                            "celery_task_id": celery_task_id, 
                            "step_number": step_number,
                            "function": "initial_fetch_profile",
                        }
                    )
                
                return {"status": "failed", "error": "fetch_info_failed"}
            
            with SyncSessionLocal() as db:
                update_target_profile(db, profile_url, profile_data)
                create_action(
                    db, user_id, outreach_profile_id, target_profile_id,
                    "fetch_profile", "success",
                    details={
                        "celery_task_id": celery_task_id, 
                        "step_number": step_number,
                        "function": "initial_fetch_profile",
                    }
                )

            # Check if already connected
            if profile_data.get("connected"):
                logger.info(f"{celery_task_id}: ✅ Already connected with {profile_url}")
                session_manager.close_service(outreach_profile_id)
                with SyncSessionLocal() as db:
                    create_action(
                        db, user_id, outreach_profile_id, target_profile_id,
                        "connection_request", "already_connected",
                        details={
                            "celery_task_id": celery_task_id, 
                            "step_number": step_number,

                        }
                    )
                return {"status": "success", "profile_url": profile_url, "already_connected": True}
            
            # Check if connection pending
            if profile_data.get("connection_pending"):
                logger.info(f"{celery_task_id}: ✅ Connection pending with {profile_url}")
                session_manager.close_service(outreach_profile_id)
                with SyncSessionLocal() as db:
                    create_action(
                        db, user_id, outreach_profile_id, target_profile_id,
                        "connection_request", "connection_pending",
                        details={
                            "celery_task_id": celery_task_id, 
                            "step_number": step_number,
                        }
                    )
                return {"status": "success", "profile_url": profile_url, "connection_pending": True}
                
            # Send connection request
            logger.info(f"{celery_task_id}: Not connected, sending connection request...")
            request_response = linkedin_service.send_connection_request(profile_url, message=additional_note_rendered)
            session_manager.close_service(outreach_profile_id)
            
            if not request_response:
                logger.error(f"{celery_task_id}: Failed to send connection request to {profile_url}")
                
                with SyncSessionLocal() as db:
                    create_action(
                        db, user_id, outreach_profile_id, target_profile_id,
                        "connection_request", "failed",
                        details={
                            "celery_task_id": celery_task_id, 
                            "step_number": step_number
                        }
                    )
                
                return {"status": "failed", "error": "connection_request_failed"}
            
            logger.info(f"{celery_task_id}: Connection request sent to {profile_url}")
            
            with SyncSessionLocal() as db:
                create_action(
                    db, user_id, outreach_profile_id, target_profile_id,
                    "connection_request", "success",
                    details={
                        "celery_task_id": celery_task_id, 
                        "step_number": step_number, 
                        "additional_message": additional_note_rendered if additional_note_rendered else None
                    }
                )
            
            # Start watcher task (non-blocking)
            logger.info(f"{celery_task_id}: Starting connection watcher...")
            # start_connection_watch_task.delay(profile_url, outreach_profile_id, delay_seconds)
            connection_watcher = start_connection_watch_task(celery_task_id, profile_url, outreach_profile_id, delay_seconds)
            if connection_watcher.get("connected"):
                logger.info(f"{celery_task_id}: Connection accepted for {profile_url}")
                with SyncSessionLocal() as db:
                    create_action(
                        db, user_id, outreach_profile_id, target_profile_id,
                        "connection_request", "success",
                        details={"celery_task_id": celery_task_id, "step_number": step_number}
                    )
                continue
            else:
            # # Wait until status changes or timeout occurs
            # is_connected = wait_until_connected_or_timeout(celery_task_id, profile_url, delay_seconds)
            # if not is_connected:
                logger.error(f"{celery_task_id}: {profile_url} did not accept connection request within {delay_seconds} seconds. Aborting.")
                
                with SyncSessionLocal() as db:
                    create_action(
                        db, user_id, outreach_profile_id, target_profile_id,
                        "connection_request", "timeout",
                        details={"celery_task_id": celery_task_id, "step_number": step_number, "timeout_seconds": delay_seconds}
                    )
                
                return {"status": "failed", "error": "connection_request_not_accepted", "reason": "timeout"}
            
            # # Connection accepted!
            # logger.info(f"{celery_task_id}: ✅ Connection accepted for {profile_url}")
            # with SyncSessionLocal() as db:
            #     create_action(
            #         db, user_id, outreach_profile_id, target_profile_id,
            #         "connection_accepted", "success",
            #         details={"celery_task_id": celery_task_id, "step_number": step_number}
            #     )
    
    logger.info(f"{celery_task_id}: Campaign completed successfully for {profile_url}")
    return {"status": "success", "profile_url": profile_url}

def wait_until_connected_or_timeout(
        celery_task_id: str,
        profile_url: str, 
        timeout_seconds: float,
        check_interval: int = CELERY_WORKER_CHECK_INTERVAL
) -> bool:
    """
    Polls the database every `check_interval` seconds until the target profile
    becomes connected or until timeout is reached.

    Returns True if connected within timeout, False otherwise.
    """
    logger.info(f"{celery_task_id}: Waiting until connected or timeout for {profile_url}...")
    start_time = datetime.now(timezone.utc)

    while (datetime.now(timezone.utc) - start_time).total_seconds() < timeout_seconds:
        with SyncSessionLocal() as db:
            # fetch the latest profile data
            profile = db.query(models.TargetLinkedInProfile).filter_by(profile_url=profile_url).first()
        if profile and getattr(profile, "connected", False):
            return True  # connected ✅

        time.sleep(check_interval)  # wait before next DB poll
    logger.warning(f"{celery_task_id}: Connection watch timeout reached for {profile_url}")
    return False  # timeout ❌        


@celery_app.task(name="app.tasks.campaign_tasks.send_connection_request", bind=True)
def send_connection_request_task(
    self,
    outreach_profile_id: int,
    target_profile_url: str,
    additional_message: str = None,
    user_id: int = None,
    target_profile_id: int = None,
    parent_task_id: str = None
):
    """
    Runs once, sends the initial connection request.
    Creates action records for tracking.
    """
    task_id = self.request.id
    logger.info(f"{task_id}: Send connection request task started for {target_profile_url}...")
    
    # Create LinkedIn service using profile ID only
    session_manager = LinkedInSessionManager()
    linkedin_service = session_manager.get_service(outreach_profile_id)

    # Initial profile fetch
    profile_data = linkedin_service.fetch_profile_info(target_profile_url)
    if not profile_data:
        logger.error(f"{task_id}: Couldn't fetch data for {target_profile_url}")
        session_manager.close_service(outreach_profile_id)
        
        # Create failed action
        if user_id and target_profile_id:
            with SyncSessionLocal() as db:
                create_action(
                    db, user_id, outreach_profile_id, target_profile_id,
                    "fetch_profile", "failed",
                    details={"task_id": task_id, "parent_task_id": parent_task_id}
                )
        
        return {"error": "fetch_info_failed"}
    
    with SyncSessionLocal() as db:
        update_target_profile(db, target_profile_url, profile_data)
        
        # Create successful fetch action
        if user_id and target_profile_id:
            create_action(
                db, user_id, outreach_profile_id, target_profile_id,
                "fetch_profile", "success",
                details={"task_id": task_id, "parent_task_id": parent_task_id}
            )

    if profile_data.get("connected"):
        logger.info(f"{task_id}: Already connected with {target_profile_url}")
        session_manager.close_service(outreach_profile_id)
        return {"connected": True}

    # Send connection
    logger.info(f"{task_id}: Not connected, sending connection request to {target_profile_url}...")
    request_response = linkedin_service.send_connection_request(target_profile_url, message=additional_message)
    session_manager.close_service(outreach_profile_id)
    
    if not request_response:
        logger.error(f"{task_id}: Failed to send connection request to {target_profile_url}")
        
        # Create failed action
        if user_id and target_profile_id:
            with SyncSessionLocal() as db:
                create_action(
                    db, user_id, outreach_profile_id, target_profile_id,
                    "connection_request", "failed",
                    details={"task_id": task_id, "parent_task_id": parent_task_id}
                )
        
        return {"error": "connection_request_failed"}
    
    logger.info(f"{task_id}: Connection request sent to {target_profile_url}")
    
    # Create successful action
    if user_id and target_profile_id:
        with SyncSessionLocal() as db:
            create_action(
                db, user_id, outreach_profile_id, target_profile_id,
                "connection_request", "success",
                details={
                    "task_id": task_id,
                    "parent_task_id": parent_task_id,
                    "additional_message": additional_message if additional_message else None
                }
            )
    
    return {"connected": False, "pending": True}


#@celery_app.task(name="app.tasks.campaign_tasks.connection_watch", bind=True)
def start_connection_watch_task(celery_task_id: str, target_profile_url: str, outreach_profile_id: int, timeout_seconds: int):
    """
    This task is scheduled every 5 minutes until connected or timeout.
    It does NOT update DB on every check, only when connection is accepted.
    """
    logger.info(f"{celery_task_id}: Connection watch task started for {target_profile_url}...")
    # Create LinkedIn service using profile ID only
    session_manager = LinkedInSessionManager()
    service = session_manager.get_service(outreach_profile_id)
    start_time = datetime.now(timezone.utc)

    counter = 0
    while (datetime.now(timezone.utc) - start_time).total_seconds() < timeout_seconds:
        counter += 1
        logger.info(f"{celery_task_id}: Checking {target_profile_url}... Counter: {counter}")
        fetched = service.fetch_profile_info(target_profile_url)
        if fetched and fetched.get("connected"):
            logger.info(f"{celery_task_id}: Connection accepted for {target_profile_url}")
            with SyncSessionLocal() as db:
                update_target_profile(db, target_profile_url, fetched)
            session_manager.close_service(outreach_profile_id)
            logger.info(f"✅ Connection accepted for {target_profile_url}. Stopping watcher.")
            return {"connected": True}
        
        logger.info(f"{celery_task_id}: Not connected, requeuing task, will repeat every {CELERY_WORKER_CHECK_INTERVAL} seconds...")
        time.sleep(CELERY_WORKER_CHECK_INTERVAL)
        # # requeue self again in 5 min instead of sleeping
        # start_connection_watch_task.apply_async(
        #     args=[target_profile_url, outreach_profile_id, timeout_seconds],
        #     countdown=CELERY_WORKER_CHECK_INTERVAL  # 5 minutes
        # )
        # logger.info(f"{self.request.id}: Rechecking {target_profile_url} in 5 minutes...")
        return {"connected": False, "rescheduled": True}

    logger.warning(f"{celery_task_id}: Timeout reached for {target_profile_url}")
    return {"connected": False, "timeout": True}
    
    # # Poll every 5 minutes up to 1 hour
    # check_interval = 300  # 5 minutes
    # timeout = 3600  # 1 hour max
    # elapsed = 0
    # attempt = 1
    # while elapsed < timeout:
    #     attempt += 1
    #     time.sleep(check_interval)
    #     fetched = linkedin_service.fetch_profile_info(target_profile_url)
    #     if not fetched:
    #         logger.error(f"Couldn't fetch data for {target_profile_url}")
    #         return {"error": "fetch_info_failed", "attempt_number": attempt}
    #     # Not connected, but pending button visible
    #     if not fetched.get("connected") and fetched.get("connection_pending"):
    #         logger.info(f"Connection request sent and pending for {target_profile_url}...")
    #         return {"connected": False, "connection_pending": True}
    #     # Connected - write data to DB
    #     if fetched.get("connected"):
    #         update_target_profile(db, target_profile_url, fetched)
    #         logger.info(f"✅ Connection accepted by {target_profile_url}")
    #         return {"connected": True}
    #     elapsed += check_interval
    #     logger.info(f"⏳ Connection request pending for {target_profile_url}...")

    # logger.warning(f"❌ Connection not accepted for {target_profile_url} within {timeout//60} min")
    # return {"connected": False, "timeout": True}
    
    #schedule_connection_listener(campaign_history_id, target_profile_id)

# @celery_app.task(name="app.tasks.fetch_latest_messages", bind=True, max_retries=3)
# def fetch_latest_messages(
#     self,
#     user_id: int,
#     outreach_profile_id: int,
# ):
#     current_attempt = self.request.retries + 1
#     max_attempts = self.max_retries + 1
#     try:
#         with SyncSessionLocal() as db:
#             user = get_user_by_id_sync(db, user_id)
#             if not user:
#                 raise ValueError(f"User ID {user_id} not found")
#             outreach_profile = get_outreach_profile_by_id_sync(db, outreach_profile_id)
#             if not outreach_profile:
#                 raise ValueError(f"Outreach profile ID {outreach_profile_id} not found")

#             try:
#                 service: LinkedInService = LinkedInSessionManager.get_service(
#                     outreach_profile.id,
#                     outreach_profile.linkedin_email,
#                     FERNET.decrypt(outreach_profile.linkedin_password.encode()).decode()
#                 )
#             except LinkedInServiceNotAvailable as e:
#                 raise LinkedInServiceNotAvailable(f"LinkedIn service unavailable: {e}")
#             except LinkedInLoginFailed:
#                 raise LinkedInLoginFailed()

#             messages = await service.fetch_latest_messages(since_message_id=target_profile.last_message_id)

#             if messages:
#                 new_last_message_id = target_profile.last_message_id or 0
#                 for msg in messages:
#                     if msg['message_id'] > new_last_message_id:
#                         new_last_message_id = msg['message_id']
#                     if msg['from_me']:
#                         message_role = "outbound"
#                     else:
#                         message_role = "inbound"
#                     create_chat_history(
#                         db,
#                         user_id=user_id,
#                         outreach_profile_id=outreach_profile.id,
#                         target_profile_id=target_profile.id,
#                         message_role=message_role,
#                         message=msg['content'],
#                         timestamp=msg['timestamp']
#                     )
#                 # Update last_message_id in target profile