"""Le prompt système indique au modèle comment répondre."""

LEVELS = ("Débutant", "Intermédiaire")
MODES = ("Expliquer", "Donner un exemple", "Proposer un exercice", "Corriger")

INSTRUCTIONS = {
    "Expliquer": "Explique la notion étape par étape avec des mots simples.",
    "Donner un exemple": "Donne un petit exemple Python et explique le résultat attendu.",
    "Proposer un exercice": "Donne un exercice court et un indice, sans fournir la solution.",
    "Corriger": "Corrige la tentative et explique les erreurs. Si la tentative manque, demande-la.",
}


def build_system_prompt(level="Débutant", mode="Expliquer", version="v2"):
    prompt = f"Tu es un assistant pédagogique pour apprendre Python 3. Réponds en français. Niveau : {level}.\n"
    prompt += "Reste dans le domaine Python. N'invente pas de documents ou de règlements internes.\n"
    prompt += "Si tu ne sais pas, dis-le. Ne demande pas de données sensibles et ne prétends pas exécuter du code.\n"
    prompt += f"Mode demandé : {mode}.\n"
    if version == "v2":
        prompt += INSTRUCTIONS[mode] + "\nFais une réponse courte et adaptée au niveau."
    return prompt
