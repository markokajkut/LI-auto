from sqlalchemy import Column, Integer, String, Boolean, JSON, ForeignKey, Table
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import relationship
from datetime import datetime, timezone
from app.database import Base

# Many-to-many: User ↔ TargetLinkedInProfile
user_target_profiles = Table(
    "user_target_profiles",
    Base.metadata,
    Column("user_id", Integer, ForeignKey("users.id"), primary_key=True),
    Column("target_profile_id", Integer, ForeignKey("target_profiles.id"), primary_key=True)
)

# Many-to-many: OutreachLinkedInProfile ↔ TargetLinkedInProfile
outreach_target_profiles = Table(
    "outreach_target_profiles",
    Base.metadata,
    Column("outreach_profile_id", Integer, ForeignKey("outreach_profiles.id"), primary_key=True),
    Column("target_profile_id", Integer, ForeignKey("target_profiles.id"), primary_key=True)
)


class RegistrationKey(Base):
    __tablename__ = "registration_keys"

    id = Column(Integer, primary_key=True)
    key = Column(String, unique=True, index=True, nullable=False)
    used = Column(Boolean, default=False)
    issued_to = Column(Integer, nullable=True)  # optional metadata
    created_at = Column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )
    expires_at = Column(TIMESTAMP(timezone=True), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    # Relationships
    user = relationship("User", back_populates="registration_keys")

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    password = Column(String, nullable=False)
    is_admin = Column(Boolean, default=False, nullable=False)
    created_at = Column(
        TIMESTAMP(timezone=True),
        #DateTime,
        default=lambda: datetime.now(timezone.utc)
    )
    modified_at = Column(
        TIMESTAMP(timezone=True),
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
    actions = relationship("Action", back_populates="user")
    registration_keys = relationship("RegistrationKey", back_populates="user")


class OutreachLinkedInProfile(Base):
    __tablename__ = "outreach_profiles"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    linkedin_url = Column(String, unique=True, nullable=False)
    linkedin_email = Column(String, nullable=False)
    linkedin_password = Column(String, nullable=False)
    added_at = Column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )
    modified_at = Column(
        TIMESTAMP(timezone=True),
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
    chat_history = relationship("ChatHistory", back_populates="outreach_profile")


class LinkedInSession(Base):
    __tablename__ = "linkedin_sessions"

    id = Column(Integer, primary_key=True, index=True)
    outreach_profile_id = Column(Integer, ForeignKey("outreach_profiles.id"), nullable=False, unique=True)

    cookies = Column(String, nullable=True)        # encrypted JSON
    user_agent = Column(String, nullable=True)     # plain JSON or string
    updated_at = Column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    outreach_profile = relationship("OutreachLinkedInProfile")


class TargetLinkedInProfile(Base):
    __tablename__ = "target_profiles"

    id = Column(Integer, primary_key=True, index=True)
    profile_url = Column(String, unique=True, nullable=False)
    name = Column(String, nullable=True)
    lastname = Column(String, nullable=True)
    title = Column(String, nullable=True)
    about = Column(String, nullable=True)
    location = Column(String, nullable=True)
    connected = Column(Boolean, default=False, nullable=True)
    connection_pending = Column(Boolean, default=False, nullable=True)
    can_message = Column(Boolean, default=False, nullable=True)
    first_fetched_at = Column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )
    modified_at = Column(
        TIMESTAMP(timezone=True),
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
    chat_history = relationship("ChatHistory", back_populates="target_profile")


class Action(Base):
    __tablename__ = "actions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    target_profile_id = Column(Integer, ForeignKey("target_profiles.id"), nullable=False)
    outreach_profile_id = Column(Integer, ForeignKey("outreach_profiles.id"), nullable=False)
    action_type = Column(String, nullable=False)
    status = Column(String, nullable=False)
    chat_history_id = Column(Integer, ForeignKey("chat_history.id"), nullable=True)
    details = Column(JSON, nullable=True)
    created_at = Column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )

    # Relationships
    user = relationship("User", back_populates="actions")
    target_profile = relationship("TargetLinkedInProfile", back_populates="actions")
    outreach_profile = relationship("OutreachLinkedInProfile", back_populates="actions")
    chat_history = relationship("ChatHistory", back_populates="actions")

class ChatHistory(Base):
    __tablename__ = "chat_history"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    outreach_profile_id = Column(Integer, ForeignKey("outreach_profiles.id"), nullable=False)
    target_profile_id = Column(Integer, ForeignKey("target_profiles.id"), nullable=False)
    message_role = Column(String, nullable=False)
    content = Column(String, nullable=False)
    created_at = Column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )

    # Relationships
    user = relationship("User")
    outreach_profile = relationship("OutreachLinkedInProfile", back_populates="chat_history")
    target_profile = relationship("TargetLinkedInProfile", back_populates="chat_history")
    actions = relationship("Action", back_populates="chat_history")