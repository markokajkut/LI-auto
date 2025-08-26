from fastapi import FastAPI
from .api import auth, profiles

app = FastAPI(title="LinkedIn Automation API")

app.include_router(auth.router)
app.include_router(profiles.router)

@app.on_event("startup")
async def startup_event():
    # Initialize database tables
    from .database import Base, engine
    Base.metadata.create_all(bind=engine)

@app.get("/")
async def root():
    return {"message": "LinkedIn Automation API"}