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

# Per-session mutex to serialize Playwright actions for that session
_session_locks = defaultdict(threading.Lock)

load_dotenv()   # Load environment variables from .env file

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


app = Flask(__name__)
CORS(app)  # Enable CORS for cross-origin requests

# Configuration

LINKEDIN_SERVICE_PORT = int(os.getenv('LINKEDIN_SERVICE_PORT', 5001))
MAIN_BACKEND_URL = os.getenv('MAIN_BACKEND_URL', 'http://localhost:8000')
# How long to wait if a session is busy (blocks instead of 429)
LOCK_TIMEOUT_SECONDS = int(os.getenv("SESSION_LOCK_TIMEOUT_SECONDS", "60"))

# Store active sessions
active_sessions: Dict[str, LinkedInService] = {}

@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({
        "status": "healthy",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "active_sessions": len(active_sessions)
    })

@app.route('/session/create', methods=['POST'])
def create_session():
    """Create a new LinkedIn session"""
    try:
        data = request.get_json() or {}
        
        # Validate required fields
        required = ["email", "password", "outreach_profile_id"]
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
        
        # Create session key -> app maps 1:1: session_key == outreach_profile_id
        session_key = outreach_profile_id
        
        # Check if session already exists
        if session_key in active_sessions:
            logger.info(f"[create_session] Session already exists for {email}")
            logger.info(f"[create_session] Reusing session for outreach_profile_id={session_key}")
            return jsonify({"status": "success", "session_key": session_key})
        
        # Create new LinkedIn service
        service = LinkedInService(
            email=email,
            password=password,
            cookies=cookies,
            user_agent=user_agent
        )
        
        # Set the outreach profile ID
        service.set_outreach_profile_id(outreach_profile_id)
        
        # Store session
        active_sessions[session_key] = service
        
        logger.info(f"[create_session] Created new session for {email} (profile_id: {outreach_profile_id})")
        
        return jsonify({
            "status": "success",
            "session_key": session_key,
        })
        
    except Exception as e:
        logger.error(f"[create_session] Error creating session: {e}")
        return jsonify({
            "error": str(e),
            "status": "error"
        }), 500

@app.route('/session/<session_key>/login', methods=['POST'])
def login_session(session_key: str):
    """Login to LinkedIn for a specific session"""
    if session_key not in active_sessions:
        return jsonify({
            "status": "error",
            "error": "Session not found",
        }), 404

    lock = _session_locks[session_key]
    if not lock.acquire(timeout=LOCK_TIMEOUT_SECONDS):
        return jsonify({"status": "error", "error": "Session lock timeout"}), 503

    # if not lock.acquire(blocking=False):
    #     return jsonify({"status": "busy", "error": "Session is busy with another action"}), 429
    try:
        service = active_sessions[session_key]
        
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
    if session_key not in active_sessions:
        return jsonify({
            "status": "error",
            "error": "Session not found"
        }), 404

    lock = _session_locks[session_key]
    if not lock.acquire(timeout=LOCK_TIMEOUT_SECONDS):
        return jsonify({"status": "error", "error": "Session lock timeout"}), 503
    
    # if not lock.acquire(blocking=False):
    #     return jsonify({"status": "busy", "error": "Session is busy with another action"}), 429
    
    try:
        try:
            service = active_sessions[session_key]
            # Close session
            service.close()
        finally:
            # Remove from active sessions
            del active_sessions[session_key]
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
    if session_key not in active_sessions:
        return jsonify({
            "status": "error",
            "error": "Session not found"
        }), 404

    lock = _session_locks[session_key]
    if not lock.acquire(timeout=LOCK_TIMEOUT_SECONDS):
        return jsonify({"status": "error", "error": "Session lock timeout"}), 503
    
    # if not lock.acquire(blocking=False):
    #     return jsonify({"status": "busy", "error": "Session is busy with another action"}), 429
    
    try:
        service = active_sessions[session_key]
        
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
    if session_key not in active_sessions:
        return jsonify({
            "status": "error",
            "error": "Session not found",
        }), 404

    lock = _session_locks[session_key]
    if not lock.acquire(timeout=LOCK_TIMEOUT_SECONDS):
        return jsonify({"status": "error", "error": "Session lock timeout"}), 503
    
    payload = request.get_json() or {}

    # if not lock.acquire(blocking=False):
    #     return jsonify({"status": "busy", "error": "Session is busy with another action"}), 429
    
    try:
        service = active_sessions[session_key]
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
    if session_key not in active_sessions:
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
        
    lock = _session_locks[session_key]
    if not lock.acquire(timeout=LOCK_TIMEOUT_SECONDS):
        return jsonify({"status": "error", "error": "Session lock timeout"}), 503
    
    # if not lock.acquire(blocking=False):
    #     return jsonify({"status": "busy", "error": "Session is busy with another action"}), 429
    try:
        message = payload.get('message')
        service = active_sessions[session_key]
        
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
    if session_key not in active_sessions:
        return jsonify({
            "status": "error",
            "error": "Session not found"
        }), 404

    lock = _session_locks[session_key]
    if not lock.acquire(timeout=LOCK_TIMEOUT_SECONDS):
        return jsonify({"status": "error", "error": "Session lock timeout"}), 503
    
    # if not lock.acquire(blocking=False):
    #     return jsonify({"status": "busy", "error": "Session is busy with another action"}), 429
    try:
        service = active_sessions[session_key]
        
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
    if session_key not in active_sessions:
        return jsonify({
            "status": "error",
            "error": "Session not found"
        }), 404
    try:
        service = active_sessions[session_key]
        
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
    if session_key not in active_sessions:
        return jsonify({
            "status": "error",
            "error": "Session not found"
        }), 404
    try:
        service = active_sessions[session_key]
        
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
