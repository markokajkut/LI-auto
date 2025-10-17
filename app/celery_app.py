from celery import Celery
from app.settings import REDIS_URL

celery_app = Celery(
    "linkedin_automation",
    broker=f"{REDIS_URL}",
    include=["app.tasks", "app.tasks.campaign_tasks"]
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=3600,  # 1 hour timeout
    task_soft_time_limit=3000,  # 50 minutes soft timeout
    broker_connection_retry_on_startup=True,
    # Optional: Rate limiting
    # task_annotations={
    #     'app.tasks.fetch_profile_task',
    #     'app.tasks.send_connection_request_task',
    #     'app.tasks.send_message_task',
    # }
)

celery_app.autodiscover_tasks(["app"])