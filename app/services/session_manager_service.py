"""
LinkedIn Session Manager for Microservice

This module manages LinkedIn sessions by communicating with the LinkedIn Flask microservice.
It replaces the direct LinkedIn service management.
"""

import json
from typing import Optional, Dict, Any
from fake_useragent import UserAgent

from app.services.linkedin_service_client import LinkedInMicroserviceClient
from app.redis import get_redis_sync
from app.database import SyncSessionLocal
from app.crud_sync import get_linkedin_session, save_linkedin_session, get_outreach_profile_by_id
from app.errors import LinkedInServiceNotAvailable, LinkedInLoginFailed, DecryptionError, LinkedInSessionNotFound
from app.settings import FERNET, COOKIES_EXPIRATION_TIME, LINKEDIN_SERVICE_URL, logger


class LinkedInSessionManager:
    """
    Manages LinkedIn sessions via the Flask microservice.
    """
    
    def __init__(self, microservice_url: str = LINKEDIN_SERVICE_URL):
        """
        Initialize the session manager.
        
        Args:
            microservice_url: URL of the LinkedIn microservice
        """
        self.microservice_client = LinkedInMicroserviceClient(microservice_url)
        self._sessions: Dict[int, str] = {}  # outreach_profile_id -> session_key mapping
        
        logger.info(f"LinkedIn session manager initialized with microservice URL: {microservice_url}")
    
    @classmethod
    def _load_session_from_store(cls, email: str, outreach_profile_id: int):
        redis_client = get_redis_sync()
        cookies_key = f"cookies:{email}"
        ua_key = f"user_agent:{email}"

        cookies = user_agent = None

        # Try Redis first
        cookies_data = redis_client.get(cookies_key)
        ua_data = redis_client.get(ua_key)
        if cookies_data and ua_data:
            logger.info(f"Found session for {email} in Redis.")
            try:
                cookies = json.loads(FERNET.decrypt(cookies_data).decode())
                user_agent = json.loads(ua_data).get("user_agent")
                logger.info(f"Restored session for {email} from Redis.")
            except Exception as e:
                logger.warning(f"Redis session decode failed for {email}: {e}")

        # Fallback to DB
        if not cookies or not user_agent:
            logger.info(f"No session found for {email} in Redis or DB, falling back to DB.")
            with SyncSessionLocal() as db:
                session = get_linkedin_session(db, outreach_profile_id)
            if session and session.cookies and session.user_agent:
                logger.info(f"Found session for {email} in DB.")
                cookies = json.loads(FERNET.decrypt(session.cookies.encode()).decode())
                user_agent = session.user_agent
                logger.info(f"Restored session for {email} from DB.")

                # repopulate Redis for faster reuse
                redis_client.setex(cookies_key, COOKIES_EXPIRATION_TIME, session.cookies.encode())
                redis_client.setex(ua_key, COOKIES_EXPIRATION_TIME, json.dumps({"user_agent": user_agent}))
                logger.info(f"Repopulated session for {email} in Redis.")

        if not user_agent:
            logger.info(f"No user agent found for {email}, generating new one.")
            ua = UserAgent()
            user_agent = ua.random
            # Retry until we get a desktop user agent
            while any(x in user_agent.lower() for x in ["mobile", "iphone", "ipad", "android"]):
                user_agent = ua.random
            logger.info(f"Generated new user agent for {email}: {user_agent}")

        redis_client.close()
        return cookies, user_agent

    @classmethod
    def _save_session_to_store(cls, email: str, outreach_profile_id: int, cookies, user_agent):
        redis_client = get_redis_sync()
        encrypted_cookies = FERNET.encrypt(json.dumps(cookies).encode())
        ua_json = json.dumps({"user_agent": user_agent})

        redis_client.setex(f"cookies:{email}", COOKIES_EXPIRATION_TIME, encrypted_cookies)
        redis_client.setex(f"user_agent:{email}", COOKIES_EXPIRATION_TIME, ua_json)

        with SyncSessionLocal() as db:
            save_linkedin_session(
                db=db,
                outreach_profile_id=outreach_profile_id,
                cookies=json.dumps(cookies),
                user_agent=user_agent,
            )
        redis_client.close()
        logger.info(f"Session stored for {email} in Redis & DB")

    def get_service(self, outreach_profile_id: int, target_profile_id: int, celery_task_id: str) -> 'LinkedInMicroserviceService':
        """
        Get LinkedIn service for a specific outreach profile.
        
        Args:
            outreach_profile_id: Outreach profile ID
            
        Returns:
            LinkedInMicroserviceService instance
            
        Raises:
            LinkedInServiceNotAvailable: If service cannot be created
        """
        try:
            session_key = None
            # Check if we already have a session for this profile
            if outreach_profile_id in self._sessions:
                session_key = self._sessions[outreach_profile_id]
                logger.info(f"Using existing session {session_key} for profile {outreach_profile_id}")
                return LinkedInMicroserviceService(self.microservice_client, session_key, outreach_profile_id)
            
            # Get profile data from database
            with SyncSessionLocal() as db:
                profile = get_outreach_profile_by_id(db, outreach_profile_id)
                if not profile:
                    raise LinkedInServiceNotAvailable(f"Outreach profile {outreach_profile_id} not found")
                # Decrypt password
                try:
                    decrypted_password = FERNET.decrypt(profile.linkedin_password.encode()).decode()
                except Exception as e:
                    raise DecryptionError(f"Failed to decrypt password for outreach profile {outreach_profile_id}: {e}")
                
                email = profile.linkedin_email
                password = decrypted_password
                
                # Try to get existing session from Redis/DB
                cookies, user_agent = self._load_session_from_store(email, outreach_profile_id)
                if not cookies and not user_agent:
                    raise LinkedInServiceNotAvailable(f"No session data found for {email}, and could not generate new one")
                
                logger.info("CREATING NEW SESSION.......")
                # Create session in microservice
                result = self.microservice_client.create_session(
                    email=email,
                    password=password,
                    outreach_profile_id=outreach_profile_id,
                    target_profile_id=target_profile_id,
                    task_id=celery_task_id,
                    cookies=cookies,
                    user_agent=user_agent
                )
                
                if result.get("status") != "success":
                    raise LinkedInServiceNotAvailable(f"Failed to create session: {result.get('error', 'Unknown error')}")
                
                session_key = result["session_key"]
                self._sessions[outreach_profile_id] = session_key

                logger.info(f"Created new session {session_key} for profile {outreach_profile_id}")
                
                # Try to login - if session already exists and is logged in, this will succeed
                # If there's a greenlet/threading conflict, we'll handle it
                login_result = self.microservice_client.login_session(session_key)
                if login_result.get("status") == "success":
                    logger.info(f"Login successful for session {session_key}")
                    service = LinkedInMicroserviceService(self.microservice_client, session_key, outreach_profile_id)
                    service._logged_in = True
                    return service
                else:
                    error_msg = login_result.get('error', 'Unknown error')
                    # Check if it's a thread/greenlet conflict (409 Conflict)
                    if 'thread' in error_msg.lower() or 'greenlet' in error_msg.lower() or 'switch' in error_msg.lower():
                        logger.warning(f"Session {session_key} has thread conflict, removing from cache and retrying...")
                        # Remove from local cache so we try to create a fresh session
                        self._sessions.pop(outreach_profile_id, None)
                        # This is a transient issue - the session exists but can't be used from this thread
                        # We should not retry automatically as it will likely fail again
                        raise LinkedInServiceNotAvailable(f"Session {session_key} cannot be reused from this thread/worker. This is expected when multiple workers try to use the same session. Error: {error_msg}")
                    logger.error(f"Login failed for session {session_key}: {error_msg}")
                    raise LinkedInServiceNotAvailable(f"Failed to login to session {session_key}: {error_msg}")
        except Exception as e:
            logger.error(f"Error getting service for profile {outreach_profile_id}: {e}")
            raise LinkedInServiceNotAvailable(f"Failed to get LinkedIn service: {e}")
    
    def close_service(self, outreach_profile_id: int):
        """
        Close LinkedIn service for a specific outreach profile.
        
        Args:
            outreach_profile_id: Outreach profile ID
        """
        try:
            if outreach_profile_id not in self._sessions:
                raise LinkedInSessionNotFound(f"Session not found for outreach profile {outreach_profile_id}")
            session_key = self._sessions[outreach_profile_id]
            # Get profile data from database
            with SyncSessionLocal() as db:
                profile = get_outreach_profile_by_id(db, outreach_profile_id)
                if not profile:
                    raise LinkedInServiceNotAvailable(f"Outreach profile {outreach_profile_id} not found")
                
                email = profile.linkedin_email
                
                # Get cookies and user agent before closing
                cookies_result = self.microservice_client.get_cookies(session_key)
                user_agent_result = self.microservice_client.get_user_agent(session_key)
                
                # Save session data to database
                if cookies_result.get("status") == "success" and user_agent_result.get("status") == "success":
                    cookies = cookies_result.get("cookies")
                    user_agent = user_agent_result.get("user_agent")
                    if cookies and user_agent:
                        self._save_session_to_store(email, outreach_profile_id, cookies, user_agent)
                    else:
                        raise LinkedInServiceNotAvailable(f"No cookies or user agent found for session {session_key}")
                
                # Close session in microservice
                logout_result = self.microservice_client.logout_session(session_key)
                if logout_result.get("status") == "success":
                    logger.info(f"Closed session {session_key} for profile {outreach_profile_id}")
                else:
                    logger.warning(f"Failed to close session {session_key}: {logout_result.get('error')}")
                
                # Remove from local mapping
                del self._sessions[outreach_profile_id]
                
        except Exception as e:
            logger.error(f"Error closing service for profile {outreach_profile_id}: {e}")
    
    # def get_service_by_profile_id(self, outreach_profile_id: int) -> 'LinkedInMicroserviceService':
    #     """
    #     Get LinkedIn service by profile ID (alias for get_service).
        
    #     Args:
    #         outreach_profile_id: Outreach profile ID
            
    #     Returns:
    #         LinkedInMicroserviceService instance
    #     """
    #     return self.get_service(outreach_profile_id)


class LinkedInMicroserviceService:
    """
    Wrapper around the microservice client to provide a service-like interface.
    """
    
    def __init__(self, client: LinkedInMicroserviceClient, session_key: str, outreach_profile_id: int):
        """
        Initialize the microservice service.
        
        Args:
            client: Microservice client
            session_key: Session key
            outreach_profile_id: Outreach profile ID
        """
        self.client = client
        self.session_key = session_key
        self.outreach_profile_id = outreach_profile_id
        self._logged_in = False
    
    def login(self) -> bool:
        """
        Start the LinkedIn session (login).
        
        Returns:
            bool: True if login successful, False otherwise
        """
        try:
            result = self.client.login_session(self.session_key)
            if result.get("status") == "success":
                self._logged_in = True
                logger.info(f"Login successful for session {self.session_key}")
                return True
            else:
                logger.error(f"Login failed for session {self.session_key}: {result.get('error')}")
                return False
        except Exception as e:
            logger.error(f"Error during login for session {self.session_key}: {e}")
            return False
    
    def close(self):
        """Close the LinkedIn session."""
        try:
            result = self.client.logout_session(self.session_key)
            if result.get("status") == "success":
                self._logged_in = False
                logger.info(f"Session {self.session_key} closed successfully")
            else:
                logger.warning(f"Failed to close session {self.session_key}: {result.get('error')}")
        except Exception as e:
            logger.error(f"Error closing session {self.session_key}: {e}")
    
    def fetch_profile_info(self, profile_url: str) -> Optional[Dict[str, Any]]:
        """
        Fetch LinkedIn profile information.
        
        Args:
            profile_url: LinkedIn profile URL
            
        Returns:
            Dict with profile information or None if failed
        """
        try:
            result = self.client.fetch_profile(self.session_key, profile_url)
            if result.get("status") == "success":
                return result.get("profile_data")
            else:
                logger.warning(f"Failed to fetch profile {profile_url}: {result.get('error')}")
                return None
        except Exception as e:
            logger.error(f"Error fetching profile {profile_url}: {e}")
            return None
    
    def send_connection_request(self, profile_url: str, note: str = '') -> bool:
        """
        Send connection request to a LinkedIn profile.
        
        Args:
            profile_url: LinkedIn profile URL
            note: Optional note to include with connection request
            
        Returns:
            bool: True if successful, False otherwise
        """
        try:
            result = self.client.send_connection_request(self.session_key, profile_url, note)
            if result.get("status") == "success":
                logger.info(f"Connection request sent successfully to {profile_url}")
                return True
            else:
                logger.warning(f"Failed to send connection request to {profile_url}: {result.get('error')}")
                return False
        except Exception as e:
            logger.error(f"Error sending connection request to {profile_url}: {e}")
            return False
    
    def send_message(self, profile_url: str, message: str) -> bool:
        """
        Send message to a LinkedIn profile.
        
        Args:
            profile_url: LinkedIn profile URL
            message: Message content
            
        Returns:
            bool: True if successful, False otherwise
        """
        try:
            result = self.client.send_message(self.session_key, profile_url, message)
            if result.get("status") == "success":
                logger.info(f"Message sent successfully to {profile_url}")
                return True
            else:
                logger.warning(f"Failed to send message to {profile_url}: {result.get('error')}")
                return False
        except Exception as e:
            logger.error(f"Error sending message to {profile_url}: {e}")
            return False
    
    def get_all_messages_from_chat(self, profile_url: str) -> Optional[list]:
        """
        Get all messages from a chat.
        
        Args:
            profile_url: LinkedIn profile URL
            
        Returns:
            List of messages or None if failed
        """
        try:
            result = self.client.get_messages(self.session_key, profile_url)
            if result.get("status") == "success":
                return result.get("messages", [])
            else:
                logger.warning(f"Failed to get messages from {profile_url}: {result.get('error')}")
                return None
        except Exception as e:
            logger.error(f"Error getting messages from {profile_url}: {e}")
            return None
    
    def get_cookies(self) -> Optional[Dict[str, Any]]:
        """
        Get cookies for the current session.
        
        Returns:
            Dict with cookies or None if not available
        """
        try:
            result = self.client.get_cookies(self.session_key)
            if result.get("status") == "success":
                return result.get("cookies")
            else:
                logger.warning(f"Failed to get cookies: {result.get('error')}")
                return None
        except Exception as e:
            logger.error(f"Error getting cookies: {e}")
            return None
    
    @property
    def user_agent(self) -> Optional[str]:
        """
        Get user agent for the current session.
        
        Returns:
            User agent string or None if not available
        """
        try:
            result = self.client.get_user_agent(self.session_key)
            if result.get("status") == "success":
                return result.get("user_agent")
            else:
                logger.warning(f"Failed to get user agent: {result.get('error')}")
                return None
        except Exception as e:
            logger.error(f"Error getting user agent: {e}")
            return None
