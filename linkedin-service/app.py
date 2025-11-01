import os
import threading
import json
import logging
from flask import Flask, request, jsonify
from flask_cors import CORS
from datetime import datetime, timezone
from typing import Dict, Any, Optional, List
from dotenv import load_dotenv
from collections import defaultdict
from linkedin_service import LinkedInService

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

load_dotenv()   # Load environment variables from .env file


app = Flask(__name__)
CORS(app)  # Enable CORS for cross-origin requests

# Configuration
LINKEDIN_SERVICE_PORT = int(os.getenv('LINKEDIN_SERVICE_PORT', 5001))
MAIN_BACKEND_URL = os.getenv('MAIN_BACKEND_URL', 'http://localhost:8000')
# How long to wait if a session is busy (blocks instead of 429)
LOCK_TIMEOUT_SECONDS = int(os.getenv("SESSION_LOCK_TIMEOUT_SECONDS", "60"))

# Per-session mutex to serialize Playwright actions for that session
active_sessions: Dict[str, LinkedInService] = {}
active_sessions_lock = threading.RLock()
_session_locks: Dict[str, threading.Lock] = {}

# # Lock per profile to prevent simultaneous browser starts
# _profile_locks: Dict[int, threading.Lock] = {}
# _profile_locks_lock = threading.RLock()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _skey(key) -> str:
    return str(key)


def _get_session_lock(session_key: str) -> threading.Lock:
    """Get or create a lock for a session key."""
    with active_sessions_lock:
        if session_key not in _session_locks:
            _session_locks[session_key] = threading.Lock()
        return _session_locks[session_key]


def _resolve_service(session_key: str) -> Optional[LinkedInService]:
    sk = _skey(session_key)
    with active_sessions_lock:
        service = active_sessions.get(sk)
        if service is not None:
            return service
        if sk in active_sessions:
            service = active_sessions.pop(sk)
            active_sessions[sk] = service
            return service
    return None  # Session not found

def _remove_session(session_key: str) -> None:
    sk = _skey(session_key)
    with active_sessions_lock:
        active_sessions.pop(sk, None)
        _session_locks.pop(sk, None)


@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({
        "status": "healthy",
        "timestamp": _now_iso(),
        "active_sessions": len(active_sessions)
    })

@app.route('/session/create', methods=['POST'])
def create_session():
    """Create a new LinkedIn session"""
    try:
        data = request.get_json() or {}
        
        # Validate required fields
        required = ["email", "password", "outreach_profile_id", "target_profile_id", "task_id"]
        missing = [k for k in required if k not in data]
        if missing:
            return jsonify(
                {
                    "status": "error", 
                    "error": f"Missing required fields: {', '.join(missing)}"
                }
            ), 400
        
        email = data['email']
        password = data['password']
        outreach_profile_id = data['outreach_profile_id']
        cookies = data.get('cookies', None)
        user_agent = data.get('user_agent', None)
        target_profile_id = data.get('target_profile_id', None)
        task_id = data.get('task_id', None)
        
        # Create session key -> app maps 1:1: session_key == outreach_profile_id-task_id
        session_key = _skey(f"{outreach_profile_id}-{task_id}-{target_profile_id}")
        # profile_key = _skey(outreach_profile_id)
        
        # Check if session already exists
        with active_sessions_lock:
            if session_key in active_sessions:
                logger.info(f"[create_session] Session already exists for {email}")
                logger.info(f"[create_session] Reusing session for outreach_profile_id={session_key}")
                return jsonify({"status": "success", "session_key": session_key})
        
        # # Get or create lock for this profile to prevent simultaneous browser starts
        # with _profile_locks_lock:
        #     if profile_key not in _profile_locks:
        #         logger.info(f"[create_session] Creating profile lock for profile {target_profile_id}")
        #         _profile_locks[profile_key] = threading.Lock()
        #     profile_lock = _profile_locks[profile_key]
        
        # # Acquire profile lock to ensure only one browser starts at a time per profile
        # logger.info(f"[create_session] Acquiring profile lock for profile {target_profile_id} before creating browser...")
        # profile_lock.acquire()
        # try:
        # Double-check session doesn't exist after acquiring lock (another thread might have created it)
        with active_sessions_lock:
            if session_key in active_sessions:
                logger.info(f"[create_session] Session {session_key} was created by another thread, reusing it")
                return jsonify({"status": "success", "session_key": session_key})
        
        # Create new LinkedIn service (this will start a browser)
        logger.info(f"[create_session] Creating new browser instance for profile {target_profile_id}, task {task_id}")
        service = LinkedInService(
            email=email,
            password=password,
            cookies=cookies,
            user_agent=user_agent
        )
        
        # Set the outreach profile ID
        service.set_outreach_profile_id(outreach_profile_id)
        
        # Store session and create lock for it
        with active_sessions_lock:
            active_sessions[session_key] = service
            # Ensure lock exists for this session
            _get_session_lock(session_key)
        
        logger.info(f"[create_session] Created new session {session_key} for {email} (profile_id: {target_profile_id})")
        
        return jsonify({
            "status": "success",
            "session_key": session_key,
        })
        # finally:
        #     profile_lock.release()
        #     logger.info(f"[create_session] Released profile lock for profile {target_profile_id}")
        
    except Exception as e:
        logger.error(f"[create_session] Error creating session: {e}")
        return jsonify({
            "error": str(e),
            "status": "error"
        }), 500

@app.route('/session/<session_key>/login', methods=['POST'])
def login_session(session_key: str):
    """Login to LinkedIn for a specific session"""
    session_key = _skey(session_key)
    service = _resolve_service(session_key)

    if service is None:
        return jsonify({
            "status": "error",
            "error": "Session not found",
        }), 404

    lock = _get_session_lock(session_key)
    if not lock.acquire(timeout=LOCK_TIMEOUT_SECONDS):
        return jsonify({"status": "error", "error": "Session lock timeout"}), 503

    # if not lock.acquire(blocking=False):
    #     return jsonify({"status": "busy", "error": "Session is busy with another action"}), 429
    try:
        # Attempt login
        login_success = service.start()
        if not login_success:
            return jsonify({
                "status": "error",
                "error": "Login failed"
            }), 401
        
        logger.info(f"[login_session] Login successful for session {session_key}")
        return jsonify({
            "status": "success",
            "session_key": session_key
        })
            
    except Exception as e:
        logger.error(f"[login_session] Error during login for session {session_key}: {e}")
        return jsonify({
            "status": "error",
            "error": str(e)
        }), 500
    finally:
        try: lock.release()
        except Exception: pass


@app.route('/session/<session_key>/logout', methods=['POST'])
def logout_session(session_key: str):
    """Logout and close a LinkedIn session"""
    session_key = _skey(session_key)
    service = _resolve_service(session_key)
    if service is None:
        return jsonify({
            "status": "error",
            "error": "Session not found"
        }), 404

    lock = _get_session_lock(session_key)
    if not lock.acquire(timeout=LOCK_TIMEOUT_SECONDS):
        return jsonify({"status": "error", "error": "Session lock timeout"}), 503
    
    # if not lock.acquire(blocking=False):
    #     return jsonify({"status": "busy", "error": "Session is busy with another action"}), 429
    
    try:
        try:
            # Close session
            service.close()
        finally:
            # Remove from active sessions
            _remove_session(session_key)
        logger.info(f"[logout_session] Session {session_key} closed successfully")
        return jsonify({
            "status": "success",
            "session_key": session_key
        })
        
    except Exception as e:
        logger.error(f"[logout_session] Error closing session {session_key}: {e}")
        return jsonify({
            "status": "error",
            "error": str(e)
        }), 500
    finally:
        try: lock.release()
        except Exception: pass


@app.route('/session/<session_key>/profile/<path:profile_url>', methods=['GET'])
def fetch_profile(session_key: str, profile_url: str):
    """Fetch LinkedIn profile information"""
    session_key = _skey(session_key)
    service = _resolve_service(session_key)
    if service is None:
        return jsonify({
            "status": "error",
            "error": "Session not found"
        }), 404

    lock = _get_session_lock(session_key)
    if not lock.acquire(timeout=LOCK_TIMEOUT_SECONDS):
        return jsonify({"status": "error", "error": "Session lock timeout"}), 503
    
    # if not lock.acquire(blocking=False):
    #     return jsonify({"status": "busy", "error": "Session is busy with another action"}), 429
    
    try:
        # Fetch profile data
        profile_data = service.fetch_profile_info(profile_url)
        if not profile_data:
            logger.error(f"[fetch_profile] Failed to fetch profile for {profile_url}")
            return jsonify({
                "status": "error",
                "message": "Failed to fetch profile data"
            }), 400

        logger.info(f"[fetch_profile] Profile fetched successfully for {profile_url}")
        return jsonify({
            "status": "success",
            "session_key": session_key,
            "profile_data": profile_data
        })

    except Exception as e:
        logger.error(f"[fetch_profile] Error fetching profile {profile_url} for session {session_key}: {e}")
        return jsonify({
            "status": "error",
            "error": str(e)
        }), 500
    finally:
        try: lock.release()
        except Exception: pass


@app.route('/session/<session_key>/connection/<path:profile_url>', methods=['POST'])
def send_connection_request(session_key: str, profile_url: str):
    """Send connection request to a LinkedIn profile"""
    session_key = _skey(session_key)
    service = _resolve_service(session_key)
    if service is None:
        return jsonify({
            "status": "error",
            "error": "Session not found",
        }), 404

    lock = _get_session_lock(session_key)
    if not lock.acquire(timeout=LOCK_TIMEOUT_SECONDS):
        return jsonify({"status": "error", "error": "Session lock timeout"}), 503
    
    payload = request.get_json() or {}

    # if not lock.acquire(blocking=False):
    #     return jsonify({"status": "busy", "error": "Session is busy with another action"}), 429
    
    try:
        note = payload.get('note', '')
        
        # Send connection request
        success = service.send_connection_request(profile_url, note)
        
        if not success:
            return jsonify({
                "status": "error",
                "error": "Failed to send connection request"
            }), 400

        logger.info(f"[send_connection_request] Connection request sent successfully to {profile_url}")
        return jsonify({
            "status": "success",
            "session_key": session_key,
            "profile_url": profile_url
        })
            
    except Exception as e:
        logger.error(f"[send_connection_request] Error sending connection request to {profile_url}: {e}")
        return jsonify({
            "status": "error",
            "error": str(e)
        }), 500
    finally:
        try: lock.release()
        except Exception: pass

@app.route('/session/<session_key>/message/<path:profile_url>', methods=['POST'])
def send_message(session_key: str, profile_url: str):
    """Send message to a LinkedIn profile"""
    session_key = _skey(session_key)
    service = _resolve_service(session_key)
    if service is None:
        return jsonify({
            "status": "error",
            "error": "Session not found"
        }), 404

    payload = request.get_json() or {}
    message = payload.get("message")
    if not message:
        return jsonify({
            "status": "error", 
            "error": "Message content is required"
        }), 400
        
    lock = _get_session_lock(session_key)
    if not lock.acquire(timeout=LOCK_TIMEOUT_SECONDS):
        return jsonify({"status": "error", "error": "Session lock timeout"}), 503
    
    # if not lock.acquire(blocking=False):
    #     return jsonify({"status": "busy", "error": "Session is busy with another action"}), 429
    try:
        message = payload.get('message')
        
        # Send message
        success = service.send_message(profile_url, message)
        
        if not success:
            logger.warning(f"[send_message] Failed to send message to {profile_url}")
            return jsonify({
                "status": "error",
                "error": "Failed to send message"
            }), 400
        logger.info(f"[send_message] Message sent successfully to {profile_url}")
        return jsonify({
            "status": "success",
            "session_key": session_key,
            "profile_url": profile_url
        })
    except Exception as e:
        logger.error(f"[send_message] Error sending message to {profile_url} for session {session_key}: {e}")
        return jsonify({
            "status": "error",
            "error": str(e)
        }), 500
    finally:
        try: lock.release()
        except Exception: pass

@app.route('/session/<session_key>/messages/<path:profile_url>', methods=['GET'])
def get_messages(session_key: str, profile_url: str):
    """Get all messages from a chat"""
    session_key = _skey(session_key)
    service = _resolve_service(session_key)
    if service is None:
        return jsonify({
            "status": "error",
            "error": "Session not found"
        }), 404

    lock = _get_session_lock(session_key)
    if not lock.acquire(timeout=LOCK_TIMEOUT_SECONDS):
        return jsonify({"status": "error", "error": "Session lock timeout"}), 503
    
    # if not lock.acquire(blocking=False):
    #     return jsonify({"status": "busy", "error": "Session is busy with another action"}), 429
    try:
        # Get all messages
        messages = service.get_all_messages_from_chat(profile_url)
        
        if messages is False:
            logger.error(f"[get_messages] Failed to retrieve messages from {profile_url} for session {session_key}")
            return jsonify({
                "status": "error",
                "error": "Failed to retrieve messages"
            }), 400

        logger.info(f"[get_messages] Retrieved {len(messages)} messages from {profile_url}")
        return jsonify({
            "status": "success",
            "messages": messages,
            "message_count": len(messages),
            "profile_url": profile_url
        })
    except Exception as e:
        logger.error(f"[get_messages] Error retrieving messages from {profile_url} for session {session_key}: {e}")
        return jsonify({
            "status": "error",
            "error": str(e)
        }), 500
    finally:
        try: lock.release()
        except Exception: pass

@app.route('/session/<session_key>/cookies', methods=['GET'])
def get_cookies(session_key: str):
    """Get cookies for a session"""
    session_key = _skey(session_key)
    service = _resolve_service(session_key)
    if service is None:
        return jsonify({
            "status": "error",
            "error": "Session not found"
        }), 404
    try:
        # Get cookies
        cookies = service.get_cookies()
        logger.info(f"[get_cookies] Retrieved cookies for session {session_key}")
        return jsonify({
            "status": "success",
            "cookies": cookies,
            "session_key": session_key
        })
        
    except Exception as e:
        logger.error(f"[get_cookies] Error getting cookies for session {session_key}: {e}")
        return jsonify({
            "status": "error",
            "error": str(e)
        }), 500

@app.route('/session/<session_key>/user-agent', methods=['GET'])
def get_user_agent(session_key: str):
    """Get user agent for a session"""
    session_key = _skey(session_key)
    service = _resolve_service(session_key)
    if service is None:
        return jsonify({
            "status": "error",
            "error": "Session not found"
        }), 404
    try:
        # Get user agent
        user_agent = service.user_agent
        logger.info(f"[get_user_agent] Retrieved user agent for session {session_key}")
        return jsonify({
            "status": "success",
            "user_agent": user_agent,
            "session_key": session_key
        })
        
    except Exception as e:
        logger.error(f"[get_user_agent] Error getting user agent for session {session_key}: {e}")
        return jsonify({
            "status": "error",
            "error": str(e)
        }), 500

@app.route('/sessions', methods=['GET'])
def list_sessions():
    """List all active sessions"""
    try:
        sessions_info = []
        for session_key, service in active_sessions.items():
            sessions_info.append({
                "session_key": session_key,
                "email": service.email,
                "user_agent": service.user_agent,
                "is_logged_in": hasattr(service, 'page') and service.page is not None
            })
        
        return jsonify({
            "status": "success",
            "sessions": sessions_info,
            "total_sessions": len(active_sessions)
        })
        
    except Exception as e:
        logger.error(f"Error listing sessions: {e}")
        return jsonify({
            "error": str(e),
            "status": "error"
        }), 500

@app.errorhandler(404)
def not_found(error):
    return jsonify({
        "error": "Endpoint not found",
        "status": "error"
    }), 404

@app.errorhandler(500)
def internal_error(error):
    return jsonify({
        "error": "Internal server error",
        "status": "error"
    }), 500

if __name__ == '__main__':
    # from gevent import monkey
    # monkey.patch_all()
    logger.info(f"Starting LinkedIn microservice on port {LINKEDIN_SERVICE_PORT}")
    app.run(host='0.0.0.0', port=LINKEDIN_SERVICE_PORT, debug=False)