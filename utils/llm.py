"""Préparer la conversation et envoyer une requête à Ollama."""
import requests
from config.settings import OLLAMA_HOST, OLLAMA_MODEL, OLLAMA_TIMEOUT, HISTORY_TURNS


def build_messages(system, history, question):
    messages = [{"role": "system", "content": system}]
    messages += history[-2 * HISTORY_TURNS:]
    messages.append({"role": "user", "content": question})

    # Retirer les échanges les plus anciens si le texte devient trop long.
    while sum(len(m["content"]) for m in messages) > 10000 and len(messages) > 2:
        del messages[1:3]
    return messages


def ask_ollama(messages):
    try:
        # Ollama est local : ne pas envoyer la requête au proxy du système.
        with requests.Session() as session:
            session.trust_env = False
            response = session.post(
                OLLAMA_HOST + "/api/chat",
                json={"model": OLLAMA_MODEL, "messages": messages, "stream": False,
                      "options": {"temperature": 0.2, "num_ctx": 4096, "num_predict": 500}},
                timeout=OLLAMA_TIMEOUT,
            )
        if response.status_code == 404:
            raise ValueError(f"Modèle absent. Lancez : ollama pull {OLLAMA_MODEL}")
        if response.status_code == 429:
            raise ValueError("Trop de requêtes. Patientez et réessayez.")
        response.raise_for_status()
        content = response.json()["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Le modèle n'a pas donné de réponse.")
        return content.strip()
    except requests.Timeout as exc:
            raise ValueError("Le délai est dépassé. Réessayez avec une question plus courte.") from exc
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
