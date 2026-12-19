"""Comparaisons calculées avec Python, à partir des seuls jugements validés."""
import argparse
import json
import sys
from pathlib import Path
from statistics import mean

from evaluation.evaluator import CRITERIA, LABELS, validate_assessment


def valid_assessment(entry):
    if not isinstance(entry, dict) or entry.get("status") != "ok":
        return None
    try:
        return validate_assessment(entry)
    except ValueError:
        return None


def compare_question(row):
    a, b = valid_assessment(row.get("v1")), valid_assessment(row.get("v2"))
    if a is None or b is None:
        return {"difference": None, "better_version": None, "criteria_difference": {},
                "status": "unavailable", "reason": "Deux évaluations réussies sont nécessaires."}
    differences = {c: b["scores"][c] - a["scores"][c] for c in CRITERIA}
    delta = b["total"] - a["total"]
    winner = "v2" if delta > 0 else "v1" if delta < 0 else "equal"
    v1_best = [LABELS[c] for c, value in differences.items() if value < 0]
    v2_best = [LABELS[c] for c, value in differences.items() if value > 0]
    reason = f"V1 : {a['total']}/25 ; V2 : {b['total']}/25."
    if v1_best:
        reason += " V1 supérieure en " + ", ".join(v1_best) + "."
    if v2_best:
        reason += " V2 supérieure en " + ", ".join(v2_best) + "."
    if winner == "equal":
        reason += " Égalité des totaux" + (" avec des profils différents." if v1_best or v2_best else " et des cinq critères.")
    mixed = bool(v1_best and v2_best)
    if mixed:
        reason += " Le meilleur total ne signifie pas une supériorité sur tous les critères."
    result = {"difference": delta, "better_version": winner, "criteria_difference": differences,
              "mixed_profile": mixed, "status": "ok", "reason": reason}
    opinion = row.get("judge", {}).get("comparison")
    if opinion:
        result.update(judge_preference=opinion["better_version"], judge_reason=opinion["reason"])
        if opinion["better_version"] != winner:
            result["warning"] = "L'avis qualitatif du juge diffère de l'avantage au score calculé ; examiner les cinq critères."
    return result


def summarize(results):
    if results.get("metadata", {}).get("schema_version") != 2:
        raise ValueError("Ancien format : consultez les archives ; ses notes ne sont pas converties vers la méthode hybride.")
    rows, versions = results["questions"], results["metadata"]["versions"]
    summary = {"versions": {}, "groups": {}, "paired_count": 0,
               "paired_difference": None, "paired_criteria_difference": {}, "winner": None}
    for v in versions:
        scores = [s for row in rows if (s := valid_assessment(row.get(v))) is not None]
        summary["versions"][v] = {
            "expected": len(rows), "success": len(scores),
            "success_rate": len(scores) / len(rows) if rows else 0,
            "average": mean(s["total"] for s in scores) if scores else None,
            "criteria": {c: mean(s["scores"][c] for s in scores) if scores else None for c in CRITERIA},
        }
    pairs = [(a, b) for row in rows if (a := valid_assessment(row.get("v1"))) is not None
             and (b := valid_assessment(row.get("v2"))) is not None]
    summary["paired_count"] = len(pairs)
    if pairs:
        summary["paired_difference"] = mean(b["total"] - a["total"] for a, b in pairs)
        differences = {c: mean(b["scores"][c] - a["scores"][c] for a, b in pairs) for c in CRITERIA}
        summary["paired_criteria_difference"] = differences
        # Seuil descriptif, pas test de significativité. Un profil mixte ne gagne pas globalement.
        if len(pairs) == len(rows) and len(pairs) >= 5 and set(versions) == {"v1", "v2"}:
            values = list(differences.values())
            if all(v == 0 for v in values):
                summary["winner"] = "equal"
            elif all(v >= 0 for v in values):
                summary["winner"] = "v2"
            elif all(v <= 0 for v in values):
                summary["winner"] = "v1"
    for field in ("theme", "level", "mode"):
        summary["groups"][field] = {}
        for name in sorted({row[field] for row in rows}):
            subset = [row for row in rows if row[field] == name]
            summary["groups"][field][name] = {}
            for v in versions:
                scores = [s for row in subset if (s := valid_assessment(row.get(v))) is not None]
                summary["groups"][field][name][v] = {
                    "success": len(scores), "expected": len(subset),
                    "average": mean(s["total"] for s in scores) if scores else None}
    return summary


def number(value):
    return "—" if value is None else f"{value:.2f}"


def print_comparison(results):
    summary = summarize(results)
    versions = results["metadata"]["versions"]
    print("\nÉVALUATION HYBRIDE — notes du juge, totaux et comparaisons calculés par Python")
    print(f"{'Mesure':<25}" + "".join(f"{v.upper():>18}" for v in versions))
    for criterion in CRITERIA:
        print(f"{LABELS[criterion] + ' /5':<25}" + "".join(
            f"{number(summary['versions'][v]['criteria'][criterion]):>18}" for v in versions))
    print(f"{'Moyenne /25':<25}" + "".join(f"{number(summary['versions'][v]['average']):>18}" for v in versions))
    for v, values in summary["versions"].items():
        print(f"{v.upper()} : {values['success']}/{values['expected']} évaluations valides ({values['success_rate']:.1%}).")
    print(f"Différence V2−V1 sur {summary['paired_count']} paires : {number(summary['paired_difference'])}/25.")
    label = "Égalité" if summary["winner"] == "equal" else summary["winner"]
    print("Avantage descriptif global : " + label.upper() if label else
          "Aucun gagnant global : campagne incomplète, moins de 5 paires ou profils contrastés.")
    for row in results["questions"]:
        comp = compare_question(row)
        print(f"Question {row['id']} [{row['status']}] : {comp['reason']}")
    for field, label in (("theme", "THÈMES"), ("level", "NIVEAUX"), ("mode", "MODES")):
        print("\n" + label + " — moyenne /25 et effectifs")
        for name, groups in summary["groups"][field].items():
            print(name + " : " + " ; ".join(
                f"{v} {number(s['average'])} ({s['success']}/{s['expected']})" for v, s in groups.items()))
    return summary


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path(__file__).parent / "results/results.json")
    args = parser.parse_args()
    try:
        print_comparison(json.loads(args.results.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Rapport impossible : {exc}\n")


if __name__ == "__main__":
    main()
