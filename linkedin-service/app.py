from flask import Flask, request, jsonify
from flask_cors import CORS
from datetime import datetime, timezone
from linkedin_service import LinkedInService
from sessions import ensure_session, close_session, get_number_of_active_sessions
from logger import logger
from settings import LINKEDIN_SERVICE_PORT, LOCK_TIMEOUT_SECONDS


app = Flask(__name__)
CORS(app)  # Enable CORS for cross-origin requests

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

def _skey(key) -> str:
    return str(key)


@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({
        "status": "healthy",
        "timestamp": _now_iso(),
        "active_sessions": get_number_of_active_sessions()
    })

@app.route('/session/create', methods=['POST'])
def create_session():
    """Create a new LinkedIn session"""
    try:
        data = request.get_json() or {}
        
        # Validate required fields
        required = "outreach_profile_id"
        if required not in data:
            return jsonify({
                "status": "error", 
                "error": f"Missing required field: {required}"
            }), 400
        
        outreach_profile_id = data['outreach_profile_id']

        # Create session key
        session_key = str(outreach_profile_id)
        # Create session
        session = ensure_session(session_key)
        logger.info(f"[create_session] Active session for {outreach_profile_id} ({session})")
        
        return jsonify({
            "status": "success",
            "session_key": session_key,
        })

    except Exception as e:
        logger.exception(f"[create_session] Error creating session: {e}")
        return jsonify({
            "error": str(e),
            "status": "error"
        }), 500


@app.route('/session/<session_key>/logout', methods=['POST'])
def logout_session(session_key: str):
    """Logout and close a LinkedIn session"""
    session_key = _skey(session_key)
    service = ensure_session(session_key)
    if service is None:
        return jsonify({
            "status": "error",
            "error": "Session not found"
        }), 404

    status = close_session(session_key)
    if not status:
        return jsonify({"status": "error", "error": "Failed to close session"}), 500
    
    logger.info(f"[logout_session] Session {session_key} closed successfully")
    return jsonify({
        "status": "success",
        "session_key": session_key
    })



@app.route('/session/<session_key>/profile/fetch', methods=['POST'])
def fetch_profile(session_key: str):
    """Fetch LinkedIn profile information"""
    session_key = _skey(session_key)
    session = ensure_session(session_key)
    if session is None:
        return jsonify({
            "status": "error",
            "error": "Session not found"
        }), 404

    data = request.get_json() or {} 
    # Validate required fields
    required = ["email", "password", "outreach_profile_id", "target_profile_url"]
    missing = [k for k in required if k not in data]
    if missing:
        return jsonify({
            "status": "error", 
            "error": f"Missing required fields: {', '.join(missing)}"
        }), 400

    email = data['email']
    password = data['password']
    outreach_profile_id = data['outreach_profile_id']
    cookies = data.get('cookies', None)
    user_agent = data.get('user_agent', None)
    target_profile_url = data['target_profile_url']

    service = LinkedInService(email, password, cookies, user_agent)
    service.set_outreach_profile_id(outreach_profile_id)
    try:
        # Attempt login
        login_success = service.login()
        if not login_success:
            logger.error(f"[fetch_profile] Login failed for {target_profile_url}")
            service.close()
            return jsonify({
                "status": "error",
                "error": "Login failed"
                }), 401
        # Fetch profile data
        profile_data = service.fetch_profile_info(target_profile_url)
        if not profile_data:
            logger.error(f"[fetch_profile] Failed to fetch profile for {target_profile_url}")
            service.close()
            return jsonify({
                "status": "error",
                "message": "Failed to fetch profile data"
            }), 400

        logger.info(f"[fetch_profile] Profile fetched successfully for {target_profile_url}")
        session_data = service.get_session_data()
        cookies = session_data.get('cookies', None)
        user_agent = session_data.get('user_agent', None)
        logger.info(f"[fetch_profile] Session data fetched successfully for {target_profile_url}")
        service.close()
        return jsonify({
            "status": "success",
            "profile_data": profile_data,
            "cookies": cookies,
            "user_agent": user_agent
        })
    except Exception as e:
        logger.error(f"[fetch_profile] Error fetching profile {target_profile_url} for session {session_key}: {e}")
        service.close()
        return jsonify({
            "status": "error",
            "error": str(e)
        }), 500


@app.route('/session/<session_key>/connection', methods=['POST'])
def send_connection_request(session_key: str):
    """Send connection request to a LinkedIn profile"""
    session_key = _skey(session_key)
    session = ensure_session(session_key)
    if session is None:
        return jsonify({
            "status": "error",
            "error": "Session not found"
        }), 404

    data = request.get_json() or {} 
    # Validate required fields
    required = ["email", "password", "outreach_profile_id", "target_profile_url"]
    missing = [k for k in required if k not in data]
    if missing:
        return jsonify({
            "status": "error", 
            "error": f"Missing required fields: {', '.join(missing)}"
        }), 400

    email = data['email']
    password = data['password']
    outreach_profile_id = data['outreach_profile_id']
    cookies = data.get('cookies', None)
    user_agent = data.get('user_agent', None)
    target_profile_url = data['target_profile_url']
    additional_note = data.get('additional_note', '')

    service = LinkedInService(email, password, cookies, user_agent)
    service.set_outreach_profile_id(outreach_profile_id)
    try:
        # Attempt login
        login_success = service.login()
        if not login_success:
            logger.error(f"[send_connection_request] Login failed for {target_profile_url}")
            service.close()
            return jsonify({
                "status": "error",
                "error": "Login failed"
                }), 401

        # Send connection request
        success = service.send_connection_request(target_profile_url, additional_note)
        if not success:
            logger.error(f"[send_connection_request] Failed to send connection request to {target_profile_url}")
            service.close()
            return jsonify({
                "status": "error",
                "error": "Failed to send connection request"
            }), 400

        logger.info(f"[send_connection_request] Connection request sent successfully to {target_profile_url}")
        session_data = service.get_session_data()
        cookies = session_data.get('cookies', None)
        user_agent = session_data.get('user_agent', None)
        logger.info(f"[send_connection_request] Session data fetched successfully for {target_profile_url}")
        service.close()
        return jsonify({
            "status": "success",
            "target_profile_url": target_profile_url,
            "cookies": cookies,
            "user_agent": user_agent
        })
            
    except Exception as e:
        logger.error(f"[send_connection_request] Error sending connection request to {target_profile_url}: {e}")
        service.close()
        return jsonify({
            "status": "error",
            "error": str(e)
        }), 500


@app.route('/session/<session_key>/messages/send', methods=['POST'])
def send_message(session_key: str):
    """Send message to a LinkedIn profile"""
    session_key = _skey(session_key)
    session = ensure_session(session_key)
    if session is None:
        return jsonify({
            "status": "error",
            "error": "Session not found"
        }), 404

    data = request.get_json() or {} 
    # Validate required fields
    required = ["email", "password", "outreach_profile_id", "target_profile_url", "message"]
    missing = [k for k in required if k not in data]
    if missing:
        return jsonify({
            "status": "error", 
            "error": f"Missing required fields: {', '.join(missing)}"
        }), 400

    email = data['email']
    password = data['password']
    outreach_profile_id = data['outreach_profile_id']
    cookies = data.get('cookies', None)
    user_agent = data.get('user_agent', None)
    target_profile_url = data['target_profile_url']
    message = data['message']

    service = LinkedInService(email, password, cookies, user_agent)
    service.set_outreach_profile_id(outreach_profile_id)
    try:
        # Attempt login
        login_success = service.login()
        if not login_success:
            logger.error(f"[send_message] Login failed for {target_profile_url}")
            service.close()
            return jsonify({
                "status": "error",
                "error": "Login failed"
                }), 401

        # Send message
        success = service.send_message(target_profile_url, message)
        if not success:
            logger.error(f"[send_message] Failed to send message to {target_profile_url}")
            service.close()
            return jsonify({
                "status": "error",
                "error": "Failed to send message"
            }), 400
        logger.info(f"[send_message] Message sent successfully to {target_profile_url}")
        session_data = service.get_session_data()
        cookies = session_data.get('cookies', None)
        user_agent = session_data.get('user_agent', None)
        logger.info(f"[send_message] Session data fetched successfully for {target_profile_url}")
        service.close()
        return jsonify({
            "status": "success",
            "target_profile_url": target_profile_url,
            "cookies": cookies,
            "user_agent": user_agent
        })
    except Exception as e:
        logger.error(f"[send_message] Error sending message to {target_profile_url} for session {session_key}: {e}")
        service.close()
        return jsonify({
            "status": "error",
            "error": str(e)
        }), 500


@app.route('/session/<session_key>/messages/get', methods=['POST'])
def get_messages(session_key: str):
    """Get all messages from a chat"""
    session_key = _skey(session_key)
    session = ensure_session(session_key)
    if session is None:
        return jsonify({
            "status": "error",
            "error": "Session not found"
        }), 404

    data = request.get_json() or {} 
    # Validate required fields
    required = ["email", "password", "outreach_profile_id", "target_profile_url"]
    missing = [k for k in required if k not in data]
    if missing:
        return jsonify({
            "status": "error", 
            "error": f"Missing required fields: {', '.join(missing)}"
        }), 400

    email = data['email']
    password = data['password']
    outreach_profile_id = data['outreach_profile_id']
    cookies = data.get('cookies', None)
    user_agent = data.get('user_agent', None)
    target_profile_url = data['target_profile_url']

    service = LinkedInService(email, password, cookies, user_agent)
    service.set_outreach_profile_id(outreach_profile_id)
    try:
        # Attempt login
        login_success = service.login()
        if not login_success:
            logger.error(f"[get_messages] Login failed for {target_profile_url}")
            service.close()
            return jsonify({
                "status": "error",
                "error": "Login failed"
                }), 401
        # Get all messages
        messages = service.get_all_messages_from_chat(target_profile_url)
        if messages is False:
            logger.error(f"[get_messages] Failed to retrieve messages from {target_profile_url} for session {session_key}")
            service.close()
            return jsonify({
                "status": "error",
                "error": "Failed to retrieve messages"
            }), 400

        logger.info(f"[get_messages] Retrieved {len(messages)} messages from {target_profile_url}")
        session_data = service.get_session_data()
        cookies = session_data.get('cookies', None)
        user_agent = session_data.get('user_agent', None)
        logger.info(f"[get_messages] Session data fetched successfully for {target_profile_url}")
        service.close()
        return jsonify({
            "status": "success",
            "messages": messages,
            "message_count": len(messages),
            "target_profile_url": target_profile_url,
            "cookies": cookies,
            "user_agent": user_agent
        })
    except Exception as e:
        logger.error(f"[get_messages] Error retrieving messages from {target_profile_url} for session {session_key}: {e}")
        service.close()
        return jsonify({
            "status": "error",
            "error": str(e)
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