from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from .. import schemas, crud, database
from ..dependencies import get_current_user, get_linkedin_service
from ..services.linkedin_service import LinkedInService
from typing import List

router = APIRouter(prefix="/profiles", tags=["profiles"])

@router.post("/upload", response_model=List[schemas.ProfileResponse])
async def upload_profiles(
    profiles: schemas.ProfileCreate,
    user: schemas.UserResponse = Depends(get_current_user),
    db: Session = Depends(database.get_db)
):
    db_profiles = crud.create_profiles(db, user.id, profiles.profile_urls)
    return db_profiles

@router.get("/fetch/{profile_url:path}", response_model=schemas.ProfileResponse)
async def fetch_profile(
    profile_url: str,
    user: schemas.UserResponse = Depends(get_current_user),
    db: Session = Depends(database.get_db),
    linkedin_service: LinkedInService = Depends(get_linkedin_service)
):
    await linkedin_service.start()
    if not await linkedin_service.login():
        raise HTTPException(status_code=400, detail="LinkedIn login failed")
    profile_data = await linkedin_service.fetch_profile_info(profile_url)
    db_profile = crud.get_profile_by_url(db, profile_url)
    if not db_profile:
        db_profile = crud.create_profiles(db, user.id, [profile_url])[0]
    db_profile = crud.update_profile(db, db_profile, profile_data)
    crud.create_action(
        db,
        user_id=user.id,
        profile_id=db_profile.id,
        action_type="fetch_profile",
        status="success",
        details=profile_data
    )
    return db_profile

@router.post("/connect", response_model=schemas.ActionResponse)
async def send_connection_request(
    request: schemas.ConnectionRequest,
    user: schemas.UserResponse = Depends(get_current_user),
    db: Session = Depends(database.get_db),
    linkedin_service: LinkedInService = Depends(get_linkedin_service)
):
    await linkedin_service.start()
    if not await linkedin_service.login():
        raise HTTPException(status_code=400, detail="LinkedIn login failed")
    success = await linkedin_service.send_connection_request(request.profile_url, request.message)
    db_profile = crud.get_profile_by_url(db, request.profile_url)
    if not db_profile:
        db_profile = crud.create_profiles(db, user.id, [request.profile_url])[0]
    action = crud.create_action(
        db,
        user_id=user.id,
        profile_id=db_profile.id,
        action_type="connection_request",
        status="success" if success else "failed",
        details={"message": request.message}
    )
    return action

@router.post("/message", response_model=schemas.ActionResponse)
async def send_message(
    request: schemas.MessageRequest,
    user: schemas.UserResponse = Depends(get_current_user),
    db: Session = Depends(database.get_db),
    linkedin_service: LinkedInService = Depends(get_linkedin_service)
):
    await linkedin_service.start()
    if not await linkedin_service.login():
        raise HTTPException(status_code=400, detail="LinkedIn login failed")
    success = await linkedin_service.send_initial_message(request.profile_url, request.message)
    db_profile = crud.get_profile_by_url(db, request.profile_url)
    if not db_profile:
        db_profile = crud.create_profiles(db, user.id, [request.profile_url])[0]
    action = crud.create_action(
        db,
        user_id=user.id,
        profile_id=db_profile.id,
        action_type="message",
        status="success" if success else "failed",
        details={"message": request.message}
    )
    return action