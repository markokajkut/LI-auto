from sqlalchemy import Column, Integer, String, Boolean, DateTime, JSON, ForeignKey, Table
from sqlalchemy.orm import relationship
from .database import Base
from .enums import ProfileType
from datetime import datetime, timezone

# Many-to-many: User ↔ TargetLinkedInProfile
user_target_profiles = Table(
    "user_target_profiles",
    Base.metadata,
    Column("user_id", Integer, ForeignKey("users.id"), primary_key=True),
    Column("target_profile_id", Integer, ForeignKey("target_profiles.id"), primary_key=True),
)

# Many-to-many: OutreachLinkedInProfile ↔ TargetLinkedInProfile
outreach_target_profiles = Table(
    "outreach_target_profiles",
    Base.metadata,
    Column("outreach_profile_id", Integer, ForeignKey("outreach_profiles.id"), primary_key=True),
    Column("target_profile_id", Integer, ForeignKey("target_profiles.id"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    password = Column(String, nullable=False)
    api_key = Column(String, unique=True, nullable=False)
    created_at = Column(
        DateTime, 
        default=lambda: datetime.now(timezone.utc)
    )
    modified_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    outreach_profiles = relationship("OutreachLinkedInProfile", back_populates="user")
    target_profiles = relationship(
        "TargetLinkedInProfile",
        secondary=user_target_profiles,
        back_populates="users"
    )
    
    failed_linkedin_profiles = relationship("FailedLinkedInProfiles", back_populates="user")
    actions = relationship("Action", back_populates="user")


class OutreachLinkedInProfile(Base):
    __tablename__ = "outreach_profiles"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    profile_url = Column(String, unique=True, nullable=False)
    linkedin_email = Column(String, nullable=False)
    linkedin_password = Column(String, nullable=False)
    added_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    modified_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    user = relationship("User", back_populates="outreach_profiles")
    target_profiles = relationship(
        "TargetLinkedInProfile",
        secondary=outreach_target_profiles,
        back_populates="outreach_profiles"
    )
    actions = relationship("Action", back_populates="outreach_profile")


class TargetLinkedInProfile(Base):
    __tablename__ = "target_profiles"

    id = Column(Integer, primary_key=True, index=True)
    profile_url = Column(String, unique=True, nullable=False)
    name = Column(String, nullable=True)
    lastname = Column(String, nullable=True)
    title = Column(String, nullable=True)
    about = Column(String, nullable=True)
    location = Column(String, nullable=True)
    connected = Column(Boolean, default=False)
    connection_pending = Column(Boolean, default=False)
    can_message = Column(Boolean, default=False)
    first_fetched_at = Column(
        DateTime, 
        default=lambda: datetime.now(timezone.utc)
    )
    modified_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    users = relationship(
        "User",
        secondary=user_target_profiles,
        back_populates="target_profiles"
    )
    outreach_profiles = relationship(
        "OutreachLinkedInProfile",
        secondary=outreach_target_profiles,
        back_populates="target_profiles"
    )
    actions = relationship("Action", back_populates="target_profile")

class FailedLinkedInProfiles(Base):
    __tablename__ = "failed_linkedin_profiles"

    id = Column(Integer, primary_key=True, index=True)
    profile_url = Column(String, unique=True, nullable=False)
    profile_type = Column(ProfileType, nullable=False) # e.g. "outreach" or "target"
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    reason = Column(String, nullable=False)
    created_at = Column(
        DateTime, 
        default=lambda: datetime.now(timezone.utc)
    )
    modified_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    user = relationship("User", back_populates="failed_linkedin_profiles")

class Action(Base):
    __tablename__ = "actions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    target_profile_id = Column(Integer, ForeignKey("target_profiles.id"), nullable=False)
    outreach_profile_id = Column(Integer, ForeignKey("outreach_profiles.id"), nullable=False)
    action_type = Column(String, nullable=False)
    status = Column(String, nullable=False)
    details = Column(JSON, nullable=True)
    created_at = Column(
        DateTime, 
        default=lambda: datetime.now(timezone.utc)
    )

    # Relationships
    user = relationship("User", back_populates="actions")
    target_profile = relationship("TargetLinkedInProfile", back_populates="actions")
    outreach_profile = relationship("OutreachLinkedInProfile", back_populates="actions")