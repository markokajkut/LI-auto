import pytest
from httpx import AsyncClient
from asgi_lifespan import LifespanManager
from app.main import app
from app import database, models
from sqlalchemy.ext.asyncio import AsyncSession
from app.settings import FERNET

# Dummy bearer token for authentication
ACCESS_TOKEN = "Bearer test-access-token"

# Sample profile data
TEST_PROFILE = {
    "linkedin_email": "testuser@example.com",
    "linkedin_password": "password123",
    "profile_url": "https://www.linkedin.com/in/testuser"
}

@pytest.mark.asyncio
async def test_register_outreach_profile():
    async with LifespanManager(app):
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.post(
                "/profiles/outreach/register",
                headers={"Authorization": ACCESS_TOKEN},
                json=TEST_PROFILE
            )
            assert response.status_code == 200
            data = response.json()
            assert data["linkedin_email"] == TEST_PROFILE["linkedin_email"]
            assert data["profile_url"] == TEST_PROFILE["profile_url"]

@pytest.mark.asyncio
async def test_list_outreach_profiles():
    async with LifespanManager(app):
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.get(
                "/profiles/outreach/list",
                headers={"Authorization": ACCESS_TOKEN}
            )
            assert response.status_code == 200
            assert isinstance(response.json(), list)

@pytest.mark.asyncio
async def test_find_outreach_by_email():
    async with LifespanManager(app):
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.get(
                "/profiles/outreach/find-by-email",
                headers={"Authorization": ACCESS_TOKEN},
                params={"linkedin_email": TEST_PROFILE["linkedin_email"]}
            )
            assert response.status_code == 200
            data = response.json()
            assert data["linkedin_email"] == TEST_PROFILE["linkedin_email"]

@pytest.mark.asyncio
async def test_find_outreach_by_url():
    async with LifespanManager(app):
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.get(
                "/profiles/outreach/find-by-url",
                headers={"Authorization": ACCESS_TOKEN},
                params={"linkedin_url": TEST_PROFILE["profile_url"]}
            )
            assert response.status_code == 200
            data = response.json()
            assert data["profile_url"] == TEST_PROFILE["profile_url"]

@pytest.mark.asyncio
async def test_update_outreach_url():
    async with LifespanManager(app):
        new_url = "https://www.linkedin.com/in/testuser-updated"
        async with AsyncClient(app=app, base_url="http://test") as client:
            # First, list to get profile ID
            list_resp = await client.get(
                "/profiles/outreach/list", headers={"Authorization": ACCESS_TOKEN}
            )
            profile_id = list_resp.json()[0]["id"]

            response = await client.put(
                f"/profiles/outreach/update/url/{profile_id}",
                headers={"Authorization": ACCESS_TOKEN},
                json={"old_profile_url": TEST_PROFILE["profile_url"], "new_profile_url": new_url}
            )
            assert response.status_code == 200
            assert response.json()["profile_url"] == new_url

@pytest.mark.asyncio
async def test_update_outreach_email():
    async with LifespanManager(app):
        new_email = "updateduser@example.com"
        async with AsyncClient(app=app, base_url="http://test") as client:
            list_resp = await client.get(
                "/profiles/outreach/list", headers={"Authorization": ACCESS_TOKEN}
            )
            profile_id = list_resp.json()[0]["id"]

            response = await client.put(
                f"/profiles/outreach/update/email/{profile_id}",
                headers={"Authorization": ACCESS_TOKEN},
                json={"old_linkedin_email": TEST_PROFILE["linkedin_email"], "new_linkedin_email": new_email}
            )
            assert response.status_code == 200
            assert response.json()["linkedin_email"] == new_email

@pytest.mark.asyncio
async def test_update_outreach_password():
    async with LifespanManager(app):
        new_password = "newpassword123"
        async with AsyncClient(app=app, base_url="http://test") as client:
            list_resp = await client.get(
                "/profiles/outreach/list", headers={"Authorization": ACCESS_TOKEN}
            )
            profile_id = list_resp.json()[0]["id"]

            response = await client.put(
                f"/profiles/outreach/update/password/{profile_id}",
                headers={"Authorization": ACCESS_TOKEN},
                json={"old_linkedin_password": TEST_PROFILE["linkedin_password"], "new_linkedin_password": new_password}
            )
            assert response.status_code == 200

            # Check password was encrypted
            stored_password_encrypted = response.json()["linkedin_password"]
            decrypted = FERNET.decrypt(stored_password_encrypted.encode()).decode()
            assert decrypted == new_password
