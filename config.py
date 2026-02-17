import os
from dotenv import load_dotenv

load_dotenv()

# SignalWire credentials
SIGNALWIRE_PROJECT_ID = os.getenv("SIGNALWIRE_PROJECT_ID", "")
SIGNALWIRE_TOKEN = os.getenv("SIGNALWIRE_TOKEN", "")
SIGNALWIRE_SPACE = os.getenv("SIGNALWIRE_SPACE", "")
SIGNALWIRE_PHONE_NUMBER = os.getenv("SIGNALWIRE_PHONE_NUMBER", "")

# SWML auth
SWML_BASIC_AUTH_USER = os.getenv("SWML_BASIC_AUTH_USER", "admin")
SWML_BASIC_AUTH_PASSWORD = os.getenv("SWML_BASIC_AUTH_PASSWORD", "password")
SWML_PROXY_URL_BASE = os.getenv("SWML_PROXY_URL_BASE", "")

# AI params
AI_MODEL = os.getenv("AI_MODEL", "gpt-4o-mini")
AI_TEMPERATURE = float(os.getenv("AI_TEMPERATURE", "0.7"))
AI_TOP_P = float(os.getenv("AI_TOP_P", "0.9"))

# Server
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "3000"))


def validate():
    """Warn about missing required environment variables."""
    required = {
        "SIGNALWIRE_PROJECT_ID": SIGNALWIRE_PROJECT_ID,
        "SIGNALWIRE_TOKEN": SIGNALWIRE_TOKEN,
        "SIGNALWIRE_SPACE": SIGNALWIRE_SPACE,
        "SIGNALWIRE_PHONE_NUMBER": SIGNALWIRE_PHONE_NUMBER,
    }
    missing = [k for k, v in required.items() if not v]
    if missing:
        print(f"WARNING: Missing config: {', '.join(missing)}")
