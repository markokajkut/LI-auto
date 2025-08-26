from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from .. import schemas, crud, database

router = APIRouter(prefix="/auth", tags=["auth"])

@router.post("/register", response_model=schemas.UserResponse, status_code=status.HTTP_201_CREATED)
async def register_user(user: schemas.UserCreate, db: AsyncSession = Depends(database.get_db)):
    """
    Register a new user.
    - Checks if the email already exists
    - Hashes the password automatically
    - Generates a secure API key
    """
    # Check if user already exists
    existing_user = await crud.get_user_by_email(db, user.email)
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )

    # Create new user (hashed password + API key automatically)
    new_user = await crud.create_user(db, user)

    # Return response
    return schemas.UserResponse(
        id=new_user.id,
        email=new_user.email
        # Do NOT return password or API key in response for security reasons
    )