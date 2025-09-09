from pydantic import BaseModel, EmailStr, HttpUrl, field_validator
from typing import Optional, List
from datetime import datetime


# -------------------------
# User Schemas
# -------------------------
class UserCreate(BaseModel):
    email: str
    password: str
    registration_key: str

class UserUpdate(BaseModel):
    email: Optional[str] = None
    password: Optional[str] = None

class UserResponse(BaseModel):
    id: int
    email: EmailStr
    created_at: datetime

    class Config:
        from_attributes = True

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"

class PasswordResetRequest(BaseModel):
    email: EmailStr

class PasswordResetConfirmRequest(BaseModel):
    token: str
    new_password: str

# --------------------
# Target LinkedIn Profile Schemas
# --------------------
class FetchProfilesRequest(BaseModel):
    target_profile_urls: List[HttpUrl]
    outreach_profile_id: int

#class FetchProfilesResponse(BaseModel):


class ConnectionRequest(BaseModel):
    target_profile_url: HttpUrl
    outreach_profile_id: int
    message: Optional[str] = None

class MessageRequest(BaseModel):
    target_profile_url: HttpUrl
    outreach_profile_id: int
    message: str

class TargetProfileResponse(BaseModel):
    id: int
    profile_url: str
    name: Optional[str]
    lastname: Optional[str]
    title: Optional[str]
    about: Optional[str]
    location: Optional[str]
    connected: bool
    connection_pending: bool
    can_message: bool
    first_fetched_at: datetime
    modified_at: datetime

    class Config:
        from_attributes = True


# --------------------
# Outreach LinkedIn Profile Schemas
# --------------------

class OutreachProfileCreate(BaseModel):
    linkedin_email: EmailStr
    linkedin_password: str
    linkedin_url: HttpUrl

class OutreachProfileResponse(BaseModel):
    id: int
    linkedin_url: HttpUrl
    linkedin_email: EmailStr

    class Config:
        from_attributes = True

class OutreachProfileListResponse(BaseModel):
    id: int
    linkedin_url: HttpUrl
    linkedin_email: EmailStr

    class Config:
        from_attributes = True

# --------------------
# Outreach LinkedIn Profile Update Schemas
# --------------------

class UpdateLinkedInUrlRequest(BaseModel):
    old_linkedin_url: HttpUrl
    new_linkedin_url: HttpUrl

class UpdateLinkedInEmailRequest(BaseModel):
    old_linkedin_email: EmailStr
    new_linkedin_email: EmailStr

class UpdateLinkedInPasswordRequest(BaseModel):
    old_linkedin_password: str
    new_linkedin_password: str

# --------------------
# Action Schemas
# --------------------
class ActionCreate(BaseModel):
    user_id: int
    target_profile_id: int
    action_type: str
    details: Optional[dict] = None

class ActionResponse(BaseModel):
    id: int
    user_id: int
    target_profile_id: int
    action_type: str
    status: str
    details: Optional[dict]
    created_at: datetime

    class Config:
        from_attributes = True

# --------------------
# Request Schemas
# --------------------
# class ConnectionRequest(BaseModel):
#     profile_url: HttpUrl
#     message: Optional[str] = None

class ConnectionRequestResponse(BaseModel):
    id: int
    profile_url: HttpUrl
    status: str
    created_at: datetime

    class Config:
        from_attributes = True

# class MessageRequest(BaseModel):
#     profile_url: HttpUrl
#     message: str

class MessageRequestResponse(BaseModel):
    outreach_profile_id: int
    outreach_profile_url: HttpUrl
    target_profile_id: int
    target_profile_url: HttpUrl
    message: str
    status: str
    sent_at: datetime

    class Config:
        from_attributes = True
