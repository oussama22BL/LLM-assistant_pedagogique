"""Paramètres du projet. Les valeurs du fichier .env sont facultatives."""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "120"))
HISTORY_MESSAGES = 6  # Messages utilisateur et assistant confondus.

# Le juge peut être différent du tuteur, sans changer les appels de l'application.
EVALUATOR_MODEL = os.getenv("EVALUATOR_MODEL", OLLAMA_MODEL)
EVALUATOR_TEMPERATURE = 0.0
EVALUATOR_MAX_TOKENS = int(os.getenv("EVALUATOR_MAX_TOKENS", "900"))
EVALUATOR_TIMEOUT = float(os.getenv("EVALUATOR_TIMEOUT", "240"))
EVALUATOR_MAX_ATTEMPTS = int(os.getenv("EVALUATOR_MAX_ATTEMPTS", "2"))
