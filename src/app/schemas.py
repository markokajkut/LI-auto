from pydantic import BaseModel, HttpUrl, field_validator
from typing import Optional, List
from datetime import datetime


# --------------------
# User Schemas
# --------------------
class UserCreate(BaseModel):
    email: str
    password: str
    api_key: str


class UserResponse(BaseModel):
    id: int
    email: str

    class Config:
        from_attributes = True


# --------------------
# Target LinkedIn Profile Schemas
# --------------------
class TargetProfileCreate(BaseModel):
    profile_urls: List[HttpUrl]

    @field_validator("profile_urls", mode="before")
    def ensure_list(cls, v):
        if isinstance(v, str):
            return [v]  # wrap single string into a list
        return v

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
    first_fetched_at: Optional[datetime]
    modified_at: Optional[datetime]

    class Config:
        from_attributes = True


# --------------------
# Outreach LinkedIn Profile Schemas
# --------------------
class OutreachProfileCreate(BaseModel):
    linkedin_email: str
    linkedin_password: str

class OutreachProfileResponse(BaseModel):
    id: int
    profile_url: str
    created_at: datetime

    class Config:
        from_attributes = True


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
class ConnectionRequest(BaseModel):
    profile_url: HttpUrl
    message: Optional[str] = None

class ConnectionRequestResponse(BaseModel):
    id: int
    profile_url: HttpUrl
    status: str
    created_at: datetime

    class Config:
        from_attributes = True

class MessageRequest(BaseModel):
    profile_url: HttpUrl
    message: str

class MessageRequestResponse(BaseModel):
    id: int
    profile_url: HttpUrl
    message: str
    status: str
    created_at: datetime

    class Config:
        from_attributes = True
