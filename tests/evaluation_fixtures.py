"""Données artificielles réservées aux tests techniques, jamais aux résultats réels."""
import json
from evaluation.evaluator import CRITERIA

QUESTION = {"id": 1, "theme": "Types", "level": "Débutant", "mode": "Expliquer", "language": "Français",
            "question": "Quelle différence entre int et str en Python ?",
            "expected": "Distinguer int et str; illustrer avec 3 et '3'; expliquer addition et concaténation."}


def assessment(value=4):
    return {"scores": dict.fromkeys(CRITERIA, value),
            "justifications": {c: "Justification spécifique de test." for c in CRITERIA},
            "strengths": ["Point fort de test"], "weaknesses": ["Limite de test"]}


def judge_response(versions=("v1", "v2"), value=4):
    return json.dumps({**{v: assessment(value) for v in versions},
                       "comparison": {"better_version": "equal" if len(versions) == 2 else "unavailable",
                                      "reason": "Comparaison de test."}}, ensure_ascii=False)


def judgement(versions=("v1", "v2"), value=4):
    return {"assessments": {v: {**assessment(value), "total": value * 5, "warnings": []} for v in versions},
            "comparison": {"better_version": "equal" if len(versions) == 2 else "unavailable",
                           "reason": "Comparaison de test."},
            "raw": judge_response(versions, value), "errors": [], "attempt_count": 1,
            "duration_seconds": 0.1, "ollama_metrics": {}}
