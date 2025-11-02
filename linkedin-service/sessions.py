import threading
from collections import defaultdict
from logger import logger

# Global registries
active_sessions = {}  # {session_key: LinkedInService}
session_locks = defaultdict(threading.RLock)  # 🔁 Reentrant lock for nested calls

def ensure_session(session_key):
    """Ensure a session exists or create a new one. Protected by a per-session lock."""
    lock = session_locks[session_key]
    with lock:  # short critical section
        service = active_sessions.get(session_key)
        if service:
            logger.info(f"[ensure_session] Reusing existing session({session_key})")
            return service
        logger.info(f"[ensure_session] Creating new session ({session_key})")
        service = f"active_{session_key}"
        active_sessions[session_key] = service
        return service


def close_session(session_key):
    """Safely close and remove an active session."""
    lock = session_locks[session_key]
    with lock:
        service = active_sessions.pop(session_key, None)
        if service:
            return True
        return False

def get_number_of_active_sessions():
    """Return the total number of active LinkedIn sessions."""
    return len(active_sessions)