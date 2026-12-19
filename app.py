
from pathlib import Path
import re
from typing import Literal
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from config.prompt import build_system_prompt
from utils.llm import ask_ollama, build_messages
from utils.language import language_notice

app = FastAPI()


_FIRST_TOPIC_PATTERNS = (
    re.compile(r"\bquel(?:le)?\s+(?:était|est)\s+(?:le|la)\s+premi(?:er|ère)\s+(?:sujet|thème|question|chose)\b", re.IGNORECASE),
    re.compile(r"\b(?:de quoi|sur quoi)\s+(?:avons[- ]nous|nous avons|on a)\s+(?:parlé|discuté)\s+(?:en premier|d'abord)\b", re.IGNORECASE),
    re.compile(r"\bwhat\s+(?:was|is)\s+(?:the\s+)?first\s+(?:topic|subject|question|thing)\b", re.IGNORECASE),
    re.compile(r"\bwhat\s+did\s+we\s+(?:talk|discuss)\s+about\s+first\b", re.IGNORECASE),
    re.compile(r"(?:ما|ماذا)\s+(?:كان\s+)?(?:أول|أولى)\s+(?:موضوع|سؤال|شيء).*?(?:تحدثنا|تكلمنا|ناقشنا)", re.IGNORECASE),
)


def first_topic_answer(question: str, history: list[dict], first_user_message: str | None, language: str):
    if not any(pattern.search(question) for pattern in _FIRST_TOPIC_PATTERNS):
        return None
    original_message = (first_user_message or "").strip()
    earliest = original_message or next(
        (message["content"] for message in history if message["role"] == "user"), None
    )
    if not earliest:
        return {
            "Français": "Je n'ai pas de message précédent disponible pour retrouver le premier sujet. Rappelle-le-moi et je pourrai poursuivre.",
            "English": "I don't have an earlier message available to retrieve the first topic. Remind me of it and I can continue.",
            "العربية": "لا توجد لدي رسالة سابقة متاحة لاسترجاع الموضوع الأول. ذكّرني به لأتابع.",
        }[language]
    if original_message:
        return {
            "Français": f"La première question de cette conversation était : « {earliest} »",
            "English": f"The first question in this conversation was: “{earliest}”",
            "العربية": f"كان أول سؤال في هذه المحادثة: « {earliest} »",
        }[language]
    return {
        "Français": f"La première question visible dans l'historique était : « {earliest.strip()} »",
        "English": f"The first question visible in the available history was: “{earliest.strip()}”",
        "العربية": f"كان أول سؤال ظاهر في السجل المتاح: « {earliest.strip()} »",
    }[language]


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=3000)
    history: list[Message] = Field(default_factory=list, max_length=6)
    first_user_message: str | None = Field(default=None, max_length=3000)
    level: Literal["Débutant", "Intermédiaire"] = "Débutant"
    mode: Literal["Expliquer", "Donner un exemple", "Proposer un exercice", "Corriger"] = "Expliquer"
    version: Literal["v1", "v2"] = "v2"
    language: Literal["Français", "English", "العربية"] = "Français"


@app.post("/api/chat")
def chat(data: Question):
    if not data.question.strip():
        raise HTTPException(400, "Écrivez une question avant d'envoyer.")
    history = [message.model_dump() for message in data.history]
    if len(history) % 2 or any(m["role"] != ("user" if i % 2 == 0 else "assistant") for i, m in enumerate(history)):
        raise HTTPException(400, "L'historique doit contenir des échanges complets.")
    notice = language_notice(data.question, data.language)
    if notice:
        return {"answer": notice}
    recalled = first_topic_answer(data.question, history, data.first_user_message, data.language)
    if recalled is not None:
        return {"answer": recalled}
    prompt = build_system_prompt(data.level, data.mode, data.version, data.language)
    messages = build_messages(prompt, history, data.question)
    try:
        answer = ask_ollama(messages)
        return {"answer": answer}
    except ValueError as error:
        raise HTTPException(503, str(error)) from error


# Le dossier dist est créé avec npm run build dans frontend.
frontend = Path(__file__).resolve().parent / "frontend" / "dist"
if frontend.exists():
    app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")
