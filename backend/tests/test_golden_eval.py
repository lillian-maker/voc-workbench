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
