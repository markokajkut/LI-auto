from flask import Flask, request, jsonify
from flask_cors import CORS
import os
import json
import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional, List
from dotenv import load_dotenv

load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Import LinkedIn service
from linkedin_service import LinkedInService

app = Flask(__name__)
CORS(app)  # Enable CORS for cross-origin requests

# Configuration
LINKEDIN_SERVICE_PORT = int(os.getenv('LINKEDIN_SERVICE_PORT', 5001))
MAIN_BACKEND_URL = os.getenv('MAIN_BACKEND_URL', 'http://localhost:8000')

# Store active sessions
active_sessions: Dict[str, LinkedInService] = {}

@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({
        "status": "healthy",
        "service": "linkedin-microservice",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "active_sessions": len(active_sessions)
    })

@app.route('/session/create', methods=['POST'])
def create_session():
    """Create a new LinkedIn session"""
    try:
        data = request.get_json()
        
        # Validate required fields
        required_fields = ['email', 'password', 'outreach_profile_id']
        for field in required_fields:
            if field not in data:
                return jsonify({
                    "error": f"Missing required field: {field}",
                    "status": "error"
                }), 400
        
        email = data['email']
        password = data['password']
        outreach_profile_id = data['outreach_profile_id']
        cookies = data.get('cookies')
        user_agent = data.get('user_agent')
        
        # Create session key
        session_key = f"{outreach_profile_id}"
        
        # Check if session already exists
        if session_key in active_sessions:
            logger.info(f"Session already exists for {email}")
            return jsonify({
                "status": "success",
                "message": "Session already exists",
                "session_key": session_key,
                "outreach_profile_id": outreach_profile_id
            })
        
        # Create new LinkedIn service
        linkedin_service = LinkedInService(
            email=email,
            password=password,
            cookies=cookies,
            user_agent=user_agent
        )
        
        # Set the outreach profile ID
        linkedin_service.set_outreach_profile_id(outreach_profile_id)
        
        # Store session
        active_sessions[session_key] = linkedin_service
        
        logger.info(f"Created new session for {email} (profile_id: {outreach_profile_id})")
        
        return jsonify({
            "status": "success",
            "message": "Session created successfully",
            "session_key": session_key,
            "outreach_profile_id": outreach_profile_id
        })
        
    except Exception as e:
        logger.error(f"Error creating session: {e}")
        return jsonify({
            "error": str(e),
            "status": "error"
        }), 500

@app.route('/session/<session_key>/login', methods=['POST'])
def login_session(session_key: str):
    """Login to LinkedIn for a specific session"""
    try:
        if session_key not in active_sessions:
            return jsonify({
                "error": "Session not found",
                "status": "error"
            }), 404
        
        linkedin_service = active_sessions[session_key]
        
        # Attempt login
        login_success = linkedin_service.start()
        # login_success = linkedin_service.login()
        
        if login_success:
            logger.info(f"Login successful for session {session_key}")
            return jsonify({
                "status": "success",
                "message": "Login successful",
                "session_key": session_key
            })
        else:
            logger.error(f"Login failed for session {session_key}")
            return jsonify({
                "status": "error",
                "message": "Login failed"
            }), 401
            
    except Exception as e:
        logger.error(f"Error during login for session {session_key}: {e}")
        return jsonify({
            "error": str(e),
            "status": "error"
        }), 500

@app.route('/session/<session_key>/logout', methods=['POST'])
def logout_session(session_key: str):
    """Logout and close a LinkedIn session"""
    try:
        if session_key not in active_sessions:
            return jsonify({
                "error": "Session not found",
                "status": "error"
            }), 404
        
        linkedin_service = active_sessions[session_key]
        
        # Close session
        linkedin_service.close()
        
        # Remove from active sessions
        del active_sessions[session_key]
        
        logger.info(f"Session {session_key} closed successfully")
        
        return jsonify({
            "status": "success",
            "message": "Session closed successfully",
            "session_key": session_key
        })
        
    except Exception as e:
        logger.error(f"Error closing session {session_key}: {e}")
        return jsonify({
            "error": str(e),
            "status": "error"
        }), 500

@app.route('/session/<session_key>/profile/<path:profile_url>', methods=['GET'])
def fetch_profile(session_key: str, profile_url: str):
    """Fetch LinkedIn profile information"""
    try:
        if session_key not in active_sessions:
            return jsonify({
                "error": "Session not found",
                "status": "error"
            }), 404
        
        linkedin_service = active_sessions[session_key]
        
        # Fetch profile data
        profile_data = linkedin_service.fetch_profile_info(profile_url)
        
        if profile_data:
            logger.info(f"Profile fetched successfully for {profile_url}")
            return jsonify({
                "status": "success",
                "profile_data": profile_data,
                "profile_url": profile_url
            })
        else:
            logger.warning(f"Failed to fetch profile for {profile_url}")
            return jsonify({
                "status": "error",
                "message": "Failed to fetch profile data"
            }), 400
            
    except Exception as e:
        logger.error(f"Error fetching profile {profile_url}: {e}")
        return jsonify({
            "error": str(e),
            "status": "error"
        }), 500

@app.route('/session/<session_key>/connection/<path:profile_url>', methods=['POST'])
def send_connection_request(session_key: str, profile_url: str):
    """Send connection request to a LinkedIn profile"""
    try:
        if session_key not in active_sessions:
            return jsonify({
                "error": "Session not found",
                "status": "error"
            }), 404
        
        data = request.get_json() or {}
        note = data.get('note', '')
        
        linkedin_service = active_sessions[session_key]
        
        # Send connection request
        success = linkedin_service.send_connection_request(profile_url, note)
        
        if success:
            logger.info(f"Connection request sent successfully to {profile_url}")
            return jsonify({
                "status": "success",
                "message": "Connection request sent successfully",
                "profile_url": profile_url
            })
        else:
            logger.warning(f"Failed to send connection request to {profile_url}")
            return jsonify({
                "status": "error",
                "message": "Failed to send connection request"
            }), 400
            
    except Exception as e:
        logger.error(f"Error sending connection request to {profile_url}: {e}")
        return jsonify({
            "error": str(e),
            "status": "error"
        }), 500

@app.route('/session/<session_key>/message/<path:profile_url>', methods=['POST'])
def send_message(session_key: str, profile_url: str):
    """Send message to a LinkedIn profile"""
    try:
        if session_key not in active_sessions:
            return jsonify({
                "error": "Session not found",
                "status": "error"
            }), 404
        
        data = request.get_json()
        if not data or 'message' not in data:
            return jsonify({
                "error": "Message content is required",
                "status": "error"
            }), 400
        
        message = data['message']
        linkedin_service = active_sessions[session_key]
        
        # Send message
        success = linkedin_service.send_message(profile_url, message)
        
        if success:
            logger.info(f"Message sent successfully to {profile_url}")
            return jsonify({
                "status": "success",
                "message": "Message sent successfully",
                "profile_url": profile_url
            })
        else:
            logger.warning(f"Failed to send message to {profile_url}")
            return jsonify({
                "status": "error",
                "message": "Failed to send message"
            }), 400
            
    except Exception as e:
        logger.error(f"Error sending message to {profile_url}: {e}")
        return jsonify({
            "error": str(e),
            "status": "error"
        }), 500

@app.route('/session/<session_key>/messages/<path:profile_url>', methods=['GET'])
def get_messages(session_key: str, profile_url: str):
    """Get all messages from a chat"""
    try:
        if session_key not in active_sessions:
            return jsonify({
                "error": "Session not found",
                "status": "error"
            }), 404
        
        linkedin_service = active_sessions[session_key]
        
        # Get all messages
        messages = linkedin_service.get_all_messages_from_chat(profile_url)
        
        if messages is not False:
            logger.info(f"Retrieved {len(messages)} messages from {profile_url}")
            return jsonify({
                "status": "success",
                "messages": messages,
                "message_count": len(messages),
                "profile_url": profile_url
            })
        else:
            logger.warning(f"Failed to retrieve messages from {profile_url}")
            return jsonify({
                "status": "error",
                "message": "Failed to retrieve messages"
            }), 400
            
    except Exception as e:
        logger.error(f"Error retrieving messages from {profile_url}: {e}")
        return jsonify({
            "error": str(e),
            "status": "error"
        }), 500

@app.route('/session/<session_key>/cookies', methods=['GET'])
def get_cookies(session_key: str):
    """Get cookies for a session"""
    try:
        if session_key not in active_sessions:
            return jsonify({
                "error": "Session not found",
                "status": "error"
            }), 404
        
        linkedin_service = active_sessions[session_key]
        
        # Get cookies
        cookies = linkedin_service.get_cookies()
        
        return jsonify({
            "status": "success",
            "cookies": cookies,
            "session_key": session_key
        })
        
    except Exception as e:
        logger.error(f"Error getting cookies for session {session_key}: {e}")
        return jsonify({
            "error": str(e),
            "status": "error"
        }), 500

@app.route('/session/<session_key>/user-agent', methods=['GET'])
def get_user_agent(session_key: str):
    """Get user agent for a session"""
    try:
        if session_key not in active_sessions:
            return jsonify({
                "error": "Session not found",
                "status": "error"
            }), 404
        
        linkedin_service = active_sessions[session_key]
        
        # Get user agent
        user_agent = linkedin_service.user_agent
        
        return jsonify({
            "status": "success",
            "user_agent": user_agent,
            "session_key": session_key
        })
        
    except Exception as e:
        logger.error(f"Error getting user agent for session {session_key}: {e}")
        return jsonify({
            "error": str(e),
            "status": "error"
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
    from gevent import monkey
    monkey.patch_all()
    logger.info(f"Starting LinkedIn microservice on port {LINKEDIN_SERVICE_PORT}")
    app.run(host='0.0.0.0', port=LINKEDIN_SERVICE_PORT, debug=False)
