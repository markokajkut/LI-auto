from sqlalchemy import Enum
class ProfileType(str, Enum):
    outreach = "outreach"
    target = "target"