# app/utils/locks.py
from contextlib import contextmanager
from app.redis import get_redis_sync
from app.settings import SESSION_LOCK_TIMEOUT_SECONDS


# @contextmanager
# def profile_lock(outreach_profile_id: int, timeout_seconds: int = 600, blocking_timeout: int = 30):
#     """
#     Distributed lock to ensure only ONE LinkedIn action runs at a time
#     for a given outreach_profile_id (works across multiple worker processes).
#     """
#     redis_client = get_redis_sync()
#     lock = redis_client.lock(
#         f"lock:outreach:{outreach_profile_id}",
#         timeout=timeout_seconds,
#         blocking_timeout=blocking_timeout,
#     )
#     acquired = lock.acquire(blocking=True)
#     try:
#         if not acquired:
#             raise RuntimeError("Outreach profile is busy with another action")
#         yield
#     finally:
#         try:
#             lock.release()
#         except Exception:
#             pass



@contextmanager
def profile_lock(outreach_profile_id: int, timeout_seconds: int = SESSION_LOCK_TIMEOUT_SECONDS):
    """
    Distributed lock so only ONE LinkedIn action runs at a time for a given outreach_profile_id.
    Blocks up to timeout_seconds; releases safely even on errors.
    """
    r = get_redis_sync()
    lock_key = f"lock:outreach:{outreach_profile_id}"
    lock = r.lock(lock_key, timeout=timeout_seconds)  # auto-expire if a worker dies

    acquired = False
    try:
        # Block until free or until timeout_seconds elapses
        acquired = lock.acquire(blocking=True, blocking_timeout=timeout_seconds)
        if not acquired:
            raise RuntimeError(f"Timeout waiting for lock {lock_key}")
        yield
    finally:
        if acquired:
            try:
                lock.release()
            except Exception:
                # If already auto-released (timeout/redis restart), ignore
                pass