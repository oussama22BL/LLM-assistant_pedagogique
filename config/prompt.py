"""Choisir le fichier de prompt selon la langue demandée."""
from config import prompt_fr, prompt_en, prompt_ar


def build_system_prompt(level="Débutant", mode="Expliquer", version="v1", language="Français"):
    prompts = {
        "Français": prompt_fr,
        "English": prompt_en,
        "العربية": prompt_ar,
    }
    selected_prompt = prompts.get(language, prompt_fr)
    return selected_prompt.build_prompt(level, mode, version)
