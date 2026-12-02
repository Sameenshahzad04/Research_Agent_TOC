from pathlib import Path
import os
from dotenv import load_dotenv

# src/config.py -> .parent is src/, .parent.parent is "Research agent TOC/", .parent.parent.parent is "Lang_graph/"
BASE_DIR = Path(__file__).resolve().parent.parent
# ENV_PATH = Path(__file__).resolve().parents[2] / ".env"

# load_dotenv(dotenv_path=ENV_PATH)

load_dotenv()
DOCS_DIR = BASE_DIR / "docs"

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY") 
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL") 
OPENROUTER_BASE_URL = os.getenv("URL") 
