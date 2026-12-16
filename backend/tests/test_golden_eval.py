"""Gold-set evaluation harness (A7): loading both vendored gold formats and scoring stored predictions."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.nlp.golden_eval import (
    MISSING,
    GoldItem,
    Prediction,
    agreement_kappa,
    evaluate,
    load_gold,
    main,
    stored_predictor,
)

GOLD_DIR = PROJECT_ROOT / "vendor" / "ai-nlp-voc" / "research" / "03-数据资产"
CONSENSUS = GOLD_DIR / "golden_set_500_consensus.jsonl"
HUMAN = GOLD_DIR / "golden_set_human149.jsonl"


def _row(rid, sentiment, nps, gold_tags, **pred):
    row = {
        "review_id": rid,
        "text": "t",
        "language": "en",
        "golden_overall_sentiment": sentiment,
        "golden_proxy_nps": nps,
        "golden_labels": gold_tags,
    }
    row.update(pred)
    return row


class GoldEvalUnitTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _write(self, rows) -> Path:
        path = Path(self.tmp.name) / "gold.jsonl"
        path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        return path

    def test_loads_dict_and_plain_string_tag_lists(self) -> None:
        path = self._write(
            [
                _row("a", "positive", "promoter", [{"tag_id": "TAG_A"}, {"tag_id": None}]),
                _row("b", "negative", "detractor", ["TAG_B", "TAG_C"]),
                _row("c", None, None, []),
            ]
        )
        items = load_gold(path, tags_trusted=True)
        self.assertEqual([i.tags for i in items], [frozenset({"TAG_A"}), frozenset({"TAG_B", "TAG_C"}), frozenset()])
        untrusted = load_gold(path, tags_trusted=False)
        self.assertTrue(all(i.tags is None for i in untrusted))

    def test_untrusted_tags_score_only_sentiment_and_nps(self) -> None:
        path = self._write(
            [
                _row("a", "positive", "promoter", [], m_pred=[{"tag_id": "X"}], m_overall_sentiment="positive", m_proxy_nps="promoter"),
                _row("b", "negative", "detractor", [], m_pred=[], m_overall_sentiment="negative", m_proxy_nps="passive"),
            ]
        )
        report = evaluate(load_gold(path, tags_trusted=False), stored_predictor(path, "m"))
        self.assertNotIn("tags", report)
        self.assertEqual(report["sentiment"]["hit_rate"], 1.0)
        self.assertEqual(report["nps_class"]["hit_rate"], 0.5)

    def test_missing_prediction_counts_as_a_miss(self) -> None:
        path = self._write(
            [
                _row("a", "positive", "promoter", ["T1"], m_pred=["T1"], m_overall_sentiment="positive", m_proxy_nps="promoter"),
                _row("b", "negative", "detractor", ["T2"]),  # model returned nothing for this row
            ]
        )
        report = evaluate(load_gold(path, tags_trusted=True), stored_predictor(path, "m"))
        self.assertEqual(report["items"], 2)
        self.assertEqual(report["predicted"], 1)
        self.assertEqual(report["sentiment"]["n"], 2)
        self.assertEqual(report["sentiment"]["hit_rate"], 0.5)
        self.assertEqual(report["sentiment"]["missing_predictions"], 1)
        self.assertFalse(report["sentiment"]["passed"])
        self.assertEqual(report["tags"]["n"], 1)

    def test_rows_without_gold_judgement_are_not_scored(self) -> None:
        items = [
            GoldItem("a", "", "en", None, None, None),
            GoldItem("b", "", "en", "positive", None, None),
        ]
        report = evaluate(items, lambda _i: Prediction("positive", "promoter"))
        self.assertEqual(report["sentiment"]["n"], 1)
        self.assertNotIn("nps_class", report)

    def test_tag_micro_scores_and_wilson_support(self) -> None:
        items = [GoldItem(str(n), "", "en", "positive", None, frozenset({"T1"})) for n in range(10)]
        preds = {str(n): frozenset({"T1"}) if n < 9 else frozenset({"T2"}) for n in range(10)}
        report = evaluate(items, lambda i: Prediction("positive", None, preds[i.item_id]), min_tag_support=5)
        tags = report["tags"]
        self.assertEqual(tags["micro_precision"], 0.9)
        self.assertEqual(tags["micro_recall"], 0.9)
        self.assertEqual(tags["exact_match"], 0.9)
        self.assertEqual(set(tags["per_tag"]), {"T1"})  # T2 has support 1, below the floor
        self.assertEqual(tags["per_tag"]["T1"]["precision"], 1.0)
        self.assertAlmostEqual(tags["per_tag"]["T1"]["precision_wilson_lower_95"], 0.7009, places=3)
        self.assertEqual(tags["tags_passing_wilson"], 1)

    def test_sentiment_gate_fails_on_low_kappa_and_wilson(self) -> None:
        items = [GoldItem(str(n), "", "en", "positive" if n % 2 else "negative", None, None) for n in range(20)]
        report = evaluate(items, lambda _i: Prediction("positive", None))
        self.assertEqual(report["sentiment"]["hit_rate"], 0.5)
        self.assertEqual(report["sentiment"]["kappa"], 0.0)
        self.assertFalse(report["sentiment"]["passed"])
        self.assertEqual(len(report["sentiment"]["failure_reasons"]), 3)

    def test_agreement_kappa(self) -> None:
        self.assertEqual(agreement_kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]), 1.0)
        self.assertEqual(agreement_kappa(["a", "a", "b", "b"], ["a", "b", "a", "b"]), 0.0)

    def test_cli_writes_report_file(self) -> None:
        path = self._write([_row("a", "positive", "promoter", [], m_pred=[], m_overall_sentiment="positive", m_proxy_nps="promoter")])
        out = Path(self.tmp.name) / "report.json"
        import io
        from contextlib import redirect_stdout

        with redirect_stdout(io.StringIO()):
            main([str(path), "--prefix", "m", "--out", str(out)])
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["sentiment"]["hit_rate"], 1.0)
        self.assertEqual(MISSING, "__missing__")


class OpenAIPredictorAdapterTest(unittest.TestCase):
    """A7-①: OpenAI-compatible adapter (DeepSeek/Kimi), 60-theme prompt, error/timeout/budget breaker."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _ok_resp(self, sentiment: str, nps: str, themes: list, prompt_tok: int = 500, comp_tok: int = 80):
        body = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"overall_sentiment": sentiment, "proxy_nps": nps, "theme_ids": themes}
                        )
                    }
                }
            ],
            "usage": {"prompt_tokens": prompt_tok, "completion_tokens": comp_tok},
        }
        return 200, json.dumps(body).encode("utf-8")

    def test_60_theme_prompt_and_closed_set_filtering(self) -> None:
        from backend.nlp.openai_predictor import (
            OpenAICompatiblePredictor,
            build_60_theme_system_prompt,
        )

        prompt, valid_ids = build_60_theme_system_prompt()
        self.assertEqual(len(valid_ids), 60)
        self.assertIn("THM-PQ-01", prompt)
        self.assertIn("电气与过热安全隐患", prompt)

        seen_requests = []

        def mock_transport(url, headers, body, timeout_s):
            seen_requests.append((url, dict(headers), json.loads(body.decode("utf-8")), timeout_s))
            return self._ok_resp("negative", "detractor", ["THM-PQ-01", "HALLUCINATED_TAG", "THM-PQ-10"])

        adapter = OpenAICompatiblePredictor.from_env(
            "deepseek",
            env={"DEEPSEEK_API_KEY": "sk-test-env-only"},
            transport=mock_transport,
        )
        items = [GoldItem("r1", "Cable overheated and leaked.", "en", "negative", "detractor", frozenset({"THM-PQ-01", "THM-PQ-10"}))]
        report = evaluate(items, adapter, min_tag_support=1)
        self.assertEqual(report["sentiment"]["hit_rate"], 1.0)
        self.assertEqual(report["nps_class"]["hit_rate"], 1.0)
        self.assertEqual(report["tags"]["exact_match"], 1.0)
        self.assertEqual(seen_requests[0][0], "https://api.deepseek.com/v1/chat/completions")
        self.assertEqual(seen_requests[0][2]["model"], "deepseek-chat")
        # Ensure API key never appears in adapter stats
        self.assertNotIn("sk-test-env-only", json.dumps(adapter.stats_dict()))

    def test_kimi_preset_and_missing_env_key_rejected(self) -> None:
        from backend.nlp.openai_predictor import MissingApiKeyError, OpenAICompatiblePredictor

        with self.assertRaises(MissingApiKeyError):
            OpenAICompatiblePredictor.from_env("kimi", env={})

        urls = []

        def mock_transport(url, headers, body, timeout_s):
            urls.append((url, json.loads(body.decode("utf-8"))["model"]))
            return self._ok_resp("positive", "promoter", ["THM-UD-08"])

        adapter = OpenAICompatiblePredictor.from_env(
            "kimi",
            env={"MOONSHOT_API_KEY": "sk-kimi-mock"},
            transport=mock_transport,
        )
        pred = adapter(GoldItem("r1", "Compact and easy to carry.", "en", "positive", "promoter", frozenset({"THM-UD-08"})))
        self.assertEqual(pred.sentiment, "positive")
        self.assertEqual(urls, [("https://api.moonshot.cn/v1/chat/completions", "moonshot-v1-8k")])

    def test_failed_call_and_timeout_count_as_miss_without_shrinking_denominator(self) -> None:
        import socket
        from backend.nlp.openai_predictor import OpenAICompatiblePredictor

        calls = {"n": 0}

        def flaky_transport(url, headers, body, timeout_s):
            calls["n"] += 1
            if calls["n"] == 1:
                return self._ok_resp("positive", "promoter", ["THM-UD-08"])
            if calls["n"] == 2:
                return 502, b"bad gateway"
            if calls["n"] == 3:
                raise socket.timeout("read timed out")
            return 200, b"not-valid-json"

        adapter = OpenAICompatiblePredictor.from_env(
            "deepseek",
            env={"DEEPSEEK_API_KEY": "sk-mock"},
            timeout_s=5.0,
            transport=flaky_transport,
        )
        items = [
            GoldItem(f"r{i}", f"review {i}", "en", "positive", "promoter", frozenset({"THM-UD-08"}))
            for i in range(4)
        ]
        report = evaluate(items, adapter)
        self.assertEqual(report["items"], 4)
        self.assertEqual(report["predicted"], 1)
        self.assertEqual(report["sentiment"]["n"], 4)
        self.assertEqual(report["sentiment"]["hit_rate"], 0.25)
        self.assertEqual(report["sentiment"]["missing_predictions"], 3)
        self.assertFalse(report["sentiment"]["passed"])
        stats = adapter.stats_dict()
        self.assertEqual(stats["succeeded_calls"], 1)
        self.assertEqual(stats["failed_calls"], 3)
        self.assertEqual(stats["timeout_calls"], 1)

    def test_budget_circuit_breaker_stops_further_calls_and_supports_raise_mode(self) -> None:
        from backend.nlp.openai_predictor import EvalBudgetExceededError, OpenAICompatiblePredictor

        calls = {"n": 0}

        def pricey_transport(url, headers, body, timeout_s):
            calls["n"] += 1
            # 1_000_000 prompt tokens at $0.27/1M = $0.27 per call
            return self._ok_resp("positive", "promoter", ["THM-UD-08"], prompt_tok=1_000_000, comp_tok=0)

        adapter = OpenAICompatiblePredictor.from_env(
            "deepseek",
            env={"DEEPSEEK_API_KEY": "sk-mock"},
            max_budget_usd=0.50,
            transport=pricey_transport,
        )
        items = [
            GoldItem(f"r{i}", f"review {i}", "en", "positive", "promoter", frozenset({"THM-UD-08"}))
            for i in range(5)
        ]
        report = evaluate(items, adapter)
        # Call 1 -> $0.27 (< $0.50); Call 2 -> $0.54 (>= $0.50, trips breaker); Calls 3..5 skipped!
        self.assertEqual(calls["n"], 2)
        self.assertEqual(report["predicted"], 2)
        self.assertEqual(report["sentiment"]["n"], 5)
        self.assertEqual(report["sentiment"]["missing_predictions"], 3)
        stats = adapter.stats_dict()
        self.assertTrue(stats["budget_tripped"])
        self.assertEqual(stats["budget_skipped_calls"], 3)

        # Raise mode raises explicitly once cap is hit
        calls["n"] = 0
        strict = OpenAICompatiblePredictor.from_env(
            "deepseek",
            env={"DEEPSEEK_API_KEY": "sk-mock"},
            max_budget_usd=0.20,
            on_budget_exceeded="raise",
            transport=pricey_transport,
        )
        strict(items[0])  # spends $0.27 >= $0.20
        with self.assertRaises(EvalBudgetExceededError):
            strict(items[1])
        self.assertEqual(calls["n"], 1)

    def test_cli_live_provider_integration_with_mocked_transport(self) -> None:
        import io
        import os
        from contextlib import redirect_stdout
        from unittest import mock

        path = Path(self.tmp.name) / "gold60.jsonl"
        path.write_text(
            json.dumps(
                _row("r1", "negative", "detractor", ["THM-PQ-01"]),
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        out = Path(self.tmp.name) / "live_report.json"

        def mock_transport(url, headers, body, timeout_s):
            return self._ok_resp("negative", "detractor", ["THM-PQ-01"])

        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-cli-mock"}, clear=False):
            with mock.patch("backend.nlp.openai_predictor.stdlib_http_transport", side_effect=mock_transport):
                with redirect_stdout(io.StringIO()):
                    main([str(path), "--provider", "deepseek", "--tags-trusted", "--max-budget-usd", "1.0", "--out", str(out)])

        saved = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(saved["sentiment"]["hit_rate"], 1.0)
        self.assertEqual(saved["adapter_stats"]["provider"], "deepseek")
        self.assertEqual(saved["adapter_stats"]["succeeded_calls"], 1)
        self.assertNotIn("sk-cli-mock", out.read_text(encoding="utf-8"))


@unittest.skipUnless(CONSENSUS.exists() and HUMAN.exists(), "vendored gold sets not present")
class VendoredGoldBaselineTest(unittest.TestCase):
    """Pins the baseline recorded in docs/engineering/A7_金标基线.md."""

    def test_consensus_set_shape(self) -> None:
        items = load_gold(CONSENSUS, tags_trusted=False)
        self.assertEqual(len(items), 435)
        raw = load_gold(CONSENSUS, tags_trusted=True)
        self.assertEqual(sum(1 for i in raw if not i.tags), 382)

    def test_human_set_kimi_baseline(self) -> None:
        items = load_gold(HUMAN, tags_trusted=True)
        self.assertEqual(len(items), 125)
        report = evaluate(items, stored_predictor(HUMAN, "kimi"))
        self.assertEqual(report["predicted"], 123)
        self.assertEqual(report["sentiment"]["hit_rate"], 0.872)
        self.assertEqual(report["nps_class"]["hit_rate"], 0.84)
        self.assertFalse(report["sentiment"]["passed"])
        self.assertLess(report["tags"]["micro_f1"], 0.1)

    def test_human_set_llm_rows_match_gold(self) -> None:
        # The stored "llm" predictions were the starting point for this gold set, so they are not an independent baseline.
        report = evaluate(load_gold(HUMAN, tags_trusted=True), stored_predictor(HUMAN, "llm"))
        self.assertEqual(report["sentiment"]["hit_rate"], 1.0)
        self.assertGreater(report["tags"]["micro_f1"], 0.95)


if __name__ == "__main__":
    unittest.main()
