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
    DEFAULT_MIN_TAG_SUPPORT,
    MISSING,
    GoldItem,
    GoldValidationError,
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
        report = evaluate(load_gold(path, tags_trusted=True), stored_predictor(path, "m"), min_tag_support=1)
        self.assertEqual(report["items"], 2)
        self.assertEqual(report["predicted"], 1)
        self.assertEqual(report["coverage"], 0.5)
        self.assertEqual(report["sentiment"]["n"], 2)
        self.assertEqual(report["sentiment"]["hit_rate"], 0.5)
        self.assertEqual(report["sentiment"]["missing_predictions"], 1)
        self.assertFalse(report["sentiment"]["passed"])
        # §3.1: theme layer keeps ALL gold-tagged rows in denominator (no shrinkage on failed calls)
        self.assertEqual(report["tags"]["n"], 2)
        self.assertEqual(report["tags"]["missing_predictions"], 1)
        self.assertEqual(report["tags"]["micro_recall"], 0.5)
        self.assertEqual(report["tags"]["exact_match"], 0.5)
        self.assertEqual(report["tags"]["per_tag"]["T2"]["gate_status"], "failed_zero_prediction")
        self.assertFalse(report["tags"]["passed"])
        self.assertFalse(report["passed"])

    def test_246_row_contract_recalculation_never_inflates_theme_recall(self) -> None:
        """§3.1 exact arithmetic check: 246 rows (3x82), 67 correct + 15 failed calls per class."""
        classes = [
            ("positive", "promoter", "THM-UD-08"),
            ("neutral", "passive", "THM-VP-01"),
            ("negative", "detractor", "THM-PQ-10"),
        ]
        items = []
        preds = {}
        idx = 0
        for sent, nps, tid in classes:
            for k in range(82):
                rid = f"r_{idx:03d}"
                items.append(
                    GoldItem(
                        rid,
                        f"review {rid}",
                        "en",
                        sent,
                        nps,
                        frozenset({tid}),
                        first_theme=tid,
                        annotator_a=tid,
                        annotator_b=tid,
                    )
                )
                if k < 67:
                    preds[rid] = Prediction(sent, nps, frozenset({tid}), first_theme=tid)
                else:
                    preds[rid] = Prediction(None, None, frozenset(), first_theme=None)
                idx += 1

        report = evaluate(items, lambda it: preds[it.item_id], min_tag_support=30)
        self.assertEqual(report["items"], 246)
        self.assertEqual(report["predicted"], 201)
        self.assertAlmostEqual(report["sentiment"]["hit_rate"], 0.8171, places=4)
        self.assertEqual(report["tags"]["n"], 246)
        self.assertEqual(report["tags"]["missing_predictions"], 45)
        # True recall is 201/246 = 0.8171, NEVER inflated to 1.0
        self.assertAlmostEqual(report["tags"]["micro_recall"], 0.8171, places=4)
        self.assertAlmostEqual(report["first_theme"]["hit_rate"], 0.8171, places=4)
        self.assertFalse(report["passed"])  # coverage 201/246 = 0.8171 < 0.90

    def test_zero_prediction_required_themes_fail_and_low_support_marked_unverified(self) -> None:
        self.assertEqual(DEFAULT_MIN_TAG_SUPPORT, 30)
        items = [GoldItem(f"a_{i}", "", "en", "negative", "detractor", frozenset({"THM-PQ-01"})) for i in range(35)]
        items += [GoldItem(f"b_{i}", "", "en", "positive", "promoter", frozenset({"THM-UD-08"})) for i in range(35)]
        items += [GoldItem(f"c_{i}", "", "en", "neutral", "passive", frozenset({"THM-VP-02"})) for i in range(6)]

        # Model predicts THM-PQ-01 accurately, completely misses THM-UD-08 (0 predictions!), and predicts 6 of THM-VP-02
        def pred(it: GoldItem) -> Prediction:
            if "THM-PQ-01" in (it.tags or ()):
                return Prediction("negative", "detractor", frozenset({"THM-PQ-01"}), first_theme="THM-PQ-01")
            if "THM-VP-02" in (it.tags or ()):
                return Prediction("neutral", "passive", frozenset({"THM-VP-02"}), first_theme="THM-VP-02")
            return Prediction("positive", "promoter", frozenset(), first_theme=None)

        report = evaluate(items, pred, min_tag_support=30, required_themes=["THM-PQ-01", "THM-UD-08"])
        tags = report["tags"]
        self.assertEqual(tags["per_tag"]["THM-PQ-01"]["gate_status"], "passed")
        self.assertEqual(tags["per_tag"]["THM-UD-08"]["gate_status"], "failed_zero_prediction")
        self.assertIn("THM-UD-08", tags["failed_tags"])
        # Under-supported theme stays visible as `unverified` instead of vanishing
        self.assertEqual(tags["per_tag"]["THM-VP-02"]["gate_status"], "unverified")
        self.assertIn("THM-VP-02", tags["unverified_tags"])
        self.assertFalse(tags["passed"])
        self.assertFalse(report["passed"])

    def test_prd_three_layer_gate_measures_first_theme_and_dual_annotator_kappa(self) -> None:
        # 1) Gold missing first_theme / dual annotators -> prd_three_layer_gate CANNOT claim PASS
        no_prd_items = [
            GoldItem(f"s_{i}", "", "en", "positive", "promoter", frozenset({"THM-UD-08"}))
            for i in range(32)
        ]
        r_incomplete = evaluate(
            no_prd_items,
            lambda _i: Prediction("positive", "promoter", frozenset({"THM-UD-08"}), first_theme="THM-UD-08"),
            require_prd_three_layer=True,
        )
        self.assertEqual(r_incomplete["prd_three_layer_gate"]["status"], "incomplete_gold_schema")
        self.assertFalse(r_incomplete["prd_three_layer_gate"]["passed"])
        self.assertFalse(r_incomplete["passed"])

        # 2) Full PRD 8.1 gold schema (4 themes x 32 = 128 rows, high annotator agreement & primary hit rate)
        themes = ("THM-PQ-01", "THM-LP-03", "THM-UD-08", "THM-CS-01")
        full_items = []
        preds = {}
        idx = 0
        for t_idx, tid in enumerate(themes):
            for k in range(32):
                rid = f"p_{idx:03d}"
                # Pre-adjudication annotators agree on 30/32 rows -> kappa >> 0.61
                ann_b = tid if k < 30 else themes[(t_idx + 1) % len(themes)]
                full_items.append(
                    GoldItem(
                        rid,
                        f"text {rid}",
                        "en",
                        "negative" if t_idx != 2 else "positive",
                        "detractor" if t_idx != 2 else "promoter",
                        frozenset({tid}),
                        first_theme=tid,
                        annotator_a=tid,
                        annotator_b=ann_b,
                    )
                )
                # Model hits 30/32 per theme -> Wilson lower ~0.799 >= 0.70, primary hit rate 93.75% >= 80%
                pred_tid = tid if k < 30 else themes[(t_idx + 1) % len(themes)]
                preds[rid] = Prediction(
                    "negative" if t_idx != 2 else "positive",
                    "detractor" if t_idx != 2 else "promoter",
                    frozenset({pred_tid}),
                    first_theme=pred_tid,
                )
                idx += 1

        r_pass = evaluate(
            full_items,
            lambda it: preds[it.item_id],
            min_tag_support=30,
            required_themes=themes,
            require_prd_three_layer=True,
        )
        self.assertTrue(r_pass["first_theme"]["passed"])
        self.assertFalse(r_pass["first_theme"]["vetoed"])
        self.assertGreaterEqual(r_pass["first_theme"]["hit_rate"], 0.90)
        self.assertTrue(r_pass["inter_annotator"]["passed"])
        self.assertEqual(r_pass["inter_annotator"]["missing_annotators"], 0)
        self.assertGreaterEqual(r_pass["inter_annotator"]["kappa"], 0.85)
        self.assertTrue(r_pass["tags"]["passed"])
        self.assertEqual(r_pass["tags"]["tags_with_support"], 4)
        self.assertEqual(r_pass["prd_three_layer_gate"]["status"], "passed")
        self.assertTrue(r_pass["prd_three_layer_gate"]["passed"])
        self.assertTrue(r_pass["passed"])
        self.assertEqual(len(r_pass["l1_domain_summary"]), 6)

        # 3) Primary theme hit rate < 0.60 triggers explicit veto
        r_veto = evaluate(
            full_items,
            lambda _it: Prediction("negative", "detractor", frozenset({"THM-PQ-01"}), first_theme="THM-PQ-01"),
            min_tag_support=30,
            require_prd_three_layer=True,
        )
        self.assertTrue(r_veto["first_theme"]["vetoed"])
        self.assertFalse(r_veto["prd_three_layer_gate"]["passed"])
        self.assertFalse(r_veto["passed"])

    def test_input_validation_and_cli_exit_codes_and_out_parent_creation(self) -> None:
        import io
        from contextlib import redirect_stderr, redirect_stdout

        # Empty file rejected
        empty = Path(self.tmp.name) / "empty.jsonl"
        empty.write_text("\n\n", encoding="utf-8")
        with self.assertRaises(GoldValidationError):
            load_gold(empty, tags_trusted=True)
        with redirect_stderr(io.StringIO()):
            self.assertEqual(main([str(empty)]), 2)

        # Duplicate review_id rejected
        dup = self._write([
            _row("dup_1", "positive", "promoter", ["THM-UD-08"]),
            _row("dup_1", "negative", "detractor", ["THM-PQ-01"]),
        ])
        with self.assertRaises(GoldValidationError):
            load_gold(dup, tags_trusted=True)

        # Invalid sentiment/NPS enum rejected
        bad_enum = self._write([_row("e1", "angry", "detractor", ["THM-PQ-01"])])
        with self.assertRaises(GoldValidationError):
            load_gold(bad_enum, tags_trusted=True)

        # Out-of-catalog tag rejected under validate_closed_set=True
        bad_tag = self._write([_row("c1", "negative", "detractor", ["TAG_OLD_MUMMY"])])
        with self.assertRaises(GoldValidationError):
            load_gold(bad_tag, tags_trusted=True, validate_closed_set=True)

        # All-failed predictions and zero-theme predictions return non-zero CLI exit code 1
        all_fail = self._write([_row("f1", "negative", "detractor", ["THM-PQ-01"])])
        nested_out = Path(self.tmp.name) / "nested" / "artifacts" / "fail_report.json"
        with redirect_stdout(io.StringIO()):
            rc_fail = main([str(all_fail), "--prefix", "m", "--tags-trusted", "--out", str(nested_out)])
        self.assertEqual(rc_fail, 1)
        self.assertTrue(nested_out.exists())
        saved = json.loads(nested_out.read_text(encoding="utf-8"))
        self.assertFalse(saved["passed"])

        # Zero theme predictions returned when gold expects themes -> fails explicitly
        zero_pred = self._write([
            _row("z1", "negative", "detractor", ["THM-PQ-01"], m_pred=[], m_overall_sentiment="negative", m_proxy_nps="detractor"),
        ])
        with redirect_stdout(io.StringIO()):
            rc_zero = main([str(zero_pred), "--prefix", "m", "--tags-trusted", "--min-tag-support", "1"])
        self.assertEqual(rc_zero, 1)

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
        self.assertEqual(tags["per_tag"]["T1"]["gate_status"], "passed")
        self.assertEqual(tags["per_tag"]["T2"]["gate_status"], "unverified")
        self.assertEqual(tags["per_tag"]["T1"]["precision"], 1.0)
        self.assertAlmostEqual(tags["per_tag"]["T1"]["precision_wilson_lower_95"], 0.7009, places=3)
        self.assertEqual(tags["tags_passing_wilson"], 1)
        self.assertTrue(tags["passed"])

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
        out = Path(self.tmp.name) / "sub" / "report.json"
        import io
        from contextlib import redirect_stdout

        with redirect_stdout(io.StringIO()):
            rc = main([str(path), "--prefix", "m", "--out", str(out)])
        # Single-row sentiment Wilson lower bound < 0.70 -> non-zero exit code
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["sentiment"]["hit_rate"], 1.0)
        self.assertEqual(MISSING, "__missing__")

    def test_adversarial_high_gold_under_recall_cannot_slip_into_unverified(self) -> None:
        """Vector 5: gold_c >= min_support (35) but 0 < pred_c (3) < 30 MUST fail, not slip into unverified."""
        items = [GoldItem(f"hi_{i}", "battery dies fast", "en", "negative", "detractor", frozenset({"THM-PQ-07"})) for i in range(35)]
        items += [GoldItem(f"ok_{i}", "overheat smoke", "en", "negative", "detractor", frozenset({"THM-PQ-01"})) for i in range(35)]

        def pred(it: GoldItem) -> Prediction:
            if "THM-PQ-01" in (it.tags or ()):
                return Prediction("negative", "detractor", frozenset({"THM-PQ-01"}), first_theme="THM-PQ-01")
            idx = int(it.item_id.split("_")[1])
            if idx < 3:
                return Prediction("negative", "detractor", frozenset({"THM-PQ-07"}), first_theme="THM-PQ-07")
            return Prediction("negative", "detractor", frozenset({"THM-PQ-01"}), first_theme="THM-PQ-01")

        report = evaluate(items, pred, min_tag_support=30)
        pq07 = report["tags"]["per_tag"]["THM-PQ-07"]
        self.assertEqual(pq07["gold"], 35)
        self.assertEqual(pq07["predicted"], 3)
        self.assertEqual(pq07["gate_status"], "insufficient_predicted_support")
        self.assertFalse(pq07["passed"])
        self.assertIn("THM-PQ-07", report["tags"]["failed_tags"])
        self.assertFalse(report["tags"]["passed"])
        self.assertFalse(report["passed"])

    def test_adversarial_single_theme_dominating_246_rows_blocked_by_prd_gate(self) -> None:
        """Vector 3: 1 theme reaches >=30 while remaining 59 themes sit <30 unverified -> --prd-gate MUST fail."""
        from contextlib import redirect_stdout
        import io
        from backend.nlp.golden_eval import load_closed_set_theme_ids

        all_themes = sorted(load_closed_set_theme_ids()[0])
        other_themes = [t for t in all_themes if t != "THM-PQ-05"]  # 59 themes
        rows = []
        idx = 0
        # 69 items on THM-PQ-05 (dominant theme >= 30)
        for k in range(69):
            sent = "negative"
            nps = "detractor"
            rows.append({
                "review_id": f"dom_{idx:03d}",
                "text": f"Motor stops working #{k}",
                "language": "en",
                "golden_overall_sentiment": sent,
                "golden_proxy_nps": nps,
                "golden_labels": ["THM-PQ-05"],
                "golden_first_theme": "THM-PQ-05",
                "annotator_a_first_theme": "THM-PQ-05",
                "annotator_b_first_theme": "THM-PQ-05" if k % 10 else "THM-PQ-04",
                "m_overall_sentiment": sent,
                "m_proxy_nps": nps,
                "m_pred": ["THM-PQ-05"],
                "m_first_theme": "THM-PQ-05",
            })
            idx += 1
        # Remaining 177 items spread evenly across 59 themes (3 per theme < 30 each!)
        for m in range(177):
            tid = other_themes[m % 59]
            rows.append({
                "review_id": f"dom_{idx:03d}",
                "text": f"Long tail topic #{m}",
                "language": "en",
                "golden_overall_sentiment": "neutral" if m % 2 == 0 else "positive",
                "golden_proxy_nps": "passive" if m % 2 == 0 else "promoter",
                "golden_labels": [tid],
                "golden_first_theme": tid,
                "annotator_a_first_theme": tid,
                "annotator_b_first_theme": tid,
                "m_overall_sentiment": "neutral" if m % 2 == 0 else "positive",
                "m_proxy_nps": "passive" if m % 2 == 0 else "promoter",
                "m_pred": [tid],
                "m_first_theme": tid,
            })
            idx += 1

        self.assertEqual(len(rows), 246)
        path = self._write(rows)
        out = Path(self.tmp.name) / "single_dom_report.json"
        with redirect_stdout(io.StringIO()):
            rc = main([str(path), "--prefix", "m", "--tags-trusted", "--prd-gate", "--out", str(out)])
        self.assertEqual(rc, 1)
        rep = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(rep["tags"]["tags_with_support"], 1)
        self.assertEqual(rep["tags"]["min_verified_themes"], 4)
        self.assertFalse(rep["tags"]["passed"])
        self.assertFalse(rep["prd_three_layer_gate"]["passed"])
        self.assertFalse(rep["passed"])
        self.assertTrue(rep["strict_closed_set"])
        self.assertEqual(len(rep["gold_sha256"]), 64)

    def test_adversarial_partial_dual_annotator_coverage_rejected_by_prd_gate(self) -> None:
        """Vector 4: only 50/246 rows carrying annotator_a/b MUST fail with incomplete_annotator_coverage."""
        from contextlib import redirect_stdout
        import io

        themes4 = ("THM-PQ-05", "THM-PQ-07", "THM-UD-03", "THM-CS-01")
        rows = []
        for idx in range(246):
            tid = themes4[idx % 4]
            row = {
                "review_id": f"ann_{idx:03d}",
                "text": f"sample text {idx}",
                "language": "en",
                "golden_overall_sentiment": "NEGATIVE" if idx % 3 else "POSITIVE",
                "golden_proxy_nps": "DETRACTOR" if idx % 3 else "PROMOTER",
                "golden_labels": [tid],
                "golden_first_theme": tid,
                "m_overall_sentiment": "NEGATIVE" if idx % 3 else "POSITIVE",
                "m_proxy_nps": "DETRACTOR" if idx % 3 else "PROMOTER",
                "m_pred": [tid],
                "m_first_theme": tid,
            }
            if idx < 50:
                row["annotator_a_first_theme"] = tid
                row["annotator_b_first_theme"] = tid
            rows.append(row)

        path = self._write(rows)
        out = Path(self.tmp.name) / "partial_ann_report.json"
        with redirect_stdout(io.StringIO()):
            rc = main([str(path), "--prefix", "m", "--tags-trusted", "--prd-gate", "--out", str(out)])
        self.assertEqual(rc, 1)
        rep = json.loads(out.read_text(encoding="utf-8"))
        # stored_predictor also normalized uppercase POSITIVE/NEGATIVE/DETRACTOR/PROMOTER
        self.assertEqual(rep["sentiment"]["hit_rate"], 1.0)
        self.assertEqual(rep["nps_class"]["hit_rate"], 1.0)
        self.assertEqual(rep["inter_annotator"]["n"], 50)
        self.assertEqual(rep["inter_annotator"]["missing_annotators"], 196)
        self.assertFalse(rep["inter_annotator"]["passed"])
        self.assertEqual(rep["prd_three_layer_gate"]["status"], "incomplete_annotator_coverage")
        self.assertFalse(rep["prd_three_layer_gate"]["passed"])
        self.assertFalse(rep["passed"])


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
        out = Path(self.tmp.name) / "auto_created" / "live_report.json"

        def mock_transport(url, headers, body, timeout_s):
            return self._ok_resp("negative", "detractor", ["THM-PQ-01"])

        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-cli-mock"}, clear=False):
            with mock.patch("backend.nlp.openai_predictor.stdlib_http_transport", side_effect=mock_transport):
                with redirect_stdout(io.StringIO()):
                    rc = main(
                        [
                            str(path),
                            "--provider",
                            "deepseek",
                            "--model",
                            "custom-deepseek-v3",
                            "--api-key-env",
                            "DEEPSEEK_API_KEY",
                            "--strict-closed-set",
                            "--tags-trusted",
                            "--max-budget-usd",
                            "1.0",
                            "--out",
                            str(out),
                        ]
                    )

        # Single row cannot clear min_tag_support=30 -> CLI returns exit code 1 (explicit verdict)
        self.assertEqual(rc, 1)
        saved = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(saved["sentiment"]["hit_rate"], 1.0)
        self.assertEqual(saved["adapter_stats"]["provider"], "deepseek")
        self.assertEqual(saved["adapter_stats"]["budget_guard_mode"], "stop_before_next_call_after_cap")
        self.assertTrue(saved["adapter_stats"]["pricing_is_estimated"])
        self.assertTrue(saved["adapter_stats"]["prompt_sha256"])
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
