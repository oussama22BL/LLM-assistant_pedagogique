
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from config.prompt import build_system_prompt
from utils.llm import ask_ollama, build_messages
from utils.language import language_notice

app = FastAPI()


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=3000)
    history: list[Message] = Field(default_factory=list, max_length=6)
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
