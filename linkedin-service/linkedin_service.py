"""
LinkedIn Service Wrapper for Flask Microservice

This module wraps the existing LinkedInService to work with the Flask microservice.
It handles session management and provides a clean interface for the Flask API.
"""

import os
import json
import logging
from typing import Dict, Any, Optional, List
from datetime import datetime, timezone

# Import the existing LinkedIn service
# import sys
# sys.path.append('/home/ubuntu/Documents/linkedin-api')

from linkedin_sync import LinkedInService as BaseLinkedInService

logger = logging.getLogger(__name__)

class LinkedInService:
    """
    Wrapper around the existing LinkedInService for Flask microservice use.
    """
    
    def __init__(self, email: str, password: str, cookies=None, user_agent=None):
        """
        Initialize LinkedIn service.
        
        Args:
            email: LinkedIn email
            password: LinkedIn password
            cookies: Optional cookies for session restoration
            user_agent: Optional user agent string
        """
        self.email = email
        self.password = password
        self.cookies = cookies
        self.user_agent = user_agent
        self._outreach_profile_id = None  # Will be set later
        
        # Initialize the base service
        self._service = BaseLinkedInService(
            email=email,
            password=password,
            cookies=cookies,
            user_agent=user_agent
        )
        
        logger.info(f"LinkedIn service initialized for {email}")
    
    def set_outreach_profile_id(self, outreach_profile_id: int):
        """Set the outreach profile ID."""
        self._outreach_profile_id = outreach_profile_id
    
    def start(self) -> bool:
        """
        Start the LinkedIn session (login).
        
        Returns:
            bool: True if login successful, False otherwise
        """
        try:
            logger.info(f"Starting LinkedIn session for {self.email}")
            
            # Check if outreach_profile_id is set
            if self._outreach_profile_id is None:
                logger.error("Outreach profile ID not set")
                return False
            
            success = self._service.login(self._outreach_profile_id)
            
            if success:
                logger.info(f"LinkedIn session started successfully for {self.email}")
            else:
                logger.error(f"Failed to start LinkedIn session for {self.email}")
            
            return success
            
        except Exception as e:
            logger.error(f"Error starting LinkedIn session for {self.email}: {e}")
            return False
    
    def close(self):
        """Close the LinkedIn session."""
        try:
            logger.info(f"Closing LinkedIn session for {self.email}")
            self._service.close()
            logger.info(f"LinkedIn session closed for {self.email}")
            
        except Exception as e:
            logger.error(f"Error closing LinkedIn session for {self.email}: {e}")
    
    def fetch_profile_info(self, profile_url: str) -> Optional[Dict[str, Any]]:
        """
        Fetch LinkedIn profile information.
        
        Args:
            profile_url: LinkedIn profile URL
            
        Returns:
            Dict with profile information or None if failed
        """
        try:
            logger.info(f"Fetching profile info for {profile_url}")
            profile_data = self._service.fetch_profile_info(profile_url)
            
            if profile_data:
                logger.info(f"Profile info fetched successfully for {profile_url}")
            else:
                logger.warning(f"Failed to fetch profile info for {profile_url}")
            
            return profile_data
            
        except Exception as e:
            logger.error(f"Error fetching profile info for {profile_url}: {e}")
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
            logger.info(f"Sending connection request to {profile_url}")
            success = self._service.send_connection_request(profile_url, note)
            
            if success:
                logger.info(f"Connection request sent successfully to {profile_url}")
            else:
                logger.warning(f"Failed to send connection request to {profile_url}")
            
            return success
            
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
            logger.info(f"Sending message to {profile_url}")
            success = self._service.send_message(profile_url, message)
            
            if success:
                logger.info(f"Message sent successfully to {profile_url}")
            else:
                logger.warning(f"Failed to send message to {profile_url}")
            
            return success
            
        except Exception as e:
            logger.error(f"Error sending message to {profile_url}: {e}")
            return False
    
    def get_all_messages_from_chat(self, profile_url: str) -> Optional[List[Dict[str, Any]]]:
        """
        Get all messages from a chat.
        
        Args:
            profile_url: LinkedIn profile URL
            
        Returns:
            List of messages or None if failed
        """
        try:
            logger.info(f"Getting messages from chat with {profile_url}")
            messages = self._service.get_all_messages_from_chat(profile_url)
            
            if messages is not False:
                logger.info(f"Retrieved {len(messages)} messages from {profile_url}")
            else:
                logger.warning(f"Failed to retrieve messages from {profile_url}")
            
            return messages
            
        except Exception as e:
            logger.error(f"Error retrieving messages from {profile_url}: {e}")
            return None
    
    def get_cookies(self) -> Optional[Dict[str, Any]]:
        """
        Get cookies for the current session.
        
        Returns:
            Dict with cookies or None if not available
        """
        try:
            # if hasattr(self._service, 'get_cookies'):
            cookies, _ = self._service.get_session_data()
            return cookies
            # else:
            #     logger.warning("get_cookies method not available")
            #     return None
                
        except Exception as e:
            logger.error(f"Error getting cookies: {e}")
            return None
    
    def is_logged_in(self) -> bool:
        """
        Check if the session is logged in.
        
        Returns:
            bool: True if logged in, False otherwise
        """
        try:
            return hasattr(self._service, 'page') and self._service.page is not None
        except Exception as e:
            logger.error(f"Error checking login status: {e}")
            return False
