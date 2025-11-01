"""
Campaign Scheduler Tasks

Implements Celery Beat-based campaign scheduling where each campaign step
is scheduled to execute at a specific time (datetime.now() + delay_timestamp)
rather than using sleep/wait mechanisms.
"""

import uuid
from datetime import datetime, timezone, timedelta

from app.celery_app import celery_app
from app.database import SyncSessionLocal
from app import models
from app.crud_sync import (
    get_user_id_by_outreach_profile,
    get_target_profile_by_url,
    create_scheduled_campaign_task,
    update_scheduled_task_status,
    create_action,
    update_target_profile,
    create_campaign_history,
    create_campaign_step_history,
    get_campaign_history_by_id
)
from app.services.session_manager_service import LinkedInSessionManager
from app.tasks.campaign_watchers import (
    connection_watcher, incoming_message_watcher, _trigger_next_campaign_step
)
from app.utils.helpers import render_message
from app.settings import logger, CELERY_WORKER_CHECK_INTERVAL, N8N_WEBHOOK_URL



@celery_app.task(
    name="app.tasks.campaign_scheduler.run_campaign", 
    bind=True
)
def run_campaign_with_scheduling(
    self,
    campaign_payload_dict: dict,
    campaign_step_templates_list: list
):
    """
    Orchestrate campaign execution by scheduling individual step tasks.
    This is the entry point called from the API.
    
    Strategy:
    1. For each target profile, schedule all campaign steps
    2. Calculate execution time: datetime.now() + cumulative delay
    3. Store scheduled task IDs in database for tracking/cancellation
    """
    celery_task_id = self.request.id
    campaign_runtime_id = uuid.uuid4()
    logger.info(f"📌 {celery_task_id}: Campaign orchestration started with runtime ID {campaign_runtime_id}")
    
    campaign_template_id = campaign_payload_dict.get("campaign_template_id")
    outreach_profile_id = campaign_payload_dict.get("outreach_profile_id")
    target_profiles = campaign_payload_dict.get("target_profiles")

    # Get user ID by outreach profile ID
    with SyncSessionLocal() as db:
        user_id = get_user_id_by_outreach_profile(db, outreach_profile_id)
        if not user_id:
            logger.error(f"Could not find user for outreach_profile {outreach_profile_id}")
            return {
                "status": "failed", 
                "error": "user_not_found"
            }
    

    # === CONCURRENCY GUARD: lock per outreach profile ===
    from app.utils.locks import profile_lock  # Step 2 import (local to avoid circulars)
    _lock_cm = profile_lock(outreach_profile_id)
    _lock_cm.__enter__()
    
    try:
        scheduled_tasks_summary = []
        # Schedule tasks for each target
        for target in target_profiles:
            target_url = target["url"]
            target_variables = target["variables"]
            
            # Ensure target profile exists in database and get target profile ID
            with SyncSessionLocal() as db:
                target_profile = get_target_profile_by_url(db, target_url)
                if not target_profile:
                    # Initialize target profile
                    update_target_profile(db, profile_url=target_url, profile_data=None)
                    target_profile = get_target_profile_by_url(db, target_url)
                    target_profile_id = target_profile.id
                else:
                    target_profile_id = target_profile.id
                
                # Create campaign history record ONCE per target profile (campaign runtime ID is unique)
                campaign_history = create_campaign_history(
                    db=db,
                    user_id=user_id,
                    campaign_runtime_id=campaign_runtime_id,
                    outreach_profile_id=outreach_profile_id,
                    target_profile_id=target_profile_id,
                    campaign_template_id=campaign_template_id,
                    number_of_steps=len(campaign_step_templates_list)
                )
                campaign_history_id = campaign_history.id
            
            # Calculate execution times and schedule tasks
            cumulative_delay_seconds = 0
            current_time = datetime.now(timezone.utc)
            
            # Schedule tasks for each step
            for step in sorted(campaign_step_templates_list, key=lambda s: s["step_number"]):
                step_number = step["step_number"]
                delay_seconds = step["delay_timestamp"]  # Already converted to seconds
                
                # Calculate when this step should execute
                cumulative_delay_seconds += delay_seconds
                execution_time = current_time + timedelta(seconds=cumulative_delay_seconds)

                # Prepare task kwargs
                task_kwargs = {
                    "target_profile_id": target_profile_id,
                    "target_url": target_url,
                    "outreach_profile_id": outreach_profile_id,
                    "user_id": user_id,
                    "step": step,
                    "variables": target_variables,
                    "campaign_history_id": campaign_history_id,
                    "campaign_template_id": campaign_template_id,
                    "campaign_runtime_id": str(campaign_runtime_id),  # Convert UUID to string for JSON
                    "delay_seconds": delay_seconds
                }
                
                # Schedule the step execution task
                task_result = execute_campaign_step.apply_async(
                    kwargs=task_kwargs,
                    eta=execution_time  # Execute at this specific time
                )
                
                # Store scheduled task in database
                with SyncSessionLocal() as db:
                    # Create scheduled campaign task record in database
                    create_scheduled_campaign_task(
                        db=db,
                        target_profile_id=target_profile_id,
                        step_number=step_number,
                        celery_task_id=task_result.id,
                        task_name="execute_campaign_step",
                        scheduled_at=execution_time,
                        campaign_history_id=campaign_history_id,
                        details={
                            "target_url": target_url,
                            "step_action": step["action"],
                            "delay_seconds": delay_seconds,
                            "cumulative_delay": cumulative_delay_seconds,
                            "kwargs": task_kwargs  # Store full kwargs for re-queuing
                        }
                    )
                    # Create action record in database
                    create_action(
                        db=db,
                        user_id=user_id,
                        outreach_profile_id=outreach_profile_id,
                        target_profile_id=target_profile_id,
                        action_type="schedule_campaign",
                        status="success",
                        details={"celery_task_id": celery_task_id}
                    )

                scheduled_tasks_summary.append({
                    "target_url": target_url,
                    "step_number": step_number,
                    "action": step["action"],
                    "scheduled_at": execution_time.isoformat(),
                    "celery_task_id": task_result.id
                })
                
                logger.info(
                    f"⌚ PARENT {self.request.id}: CHILD {task_result.id}: Scheduled step {step_number} ({step['action']}) for {target_url} "
                    f"at {execution_time.isoformat()} (in {cumulative_delay_seconds}s)"
                )
        
        logger.info(f"✅ {celery_task_id}: Campaign orchestration completed. Scheduled {len(scheduled_tasks_summary)} tasks")
        
        return {
            "status": "success",
            "campaign_runtime_id": str(campaign_runtime_id),
            "parent_task_id": celery_task_id,
            "message": f"Scheduled {len(scheduled_tasks_summary)} campaign step tasks for {len(target_profiles)} targets",
            "total_targets": len(target_profiles),
            "total_steps_per_target": len(campaign_step_templates_list),
            "scheduled_tasks": scheduled_tasks_summary
        }
    finally:
        try:
            _lock_cm.__exit__(None, None, None)
        except Exception:
            pass 


@celery_app.task(name="app.tasks.campaign_scheduler.execute_campaign_step", bind=True)
def execute_campaign_step(
    self,
    target_profile_id: int,
    target_url: str,
    outreach_profile_id: int,
    user_id: int,
    step: dict,
    variables: dict,
    campaign_template_id: int,
    campaign_history_id: int,
    campaign_runtime_id: uuid.UUID,
    delay_seconds: int
):
    """
    Execute a single campaign step at the scheduled time.
    This task is triggered by Celery Beat at the calculated ETA.
    
    Args:
        step: dict with keys: step_number, action, additional_note_template, message_template, delay_timestamp
    """
    celery_task_id = self.request.id
    parent_task_id = self.request.parent_id
    step_number = step["step_number"]
    action = step["action"]
    
    logger.info(
        f"🧰 PARENT {parent_task_id}: CHILD {celery_task_id}: Executing campaign step {step_number} ({action}) "
        f"for target {target_url}"
    )
    
    # Update scheduled task status to "executing"
    with SyncSessionLocal() as db:
        update_scheduled_task_status(db, celery_task_id, "executing")
    
    try:
        # Execute the action based on step type
        if action == "send_connection":
            result = _execute_connection_request(
                celery_task_id=celery_task_id,
                parent_task_id=parent_task_id,
                campaign_history_id=campaign_history_id,
                campaign_runtime_id=campaign_runtime_id,
                campaign_template_id=campaign_template_id,
                target_url=target_url,
                target_profile_id=target_profile_id,
                outreach_profile_id=outreach_profile_id,
                user_id=user_id,
                step=step,
                variables=variables,
                step_number=step_number,
                max_wait_seconds=delay_seconds
            )
        elif action == "send_message":
            result = _execute_send_message(
                celery_task_id,
                target_url,
                target_profile_id,
                outreach_profile_id,
                user_id,
                step,
                variables,
                step_number,
                max_wait_seconds=delay_seconds
            )
        else:
            logger.error(f"Unknown action type: {action}")
            result = {"status": "failed", "details": "unknown_action"}
        
        # Update scheduled task status based on result
        with SyncSessionLocal() as db:
            # Create campaign step history record in database
            campaign_step_history = create_campaign_step_history(
                db=db,
                campaign_history_id=campaign_history_id,
                campaign_runtime_id=campaign_runtime_id,
                step_number=step_number,
                action=action,
                status=result.get("status"),
                details=result.get("details")
            )
            # Create action record in database
            create_action(
                db=db,
                user_id=user_id,
                outreach_profile_id=outreach_profile_id,
                target_profile_id=target_profile_id,
                action_type=action,
                status=result.get("status"),
                details={
                    "details": result.get("details"),
                    "celery_task_id": celery_task_id,
                    "parent_task_id": parent_task_id,
                    "campaign_history_id": campaign_history_id,
                    "campaign_runtime_id": str(campaign_runtime_id),
                    "campaign_step_history_id": campaign_step_history.id,
                    "campaign_template_id": campaign_template_id,
                    "step_number": step_number
                }
            )
            if result.get("status") == "success":
                update_scheduled_task_status(
                    db, celery_task_id, "executed", 
                    executed_at=datetime.now(timezone.utc)
                )
            else:
                update_scheduled_task_status(db, celery_task_id, "failed")
            
            # Check if this is the last step in the campaign
            campaign_history = get_campaign_history_by_id(db, campaign_history_id)
            if campaign_history and step_number == campaign_history.number_of_steps:
                # Get the delay_timestamp for this last step to know when to cancel watchers
                # delay_seconds was already calculated and passed to this function
                watcher_cancel_delay = delay_seconds if delay_seconds else 0
                
                logger.info(
                    f"🏁 {celery_task_id}: Last step ({step_number}/{campaign_history.number_of_steps}) "
                    f"completed for campaign {campaign_history_id}. "
                    f"Scheduling watcher cancellation in {watcher_cancel_delay} seconds..."
                )
                
                # Schedule watcher cancellation AFTER the delay_timestamp period
                # This gives the target time to respond within the expected timeframe
                cancel_watchers_task.apply_async(
                    args=[target_profile_id, outreach_profile_id, campaign_history_id],
                    countdown=watcher_cancel_delay
                )
                
                # Mark campaign as completed (but watchers will be cancelled later)
                campaign_history.status = "completed"
                campaign_history.finished_at = datetime.now(timezone.utc)
                db.commit()
                
                logger.info(
                    f"✅ Campaign {campaign_history_id} marked as completed. "
                    f"Watchers will be cancelled in {watcher_cancel_delay}s if no response received."
                )
        
        logger.info(f"✅ PARENT {parent_task_id}: CHILD {celery_task_id}: Step {step_number} completed with status: {result.get('status')}")
        return result
        
    except Exception as e:
        logger.error(f"❌ PARENT {parent_task_id}: CHILD {celery_task_id}: Error executing step {step_number}: {e}")
        
        # Mark task as failed
        with SyncSessionLocal() as db:
            update_scheduled_task_status(db, celery_task_id, "failed")
        
        return {"status": "failed", "details": str(e)}


def _execute_connection_request(
    celery_task_id: str,
    parent_task_id: str,
    campaign_history_id: int,
    campaign_runtime_id: uuid.UUID,
    campaign_template_id: int,
    target_url: str,
    target_profile_id: int,
    outreach_profile_id: int,
    user_id: int,
    step: dict,
    variables: dict,
    step_number: int,
    max_wait_seconds: int
) -> dict:
    """
    Execute connection request action.
    """
    # Render message template if provided
    additional_note = None
    if step.get("additional_note_template"):
        additional_note = render_message(step["additional_note_template"], variables)
    
    # Create LinkedIn service
    session_manager = LinkedInSessionManager()
    linkedin_service = session_manager.get_service(outreach_profile_id, target_profile_id, celery_task_id)
    
    # Login to LinkedIn (if not already logged in)
    if not linkedin_service._logged_in:
        logger.error(f"{celery_task_id}: Failed to login to LinkedIn")
        session_manager.close_service(outreach_profile_id)
        return {"status": "failed", "details": "login_failed"}
    
    # Fetch profile info
    profile_data = linkedin_service.fetch_profile_info(target_url)
    if not profile_data:
        logger.error(f"{celery_task_id}: Couldn't fetch profile data for {target_url}")
        session_manager.close_service(outreach_profile_id)
        
        # with SyncSessionLocal() as db:
        #     create_action(
        #         db=db, 
        #         user_id=user_id, 
        #         outreach_profile_id=outreach_profile_id, 
        #         target_profile_id=target_profile_id,
        #         action_type="fetch_profile", 
        #         status="failed",
        #         details={
        #             "celery_task_id": celery_task_id,
        #             "parent_task_id": parent_task_id,
        #             "campaign_history_id": campaign_history_id,
        #             "campaign_runtime_id": campaign_runtime_id,
        #             "campaign_step_history_id": campaign_step_history_id,
        #             "campaign_template_id": campaign_template_id,
        #             "step_number": step_number
        #         }
        #     )
        
        return {"status": "failed", "details": "fetch_profile_failed"}
    
    # Update target profile data
    with SyncSessionLocal() as db:
        update_target_profile(db=db, profile_url=target_url, profile_data=profile_data)
        create_action(
            db=db,
            user_id=user_id,
            outreach_profile_id=outreach_profile_id,
            target_profile_id=target_profile_id,
            action_type="fetch_profile",
            status="success",
            details={
                "celery_task_id": celery_task_id,
                "parent_task_id": parent_task_id,
                "campaign_history_id": campaign_history_id,
                "campaign_runtime_id": str(campaign_runtime_id),
                "campaign_template_id": campaign_template_id,
                "step_number": step_number
            }
        )
    
    # Check if already connected
    if profile_data.get("connected"):
        logger.warning(f"{celery_task_id}: Already connected with {target_url}")
        session_manager.close_service(outreach_profile_id)

        with SyncSessionLocal() as db:
            _trigger_next_campaign_step(
                db,
                campaign_history_id,
                step_number + 1,
                target_profile_id,
                target_url,
                outreach_profile_id,
                user_id,
                campaign_template_id,
                campaign_runtime_id
            )
        # with SyncSessionLocal() as db:
        #     create_action(
        #         db=db,
        #         user_id=user_id,
        #         outreach_profile_id=outreach_profile_id,
        #         target_profile_id=target_profile_id,
        #         action_type="connection_request",
        #         status="already_connected",
        #         details={
        #             "celery_task_id": celery_task_id,
        #             "parent_task_id": parent_task_id,
        #             "campaign_history_id": campaign_history_id,
        #             "campaign_runtime_id": campaign_runtime_id,
        #             "campaign_step_history_id": campaign_step_history_id,
        #             "campaign_template_id": campaign_template_id,
        #             "step_number": step_number
        #         }
        #     )
        #     # Create campaign step history record in database
        #     campaign_step_history = create_campaign_step_history(
        #         db=db,
        #         campaign_history_id=campaign_history_id,
        #         campaign_runtime_id=campaign_runtime_id,
        #         step_number=step_number,
        #         action=action,
        #         status=result.get("status")
        #     )
        
        return {"status": "ignored", "details": "already_connected"}
    
    # Check if connection pending
    if profile_data.get("connection_pending"):
        logger.warning(f"{celery_task_id}: Connection pending with {target_url}")
        session_manager.close_service(outreach_profile_id)
        return {"status": "ignored", "details": "connection_pending"}

    # Send connection request
    logger.info(f"🔗 {celery_task_id}: Sending connection request to {target_url}")
    request_response = linkedin_service.send_connection_request(target_url, message=additional_note)
    session_manager.close_service(outreach_profile_id)
    
    if not request_response:
        logger.error(f"❌ {celery_task_id}: Failed to send connection request")
        
        # with SyncSessionLocal() as db:
        #     create_action(
        #         db, user_id, outreach_profile_id, target_profile_id,
        #         "connection_request", "failed",
        #         details={"celery_task_id": celery_task_id, "step_number": step_number}
        #     )
        
        return {"status": "failed", "details": "connection_request_failed"}
    
    # # Success - log action
    # with SyncSessionLocal() as db:
    #     create_action(
    #         db, user_id, outreach_profile_id, target_profile_id,
    #         "connection_request", "success",
    #         details={
    #             "celery_task_id": celery_task_id,
    #             "step_number": step_number,
    #             "additional_note": additional_note if additional_note else None
    #         }
    #     )
    
    logger.info(f"✅ {celery_task_id}: Connection request sent successfully")
    
    # Start connection watcher to monitor when target accepts

    
    # # Calculate max wait time from next step's delay
    # # If next step exists, use its delay; otherwise default to 1 hour
    # max_wait_seconds = 3600  # Default 1 hour
    
    # Schedule connection watcher (starts immediately, checks every 5 min)
    watcher_result = connection_watcher.apply_async(
        args=[
            target_profile_id,
            target_url,
            outreach_profile_id,
            campaign_history_id,
            campaign_runtime_id,
            step,
            variables,
            campaign_template_id,
            step_number + 1,  # Next step number
            max_wait_seconds
        ],
        countdown=CELERY_WORKER_CHECK_INTERVAL  # Start first check in 5 minutes by default
    )
    
    logger.info(
        f"👀 {celery_task_id}: Started connection watcher (task_id: {watcher_result.id}) "
        f"for {target_url}"
    )
    
    return {"status": "success", "details": "connection_request_sent", "watcher_task_id": watcher_result.id}


def _execute_send_message(
    celery_task_id: str,
    target_url: str,
    target_profile_id: int,
    outreach_profile_id: int,
    user_id: int,
    step: dict,
    variables: dict,
    step_number: int,
    max_wait_seconds: int
) -> dict:
    """
    Execute send message action.
    """
    # Render message template
    if not step.get("message_template"):
        logger.error(f"{celery_task_id}: No message template provided for send_message action")
        return {"status": "failed", "details": "no_message_template"}
    
    message = render_message(step["message_template"], variables)
    
    # Create LinkedIn service
    session_manager = LinkedInSessionManager()
    linkedin_service = session_manager.get_service(outreach_profile_id, target_profile_id, celery_task_id)
    
    # Login to LinkedIn (if not already logged in)
    if not linkedin_service._logged_in:
        logger.error(f"{celery_task_id}: Failed to login to LinkedIn")
        session_manager.close_service(outreach_profile_id)
        return {"status": "failed", "details": "login_failed"}
    
    # Send message
    logger.info(f"✉️ {celery_task_id}: Sending message to {target_url}")
    message_sent = linkedin_service.send_message(target_url, message)
    
    if not message_sent:
        session_manager.close_service(outreach_profile_id)
        logger.error(f"❌ {celery_task_id}: Failed to send message")
        return {"status": "failed", "details": "send_message_failed"}
    
    logger.info(f"✅ {celery_task_id}: Message sent successfully")
    
    # Fetch all messages from chat to establish baseline for incoming message watcher
    logger.info(f"📥 {celery_task_id}: Fetching all messages to establish baseline for {target_url}")
    all_messages = linkedin_service.get_all_messages_from_chat(target_url)
    session_manager.close_service(outreach_profile_id)
    
    if all_messages and all_messages is not False:
        # Store messages in ChatHistory
        with SyncSessionLocal() as db:
            # Delete existing chat history for this conversation
            db.query(models.ChatHistory).filter(
                models.ChatHistory.target_profile_id == target_profile_id,
                models.ChatHistory.outreach_profile_id == outreach_profile_id
            ).delete()
            
            # Prepare all chat records for bulk insert
            chat_records = [
                models.ChatHistory(
                    outreach_profile_id=outreach_profile_id,
                    target_profile_id=target_profile_id,
                    message_role=msg.get("type"),  # "sent" or "received"
                    content=msg.get("content"),
                    message_sent_at=msg.get("timestamp") if msg.get("timestamp") else None
                )
                for msg in all_messages
            ]
            
            # Bulk insert all messages
            db.bulk_save_objects(chat_records)
            db.commit()
            logger.info(f"💾 {celery_task_id}: Stored {len(all_messages)} messages in ChatHistory for {target_url}")
    else:
        logger.warning(f"⚠️ {celery_task_id}: Could not fetch messages for baseline, watcher may not work correctly")
    
    # Schedule incoming message watcher (starts in 5 min, checks every 5 min)
    watcher_result = incoming_message_watcher.apply_async(
        args=[
            target_profile_id,
            target_url,
            outreach_profile_id,
            user_id,
            max_wait_seconds,
            N8N_WEBHOOK_URL
        ],
        countdown=CELERY_WORKER_CHECK_INTERVAL  # Start first check in 5 minutes by default
    )
    
    # Track the watcher task in database
    with SyncSessionLocal() as db:
        create_scheduled_campaign_task(
            db=db,
            target_profile_id=target_profile_id,
            step_number=step_number,  # Associate with the step that triggered it
            celery_task_id=watcher_result.id,
            task_name="incoming_message_watcher",
            scheduled_at=datetime.now(timezone.utc) + timedelta(seconds=CELERY_WORKER_CHECK_INTERVAL),
            campaign_history_id=None,  # Watchers are not part of main campaign history
            details={
                "target_url": target_url,
                "outreach_profile_id": outreach_profile_id,  # Store for filtering when cancelling
                "watcher_type": "incoming_message",
                "triggered_by_step": step_number
            }
        )
    
    logger.info(
        f"👀 {celery_task_id}: Started incoming message watcher (task_id: {watcher_result.id}) "
        f"for {target_url}"
    )
    
    return {"status": "success", "details": "message_sent", "watcher_task_id": watcher_result.id}


@celery_app.task(name="cancel_watchers_task", bind=True)
def cancel_watchers_task(self, target_profile_id: int, outreach_profile_id: int, campaign_history_id: int):
    """
    Celery task to cancel message watchers after the delay_timestamp period.
    
    This task is scheduled when the last campaign step completes.
    It waits for the delay_timestamp period to elapse, then:
    1. Checks if the target responded during that time
    2. If no response, cancels the message watchers
    3. If target responded, watchers were already cancelled by incoming_message_watcher
    
    Args:
        target_profile_id: ID of the target profile
        outreach_profile_id: ID of the outreach profile
        campaign_history_id: ID of the campaign history record
    """
    celery_task_id = self.request.id
    
    logger.info(
        f"⏰ {celery_task_id}: Executing scheduled watcher cancellation for "
        f"campaign {campaign_history_id}, target {target_profile_id}, outreach {outreach_profile_id}"
    )
    
    with SyncSessionLocal() as db:
        # Check if campaign is still marked as completed (not paused by incoming message)
        campaign_history = get_campaign_history_by_id(db, campaign_history_id)
        
        if not campaign_history:
            logger.warning(f"Campaign history {campaign_history_id} not found, skipping watcher cancellation")
            return {"status": "skipped", "reason": "campaign_not_found"}
        
        if campaign_history.status == "paused":
            logger.info(
                f"✅ Campaign {campaign_history_id} is paused (target responded!). "
                f"Watchers were already cancelled. Nothing to do."
            )
            return {"status": "skipped", "reason": "target_responded"}
        
        # Target didn't respond - cancel watchers
        logger.info(
            f"❌ No response received during delay period for campaign {campaign_history_id}. "
            f"Cancelling watchers..."
        )
        
        _cancel_message_watchers_for_target(db, target_profile_id, outreach_profile_id)
        
        return {"status": "success", "watchers_cancelled": True}


def _cancel_message_watchers_for_target(db, target_profile_id: int, outreach_profile_id: int):
    """
    Cancel all active incoming_message_watcher tasks for a specific target AND outreach profile.
    Called when campaign completes without receiving a response.
    
    Note: We filter by both target_profile_id AND outreach_profile_id because
    multiple outreach profiles might be running campaigns to the same target.
    """
    # Find all scheduled/executing incoming_message_watcher tasks for this target+outreach combination
    active_watchers = db.query(models.ScheduledCampaignTask).filter(
        models.ScheduledCampaignTask.target_profile_id == target_profile_id,
        models.ScheduledCampaignTask.task_name == "incoming_message_watcher",
        models.ScheduledCampaignTask.status.in_(["scheduled", "executing"])
    ).all()
    
    # Filter by outreach_profile_id from the task details
    # (We store the outreach_profile_id in the task's details or can check via campaign_history)
    filtered_watchers = [
        w for w in active_watchers
        if w.details and w.details.get("outreach_profile_id") == outreach_profile_id
    ]
    
    if not filtered_watchers:
        logger.info(
            f"No active message watchers found for target {target_profile_id} "
            f"and outreach profile {outreach_profile_id}"
        )
        return
    
    logger.info(
        f"Found {len(filtered_watchers)} active message watcher(s) for target {target_profile_id} "
        f"and outreach profile {outreach_profile_id}"
    )
    
    for watcher in filtered_watchers:
        # Revoke the Celery task
        celery_app.control.revoke(watcher.celery_task_id, terminate=True)
        
        # Update status in database
        watcher.status = "cancelled"
        watcher.details = watcher.details or {}
        watcher.details["cancelled_reason"] = "Campaign completed without response within delay period"
        watcher.details["cancelled_at"] = datetime.now(timezone.utc).isoformat()
        
        logger.info(
            f"Cancelled watcher task {watcher.celery_task_id} for target {target_profile_id} "
            f"and outreach profile {outreach_profile_id}"
        )
    
    db.commit()
    logger.info(f"✅ Successfully cancelled {len(filtered_watchers)} message watcher(s)")

