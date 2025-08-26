from pathlib import Path
import os
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
JSON_FILES = Path(os.getenv("JSON_FILES_PATH", BASE_DIR / "json_files"))
JSON_FILES.mkdir(exist_ok=True)