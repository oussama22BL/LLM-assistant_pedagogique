"""Comparer les deux prompts : python -m evaluation.run --limit 2."""
import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from config.prompt import build_system_prompt
from config.settings import OLLAMA_MODEL
from utils.llm import ask_ollama, build_messages


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=15)
    args = parser.parse_args()
    if not 1 <= args.limit <= 15:
        parser.error("Choisissez un nombre de questions entre 1 et 15.")

    questions = json.loads(Path(__file__).with_name("questions_test.json").read_text(encoding="utf-8"))
    folder = Path(__file__).parent / "runs" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder.mkdir(parents=True)
    errors = 0
    with (folder / "responses.jsonl").open("w", encoding="utf-8") as output, (folder / "grille.csv").open("w", encoding="utf-8-sig", newline="") as grid:
        writer = csv.writer(grid)
        writer.writerow(["id", "version", "exactitude_0_2", "clarte_0_2", "pertinence_0_2", "coherence_0_2", "prudence_0_2", "justification"])
        for question in questions[:args.limit]:
            for version in ("v1", "v2"):
                prompt = build_system_prompt(question["level"], question["mode"], version)
                result = {**question, "version": version, "model": OLLAMA_MODEL, "system_prompt": prompt}
                try:
                    result["response"] = ask_ollama(build_messages(prompt, [], question["question"]))
                    result["status"] = "ok"
                except ValueError as error:
                    result.update(status="error", error=str(error))
                    errors += 1
                output.write(json.dumps(result, ensure_ascii=False) + "\n")
                output.flush()  # Ne pas perdre les réponses déjà obtenues si on arrête le script.
                writer.writerow([question["id"], version, "", "", "", "", "", ""])
                grid.flush()
                print(f"Question {question['id']} - {version} : {result['status']}", flush=True)
    print(f"Résultats dans {folder}. Remplissez la grille après lecture des réponses.")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
