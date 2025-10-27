import uuid
from sqlalchemy import Column, Integer, String, Boolean, JSON, ForeignKey, Table, Interval
from sqlalchemy.dialects.postgresql import TIMESTAMP, UUID, ARRAY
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
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, unique=True)

    # Relationships
    user = relationship("User", back_populates="registration_key") # one user-one key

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
    outreach_profiles = relationship("OutreachLinkedInProfile", back_populates="user") # one user-many outreach profiles (user can have multiple LinkedIn accounts)
    # target_profiles = relationship(
    #     "TargetLinkedInProfile",
    #     secondary=user_target_profiles,
    #     back_populates="users"
    # ) # many users-many target profiles (multiple users can share same target profile)
    linkedin_sessions = relationship("LinkedInSession", back_populates="user") # one user-many sessions (user can have multiple LinkedIn sessions)
    actions = relationship("Action", back_populates="user") # one user-many actions
    registration_key = relationship("RegistrationKey", back_populates="user") # one user-one key
    campaign_templates = relationship("CampaignTemplate", back_populates="user") # one user-many campaign templates
    campaign_histories = relationship("CampaignHistory", back_populates="user") # one user-many campaign history records
    # chat_history = relationship("ChatHistory", back_populates="user") # one user-many chat history records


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
    user = relationship("User", back_populates="outreach_profiles") # one user-many outreach profiles
    target_profiles = relationship(
        "TargetLinkedInProfile",
        secondary=outreach_target_profiles,
        back_populates="outreach_profiles"
    ) # many outreach profiles-many target profiles (multiple LinkedIn accounts can share same target profile)
    actions = relationship("Action", back_populates="outreach_profile") # one outreach profile-many actions
    chat_histories = relationship("ChatHistory", back_populates="outreach_profile") # one outreach profile-many chat history records
    linkedin_session = relationship("LinkedInSession", back_populates="outreach_profile", uselist=False) # one outreach profile-one session
    campaign_histories = relationship("CampaignHistory", back_populates="outreach_profile") # one outreach profile-many campaign history records


class LinkedInSession(Base):
    __tablename__ = "linkedin_sessions"

    id = Column(Integer, primary_key=True, index=True)
    outreach_profile_id = Column(Integer, ForeignKey("outreach_profiles.id"), nullable=False, unique=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    cookies = Column(String, nullable=True)        # encrypted JSON
    user_agent = Column(String, nullable=True)     # plain JSON or string
    updated_at = Column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    outreach_profile = relationship("OutreachLinkedInProfile", back_populates="linkedin_session") # one outreach profile-one session
    user = relationship("User", back_populates="linkedin_sessions") # one user-many outreach profiles

class TargetLinkedInProfile(Base):
    __tablename__ = "target_profiles"

    id = Column(Integer, primary_key=True, index=True)
    outreach_profile_id = Column(Integer, ForeignKey("outreach_profiles.id"), nullable=False)
    # user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    profile_url = Column(String, unique=True, nullable=False)
    name = Column(String, nullable=True)
    lastname = Column(String, nullable=True)
    title = Column(String, nullable=True)
    about = Column(String, nullable=True)
    location = Column(String, nullable=True)
    connected = Column(Boolean, default=False, nullable=True)
    connection_pending = Column(Boolean, default=False, nullable=True)
    created_at = Column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )
    modified_at = Column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    first_fetched_at = Column(
        TIMESTAMP(timezone=True),
        nullable=True
        #default=lambda: datetime.now(timezone.utc)
    )
    last_fetched_at = Column(
        TIMESTAMP(timezone=True),
        nullable=True
        #default=lambda: datetime.now(timezone.utc)
    )


    # Relationships
    # users = relationship(
    #     "User",
    #     secondary=user_target_profiles,
    #     back_populates="target_profiles"
    # ) # many users-many target profiles (multiple users can share same target profile)
    outreach_profiles = relationship(
        "OutreachLinkedInProfile",
        secondary=outreach_target_profiles,
        back_populates="target_profiles"
    ) # many outreach profiles-many target profiles (multiple LinkedIn accounts can share same target profile)
    campaign_histories = relationship("CampaignHistory", back_populates="target_profile") # one target profile-many campaign history records
    actions = relationship("Action", back_populates="target_profile") # one target profile-many actions
    chat_histories = relationship("ChatHistory", back_populates="target_profile") # one target profile-many chat history records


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
    user = relationship("User", back_populates="actions") # one user-many actions
    target_profile = relationship("TargetLinkedInProfile", back_populates="actions") # one target profile-many actions
    outreach_profile = relationship("OutreachLinkedInProfile", back_populates="actions") # one outreach profile-many actions
    chat_history = relationship("ChatHistory", back_populates="action") # one chat history record-one action

class ChatHistory(Base):
    __tablename__ = "chat_history"

    id = Column(Integer, primary_key=True, index=True)
    # user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    outreach_profile_id = Column(Integer, ForeignKey("outreach_profiles.id"), nullable=False)
    target_profile_id = Column(Integer, ForeignKey("target_profiles.id"), nullable=False)
    message_role = Column(String, nullable=False)
    content = Column(String, nullable=False)
    message_sent_at = Column(
        TIMESTAMP(timezone=True),
        nullable=True
    )
    record_created_at = Column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )

    # Relationships
    # user = relationship("User", back_populates="chat_history") # one user-many chat history records
    outreach_profile = relationship("OutreachLinkedInProfile", back_populates="chat_histories") # one outreach profile-many chat history records
    target_profile = relationship("TargetLinkedInProfile", back_populates="chat_histories") # one target profile-many chat history records
    action = relationship("Action", back_populates="chat_history") # one chat history record-one action

class CampaignTemplate(Base):
    __tablename__ = "campaign_templates"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String)
    description = Column(String)
    number_of_steps = Column(Integer, default=1)
    #outreach_profile_id = Column(Integer, ForeignKey("outreach_profiles.id"), nullable=False)
    #target_profile_id = Column(Integer, ForeignKey("target_profiles.id"), nullable=False)
    created_at = Column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )
    modified_at = Column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    #status = Column(String, default="active")  # active, paused, completed

    #outreach_profile = relationship("OutreachLinkedInProfile", back_populates="campaigns")
    user = relationship("User", back_populates="campaign_templates") # one user-many campaign templates
    campaign_steps = relationship("CampaignStepTemplate", back_populates="campaign_template", cascade="all, delete-orphan") # one campaign template-many steps
    campaign_histories = relationship("CampaignHistory", back_populates="campaign_template") # one campaign template-many campaign history records

class CampaignStepTemplate(Base):
    __tablename__ = "campaign_template_steps"

    id = Column(Integer, primary_key=True, index=True)
    campaign_template_id = Column(Integer, ForeignKey("campaign_templates.id"))
    step_number = Column(Integer, nullable=False)
    action = Column(String, nullable=False)
    additional_note_template = Column(String, nullable=True)
    delay_timestamp = Column(Interval, nullable=False)
    message_template = Column(String, nullable=True)
    variables = Column(ARRAY(String), nullable=False, default=list)

    campaign_template = relationship("CampaignTemplate", back_populates="campaign_steps") # one campaign template-many steps

# class CampaignHistory(Base):
#     __tablename__ = "campaign_history"

#     id = Column(Integer, primary_key=True, index=True)
#     campaign_id = Column(UUID(as_uuid=True), default=uuid.uuid4)
#     user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
#     outreach_profile_id = Column(Integer, ForeignKey("outreach_profiles.id"), nullable=False)
#     target_profile_id = Column(Integer, ForeignKey("target_profiles.id"), nullable=False)
#     campaign_template_id = Column(Integer, ForeignKey("campaign_templates.id"), nullable=False)
#     campaign_step = Column(Integer, nullable=False)
#     status = Column(String, nullable=False, default="active")  # active, paused, completed
#     started_at = Column(
#         TIMESTAMP(timezone=True),
#         default=lambda: datetime.now(timezone.utc)
#     )
#     modified_at = Column(
#         TIMESTAMP(timezone=True),
#         default=lambda: datetime.now(timezone.utc),
#         onupdate=lambda: datetime.now(timezone.utc),
#     )

#     user = relationship("User", back_populates="campaign_histories") # one user-many campaign history records
#     outreach_profile = relationship("OutreachLinkedInProfile", back_populates="campaign_histories") # one outreach profile-many campaign history records
#     target_profile = relationship("TargetLinkedInProfile", back_populates="campaign_histories") # one target profile-many campaign history records
#     campaign_template = relationship("CampaignTemplate", back_populates="campaign_histories") # one campaign template-many campaign history records



class CampaignHistory(Base):
    __tablename__ = "campaign_history"

    id = Column(Integer, primary_key=True, index=True)
    runtime_id = Column(UUID(as_uuid=True), default=uuid.uuid4, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    outreach_profile_id = Column(Integer, ForeignKey("outreach_profiles.id"), nullable=False)
    target_profile_id = Column(Integer, ForeignKey("target_profiles.id"), nullable=False)
    campaign_template_id = Column(Integer, ForeignKey("campaign_templates.id"), nullable=False)
    number_of_steps = Column(Integer, nullable=False)
    status = Column(String, nullable=False, default="active")  # active, paused, completed
    started_at = Column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )
    modified_at = Column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    finished_on_step_number = Column(Integer, nullable=True)
    target_profile_responded = Column(Boolean, default=False)
    details = Column(JSON, nullable=True)

    user = relationship("User", back_populates="campaign_histories") # one user-many campaign history records
    outreach_profile = relationship("OutreachLinkedInProfile", back_populates="campaign_histories") # one outreach profile-many campaign history records
    target_profile = relationship("TargetLinkedInProfile", back_populates="campaign_histories") # one target profile-many campaign history records
    campaign_template = relationship("CampaignTemplate", back_populates="campaign_histories") # one campaign template-many campaign history records
    campaign_step_histories = relationship("CampaignStepHistory", back_populates="campaign_history", cascade="all, delete-orphan", foreign_keys="[CampaignStepHistory.campaign_history_id]") # one campaign history record-many step history records


class CampaignStepHistory(Base):
    __tablename__ = "campaign_step_history"

    id = Column(Integer, primary_key=True, index=True)
    campaign_history_id = Column(Integer, ForeignKey("campaign_history.id"), nullable=False)
    campaign_runtime_id = Column(UUID(as_uuid=True), nullable=False)
    step_number = Column(Integer, nullable=False)
    action = Column(String, nullable=False)
    status = Column(String, nullable=False)  # completed, failed, ignored
    started_at = Column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )
    modified_at = Column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    details = Column(JSON, nullable=True)

    campaign_history = relationship("CampaignHistory", back_populates="campaign_step_histories", foreign_keys=[campaign_history_id]) # one campaign history record-many step history records


class ScheduledCampaignTask(Base):
    """
    Tracks dynamically scheduled Celery tasks for campaign steps.
    Used to manage and cancel scheduled campaign actions.
    """
    __tablename__ = "scheduled_campaign_tasks"
    
    id = Column(Integer, primary_key=True, index=True)
    campaign_history_id = Column(Integer, ForeignKey("campaign_history.id"), nullable=True)  # Nullable: set after campaign_history created
    campaign_step_history_id = Column(Integer, ForeignKey("campaign_step_history.id"), nullable=True)
    target_profile_id = Column(Integer, ForeignKey("target_profiles.id"), nullable=False)
    step_number = Column(Integer, nullable=False)
    celery_task_id = Column(String, unique=True, nullable=False, index=True)  # UUID from Celery
    task_name = Column(String, nullable=False)  # e.g., 'execute_campaign_step'
    scheduled_at = Column(TIMESTAMP(timezone=True), nullable=False)  # When to execute
    status = Column(String, nullable=False, default="scheduled")  # scheduled, executed, cancelled, failed
    created_at = Column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )
    executed_at = Column(TIMESTAMP(timezone=True), nullable=True)
    details = Column(JSON, nullable=True)  # Store task arguments
    
    # No relationships needed - lightweight tracking table