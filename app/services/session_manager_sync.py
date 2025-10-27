import json
from fake_useragent import UserAgent
from app.services.linkedin_sync import LinkedInService
from app.redis import get_redis_sync
from app.database import SyncSessionLocal
from app.crud_sync import get_linkedin_session, save_linkedin_session, get_outreach_profile_by_id
from app.database import SyncSessionLocal
from app.errors import LinkedInServiceNotAvailable, LinkedInLoginFailed, DecryptionError
from app.settings import FERNET, COOKIES_EXPIRATION_TIME, logger


class LinkedInSessionManager:
    _services: dict[int, "LinkedInService"] = {}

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

    # @classmethod
    # def get_service_by_profile_id(cls, outreach_profile_id: int) -> "LinkedInServiceSync":
    #     """
    #     Get LinkedIn service by outreach profile ID only.
    #     Handles database lookup internally.
    #     """
        
        
    #     # Use the existing get_service method with the retrieved credentials
    #     return cls.get_service(
    #         outreach_profile_id, 
    #         outreach_profile.linkedin_email, 
    #         decrypted_password
    #     )

    @classmethod
    def get_service(cls, outreach_profile_id: int) -> "LinkedInService":
        # Get outreach profile details from database
        with SyncSessionLocal() as db:
            outreach_profile = get_outreach_profile_by_id(db, outreach_profile_id)
            if not outreach_profile:
                raise LinkedInServiceNotAvailable(f"Outreach profile {outreach_profile_id} not found")
            # Decrypt password
            try:
                decrypted_password = FERNET.decrypt(outreach_profile.linkedin_password.encode()).decode()
            except Exception as e:
                raise DecryptionError(f"Failed to decrypt password for outreach profile {outreach_profile_id}: {e}")

        email = outreach_profile.linkedin_email
        password = decrypted_password
        
        # Reuse alive instance
        service = cls._services.get(outreach_profile_id)
        if service and service.is_alive():
            logger.info(f"Reused active LinkedIn service for {email}")
            return service
        logger.info(f"No active LinkedIn service found for {email}, creating new service")

        # Load cookies and UA
        cookies, ua = cls._load_session_from_store(email, outreach_profile_id)
        # Create new service and login
        try:
            service = LinkedInService(email, password, cookies=cookies, user_agent=ua)
            # service.start()
        except Exception as e:
            raise LinkedInServiceNotAvailable(f"Failed to initialize LinkedIn service: {e}")
        
        logged_in = service.login(outreach_profile_id)
        if not logged_in:
            raise LinkedInLoginFailed("Failed to login to LinkedIn")

        # Save cookies again if login succeeded
        new_cookies, new_ua = service.get_session_data()
        if new_cookies != cookies or new_ua != ua:
            cls._save_session_to_store(email, outreach_profile_id, new_cookies, new_ua)

        cls._services[outreach_profile_id] = service
        return service

    @classmethod
    def get_active_service(cls, outreach_profile_id: int):
        service = cls._services.get(outreach_profile_id)
        if service and service.is_alive():
            return service
        raise LinkedInServiceNotAvailable(f"No active LinkedIn service for {outreach_profile_id}")

    @classmethod
    def close_service(cls, outreach_profile_id: int):
        service = cls._services.pop(outreach_profile_id, None)
        if service:
            service.close()


    # @classmethod
    # def get_service(cls, outreach_profile_id: int, email: str, password: str) -> "LinkedInServiceSync":
    #     service = cls._services.get(outreach_profile_id)
    #     if service and service.is_alive():
    #         return service

    #     # Initialize new service if not exists or dead
    #     try:
    #         service = LinkedInServiceSync(email, password)
    #         service.start()  # start playwright synchronously
    #     except Exception as e:
    #         raise LinkedInServiceNotAvailable(f"Failed to initialize LinkedIn service: {e}")

    #     if not service.login(outreach_profile_id):
    #         raise LinkedInLoginFailed("Failed to login to LinkedIn")

    #     cls._services[outreach_profile_id] = service
    #     return service
    
    # @classmethod
    # def get_active_service(cls, outreach_profile_id: int | None = None) -> "LinkedInServiceSync":
    #     """
    #     Return an active LinkedIn service (optionally filtered by outreach_profile_id).

    #     - If outreach_profile_id is given → return its service if active.
    #     - If not given → return the first active service (useful for watcher tasks).
    #     - Raises LinkedInServiceNotAvailable if no alive session found.
    #     """
    #     # Case 1: specific outreach profile requested
    #     if outreach_profile_id is not None:
    #         service = cls._services.get(outreach_profile_id)
    #         if service and service.is_alive():
    #             return service
    #         raise LinkedInServiceNotAvailable(
    #             f"No active LinkedIn session for outreach_profile_id={outreach_profile_id}"
    #         )

    #     # # Case 2: find any active session
    #     # for sid, service in cls._services.items():
    #     #     if service.is_alive():
    #     #         return service

    #     # # No sessions available
    #     # raise LinkedInServiceNotAvailable("No active LinkedIn service found")

    # @classmethod
    # def close_service(cls, outreach_profile_id: int):
    #     """
    #     Gracefully close and remove the service for a given outreach profile.
    #     """
    #     service = cls._services.pop(outreach_profile_id, None)
    #     if service:
    #         try:
    #             service.close()
    #         except Exception as e:
    #             logger.warning(f"Error stopping LinkedIn service for {outreach_profile_id}: {e}")