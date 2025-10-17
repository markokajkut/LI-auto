from sqlalchemy import Enum
from enum import StrEnum

class ProfileType(str, Enum):
    outreach = "outreach"
    target = "target"

class CampaignStatus(StrEnum):
    ACTIVE = "active"
    EXPIRED = "expired"
    SUCCESSFUL = "successful"
    ERROR = "error"
    CANCELED = "canceled"