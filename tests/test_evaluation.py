"""Orchestration hybride, reprise et export, sans serveur Ollama."""
import copy
import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from evaluation.comparison import compare_question, summarize
from evaluation.evaluator import CRITERIA, EvaluationError
from evaluation.run import HERE, atomic_json, load_dataset, run_evaluation
from evaluation_fixtures import QUESTION, assessment, judgement


class DatasetTests(unittest.TestCase):
    def test_current_dataset_is_preserved_and_prompts_support_it(self):
        dataset = load_dataset(HERE / "questions_test.json")
        self.assertEqual(len(dataset), 30)
        self.assertEqual({q["level"] for q in dataset}, {"Débutant", "Intermédiaire", "Avancé"})
        self.assertEqual(len({q["mode"] for q in dataset}), 4)
        from config.prompt import build_system_prompt
        for q in dataset:
            for v in ("v1", "v2"):
                self.assertTrue(build_system_prompt(q["level"], q["mode"], v, q["language"]))

    def test_invalid_dataset_is_rejected(self):
        invalid = [[], {}, [QUESTION, QUESTION], [{**QUESTION, "language": "Español"}],
                   [{**QUESTION, "id": True}], [{**QUESTION, "expected": ""}],
                   [{**QUESTION, "mode": "Autre"}], [{**QUESTION, "level": "Inconnu"}],
                   [{**QUESTION, "min_length": 0}], [{**QUESTION, "expected_elements": []}],
                   [{**QUESTION, "level": "Avancé", "language": "English"}]]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "questions.json"
            for value in invalid:
                path.write_text(json.dumps(value), encoding="utf-8")
                with self.subTest(value=value), self.assertRaises(ValueError):
                    load_dataset(path)


class CampaignTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.output = Path(self.folder.name) / "results.json"
        self.dataset = [copy.deepcopy(QUESTION), {**QUESTION, "id": 2}]
        stream = redirect_stdout(io.StringIO())
        stream.__enter__()
        self.addCleanup(stream.__exit__, None, None, None)

    def run_campaign(self, **kwargs):
        return run_evaluation(self.dataset, output=self.output, max_attempts=1, judge_attempts=1, **kwargs)

    def test_two_independent_generations_then_one_judge_per_question(self):
        def judge(question, answers, checks, **kwargs):
            self.assertEqual(set(answers), {"v1", "v2"})
            self.assertTrue(all(c["eligible"] for c in checks.values()))
            self.assertIn("expected_coverage", checks["v1"])
            return judgement()
        with patch("evaluation.run.ask_ollama", side_effect=["Réponse A", "Réponse B"]) as model, patch(
                "evaluation.run.evaluate_pair", side_effect=judge) as evaluator:
            results = self.run_campaign(limit=1)
        self.assertEqual(model.call_count, 2)
        self.assertEqual(evaluator.call_count, 1)
        messages = [call.args[0] for call in model.call_args_list]
        self.assertEqual([len(m) for m in messages], [2, 2])
        self.assertEqual(messages[0][-1], messages[1][-1])
        self.assertNotEqual(messages[0][0], messages[1][0])
        self.assertNotIn("Réponse A", json.dumps(messages[1]))
        self.assertEqual(results["questions"][0]["status"], "ok")

    def test_only_available_version_is_evaluated(self):
        for failed in ("v1", "v2"):
            with self.subTest(failed=failed):
                output = self.output.with_name(failed + ".json")
                values = [ValueError("Ollama indisponible"), "Réponse disponible"] if failed == "v1" else [
                    "Réponse disponible", ValueError("Ollama indisponible")]
                good = "v2" if failed == "v1" else "v1"
                with patch("evaluation.run.ask_ollama", side_effect=values), patch(
                        "evaluation.run.evaluate_pair", return_value=judgement((good,))) as judge:
                    results = run_evaluation(self.dataset, output=output, limit=1, max_attempts=1, judge_attempts=1)
                row = results["questions"][0]
                self.assertEqual(set(judge.call_args.args[1]), {good})
                self.assertEqual(row[failed]["status"], "generation_failed")
                self.assertNotIn("scores", row[failed])
                self.assertEqual(row[good]["status"], "ok")
                self.assertEqual(row["status"], "partial")
                self.assertIsNone(row["comparison"]["difference"])

    def test_two_failed_generations_skip_judge_and_do_not_invent_zero(self):
        with patch("evaluation.run.ask_ollama", side_effect=ValueError("API arrêtée")), patch(
                "evaluation.run.evaluate_pair") as judge:
            results = self.run_campaign(limit=1)
        judge.assert_not_called()
        row = results["questions"][0]
        self.assertEqual(row["status"], "generation_failed")
        self.assertEqual(row["judge"]["status"], "skipped")
        self.assertTrue(all("scores" not in row[v] for v in ("v1", "v2")))

    def test_empty_model_response_is_generation_failure(self):
        with patch("evaluation.run.ask_ollama", return_value="   "), patch("evaluation.run.evaluate_pair") as judge:
            results = self.run_campaign(limit=1)
        judge.assert_not_called()
        self.assertEqual(results["questions"][0]["v1"]["error_type"], "invalid_response")

    def test_judge_failure_does_not_stop_next_question_and_retries_only_failed_judge(self):
        error = EvaluationError([{"attempt": 1, "error": "Timeout", "error_type": "timeout", "raw": None}], 240)
        with patch("evaluation.run.ask_ollama", return_value="Réponse"), patch(
                "evaluation.run.evaluate_pair", side_effect=[error, judgement()]) as judge:
            results = self.run_campaign()
        self.assertEqual(judge.call_count, 2)
        self.assertEqual(results["questions"][0]["status"], "evaluation_failed")
        self.assertNotIn("scores", results["questions"][0]["v1"])
        self.assertEqual(results["questions"][1]["status"], "ok")
        with patch("evaluation.run.ask_ollama") as model, patch(
                "evaluation.run.evaluate_pair", return_value=judgement()) as judge:
            results = self.run_campaign(retry_failed=True)
        model.assert_not_called()
        self.assertEqual(judge.call_count, 1)
        self.assertEqual(results["questions"][0]["judge"]["errors"][0]["error_type"], "timeout")

    def test_completed_campaign_does_not_call_any_model_on_resume(self):
        with patch("evaluation.run.ask_ollama", return_value="Réponse"), patch(
                "evaluation.run.evaluate_pair", return_value=judgement()):
            self.run_campaign()
        with patch("evaluation.run.ask_ollama") as model, patch("evaluation.run.evaluate_pair") as judge:
            self.run_campaign()
        model.assert_not_called()
        judge.assert_not_called()

    def test_interruption_after_first_generation_keeps_it(self):
        with patch("evaluation.run.ask_ollama", side_effect=["Réponse V1 conservée", KeyboardInterrupt]):
            with self.assertRaises(KeyboardInterrupt):
                self.run_campaign(limit=1)
        with patch("evaluation.run.ask_ollama", return_value="Réponse V2") as model, patch(
                "evaluation.run.evaluate_pair", return_value=judgement()):
            results = self.run_campaign(limit=1)
        self.assertEqual(model.call_count, 1)
        self.assertEqual(results["questions"][0]["v1"]["response"], "Réponse V1 conservée")

    def test_interruption_at_judge_does_not_repeat_generations(self):
        with patch("evaluation.run.ask_ollama", return_value="Réponse"), patch(
                "evaluation.run.evaluate_pair", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_campaign(limit=1)
        with patch("evaluation.run.ask_ollama") as model, patch(
                "evaluation.run.evaluate_pair", return_value=judgement()):
            self.run_campaign(limit=1, retry_failed=True)
        model.assert_not_called()

    def test_retry_failed_never_repeats_failed_generations(self):
        with patch("evaluation.run.ask_ollama", side_effect=ValueError("Erreur")), patch("evaluation.run.evaluate_pair"):
            self.run_campaign(limit=1)
        with patch("evaluation.run.ask_ollama") as model, patch("evaluation.run.evaluate_pair") as judge:
            self.run_campaign(limit=1, retry_failed=True)
        model.assert_not_called()
        judge.assert_not_called()

    def test_one_csv_row_per_question_and_failed_scores_are_blank(self):
        error = EvaluationError([{"attempt": 1, "error": "JSON invalide", "error_type": "invalid_json"}])
        with patch("evaluation.run.ask_ollama", return_value="Réponse"), patch(
                "evaluation.run.evaluate_pair", side_effect=[error, judgement(value=0)]):
            self.run_campaign()
        with self.output.with_suffix(".csv").open(encoding="utf-8-sig", newline="") as source:
            rows = list(csv.DictReader(source))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["v1_total"], "")
        self.assertEqual(rows[1]["v1_total"], "0")
        self.assertIn("invalid_json", rows[0]["errors"])
        self.assertIn("v2_prudence", rows[0])
        saved = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(saved["summary"]["versions"]["v1"]["success"], 1)
        self.assertEqual(saved["summary"]["versions"]["v1"]["average"], 0)

    def test_incompatible_checkpoint_is_not_overwritten(self):
        with patch("evaluation.run.ask_ollama", return_value="Réponse"), patch(
                "evaluation.run.evaluate_pair", return_value=judgement()):
            self.run_campaign(limit=1)
        before = self.output.read_bytes()
        self.dataset[0]["expected"] += " Changement."
        with self.assertRaisesRegex(ValueError, "incompatible"):
            self.run_campaign()
        self.assertEqual(self.output.read_bytes(), before)

    def test_limit_can_expand_without_repeating_completed_question(self):
        with patch("evaluation.run.ask_ollama", return_value="Réponse") as model, patch(
                "evaluation.run.evaluate_pair", return_value=judgement()) as judge:
            self.run_campaign(limit=1)
            results = self.run_campaign()
        self.assertEqual(model.call_count, 4)
        self.assertEqual(judge.call_count, 2)
        self.assertEqual(len(results["questions"]), 2)

    def test_select_one_question_by_id(self):
        with patch("evaluation.run.ask_ollama", return_value="Réponse"), patch(
                "evaluation.run.evaluate_pair", return_value=judgement()) as judge:
            results = self.run_campaign(question_id=2)
        self.assertEqual([q["id"] for q in results["questions"]], [2])
        self.assertEqual(judge.call_args.args[0]["id"], 2)

    def test_failed_atomic_write_preserves_previous_json(self):
        atomic_json(self.output, {"original": True})
        with self.assertRaises(TypeError):
            atomic_json(self.output, {"invalid": object()})
        self.assertEqual(json.loads(self.output.read_text()), {"original": True})
        self.assertEqual(list(self.output.parent.glob("*.tmp")), [])

    def test_csv_locked_does_not_lose_json(self):
        with patch("evaluation.run.ask_ollama", return_value="Réponse"), patch(
                "evaluation.run.evaluate_pair", return_value=judgement()), patch(
                "evaluation.run.export_csv", side_effect=PermissionError("Excel")):
            with self.assertRaisesRegex(OSError, "JSON conservé"):
                self.run_campaign(limit=1)
        self.assertEqual(json.loads(self.output.read_text(encoding="utf-8"))["questions"][0]["status"], "ok")


class ComparisonTests(unittest.TestCase):
    def row(self, a=3, b=4):
        return {**QUESTION, "status": "ok", "v1": {**assessment(a), "status": "ok", "total": a*5},
                "v2": {**assessment(b), "status": "ok", "total": b*5}}

    def test_comparison_explains_each_criterion_and_total(self):
        result = compare_question(self.row())
        self.assertEqual(result["difference"], 5)
        self.assertEqual(result["better_version"], "v2")
        self.assertEqual(set(result["criteria_difference"]), set(CRITERIA))
        self.assertFalse(result["mixed_profile"])

    def test_equal_total_can_have_different_profiles(self):
        row = self.row(4, 4)
        row["v2"]["scores"].update(accuracy=5, clarity=3)
        result = compare_question(row)
        self.assertEqual(result["better_version"], "equal")
        self.assertTrue(result["mixed_profile"])
        self.assertIn("profils différents", result["reason"])

    def test_missing_version_is_not_treated_as_zero(self):
        row = self.row()
        row["v2"] = {"status": "generation_failed"}
        result = compare_question(row)
        self.assertIsNone(result["difference"])
        self.assertIsNone(result["better_version"])

    def test_means_use_only_valid_assessments_and_matched_pairs(self):
        rows = [self.row(), self.row(0, 5)]
        rows[1]["v2"] = {"status": "evaluation_failed"}
        result = summarize({"metadata": {"schema_version": 2, "versions": ["v1", "v2"]}, "questions": rows})
        self.assertEqual(result["versions"]["v2"]["average"], 20)
        self.assertEqual(result["versions"]["v2"]["success_rate"], .5)
        self.assertEqual(result["paired_count"], 1)
        self.assertEqual(result["paired_difference"], 5)
        self.assertIsNone(result["winner"])

    def test_no_global_winner_for_conflicting_criteria(self):
        row = self.row(3, 4)
        row["v2"]["scores"]["accuracy"] = 2
        results = {"metadata": {"schema_version": 2, "versions": ["v1", "v2"]},
                   "questions": [copy.deepcopy(row) for _ in range(5)]}
        self.assertIsNone(summarize(results)["winner"])

    def test_complete_dominant_profile_has_descriptive_advantage(self):
        result = summarize({"metadata": {"schema_version": 2, "versions": ["v1", "v2"]},
                            "questions": [self.row() for _ in range(5)]})
        self.assertEqual(result["winner"], "v2")

    def test_legacy_results_are_not_relabelled(self):
        with self.assertRaisesRegex(ValueError, "Ancien format"):
            summarize({"metadata": {}, "questions": []})
