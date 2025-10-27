import re
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Set
from app.database import get_db
from app.tasks.campaign_scheduler import run_campaign_with_scheduling
from app.crud_async import (
    get_outreach_profile_by_id, get_template_by_id, get_step_templates_by_id, 
    create_campaign_template_record, get_campaign_history_by_id, get_campaign_steps_history_by_history_id,
    get_latest_campaign_step_by_history_id, bulk_create_target_profiles, bulk_create_campaign_histories_with_steps,
    get_required_variables_for_template
)
from app.models import CampaignTemplate, CampaignStepTemplate, CampaignHistory, CampaignStepHistory
from app.schemas import CampaignTemplateCreateRequest, CampaignTemplateCreateResponse, RunCampaignRequest, UserResponse, CampaignStatusResponse
from app.dependencies import get_current_user
from app.settings import FERNET
from datetime import datetime, timezone

router = APIRouter(prefix="/campaigns", tags=["campaigns"])

@router.post("/templates/create", response_model=CampaignTemplateCreateResponse)
async def create_campaign_template(
    payload: CampaignTemplateCreateRequest,
    db: AsyncSession = Depends(get_db),
    user: UserResponse = Depends(get_current_user),
):
    new_campaign_template_response = await create_campaign_template_record(
        db,
        user.id,
        payload.steps,
        payload.name if payload.name else None,
        payload.description if payload.description else None
    )

    new_campaign_template = new_campaign_template_response.get("template", None)
    required_variables = new_campaign_template_response.get("required_variables", None)

    return CampaignTemplateCreateResponse(
        id=new_campaign_template.id,
        name=new_campaign_template.name if new_campaign_template.name else None,
        variables=required_variables if required_variables else None
    )

@router.post("/run", response_model=dict)
async def run_campaign(
    payload: RunCampaignRequest,
    db: AsyncSession = Depends(get_db),
    user: UserResponse = Depends(get_current_user),
):  
    # Verify that outreach profile exists
    outreach_profile = await get_outreach_profile_by_id(db, payload.outreach_profile_id)
    if not outreach_profile:
        raise HTTPException(status_code=404, detail="Outreach profile not found")
    if outreach_profile.user_id != user.id:
        raise HTTPException(status_code=403, detail="Outreach profile owned")

    # Verify that the campaign template exists
    campaign_template = await get_template_by_id(db, payload.campaign_template_id)
    if not campaign_template:
        raise HTTPException(status_code=404, detail="Campaign template not found")

    # Verify that step templates exist
    step_templates = await get_step_templates_by_id(db, payload.campaign_template_id)
    if not step_templates:
        raise HTTPException(status_code=400, detail="No steps found for this campaign template")
    
    # Validate that all target profiles have the required variables
    try:
        required_vars = await get_required_variables_for_template(db, payload.campaign_template_id)
        for target_profile in payload.target_profiles:
            if target_profile.variables:
                missing_vars = [var for var in required_vars if var not in target_profile.variables]
                if missing_vars:
                    raise HTTPException(
                        status_code=400, 
                        detail=f"Target profile {target_profile.url} is missing required variables: {missing_vars}"
                    )
            else:
                if required_vars:  # Only check if there are required variables
                    raise HTTPException(
                        status_code=400,
                        detail=f"Target profile {target_profile.url} is missing all required variables: {required_vars}"
                    )
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail=f"Error validating variables: {str(e)}")
    
    # Initialize target profiles in the DB
    all_target_urls = [profile.url for profile in payload.target_profiles]
    created_target_profiles = await bulk_create_target_profiles(db, payload.outreach_profile_id, all_target_urls)
    target_profile_ids = [profile.id for profile in created_target_profiles]
    
    # Check if target profiles were created successfully
    if not target_profile_ids:
        raise HTTPException(status_code=500, detail="Failed to create target profiles")

    campaign_histories, campaign_step_histories, actions = await bulk_create_campaign_histories_with_steps(
        db, 
        user.id, 
        payload.outreach_profile_id,
        payload.campaign_template_id,
        target_profile_ids,
        step_templates
    )

    # Convert objects to JSON-serializable format for Celery
    payload_dict = payload.model_dump()
    outreach_profile_dict = {
        "id": outreach_profile.id,
        "user_id": outreach_profile.user_id,
        "linkedin_url": outreach_profile.linkedin_url,
        "linkedin_email": outreach_profile.linkedin_email,
        "linkedin_password": outreach_profile.linkedin_password
    }
    campaign_template_dict = {
        "id": campaign_template.id,
        "user_id": campaign_template.user_id,
        "name": campaign_template.name,
        "description": campaign_template.description,
        "number_of_steps": campaign_template.number_of_steps,
        "created_at": campaign_template.created_at.isoformat() if campaign_template.created_at else None
    }
    step_templates_list = [
        {
            "id": step.id,
            "campaign_template_id": step.campaign_template_id,
            "step_number": step.step_number,
            "action": step.action,
            "additional_note_template": step.additional_note_template,
            "delay_timestamp": step.delay_timestamp.total_seconds(),  # Convert to seconds
            "message_template": step.message_template,
            "variables": step.variables
        }
        for step in step_templates
    ]

    run_campaign_with_scheduling.delay(
        payload_dict,
        step_templates_list
    )
    
    # Check if campaign histories were created successfully
    if not campaign_histories:
        raise HTTPException(status_code=500, detail="Failed to create campaign histories")
    
    return {
        "status": "success",
        "message": f"Campaign with ID {campaign_histories[0].runtime_id} started for {len(target_profile_ids)} target profiles."
    }
    

@router.get("/status/{campaign_history_id}", response_model=CampaignStatusResponse)
async def get_campaign_status(
    campaign_history_id: int, 
    db: AsyncSession = Depends(get_db), 
    user: UserResponse = Depends(get_current_user)
):
    history = await get_campaign_history_by_id(db, campaign_history_id)
    if not history:
        raise HTTPException(status_code=404, detail="Campaign not found")
    if user.id != history.user_id:
        raise HTTPException(status_code=403, detail="Campaign not owned")
    
    # steps = await get_campaign_steps_history_by_history_id(db, campaign_history_id)
    latest_recorded_step = await get_latest_campaign_step_by_history_id(db, campaign_history_id)
    return CampaignStatusResponse(
        started_at=history.started_at,
        modified_at=history.modified_at,
        status=history.status,
        latest_step=latest_recorded_step,
        total_steps=history.number_of_steps,
        details=history.details
    )
