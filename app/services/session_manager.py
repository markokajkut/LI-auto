from app.services.linkedin import LinkedInService
from app.errors import LinkedInServiceNotAvailable, LinkedInLoginFailed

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
            await service.start()   # start Playwright, login
        except:
            raise LinkedInServiceNotAvailable("Failed to initialize LinkedIn service")

        if not await service.login(outreach_profile_id):
            raise LinkedInLoginFailed()
        
        cls._services[outreach_profile_id] = service
        return service