from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from redis.asyncio import Redis
from datetime import datetime, timezone
from typing import List
from app import schemas, crud_async, database
from app.models import User, OutreachLinkedInProfile
from app.dependencies import get_current_user, get_redis
from app.tasks.tasks import fetch_profile_task, send_connection_request_task_old, send_message_task
from app.services.session_manager_service import LinkedInSessionManager
from app.errors import LinkedInServiceNotAvailable, LinkedInLoginFailed
from app.settings import FERNET, logger

router = APIRouter(prefix="/profiles", tags=["profiles"])

async def fetch_target_profiles_info(
    redis: Redis,
    user: User,
    outreach_profile: OutreachLinkedInProfile,
    target_profile_urls: list[str],
):
    """
    Reusable logic to fetch multiple LinkedIn target profiles.
    Can be called from both the API endpoint and the campaign runner.
    """

    rate_limit_key = f"user:{user.id}:profile_fetches:{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
    count = await redis.get(rate_limit_key)
    count = int(count) if count else 0
    if count + len(target_profile_urls) > 100:
        raise HTTPException(status_code=429, detail="Daily profile fetch limit exceeded")

    try:
        service = await LinkedInSessionManager.get_service(
            outreach_profile.id,
            outreach_profile.linkedin_email,
            FERNET.decrypt(outreach_profile.linkedin_password.encode()).decode(),
        )
    except LinkedInServiceNotAvailable as e:
        raise HTTPException(status_code=503, detail=f"LinkedIn service unavailable: {e}")
    except LinkedInLoginFailed:
        raise HTTPException(status_code=401, detail="LinkedIn login failed")

    results = []
    for url in target_profile_urls:
        try:
            profile_data = await service.fetch_profile_info(str(url))
            results.append(profile_data)

            # Queue async background task to save data
            fetch_profile_task.delay(
                profile_data,
                user.id,
                outreach_profile.id,
                str(url)
            )

            await redis.incr(rate_limit_key)
        except Exception as e:
            logger.error(f"Failed to fetch profile {url}: {e}")
    await redis.expire(rate_limit_key, 86400)
    await service.close()
    return results

# ------------------------------------
# Outreach LinkedIn Profiles Endpoints
# ------------------------------------
@router.post("/outreach/register", response_model=schemas.OutreachProfileCreateResponse)
async def register_outreach_profile(
    request: schemas.OutreachProfileCreateRequest,
    user: schemas.UserResponse = Depends(get_current_user),
    db: AsyncSession = Depends(database.get_db)
):
    """
    Register a single outreach LinkedIn profile for the user.
    """
    outreach_profile = await crud_async.get_outreach_profile_by_url(db, str(request.linkedin_url), user.id)
    if outreach_profile:
        raise HTTPException(status_code=403, detail="Outreach profile already registered")
    
    outreach_profile = await crud_async.create_outreach_profile(
        db,
        user_id=user.id,
        linkedin_email=request.linkedin_email,
        linkedin_password=request.linkedin_password,
        linkedin_url=str(request.linkedin_url)
    )
    return schemas.OutreachProfileCreateResponse.model_validate(outreach_profile)


@router.get("/outreach/list", response_model=List[schemas.OutreachProfileListResponse])
async def list_outreach_profiles(
    user: schemas.UserResponse = Depends(get_current_user),
    db: AsyncSession = Depends(database.get_db)
):
    """
    List all outreach profiles registered by the user.
    """
    profiles = await crud_async.get_outreach_profiles_by_user(db, user.id)
    return profiles

@router.get("/outreach/find-by-email", response_model=schemas.OutreachProfileListResponse)
async def find_outreach_profile_by_email(
    linkedin_email: str = Query(..., description="LinkedIn email to search for"),
    user: schemas.UserResponse = Depends(get_current_user),
    db: AsyncSession = Depends(database.get_db)
):
    """
    Find an outreach profile by LinkedIn email for the current user.
    """
    profile = await crud_async.get_outreach_profile_by_email(db, linkedin_email, user.id)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return profile

@router.get("/outreach/find-by-url", response_model=schemas.OutreachProfileListResponse)
async def find_outreach_profile_by_url(
    linkedin_url: str = Query(..., description="LinkedIn URL to search for"),
    user: schemas.UserResponse = Depends(get_current_user),
    db: AsyncSession = Depends(database.get_db)
):
    """
    Find an outreach profile by LinkedIn URL for the current user.
    """
    profile = await crud_async.get_outreach_profile_by_url(db, linkedin_url, user.id)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return profile

@router.put("/outreach/update/url/{id}", response_model=schemas.OutreachProfileCreateResponse)
async def update_outreach_profile_url(
    id: int,
    request: schemas.UpdateLinkedInUrlRequest,
    user: schemas.UserResponse = Depends(get_current_user),
    db: AsyncSession = Depends(database.get_db)
):
    profile = await crud_async.get_outreach_profile_by_id(db, id)
    if not profile:
        raise HTTPException(status_code=404, detail="Outreach profile not found")
    
    if profile.user_id != user.id:
        raise HTTPException(status_code=403, detail="Outreach profile not owned")

    if str(profile.linkedin_url) != str(request.old_linkedin_url):
        raise HTTPException(status_code=409, detail="Old profile URL does not match")
    
    if str(profile.linkedin_url) == str(request.new_linkedin_url):
        raise HTTPException(status_code=409, detail="Profile URL already exists")

    profile = await crud_async.update_outreach_profile_url_only(
        db, id, str(request.new_linkedin_url)
    )
    return profile

@router.put("/outreach/update/email/{id}", response_model=schemas.OutreachProfileCreateResponse)
async def update_outreach_profile_email(
    id: int,
    request: schemas.UpdateLinkedInEmailRequest,
    user: schemas.UserResponse = Depends(get_current_user),
    db: AsyncSession = Depends(database.get_db)
):
    profile = await crud_async.get_outreach_profile_by_id(db, id)
    if not profile:
        raise HTTPException(status_code=404, detail="Outreach profile not found")
    
    if profile.user_id != user.id:
        raise HTTPException(status_code=403, detail="Outreach profile not owned")

    if profile.linkedin_email == request.new_linkedin_email:
        raise HTTPException(status_code=409, detail="Outreach profile email already exists")

    if profile.linkedin_email != request.old_linkedin_email:
        raise HTTPException(status_code=400, detail="Old email does not match")

    profile = await crud_async.update_outreach_profile_email_only(
        db, id, request.new_linkedin_email
    )
    return profile

@router.put("/outreach/update/password/{id}", response_model=schemas.OutreachProfileCreateResponse)
async def update_outreach_profile_password(
    id: int,
    request: schemas.UpdateLinkedInPasswordRequest,
    user: schemas.UserResponse = Depends(get_current_user),
    db: AsyncSession = Depends(database.get_db)
):
    profile = await crud_async.get_outreach_profile_by_id(db, id)
    if not profile:
        raise HTTPException(status_code=404, detail="Outreach profile not found")
    if profile.user_id != user.id:
        raise HTTPException(status_code=403, detail="Outreach profile not owned")
    
    # decrypt stored password to compare with old password provided
    old_decrypted_password = FERNET.decrypt(profile.linkedin_password.encode()).decode()

    if str(old_decrypted_password) == str(request.new_linkedin_password):
        raise HTTPException(status_code=409, detail="Password already set to this value")
    
    if old_decrypted_password != request.old_linkedin_password:
        raise HTTPException(status_code=409, detail="Old password does not match")

    # store new password encrypted
    profile = await crud_async.update_outreach_profile_password_only(
        db, id, request.new_linkedin_password
    )
    return profile


# ------------------------------------
# Target LinkedIn Profiles Endpoints
# ------------------------------------
@router.post("/target/fetch-info", response_model=list | dict)
async def fetch_info(
    request: schemas.FetchProfilesRequest,
    user: schemas.UserResponse = Depends(get_current_user),
    redis: Redis = Depends(get_redis),
    db: AsyncSession = Depends(database.get_db),
):
    outreach_profile = await crud_async.get_outreach_profile_by_id(db, request.outreach_profile_id)
    if not outreach_profile:
        raise HTTPException(status_code=404, detail="Outreach profile not found")
    if outreach_profile.user_id != user.id:
        raise HTTPException(status_code=403, detail="Outreach profile owned")

    all_profiles_data = await fetch_target_profiles_info(
        redis=redis,
        user=user,
        outreach_profile=outreach_profile,
        target_profile_urls=request.target_profile_urls,
    )

    return all_profiles_data if len(all_profiles_data) > 1 else all_profiles_data[0]


@router.post("/target/connect", response_model=dict)
async def send_connection_request(
    request: schemas.ConnectionRequest,
    user: schemas.UserResponse = Depends(get_current_user),
    redis: Redis = Depends(get_redis),
    db: AsyncSession = Depends(database.get_db)
):
    """
    Queue tasks to send connection requests to multiple LinkedIn profiles.
    """
    rate_limit_key = f"user:{user.id}:connection_requests:{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
    count = await redis.get(rate_limit_key)
    count = int(count) if count else 0
    if count > 50:
        raise HTTPException(status_code=429, detail="Daily connection request limit reached")
    
    outreach_profile = await crud_async.get_outreach_profile_by_id(db, request.outreach_profile_id)
    if not outreach_profile:
        raise HTTPException(status_code=404, detail="Outreach profile not found")
    if outreach_profile.user_id != user.id:
        raise HTTPException(status_code=403, detail="Outreach profile owned")
    
    try:
        service = await LinkedInSessionManager.get_service(
            outreach_profile.id,
            outreach_profile.linkedin_email,
            FERNET.decrypt(outreach_profile.linkedin_password.encode()).decode(),
        )
    except LinkedInServiceNotAvailable as e:
        # return {
        #         "status": "connection_request_failed",
        #         "reason": "LinkedIn service unavailable."
        # }
        raise HTTPException(status_code=503, detail=f"LinkedIn service unavailable: {e}")
    except LinkedInLoginFailed:
        # return {
        #         "status": "connection_request_failed",
        #         "reason": "LinkedIn login failed."
        # }
        raise HTTPException(status_code=401, detail="LinkedIn login failed")

    target_profile = await crud_async.get_target_profile_by_url(db, str(request.target_profile_url))
    if not target_profile:
        logger.info("Target profile not found in DB, fetching new data...")
        profile_data = await service.fetch_profile_info(str(request.target_profile_url))
        logger.info(profile_data)
        if not profile_data:
            await service.close()
            # return {
            #     "status": "connection_request_failed",
            #     "reason": "Target profile info can't be found in the database and can't be fetched."
            # }
            raise HTTPException(status_code=404, detail="Target profile info can't be found in the database and can't be fetched.")
        if profile_data['connected']:
            await service.close()
            return {
                "status": "connection_request_failed",
                "reason": "Target profile already connected to the outreach profile."
            }
            # raise HTTPException(status_code=405, detail="Target profile already connected to the outreach profile.")
        if profile_data.get('connection_pending'):
            await service.close()
            return {
                "status": "connection_request_failed",
                "reason": "Connection request already sent to the target profile."
            }
            # raise HTTPException(status_code=405, detail="Connection request already sent to the target profile.")
        
        success = await service.send_connection_request(str(request.target_profile_url), request.message)

        send_connection_request_task_old.delay(
            user.id,
            success,
            outreach_profile.id,
            str(request.target_profile_url),
            profile_data,
            request.message
        )
        if not success:
            await service.close()
            return {
                "status": "connection_request_failed",
                "reason": "Target profile doesn't exist in the DB, and connection request not sent successfully."
            }
            # raise HTTPException(status_code=405, detail="Target profile doesn't exist in the DB, and connection request not sent successfully.")
        await redis.incr(rate_limit_key)
        await redis.expire(rate_limit_key, 86400)
        await service.close()
        return {"status": "connection_request_success"}
    else:
        if not target_profile.connected or not target_profile.connection_pending:
            success = await service.send_connection_request(str(request.target_profile_url), request.message)

            send_connection_request_task_old.delay(
                user.id,
                success,
                outreach_profile.id,
                str(request.target_profile_url),
                None,
                request.message
            )
            if not success:
                await redis.incr(rate_limit_key)
                await redis.expire(rate_limit_key, 86400)
                await service.close()
                return {
                    "status": "connection_request_failed",
                    "reason": "Target profile exists in the DB, but connection request not sent successfully."
                }
                # raise HTTPException(status_code=405, detail="Target profile exists in the DB, but connection request not sent successfully.")
            await redis.incr(rate_limit_key)
            await redis.expire(rate_limit_key, 86400)
            await service.close()
            return {"status": "connection_request_success"}
        elif target_profile.connected or not target_profile.connection_pending:
            await service.close()
            return {
                "status": "connection_request_failed",
                "reason": "Target profile already connected to the outreach profile."
            }
            # raise HTTPException(status_code=405, detail="Target profile already connected to the outreach profile.")
        elif not target_profile.connected or target_profile.connection_pending:
            await service.close()
            return {
                "status": "connection_request_failed",
                "reason": "Connection request already sent to the target profile."
            }
            # raise HTTPException(status_code=405, detail="Connection request already sent to the target profile.")


@router.post("/target/message", response_model=dict)
async def send_message(
    request: schemas.MessageRequest,
    user: schemas.UserResponse = Depends(get_current_user),
    redis: Redis = Depends(get_redis),
    db: AsyncSession = Depends(database.get_db)
):
    """
    Queue a task to send a message to a single LinkedIn profile.
    """
    rate_limit_key = f"user:{user.id}:messages:{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
    count = await redis.get(rate_limit_key)
    count = int(count) if count else 0
    if count >= 50:
        raise HTTPException(status_code=429, detail="Daily message limit reached")
    
    outreach_profile = await crud_async.get_outreach_profile_by_id(db, request.outreach_profile_id)
    if not outreach_profile:
        raise HTTPException(status_code=404, detail="Outreach profile not found")
    if outreach_profile.user_id != user.id:
        raise HTTPException(status_code=403, detail="Outreach profile owned")
    
    try:
        service = await LinkedInSessionManager.get_service(
            outreach_profile.id,
            outreach_profile.linkedin_email,
            FERNET.decrypt(outreach_profile.linkedin_password.encode()).decode(),
        )
    except LinkedInServiceNotAvailable as e:
        raise HTTPException(status_code=503, detail=f"LinkedIn service unavailable: {e}")
    except LinkedInLoginFailed:
        raise HTTPException(status_code=401, detail="LinkedIn login failed")
    
    target_profile = await crud_async.get_target_profile_by_url(db, str(request.target_profile_url))
    if not target_profile:
        logger.info(f"Target profile {str(request.target_profile_url)} not found in DB, fetching new data...")
        profile_data = await service.fetch_profile_info(str(request.target_profile_url))
        if not profile_data:
            await service.close()
            raise HTTPException(status_code=404, detail="Target profile info can't be found in the database and can't be fetched.")
        if not profile_data.get('connected', None) and not profile_data.get('can_message', None):
            await service.close()
            return {
                "status": "send_message_failed",
                "reason": "Target profile not connected."
            }
            # raise HTTPException(status_code=405, detail="Target profile not connected, cannot send message to it.")
        if profile_data.get('connection_pending', None):
            await service.close()
            return {
                "status": "send_message_failed",
                "reason": "Target profile connection request pending."
            }
            # raise HTTPException(status_code=405, detail="Target profile connection request pending, cannot send message to it.")
        
        success = await service.send_message(str(request.target_profile_url), request.message)
        send_message_task.delay(
            user.id,
            success,
            outreach_profile.id,
            request.target_profile_url,
            request.message,
            profile_data
        )
        if not success:
            await redis.incr(rate_limit_key)
            await redis.expire(rate_limit_key, 86400)
            await service.close()
            return {
                "status": "send_message_failed",
                "reason": "Target profile doesn't exist in the DB, and message was not sent successfully."
            }
            # raise HTTPException(status_code=405, detail="Target profile doesn't exist in the DB, and message was not sent successfully.")
        await redis.incr(rate_limit_key)
        await redis.expire(rate_limit_key, 86400)
        await service.close()
        return {
            "status": "send_message_success"
        }
    else:
        logger.info(f"Target profile {str(request.target_profile_url)} found in DB...")
        if not target_profile.connected and not target_profile.can_message:
            await service.close()
            return {
                "status": "send_message_failed",
                "reason": "Target profile not connected."
            }
        if target_profile.connection_pending:
            await service.close()
            return {
                "status": "send_message_failed",
                "reason": "Target profile connection request pending."
            }
        success = await service.send_message(str(request.target_profile_url), request.message)
        send_message_task.delay(
            user.id,
            success,
            outreach_profile.id,
            str(request.target_profile_url),
            request.message,
            None
        )
        if not success:
            await redis.incr(rate_limit_key)
            await redis.expire(rate_limit_key, 86400)
            await service.close()
            return {
                "status": "send_message_failed",
                "reason": "Target profile exists in the DB, and message was not sent successfully."
            }
            # raise HTTPException(status_code=405, detail="Target profile doesn't exist in the DB, and message was not sent successfully.")
        await redis.incr(rate_limit_key)
        await redis.expire(rate_limit_key, 86400)
        await service.close()
        return {
            "status": "send_message_success"
        }


@router.get("/target/list", response_model=List[schemas.TargetProfileResponse])
async def list_target_profiles(
    user: schemas.UserResponse = Depends(get_current_user),
    db: AsyncSession = Depends(database.get_db)
):
    """
    List all target profiles for the user.
    """
    profiles = await crud_async.get_target_profiles_by_user(db, user.id)
    return profiles

@router.get("/target/find-by-url", response_model=schemas.TargetProfileResponse)
async def find_outreach_profile_by_url(
    linkedin_url: str = Query(..., description="LinkedIn URL to search for"),
    user: schemas.UserResponse = Depends(get_current_user),
    db: AsyncSession = Depends(database.get_db)
):
    """
    Find a target profile by LinkedIn URL for the current user.
    """
    profile = await crud_async.get_outreach_profile_by_url(db, linkedin_url, user.id)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return profile

