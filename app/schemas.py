from pydantic import BaseModel, EmailStr, HttpUrl, field_validator, Field, model_validator
from uuid import UUID
from typing import Literal, Union
from typing import Optional, List, Dict
from datetime import datetime, timedelta
import re
import json
import ast
from app.enums import CampaignStatus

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

class OutreachProfileCreateRequest(BaseModel):
    linkedin_email: EmailStr
    linkedin_password: str
    linkedin_url: HttpUrl

class OutreachProfileCreateResponse(BaseModel):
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

# --------------------
# Campaign Schemas
# --------------------
class CampaignStepTemplate(BaseModel):
    step_number: int = Field(..., description="Step number (1, 2, 3, etc.)")
    action: Literal["send_connection", "send_message"] = Field(..., description="Action type")
    additional_note_template: Optional[str] = Field(None, description="Additional message when sending connection request")
    delay_timestamp: Union[str, dict, timedelta] = Field(..., description="Delay after previous step - accepts time strings, dicts, or timedelta objects")
    message_template: Optional[str] = Field(None, description="Personalized message content")

    @field_validator('step_number')
    @classmethod
    def validate_step_number(cls, v):
        if v < 1:
            raise ValueError("Step number must be greater than 0")
        return v

    @field_validator('delay_timestamp', mode='before')
    @classmethod
    def validate_delay_timestamp(cls, v):
        if isinstance(v, str):
            # Handle JSON string format like '{"days": 0, "hours": 0, "minutes": 0, "seconds": 0}'
            # Also handle Python dict string format like "{'hours': 1, 'minutes': 10, 'seconds': 15}"
            if v.strip().startswith('{') and v.strip().endswith('}'):
                try:
                    # First try JSON parsing (double quotes)
                    try:
                        time_dict = json.loads(v)
                    except json.JSONDecodeError:
                        # If JSON fails, try ast.literal_eval (handles single quotes)
                        time_dict = ast.literal_eval(v)
                    
                    if all(key in time_dict for key in ['days', 'hours', 'minutes', 'seconds']):
                        days = int(time_dict['days'])
                        hours = int(time_dict['hours'])
                        minutes = int(time_dict['minutes'])
                        seconds = int(time_dict['seconds'])
                        return timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)
                except (json.JSONDecodeError, ValueError, KeyError, SyntaxError):
                    pass
            
            # Handle time string formats like "00:00", "01:30", "00:00:00", "2:15:30", "1:22:15"
            time_pattern = r'^(\d{1,3}):(\d{2})(?::(\d{2}))?$'
            match = re.match(time_pattern, v)
            if match:
                hours = int(match.group(1))
                minutes = int(match.group(2))
                seconds = int(match.group(3)) if match.group(3) else 0
                return timedelta(hours=hours, minutes=minutes, seconds=seconds)
            
            # Handle duration string formats like "1d2h30m40s", "1h30m", "30m40s", "1h", "30m", "40s"
            duration_pattern = r'^(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$'
            match = re.match(duration_pattern, v)
            if match and any(match.groups()):
                days = int(match.group(1)) if match.group(1) else 0
                hours = int(match.group(2)) if match.group(2) else 0
                minutes = int(match.group(3)) if match.group(3) else 0
                seconds = int(match.group(4)) if match.group(4) else 0
                return timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)
            
            raise ValueError("delay_timestamp must be in format 'HH:MM', 'HH:MM:SS', '1d2h30m40s', or '{\"days\": 0, \"hours\": 0, \"minutes\": 0, \"seconds\": 0}'")

        elif isinstance(v, dict):
            # Handle dictionary format like {"days": 0, "hours": 0, "minutes": 0, "seconds": 0}
            if all(key in v for key in ['days', 'hours', 'minutes', 'seconds']):
                days = int(v['days'])
                hours = int(v['hours'])
                minutes = int(v['minutes'])
                seconds = int(v['seconds'])
                return timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)
            else:
                raise ValueError("Dictionary format must contain 'days', 'hours', 'minutes', and 'seconds' keys")

        elif isinstance(v, timedelta):
            # Ensure timedelta is normalized with explicit components
            total_seconds = int(v.total_seconds())
            days = total_seconds // 86400
            hours = (total_seconds % 86400) // 3600
            minutes = (total_seconds % 3600) // 60
            seconds = total_seconds % 60
            return timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)
        else:
            raise ValueError("delay_timestamp must be a timedelta object, time string, or dictionary")

    @model_validator(mode="after")
    def validate_message_required_for_send_message(self):
        action = self.action
        message_template = self.message_template
        if action == "send_message" and not message_template:
            raise ValueError("message_template is required when action is 'send_message'")
        return self

    @model_validator(mode="after")
    def validate_additional_note_required_for_send_connection(self):
        action = self.action
        additional_note_template = self.additional_note_template
        if action == "send_connection" and not additional_note_template:
            raise ValueError("additional_note_template is required when action is 'send_connection'")
        return self

class CampaignTemplateCreateRequest(BaseModel):
    name: Optional[str] = Field(None, description="Campaign name, optional")
    description: Optional[str] = Field(None, description="Campaign description, optional")
    steps: List[CampaignStepTemplate]

    @field_validator('steps')
    @classmethod
    def validate_steps(cls, steps):
        if not steps:
            raise ValueError("Steps must not be empty")
        step_numbers = [s.step_number for s in steps]
        if len(set(step_numbers)) != len(step_numbers):
            raise ValueError("Duplicate step numbers are not allowed")
        return steps

class CampaignTemplateCreateResponse(BaseModel):
    id: int
    name: Optional[str]
    variables: Optional[List[str]] = Field(default_factory=list, description="List of template variable names used in steps")

class TargetProfileVariables(BaseModel):
    url: str = Field(..., description="LinkedIn profile URL")
    variables: Dict[str, str] = Field(None, description="Variables required by the campaign template")

class RunCampaignRequest(BaseModel):
    campaign_template_id: int = Field(..., description="Campaign template ID")
    outreach_profile_id: int = Field(..., description="LinkedIn outreach profile ID")
    target_profiles: List[TargetProfileVariables]

    # Note: Variable validation is now handled in the API endpoint where database session is available


class CampaignStepStatusResponse(BaseModel):
    started_at: datetime
    modified_at: datetime
    status: CampaignStatus
    step_number: int
    details: Optional[Dict[str, str]]


class CampaignStatusResponse(BaseModel):
    campaign_history_id: int
    runtime_id: UUID
    started_at: datetime
    modified_at: datetime
    status: CampaignStatus
    latest_step: int
    total_steps: int
    details: Optional[Dict[str, str]]

    class Config:
        from_attributes = True
