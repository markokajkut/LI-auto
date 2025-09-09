# LinkedIn Automation API

This project provides a FastAPI-based backend for automating LinkedIn outreach, profile management, and messaging. It integrates with LinkedIn via browser automation and supports AI-powered message generation using OpenAI or local LLMs.

## Features

- **User Management:** Register and authenticate users via API keys.
- **Profile Management:** Upload, fetch, and update LinkedIn profiles.
- **Outreach Automation:** Send connection requests and messages.
- **Action Logging:** Track all actions (fetch, connect, message) per user/profile.
- **AI Chatbot:** Generate LinkedIn replies using OpenAI or local LLMs.
- **Caching:** Redis-based caching for user sessions.
- **Database:** SQLAlchemy models for users, profiles, actions, etc.
- **Docker Support:** Ready-to-use Dockerfiles and Compose for development and production.

## Project Structure

```
.
├── app/
│   ├── api/                       # FastAPI route handlers
│   ├── services/                  # Services directory
│   │       │──linkedin.py           # Linkedin playwright automation logic
│   │       │──session_manager.py    # Linkedin user scope session manager
│   │       │──chatbot.py            # AI chatbot integration - to be finished
│   │       │──proxy.py              # Proxy rotation logic - for bypassing security checks during login
│   │       │──captcha.py            # Captcha solver logic - uses 2Captcha API key - to be finished
│   │       │──json_files            # Json files - Gmail API credentials should be stored here
│   ├── models.py                   # SQLAlchemy ORM models
│   ├── schemas.py                  # Pydantic schemas
│   ├── crud.py                     # Database CRUD operations
│   ├── database.py                 # DB setup
│   ├── dependencies.py             # FastAPI dependencies
│   ├── settings.py                 # Config & environment
│   ├── main.py                     # FastAPI app entrypoint
│   ├── mail.py                     # Mail integration (Gmail API)
│   ├── init_admin.py               # Default admin user creation on app startup
│   ├── redis.py                    # Redis client
│   ├── errors.py                   # Custom error exceptions
│   ├── enums.py                    # Enumerations
│   ├── celery_app.py               # Celery worker registration and configuration
│   ├── tasks.py                    # Celery worker tasks
│   └── tests                       # Pytest tests
├── requirements.txt                # Python package dependencies 
├── Dockerfile.dev                  # Development Dockerfile
├── Dockerfile.prod                 # Production Dockerfile
├── docker-compose.dev.yml          # Development Docker compose file
├── docker-compose.prod.yml         # Production Docker compose file 
├── nginx                           # Nginx configuration
└── ...
```

## Getting Started

### Prerequisites

- Python 3.11+
- Docker Engine
- Redis (for caching)
- PostgreSQL (persistent storage)
- Playwright (for browser automation)

### Installation

1. **Clone the repository:**
   ```sh
   git clone https://github.com/FLUENCE-GROUP-LTD/linkedin-api.git
   cd linkedin-api
   ```

2. **Install dependencies:**
   ```sh
   pip install -r requirements.txt
   playwright install # Chromium prefered
   ```

3. **Configure environment:**
   - Copy `.env.example` to `.env` and fill in required variables (DB, Redis, OpenAI API key, etc).

4. **Run with Docker (recommended):**
   ```sh
   docker-compose -f docker-compose.dev.yml up --build
   ```

5. **Or run locally:**
   ```sh
   uvicorn app.main:app --reload
   ```

## API Endpoints

### Auth

- `POST /auth/register` — Register a new user.
- `POST /auth/login` — Log in as user, obtain JWT session token and refresh token
- `POST /auth/refresh` — Refresh session and refresh tokens.
- `POST /auth/logout` — Log out.
- `POST /auth/password-reset/request` — Request a user password reset token.
- `POST /auth/password-reset/confirm` — Confirm a user password reset with new password and reset token.

### Admin
- `POST /admin/registration-keys` — Generate a registration key for user (only as admin).
- `DELETE /users/{user_id}` — Delete users (only as admin).

### Profiles

- `POST /profiles/outreach/register` — Register a new LinkedIn profile.
- `GET /profiles/outreach/list` — Get all outreach profiles for current user.
- `GET /profiles/outreach/find-by-email` — Find outreach profile by it's email, for current user.
- `POST /profiles/outreach/find-by-url` — Find outreach profile by it's URL, for current user.
- `PUT /profiles/outreach/update/url/{id}` — Update outreach profile's URL.
- `PUT /profiles/outreach/update/email/{id}` — Update outreach profile's email.
- `PUT /profiles/outreach/update/password/{id}` — Update outreach profile's password.
- `POST /profiles/target/fetch-info` — Fetch target profile information on behalf of one of user's outreach profiles.
- `POST /profiles/target/connect` — Send connection request to target profile from outreach profile.
- `GET /profiles/target/list` — List all target profiles associated with current user.
- `GET /profiles/target/find-by-url` — Find target profile by it's URL.

### Actions

- All profile actions are logged and retrievable via the database.

### Example of action flow:

#### 1. Register as an admin (it can be default one), and generate registration key, which will be given to the client.
#### 2. Using register key, register a new user (non-admin, client)
#### 3. Log in as new user, and obtain session and refresh tokens.
#### 4. Register a LinkedIn outreach profile.
#### 5. Make actions from outreach profile - fetch target profile's info, send connection requests, send messages


### To Dos
1. Finish AI chatbot integration
2. Finish Captcha solver integration