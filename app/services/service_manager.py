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
from app.settings import FERNET, COOKIES_EXPIRATION_TIME, logger


class LinkedInSessionManager:
    """
    Manages LinkedIn sessions via the Flask microservice.
    """
    
    def __init__(self):
        """
        Initialize the session manager.
        """        
        logger.info(f"LinkedIn session manager initialized")
    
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

    def get_user_and_password(self, outreach_profile_id: int) -> tuple[str, str]:
        # Get profile data from database
        with SyncSessionLocal() as db:
            profile = get_outreach_profile_by_id(db, outreach_profile_id)
        if not profile:
            logger.error(f"Can't get user and password for outreach profile {outreach_profile_id} because it doesn't exist")
            return None, None
        # Decrypt password
        try:
            decrypted_password = FERNET.decrypt(profile.linkedin_password.encode()).decode()
        except Exception as e:
            raise DecryptionError(f"Failed to decrypt password for outreach profile {outreach_profile_id}: {e}")
        
        email = profile.linkedin_email
        password = decrypted_password
        return email, password


class LinkedInMicroserviceService:
    """
    Wrapper around the microservice client to provide a service-like interface.
    """
    
    def __init__(self, outreach_profile_id: int):
        """
        Initialize the microservice service.
        
        Args:
            client: Microservice client
            session_manager: Session manager
            outreach_profile_id: Outreach profile ID
        """
        self.client = LinkedInMicroserviceClient()
        self.session_manager = LinkedInSessionManager()
        self.outreach_profile_id = outreach_profile_id
        self.session_key = None
        self._logged_in = False
    
    def start(self) -> bool:
        """
        Start the Flask microservice session.
        
        Returns:
            bool: True if login successful, False otherwise
        """
        try:
            result = self.client.create_session(self.outreach_profile_id)
            if result.get("status") == "success":
                self._logged_in = True
                self.session_key = result.get('session_key')
                logger.info(f"Flask session created with key {self.session_key}")
                return True
            else:
                logger.error(f"Failed to create Flask session: {result.get('error')}")
                return False
        except Exception as e:
            logger.error(f"Error during Flask session creation: {e}")
            return False
    
    def close(self):
        """Close the Flask microservice session."""
        try:
            result = self.client.logout_session(self.session_key)
            if result.get("status") == "success":
                self._logged_in = False
                logger.info(f"Flask session {self.session_key} closed successfully")
            else:
                logger.error(f"Failed to close Flask session {self.session_key}: {result.get('error')}")
        except Exception as e:
            logger.exception(f"Error closing Flask session {self.session_key}: {e}")
    
    def fetch_profile_info(self, profile_url: str) -> Optional[Dict[str, Any]]:
        """
        Fetch LinkedIn profile information.
        
        Args:
            profile_url: LinkedIn profile URL
            
        Returns:
            Dict with profile information or None if failed
        """
        try:
            email, password = self.session_manager.get_user_and_password(self.outreach_profile_id)
            cookies, user_agent = self.session_manager._load_session_from_store(email, self.outreach_profile_id)
            result = self.client.fetch_profile(
                self.session_key,
                email,
                password,
                self.outreach_profile_id,
                profile_url,
                cookies,
                user_agent
            )
            if result.get("status") != "success":
                logger.error(f"Failed to fetch profile {profile_url}: {result.get('error')}")
                return None
            new_cookies = result.get("cookies")
            new_user_agent = result.get("user_agent")
            if new_cookies!=cookies or new_user_agent!=user_agent:
                self.session_manager._save_session_to_store(email, self.outreach_profile_id, new_cookies, new_user_agent)
            return result.get("profile_data")
        except Exception as e:
            logger.exception(f"Error fetching profile {profile_url}: {e}")
            return None
    
    def send_connection_request(self, profile_url: str, additional_note: Optional[str] = None) -> bool:
        """
        Send connection request to a LinkedIn profile.
        
        Args:
            profile_url: LinkedIn profile URL
            note: Optional note to include with connection request
            
        Returns:
            bool: True if successful, False otherwise
        """
        try:
            email, password = self.session_manager.get_user_and_password(self.outreach_profile_id)
            cookies, user_agent = self.session_manager._load_session_from_store(email, self.outreach_profile_id)
            result = self.client.send_connection_request(
                self.session_key,
                email,
                password,
                self.outreach_profile_id,
                profile_url,
                additional_note,
                cookies,
                user_agent
            )
            if result.get("status") != "success":
                logger.error(f"Failed to send connection request to {profile_url}: {result.get('error')}")
                return False
            new_cookies = result.get("cookies")
            new_user_agent = result.get("user_agent")
            if new_cookies!=cookies or new_user_agent!=user_agent:
                self.session_manager._save_session_to_store(email, self.outreach_profile_id, new_cookies, new_user_agent)
            return True
        except Exception as e:
            logger.exception(f"Error sending connection request to {profile_url}: {e}")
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
            email, password = self.session_manager.get_user_and_password(self.outreach_profile_id)
            cookies, user_agent = self.session_manager._load_session_from_store(email, self.outreach_profile_id)
            result = self.client.send_message(
                self.session_key,
                email,
                password,
                self.outreach_profile_id,
                profile_url,
                message, 
                cookies, 
                user_agent
            )
            if result.get("status") != "success":
                logger.error(f"Failed to send message to {profile_url}: {result.get('error')}")
                return False
            new_cookies = result.get("cookies")
            new_user_agent = result.get("user_agent")
            if new_cookies!=cookies or new_user_agent!=user_agent:
                self.session_manager._save_session_to_store(email, self.outreach_profile_id, new_cookies, new_user_agent)
            return True
        except Exception as e:
            logger.exception(f"Error sending message to {profile_url}: {e}")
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
            email, password = self.session_manager.get_user_and_password(self.outreach_profile_id)
            cookies, user_agent = self.session_manager._load_session_from_store(email, self.outreach_profile_id)
            result = self.client.get_messages(
                self.session_key,
                email,
                password,
                self.outreach_profile_id,
                profile_url,
                cookies,
                user_agent
            )
            if result.get("status") != "success":
                logger.error(f"Failed to get messages from {profile_url}: {result.get('error')}")
                return None
            new_cookies = result.get("cookies")
            new_user_agent = result.get("user_agent")
            if new_cookies!=cookies or new_user_agent!=user_agent:
                self.session_manager._save_session_to_store(email, self.outreach_profile_id, new_cookies, new_user_agent)
            return result.get("messages", [])
        except Exception as e:
            logger.exception(f"Error getting messages from {profile_url}: {e}")
            return None