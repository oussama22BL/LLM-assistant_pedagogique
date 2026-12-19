"""Validation du juge et signaux Python : aucune citation exacte obligatoire."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evaluation.automatic_checks import check_answer, expected_elements
from evaluation.evaluator import CRITERIA, parse_judgement, validate_assessment, evaluate_pair, EvaluationError
from evaluation_fixtures import QUESTION, assessment, judge_response


class ValidationTests(unittest.TestCase):
    def test_exactly_five_criteria_and_total_recalculated(self):
        self.assertEqual(CRITERIA, ("accuracy", "clarity", "relevance", "coherence", "prudence"))
        value = assessment()
        value["total"] = 1
        result = validate_assessment(value)
        self.assertEqual(result["total"], 20)
        self.assertTrue(result["warnings"])

    def test_all_integer_bounds_and_missing_criteria(self):
        for criterion in CRITERIA:
            for bad in (-1, 6, True, 4.0, "4", None):
                value = assessment()
                value["scores"][criterion] = bad
                with self.subTest(criterion=criterion, bad=bad), self.assertRaises(ValueError):
                    validate_assessment(value)
            value = assessment()
            del value["scores"][criterion]
            with self.assertRaises(ValueError):
                validate_assessment(value)
        self.assertEqual(validate_assessment(assessment(0))["total"], 0)
        self.assertEqual(validate_assessment(assessment(5))["total"], 25)

    def test_justification_required_for_each_score(self):
        for c in CRITERIA:
            for bad in ("", "  ", None, 2):
                value = assessment()
                value["justifications"][c] = bad
                with self.subTest(criterion=c, bad=bad), self.assertRaises(ValueError):
                    validate_assessment(value)

    def test_strengths_and_weaknesses_are_lists_not_forced_inventions(self):
        value = assessment()
        value["weaknesses"] = []
        self.assertEqual(validate_assessment(value)["weaknesses"], [])
        for field in ("strengths", "weaknesses"):
            value = assessment()
            value[field] = ["", 4]
            with self.assertRaises(ValueError):
                validate_assessment(value)

    def test_valid_pair_and_markdown_format_repair(self):
        raw = "\n```json\n" + judge_response() + "\n```\n"
        result = parse_judgement(raw, ("v1", "v2"))
        self.assertEqual(result["assessments"]["v1"]["total"], 20)
        self.assertEqual(result["assessments"]["v2"]["total"], 20)

    def test_duplicate_keys_invalid_json_and_missing_version_are_rejected(self):
        values = ["{", "[]", "null", '{"v1": {}, "v1": {}}', judge_response(("v1",))]
        for raw in values:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_judgement(raw, ("v1", "v2"))

    def test_one_available_version_does_not_create_the_other(self):
        for v in ("v1", "v2"):
            result = parse_judgement(judge_response((v,)), (v,))
            self.assertEqual(set(result["assessments"]), {v})
            self.assertEqual(result["comparison"]["better_version"], "unavailable")

    def test_no_exact_citation_is_required_for_success(self):
        raw = judge_response()
        self.assertNotIn("evidence", raw)
        with patch("evaluation.evaluator.ask_ollama", return_value=raw) as model:
            result = evaluate_pair(QUESTION, {"v1": "Première explication.", "v2": "Autre explication."})
        self.assertEqual(model.call_count, 1)
        self.assertEqual(result["assessments"]["v1"]["total"], 20)

    def test_same_request_contains_both_answers_expected_and_automatic_checks(self):
        answers = {"v1": "Réponse A", "v2": "Réponse B"}
        checks = {v: check_answer(QUESTION, a) for v, a in answers.items()}
        with patch("evaluation.evaluator.ask_ollama", return_value=judge_response()) as model:
            evaluate_pair(QUESTION, answers, checks)
        data = json.loads(model.call_args.args[0][1]["content"])
        self.assertEqual(data["answers"], answers)
        self.assertEqual(data["expected"], QUESTION["expected"])
        self.assertEqual(data["automatic_checks"], checks)
        self.assertEqual(len(data["expected_elements"]), 3)
        self.assertEqual(model.call_args.kwargs["temperature"], 0)

    def test_invalid_json_retried_without_filling_in_missing_notes(self):
        broken = json.loads(judge_response())
        del broken["v1"]["scores"]["accuracy"]
        with patch("evaluation.evaluator.ask_ollama", side_effect=[json.dumps(broken), judge_response()]) as model, patch(
                "evaluation.evaluator.time.sleep"), self.assertLogs("evaluation.evaluator", level="WARNING"):
            result = evaluate_pair(QUESTION, {"v1": "Réponse A", "v2": "Réponse B"}, max_attempts=2)
        self.assertEqual(model.call_count, 2)
        self.assertEqual(result["attempt_count"], 2)
        self.assertEqual(result["errors"][0]["error_type"], "invalid_json")

    def test_no_available_answer_is_rejected_before_network(self):
        with patch("evaluation.evaluator.ask_ollama") as model:
            with self.assertRaises(ValueError):
                evaluate_pair(QUESTION, {})
            with self.assertRaises(ValueError):
                evaluate_pair(QUESTION, {"v1": ""})
        model.assert_not_called()


class AutomaticCheckTests(unittest.TestCase):
    def test_invalid_format_and_service_errors_are_not_eligible(self):
        for value in (None, 42, "", "   ", "Timeout Ollama (lecture)", "Erreur HTTP reçue : 503"):
            with self.subTest(value=value):
                self.assertFalse(check_answer(QUESTION, value)["eligible"])
        self.assertFalse(check_answer({**QUESTION, "min_length": 50}, "Trop court.")["eligible"])

    def test_exercise_only_in_explanation_is_a_signal_not_an_automatic_grade(self):
        checks = check_answer(QUESTION, "Exercice : déclarez trois variables.")
        self.assertTrue(checks["eligible"])
        signal = next(s for s in checks["signals"] if s["code"] == "exercise_in_explanation")
        self.assertFalse(signal["explanation_markers_observed"])
        self.assertNotIn("scores", checks)

    def test_exercise_heading_with_explanation_is_distinguished(self):
        checks = check_answer(QUESTION, "Exercice : les types. Un entier est un nombre sans fraction.")
        signal = next(s for s in checks["signals"] if s["code"] == "exercise_in_explanation")
        self.assertTrue(signal["explanation_markers_observed"])

    def test_expected_omissions_are_reported_as_lexical_signals(self):
        checks = check_answer(QUESTION, "int et str sont deux types.")
        missing = [p for p in checks["expected_coverage"] if p["signal"] == "not_observed"]
        self.assertTrue(any("concaténation" in p["element"] for p in missing))
        self.assertIn("ni preuve de vérité", checks["limitations"])

    def test_keyword_presence_cannot_prove_technical_correctness(self):
        checks = check_answer(QUESTION, "int str addition concaténation : tout est identique.")
        self.assertTrue(checks["eligible"])
        self.assertNotIn("accuracy", checks)
        self.assertTrue(checks["expected_coverage"])

    def test_expected_segmentation_preserves_python_commas_and_french_apostrophes(self):
        q = {**QUESTION, "expected": "Illustrer f(1, 2), expliquer l'appel; comparer 'a,b' et 'c'."}
        self.assertEqual(len(expected_elements(q)), 3)
        q["expected_elements"] = ["Premier point explicite", "Second point"]
        self.assertEqual(expected_elements(q), q["expected_elements"])

    def test_python_syntax_and_literal_examples_without_execution(self):
        answer = "```python\nx = 3 + 3\ny = 'a' + 'b'\n```"
        checks = check_answer(QUESTION, answer)
        self.assertTrue(checks["python_syntax"][0]["valid"])
        self.assertTrue(checks["literal_examples"]["numeric_addition"])
        self.assertTrue(checks["literal_examples"]["string_concatenation"])
        invalid = check_answer(QUESTION, "```python\nfor x in:\n```")
        self.assertFalse(invalid["python_syntax"][0]["valid"])
        self.assertTrue(invalid["eligible"])  # Fragment possible, à interpréter par le juge.

    def test_analyzed_code_is_never_executed(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "must_not_exist"
            code = f"from pathlib import Path\nPath({str(target)!r}).write_text('interdit')"
            checks = check_answer(QUESTION, "```python\n" + code + "\n```")
            self.assertTrue(checks["python_syntax"][0]["valid"])
            self.assertFalse(target.exists())

    def test_other_modes_are_checked_as_complementary_signals(self):
        cases = [("Donner un exemple", "Une définition seule.", "example_not_observed"),
                 ("Proposer un exercice", "Exercice : faire une boucle.\nSolution : voici tout.", "possible_solution"),
                 ("Corriger", "Bonjour.", "correction_not_observed")]
        for mode, text, expected in cases:
            with self.subTest(mode=mode):
                checks = check_answer({**QUESTION, "mode": mode}, text)
                self.assertIn(expected, [s["code"] for s in checks["signals"]])
