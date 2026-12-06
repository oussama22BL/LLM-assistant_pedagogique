"""Vérifier la langue de la question avant d'appeler le modèle."""
import ast
import re
from langdetect import detect_langs, DetectorFactory, LangDetectException

DetectorFactory.seed = 0
LANGUAGES = {"Français": "fr", "English": "en", "العربية": "ar"}
MESSAGES = {
    "Français": "La langue de votre question ne correspond pas à la langue sélectionnée. Veuillez choisir la langue de votre question dans le menu « Langue de réponse », puis renvoyer votre question.",
    "English": "Your question's language does not match the selected language. Please select the language of your question in the « Langue de réponse » menu, then send your question again.",
    "العربية": "لغة سؤالك لا تتوافق مع اللغة المختارة. يرجى اختيار لغة سؤالك من قائمة « Langue de réponse » ثم إرسال السؤال من جديد.",
}


def language_notice(question, selected_language):
    text = re.sub(r"```.*?```|`[^`]*`", " ", question, flags=re.DOTALL).strip()
    if len(re.findall(r"[^\W\d_]+", text)) < 3:
        return None  # Un texte trop court est difficile à identifier.
    try:
        ast.parse(text)
        return None  # Le code seul n'a pas de langue de conversation.
    except SyntaxError:
        pass
    try:
        detected = detect_langs(text)[0]
    except LangDetectException:
        return None
    if detected.prob >= 0.85 and detected.lang != LANGUAGES[selected_language]:
        return MESSAGES[selected_language]
    return None
