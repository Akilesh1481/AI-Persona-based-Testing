import os
from pathlib import Path
from dotenv import load_dotenv

BASE=Path(__file__).resolve().parent.parent
DATA=BASE/"data"
SCREENSHOTS=DATA/"screenshots"
REPORTS=DATA/"reports"
for d in (DATA,SCREENSHOTS,REPORTS):
    d.mkdir(parents=True,exist_ok=True)

load_dotenv(BASE/".env")
GEMINI_API_KEY=os.getenv("GEMINI_API_KEY","").strip()
GEMINI_MODEL=os.getenv("GEMINI_MODEL","gemini-2.5-flash")
DEMO_URL=os.getenv("DEMO_URL","http://localhost:8000/demo")
