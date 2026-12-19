"""Évaluation hybride : python -m evaluation.run (sans serveur FastAPI)."""
import argparse
import csv
import hashlib
import json
import logging
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from config.prompt import build_system_prompt
from config.settings import (OLLAMA_HOST, OLLAMA_MODEL, OLLAMA_TIMEOUT, EVALUATOR_MODEL,
                             EVALUATOR_TEMPERATURE, EVALUATOR_MAX_TOKENS, EVALUATOR_TIMEOUT,
                             EVALUATOR_MAX_ATTEMPTS)
from evaluation.automatic_checks import check_answer
from evaluation.comparison import valid_assessment, compare_question, summarize, print_comparison
from evaluation.evaluator import CRITERIA, JUDGE_PROMPT, judge_schema, EvaluationError, evaluate_pair
from utils.llm import ask_ollama, build_messages

HERE = Path(__file__).resolve().parent
DEFAULT_OUTPUT = HERE / "results/results.json"
logger = logging.getLogger(__name__)


def load_dataset(path):
    questions = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(questions, list) or not questions:
        raise ValueError("Le dataset doit être une liste non vide.")
    ids = set()
    for row in questions:
        if not isinstance(row, dict) or type(row.get("id")) is not int or row["id"] < 1:
            raise ValueError("Chaque question doit avoir un identifiant entier positif.")
        if row["id"] in ids:
            raise ValueError(f"Identifiant en double : {row['id']}.")
        ids.add(row["id"])
        row.setdefault("theme", "Général")
        for field in ("theme", "level", "mode", "language", "question", "expected"):
            if not isinstance(row.get(field), str) or not row[field].strip():
                raise ValueError(f"Question {row['id']} : champ {field} absent ou vide.")
        if row["level"] not in ("Débutant", "Intermédiaire", "Avancé"):
            raise ValueError("Niveau inconnu.")
        if row["mode"] not in ("Expliquer", "Donner un exemple", "Proposer un exercice", "Corriger"):
            raise ValueError("Mode inconnu.")
        if row["language"] not in ("Français", "English", "العربية"):
            raise ValueError("Langue inconnue.")
        if row["level"] == "Avancé" and row["language"] != "Français":
            raise ValueError("Les prompts actuels acceptent le niveau avancé uniquement en français.")
        if "min_length" in row and (type(row["min_length"]) is not int or row["min_length"] < 1):
            raise ValueError("min_length doit être un entier positif.")
        if "expected_elements" in row and (not isinstance(row["expected_elements"], list) or
                not row["expected_elements"] or any(not isinstance(s, str) or not s.strip() for s in row["expected_elements"])):
            raise ValueError("expected_elements doit être une liste non vide de textes.")
    return questions


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=path.name + ".", suffix=".tmp", delete=False) as output:
            temporary = Path(output.name)
            json.dump(value, output, ensure_ascii=False, indent=2, allow_nan=False)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def export_csv(path, results):
    fields = ["id", "theme", "level", "mode", "language", "question", "expected"]
    for v in ("v1", "v2"):
        fields += [f"{v}_response", f"{v}_status", *(f"{v}_{c}" for c in CRITERIA),
                   f"{v}_total", *(f"{v}_{c}_justification" for c in CRITERIA), f"{v}_checks"]
    fields += ["difference", "better_version", "comparison_reason", "status", "errors"]
    with Path(path).open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        for row in results["questions"]:
            record = {key: row[key] for key in fields[:7]}
            errors = []
            for v in ("v1", "v2"):
                entry = row.get(v, {})
                assessment = valid_assessment(entry)
                record.update({f"{v}_response": entry.get("response", ""),
                               f"{v}_status": entry.get("status", "not_requested"),
                               f"{v}_checks": json.dumps(entry.get("automatic_checks", {}), ensure_ascii=False)})
                errors += [{"version": v, **error} for error in entry.get("errors", [])]
                if assessment is not None:
                    record.update({f"{v}_{c}": assessment["scores"][c] for c in CRITERIA})
                    record[f"{v}_total"] = assessment["total"]
                    record.update({f"{v}_{c}_justification": assessment["justifications"][c] for c in CRITERIA})
            comp = compare_question(row)
            errors += [{"stage": "judge", **e} for e in row.get("judge", {}).get("errors", [])]
            record.update(difference=comp["difference"], better_version=comp["better_version"],
                          comparison_reason=comp["reason"], status=row["status"],
                          errors=json.dumps(errors, ensure_ascii=False))
            writer.writerow(record)


def prepare_results(path, dataset, selected, versions=("v1", "v2")):
    config = {"assistant_model": OLLAMA_MODEL, "judge_model": EVALUATOR_MODEL, "host": OLLAMA_HOST,
              "assistant_timeout": OLLAMA_TIMEOUT, "judge_timeout": EVALUATOR_TIMEOUT,
              "assistant_options": {"temperature": 0.2, "num_ctx": 4096, "num_predict": 500},
              "judge_options": {"temperature": EVALUATOR_TEMPERATURE, "num_ctx": 4096,
                                "num_predict": EVALUATOR_MAX_TOKENS}}
    prompts = [build_system_prompt(q["level"], q["mode"], v, q["language"]) for q in dataset for v in versions]
    signature = fingerprint({"dataset": dataset, "prompts": prompts, "judge": JUDGE_PROMPT,
                             "schema": judge_schema(versions), "config": config, "checks_version": 1})
    path = Path(path)
    if path.exists():
        results = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(results, dict) or results.get("metadata", {}).get("schema_version") != 2:
            raise ValueError("Ancien format : utilisez un nouveau fichier de résultats.")
        if results["metadata"].get("signature") != signature:
            raise ValueError("Campagne incompatible (dataset, versions, prompts ou configuration). Utilisez --output avec un nouveau chemin.")
        if not isinstance(results.get("questions"), list):
            raise ValueError("Checkpoint invalide : questions doit être une liste.")
        rows = results["questions"]
        if any(not isinstance(r, dict) or "id" not in r for r in rows) or len({r["id"] for r in rows}) != len(rows):
            raise ValueError("Checkpoint invalide : identifiants absents ou répétés.")
        known = {q["id"]: q for q in dataset}
        if any(r["id"] not in known or any(r.get(k) != value for k, value in known[r["id"]].items()) for r in rows):
            raise ValueError("Les questions du checkpoint diffèrent du dataset.")
    else:
        results = {"metadata": {"schema_version": 2, "method": "hybrid_pairwise", "signature": signature,
                                "created_at": utc_now(), "versions": list(versions), "criteria": list(CRITERIA),
                                "config": config, "scope": "Prompts sans historique ; contrôles lexicaux non probants ; aucun code exécuté."},
                   "questions": []}
    existing = {r["id"] for r in results["questions"]}
    for q in selected:
        if q["id"] not in existing:
            results["questions"].append({**q, "status": "pending", **{
                v: {"status": "pending", "errors": []} for v in versions}})
    return results


def generate_record(question, version, *, max_attempts=3, prior_errors=None):
    prompt = build_system_prompt(question["level"], question["mode"], version, question["language"])
    record = {"system_prompt": prompt, "errors": list(prior_errors or [])}
    started = time.perf_counter()
    for attempt in range(1, max_attempts + 1):
        attempt_start, raw, metrics = time.perf_counter(), None, {}
        kind = "api_error"
        logger.info("Génération question=%s version=%s tentative=%d/%d",
                    question["id"], version, attempt, max_attempts)
        try:
            # Conversation vide et indépendante pour chacune des deux générations.
            raw = ask_ollama(build_messages(prompt, [], question["question"]), response_info=metrics)
            checks = check_answer(question, raw)
            if not checks["eligible"]:
                kind = "invalid_response"
                raise ValueError("Réponse générée vide, non textuelle, trop courte ou erreur de service.")
            record.update(status="generated", response=raw, automatic_checks=checks)
            break
        except ValueError as exc:
            kind = getattr(exc, "kind", kind)
            record["errors"].append({"stage": "generation", "attempt": attempt, "error": str(exc), "error_type": kind,
                                     "duration_seconds": round(time.perf_counter() - attempt_start, 3),
                                     "raw_response": raw, "ollama_metrics": metrics})
            logger.warning("Génération question=%s version=%s état=%s durée=%.3fs : %s",
                           question["id"], version, kind, time.perf_counter() - attempt_start, exc)
            record.update(status="generation_failed", error=str(exc), error_type=kind)
            if attempt < max_attempts:
                time.sleep(attempt)
    record.update(generation_attempt_count=attempt, generation_duration_seconds=round(time.perf_counter() - started, 3),
                  generation_metrics=metrics)
    if record["status"] == "generated":
        record.pop("error", None)
        record.pop("error_type", None)
    logger.info("Génération question=%s version=%s état=%s durée=%.3fs tentatives=%d",
                question["id"], version, record["status"], record["generation_duration_seconds"], attempt)
    return record


def run_evaluation(dataset, *, output=DEFAULT_OUTPUT, versions=("v1", "v2"), limit=None,
                   question_id=None, retry_failed=False, max_attempts=3, judge_attempts=EVALUATOR_MAX_ATTEMPTS):
    if not 1 <= max_attempts <= 5 or not 1 <= judge_attempts <= 3:
        raise ValueError("Tentatives autorisées : génération 1 à 5, juge 1 à 3.")
    if not versions or len(set(versions)) != len(versions) or set(versions) - {"v1", "v2"}:
        raise ValueError("Versions autorisées : v1, v2.")
    if limit is not None and not 1 <= limit <= len(dataset):
        raise ValueError(f"La limite doit être comprise entre 1 et {len(dataset)}.")
    output = Path(output)
    if output.suffix.lower() != ".json":
        raise ValueError("--output doit se terminer par .json.")
    if retry_failed and not output.exists():
        raise ValueError("--retry-failed nécessite une campagne existante.")
    selected = [q for q in dataset if question_id is None or q["id"] == question_id]
    if not selected:
        raise ValueError("Identifiant de question introuvable.")
    selected = selected[:limit]
    results = prepare_results(output, dataset, selected, versions)
    by_id = {r["id"]: r for r in results["questions"]}

    def save():
        results["metadata"]["updated_at"] = utc_now()
        results["summary"] = summarize(results)
        atomic_json(output, results)

    save()
    try:
        for q in selected:
            row = by_id[q["id"]]
            if row["status"] == "ok" and all(valid_assessment(row.get(v)) is not None for v in versions):
                continue
            if retry_failed and row.get("judge", {}).get("status") not in ("evaluation_failed", "evaluating"):
                logger.info("Question %s : aucun jugement échoué à reprendre ; générations conservées.", q["id"])
                continue
            if not retry_failed:
                for v in versions:
                    entry = row[v]
                    cached = check_answer(q, entry.get("response"))
                    if not cached["eligible"]:
                        row["status"] = "generating"
                        save()
                        row[v] = generate_record(q, v, max_attempts=max_attempts, prior_errors=entry.get("errors"))
                        save()
            available = {}
            checks = {}
            for v in versions:
                entry = row[v]
                control = check_answer(q, entry.get("response"))
                entry["automatic_checks"] = control
                if control["eligible"]:
                    available[v] = entry["response"]
                    checks[v] = control
            if not available:
                row["status"] = "generation_failed"
                row["judge"] = {"status": "skipped", "errors": [], "reason": "Aucune réponse évaluable."}
                row["comparison"] = compare_question(row)
                save()
                continue
            if (row.get("judge", {}).get("status") == "ok" and
                    set(row["judge"].get("assessed_versions", [])) == set(available) and
                    all(valid_assessment(row[v]) is not None for v in available)):
                row["status"] = "ok" if len(available) == len(versions) else "partial"
                row["comparison"] = compare_question(row)
                save()
                continue
            if row.get("judge", {}).get("status") == "ok":
                row.setdefault("judge_history", []).append(row["judge"])
            for v in available:
                for field in ("scores", "total", "justifications", "strengths", "weaknesses", "warnings"):
                    row[v].pop(field, None)
                row[v]["status"] = "generated"
            previous_errors = row.get("judge", {}).get("errors", [])
            row.update(status="evaluating", judge={"status": "evaluating", "errors": previous_errors})
            save()
            try:
                judgement = evaluate_pair(q, available, checks, max_attempts=judge_attempts)
                row["judge"] = {k: value for k, value in judgement.items() if k != "assessments"}
                row["judge"]["status"] = "ok"
                row["judge"]["assessed_versions"] = list(available)
                row["judge"]["errors"] = previous_errors + judgement["errors"]
                for v, assessment in judgement["assessments"].items():
                    row[v].update(assessment, status="ok")
                    row[v].pop("error", None)
                    row[v].pop("error_type", None)
                row["status"] = "ok" if len(available) == len(versions) else "partial"
            except EvaluationError as exc:
                row["status"] = "evaluation_failed"
                row["judge"] = {"status": "evaluation_failed", "error": str(exc),
                                "error_type": exc.attempts[-1]["error_type"],
                                "attempt_count": len(exc.attempts), "duration_seconds": exc.duration_seconds,
                                "errors": previous_errors + exc.attempts}
                for v in available:
                    row[v]["status"] = "evaluation_failed"
            row["comparison"] = compare_question(row)
            logger.info("Question %s état final=%s", q["id"], row["status"])
            save()
    finally:
        save()
        try:
            export_csv(output.with_suffix(".csv"), results)
        except OSError as exc:
            raise OSError(f"CSV indisponible, JSON conservé : {exc}") from exc
    return results


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=HERE / "questions_test.json")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--question-id", type=int)
    parser.add_argument("--version", choices=("both", "v1", "v2"), default="both")
    parser.add_argument("--attempts", type=int, default=3, help="Tentatives de génération (1 à 5).")
    parser.add_argument("--judge-attempts", type=int, default=EVALUATOR_MAX_ATTEMPTS)
    parser.add_argument("--retry-failed", action="store_true", help="Reprendre seulement les jugements échoués, sans régénérer.")
    parser.add_argument("--show-results", action="store_true", help="Afficher le rapport sans appeler Ollama.")
    args = parser.parse_args()
    try:
        if args.show_results:
            print_comparison(json.loads(args.output.read_text(encoding="utf-8")))
            return 0
        if args.output.resolve() == args.dataset.resolve():
            raise ValueError("Le fichier de résultats doit être différent du dataset.")
        dataset = load_dataset(args.dataset)
        versions = ("v1", "v2") if args.version == "both" else (args.version,)
        results = run_evaluation(dataset, output=args.output, versions=versions, limit=args.limit,
                                 question_id=args.question_id, retry_failed=args.retry_failed,
                                 max_attempts=args.attempts, judge_attempts=args.judge_attempts)
        print_comparison(results)
        print(f"Résultats : {args.output.resolve()} et {args.output.with_suffix('.csv').resolve()}")
        return int(any(r["status"] != "ok" for r in results["questions"]))
    except KeyboardInterrupt:
        print("\nInterruption : relancez la même commande pour reprendre, ou --retry-failed pour le juge seul.")
        return 130
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Erreur : {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
