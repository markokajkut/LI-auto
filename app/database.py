from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from sqlalchemy import create_engine
from contextlib import asynccontextmanager
from app.settings import SQLALCHEMY_DATABASE_URL_ASYNC, SQLALCHEMY_DATABASE_URL_SYNC

# Create async engine
async_engine = create_async_engine(
    SQLALCHEMY_DATABASE_URL_ASYNC,
    echo=True,  # Optional: SQL query logging
    future=True
)

# Async session factory
AsyncSessionLocal = sessionmaker(
    bind=async_engine,
    class_=AsyncSession,  # Use AsyncSession
    expire_on_commit=False,
    autoflush=False,
    autocommit=False
)

# Create sync engine
sync_engine = create_engine(SQLALCHEMY_DATABASE_URL_SYNC)
SyncSessionLocal = sessionmaker(bind=sync_engine, autocommit=False, autoflush=False)

# Base class for models
Base = declarative_base()

# Dependency
async def get_db() -> AsyncSession:
    """
    Async database session generator for FastAPI.
    """
    async with AsyncSessionLocal() as session:
        yield session

@asynccontextmanager
async def get_db_context():
    async with AsyncSessionLocal() as session:
        yield session