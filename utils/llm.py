"""Préparer la conversation et envoyer une requête à Ollama."""
import re
import requests
from config.settings import OLLAMA_HOST, OLLAMA_MODEL, OLLAMA_TIMEOUT, HISTORY_MESSAGES


_EXERCISE_PREFIX = re.compile(r"^\s*(?:#{1,6}\s*)?(?:\*\*)?exercice\s*;\s*(?:\*\*)?\s*", re.IGNORECASE)


def clean_answer(answer):
    """Retirer le marqueur parasite parfois ajouté au début par le modèle."""
    answer = answer.lstrip("\ufeff")
    while _EXERCISE_PREFIX.match(answer):
        answer = _EXERCISE_PREFIX.sub("", answer, count=1)
    return answer.strip()


class OllamaTimeoutError(ValueError):
    """Erreur identifiable par l'évaluation, avec le délai effectivement appliqué."""

    kind = "timeout"

    def __init__(self, model, timeout, phase):
        self.timeout = timeout
        self.phase = phase
        super().__init__(f"Timeout Ollama ({phase}, modèle {model}, délai d'attente {timeout:g} s). "
                         "Le service n'a pas répondu dans le délai configuré.")


def build_messages(system, history, question):
    messages = [{"role": "system", "content": system}]
    messages += history[-HISTORY_MESSAGES:]
    messages.append({"role": "user", "content": question})

    # Retirer les échanges les plus anciens si le texte devient trop long.
    while sum(len(m["content"]) for m in messages) > 10000 and len(messages) > 2:
        del messages[1:3]
    return messages


def ask_ollama(messages, *, model=None, temperature=0.2, max_tokens=500, response_format=None,
               timeout=None, response_info=None):
    # Les valeurs par défaut conservent la génération actuelle du tuteur.
    selected_model = model or OLLAMA_MODEL
    selected_timeout = OLLAMA_TIMEOUT if timeout is None else float(timeout)
    if selected_timeout <= 0:
        raise ValueError("Le timeout Ollama doit être positif.")
    payload = {"model": selected_model, "messages": messages, "stream": False,
               "options": {"temperature": temperature, "num_ctx": 4096, "num_predict": max_tokens}}
    if response_format is not None:
        payload["format"] = response_format
    try:
        # Ollama est local : ne pas envoyer la requête au proxy du système.
        with requests.Session() as session:
            session.trust_env = False
            response = session.post(
                OLLAMA_HOST + "/api/chat",
                json=payload,
                timeout=selected_timeout,
            )
        if response.status_code == 404:
            raise ValueError(f"Modèle absent. Lancez : ollama pull {selected_model}")
        if response.status_code == 429:
            raise ValueError("Trop de requêtes. Patientez et réessayez.")
        response.raise_for_status()
        data = response.json()
        if response_info is not None:
            # Métriques Ollama facultatives : aucun changement du retour texte habituel.
            response_info.update({key: data[key] for key in (
                "total_duration", "load_duration", "prompt_eval_count", "prompt_eval_duration",
                "eval_count", "eval_duration", "done_reason") if key in data})
        content = data["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Le modèle n'a pas donné de réponse.")
        content = clean_answer(content)
        if not content:
            raise ValueError("Le modèle n'a pas donné de réponse utilisable.")
        return content
    except requests.Timeout as exc:
        phase = "connexion" if isinstance(exc, requests.ConnectTimeout) else "lecture"
        raise OllamaTimeoutError(selected_model, selected_timeout, phase) from exc
    except requests.ConnectionError as exc:
        raise ValueError("Connexion impossible. Vérifiez qu'Ollama est lancé avec ollama serve.") from exc
    except requests.HTTPError as exc:
        statut = exc.response.status_code

        print("Erreur HTTP reçue :", statut)
        print("Réponse du service :", exc.response.text[:1000])

        raise ValueError(
            f"Ollama ou un intermédiaire a renvoyé une erreur HTTP {statut}. "
            "Consultez le terminal Python."
        ) from exc

    except requests.exceptions.JSONDecodeError as exc:
        print("Réponse non JSON :", response.text[:1000])

        raise ValueError(
            "Le service a renvoyé une réponse qui n'est pas du JSON."
        ) from exc

    except requests.RequestException as exc:
        print("Type d'erreur :", type(exc).__name__)
        print("Détail :", str(exc))

        raise ValueError(
            "Erreur lors de l'appel à Ollama. Consultez le terminal Python."
        ) from exc
    except (KeyError, TypeError) as exc:
        raise ValueError("La réponse d'Ollama est invalide.") from exc
