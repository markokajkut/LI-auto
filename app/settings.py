import os
import logging
from cryptography.fernet import Fernet
from passlib.context import CryptContext
from pathlib import Path
from dotenv import load_dotenv

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

load_dotenv()

ENVIRONMENT = os.getenv("ENVIRONMENT", "development")

if ENVIRONMENT == "development":
    REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6380")

elif ENVIRONMENT == "production":
    REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379")

DEFAULT_ADMIN_EMAIL = os.getenv("DEFAULT_ADMIN_EMAIL", "admin@admin.com")
DEFAULT_ADMIN_PASSWORD = os.getenv("DEFAULT_ADMIN_PASSWORD", "ChangeMe123!")

BASE_DIR = Path(__file__).resolve().parent
JSON_FILES = Path(BASE_DIR / "json_files")
JSON_FILES.mkdir(exist_ok=True)

SQLALCHEMY_DATABASE_URL_ASYNC = os.getenv("DATABASE_URL_ASYNC")
SQLALCHEMY_DATABASE_URL_SYNC = os.getenv("DATABASE_URL_SYNC")

SECRET_KEY = os.getenv("JWT_SECRET")
ALGORITHM = "HS256"

FERNET_KEY = os.getenv("FERNET_KEY", Fernet.generate_key())
FERNET = Fernet(FERNET_KEY)

PWD_CONTEXT = CryptContext(schemes=["bcrypt"], deprecated="auto")

COOKIES_EXPIRATION_TIME = 365 * 24 * 60 * 60

ACCESS_TOKEN_EXPIRE_MINUTES = 15
REFRESH_TOKEN_EXPIRE_DAYS = 7
PASSWORD_RESET_TOKEN_EXPIRE_MINUTES = 30

TWO_CAPTCHA_API_KEY = os.getenv("2CAPTCHA_API_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")