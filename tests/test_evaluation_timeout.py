"""Transport Ollama et mesures du juge ; les appels réseau sont remplacés."""
import unittest
from unittest.mock import patch

import requests
from config.settings import OLLAMA_TIMEOUT, EVALUATOR_TIMEOUT, EVALUATOR_MAX_TOKENS
from evaluation.evaluator import EvaluationError, evaluate_pair
from utils.llm import ask_ollama, OllamaTimeoutError
from evaluation_fixtures import QUESTION, judge_response


class TimeoutTests(unittest.TestCase):
    def test_tutor_parameters_remain_unchanged_and_judge_timeout_is_separate(self):
        with patch("utils.llm.requests.Session.post") as post:
            post.return_value.status_code = 200
            post.return_value.json.return_value = {"message": {"content": "Réponse"}}
            ask_ollama([])
            payload = post.call_args.kwargs
            self.assertEqual(payload["timeout"], OLLAMA_TIMEOUT)
            self.assertEqual(payload["json"]["options"], {"temperature": .2, "num_ctx": 4096, "num_predict": 500})
            self.assertFalse(payload["json"]["stream"])
            self.assertNotIn("format", payload["json"])
            ask_ollama([], timeout=240)
            self.assertEqual(post.call_args.kwargs["timeout"], 240)

    def test_timeout_kind_and_phase_are_identifiable(self):
        for error, phase in ((requests.ReadTimeout(), "lecture"), (requests.ConnectTimeout(), "connexion")):
            with patch("utils.llm.requests.Session.post", side_effect=error):
                with self.assertRaises(OllamaTimeoutError) as caught:
                    ask_ollama([], timeout=240)
            self.assertEqual(caught.exception.kind, "timeout")
            self.assertEqual(caught.exception.phase, phase)

    def test_real_metrics_can_be_recorded_without_changing_text_return(self):
        metrics = {}
        with patch("utils.llm.requests.Session.post") as post:
            post.return_value.status_code = 200
            post.return_value.json.return_value = {"message": {"content": "Réponse"},
                                                   "eval_count": 400, "done_reason": "stop"}
            self.assertEqual(ask_ollama([], response_info=metrics), "Réponse")
        self.assertEqual(metrics["eval_count"], 400)

    def test_paired_judge_uses_its_limits_and_logs_duration(self):
        def model(messages, **kwargs):
            self.assertEqual(kwargs["timeout"], EVALUATOR_TIMEOUT)
            self.assertEqual(kwargs["max_tokens"], EVALUATOR_MAX_TOKENS)
            self.assertEqual(set(kwargs["response_format"]["properties"]), {"v1", "v2", "comparison"})
            kwargs["response_info"]["eval_count"] = 400
            return judge_response()
        with patch("evaluation.evaluator.ask_ollama", side_effect=model), self.assertLogs(
                "evaluation.evaluator", level="INFO") as log:
            result = evaluate_pair(QUESTION, {"v1": "Réponse A", "v2": "Réponse B"})
        self.assertGreaterEqual(result["duration_seconds"], 0)
        self.assertEqual(result["ollama_metrics"]["eval_count"], 400)
        self.assertTrue(any("durée=" in message for message in log.output))

    def test_timeouts_are_bounded_and_do_not_create_scores(self):
        error = OllamaTimeoutError("llama3.2:3b", 240, "lecture")
        with patch("evaluation.evaluator.ask_ollama", side_effect=error) as model, patch(
                "evaluation.evaluator.time.sleep"), self.assertLogs("evaluation.evaluator", level="WARNING"):
            with self.assertRaises(EvaluationError) as caught:
                evaluate_pair(QUESTION, {"v1": "Réponse A", "v2": "Réponse B"})
        self.assertEqual(model.call_count, 2)
        self.assertEqual(len(caught.exception.attempts), 2)
        self.assertTrue(all(e["error_type"] == "timeout" for e in caught.exception.attempts))
        self.assertTrue(all("scores" not in e for e in caught.exception.attempts))

    def test_api_error_and_truncated_json_are_preserved(self):
        for truncated in (False, True):
            def model(messages, **kwargs):
                if truncated:
                    kwargs["response_info"]["done_reason"] = "length"
                    return judge_response()
                raise ValueError("Ollama indisponible")
            with patch("evaluation.evaluator.ask_ollama", side_effect=model), self.assertLogs(
                    "evaluation.evaluator", level="WARNING"):
                with self.assertRaises(EvaluationError) as caught:
                    evaluate_pair(QUESTION, {"v1": "Réponse A"}, max_attempts=1)
            attempt = caught.exception.attempts[0]
            self.assertEqual(attempt["error_type"], "invalid_json" if truncated else "api_error")
            self.assertIn("tronqué" if truncated else "indisponible", attempt["error"])

    def test_zero_or_excessive_retry_count_is_rejected(self):
        for attempts in (0, 4):
            with self.assertRaises(ValueError):
                evaluate_pair(QUESTION, {"v1": "Réponse"}, max_attempts=attempts)
