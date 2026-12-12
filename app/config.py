"""Settings. Everything can be overridden with an environment variable."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DOCS_DIR = Path(os.getenv("DOCS_DIR", BASE_DIR / "data" / "docs"))

# the google-genai SDK also looks at GOOGLE_API_KEY, so accept both
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
LLM_MODEL = os.getenv("LLM_MODEL", "gemini-3.8-flash")

MAX_AGENT_STEPS = int(os.getenv("MAX_AGENT_STEPS", "5"))
RETRIEVAL_TOP_K = int(os.getenv("RETRIEVAL_TOP_K", "3"))
RETRIEVAL_MIN_SCORE = float(os.getenv("RETRIEVAL_MIN_SCORE", "0.08"))
GROUNDING_THRESHOLD = float(os.getenv("GROUNDING_THRESHOLD", "0.4"))
MAX_INPUT_CHARS = int(os.getenv("MAX_INPUT_CHARS", "2000"))
