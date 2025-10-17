import json
from fake_useragent import UserAgent
from app.services.linkedin_async import LinkedInService
from app.redis import get_redis_sync
from app.database import SyncSessionLocal
from app.crud_async import get_outreach_profile_by_id
from app.database import AsyncSessionLocal
from app.errors import LinkedInServiceNotAvailable, LinkedInLoginFailed, DecryptionError
from app.settings import FERNET, COOKIES_EXPIRATION_TIME, logger


class LinkedInSessionManager:
    _services: dict[int, "LinkedInService"] = {}

    @classmethod
    async def get_service(cls, outreach_profile_id: int, email: str, password: str) -> "LinkedInService":
        service = cls._services.get(outreach_profile_id)
        if service and await service.is_alive():
            return service
        
        # Initialize new service if not exists or dead
        try:
            service = LinkedInService(email, password)
            await service.start()   # start playwright
        except Exception as e:
            raise LinkedInServiceNotAvailable(f"Failed to initialize LinkedIn service: {e}")

        if not await service.login(outreach_profile_id):
            raise LinkedInLoginFailed("Failed to login to LinkedIn")
        
        cls._services[outreach_profile_id] = service
        return service

    @classmethod
    async def get_service_by_profile_id(cls, outreach_profile_id: int) -> "LinkedInService":
        """
        Get LinkedIn service by outreach profile ID only.
        Handles database lookup internally.
        """
        # Get outreach profile details from database
        with SyncSessionLocal() as db:
            outreach_profile = get_outreach_profile_by_id(db, outreach_profile_id)
            if not outreach_profile:
                raise LinkedInServiceNotAvailable(f"Outreach profile {outreach_profile_id} not found")
            
            # Decrypt password
            try:
                decrypted_password = FERNET.decrypt(outreach_profile.linkedin_password.encode()).decode()
            except Exception as e:
                raise LinkedInServiceNotAvailable(f"Failed to decrypt password for outreach profile {outreach_profile_id}: {e}")
        
        # Use the existing get_service method with the retrieved credentials
        return await cls.get_service(
            outreach_profile_id, 
            outreach_profile.linkedin_email, 
            decrypted_password
        )