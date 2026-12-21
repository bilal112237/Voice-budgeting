"""
baseline_sklearn.py - Local classical ML baseline for Voice Finance AI.

Pipeline:
  1. FeatureUnion: Word TF-IDF (1-2 grams) + Character TF-IDF (3-5 char_wb grams)
  2. Classifier:   LogisticRegression(class_weight="balanced")
  3. Amount:       Naive digit regex (intentionally leaves Urdu word numbers & "k" slang
                   as failure modes to benchmark honestly against gpt-oss-120b)
  4. Review flag:  needs_review = True if text is empty, amount is missing/ambiguous,
                   or max predicted probability < confidence threshold.

Usage (run from repo root):
  py evaluation/baseline_sklearn.py
  py evaluation/baseline_sklearn.py --threshold 0.50
  py evaluation/baseline_sklearn.py --interactive
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import FeatureUnion, Pipeline

# Prevent UnicodeEncodeError when printing Urdu Nastaliq text in Windows terminals
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

EVAL_DIR = Path(__file__).resolve().parent
DEFAULT_TRAIN_CSV = EVAL_DIR / "train_data.csv"
DEFAULT_TEST_JSON = EVAL_DIR / "test_cases.json"
DEFAULT_MODEL_PATH = EVAL_DIR / "baseline_model.joblib"
DEFAULT_RESULTS_JSON = EVAL_DIR / "baseline_results.json"
DEFAULT_FAILURES_MD = EVAL_DIR / "baseline_failures.md"

EXPENSE_CATEGORIES = [
    "Food & Drinks",
    "Transport & Fuel",
    "Bills & Utilities",
    "Groceries",
    "Shopping",
    "Health",
    "Education",
    "Entertainment",
    "Other Expense",
]
INCOME_CATEGORIES = [
    "Salary",
    "Freelance",
    "Allowance",
    "Business",
    "Other Income",
]
ALL_CATEGORIES = EXPENSE_CATEGORIES + INCOME_CATEGORIES
INCOME_SET = set(INCOME_CATEGORIES)
VALID_CATEGORY_SET = set(ALL_CATEGORIES)

DEFAULT_CONF_THRESHOLD = 0.45
THRESHOLD_SWEEP = [0.25, 0.35, 0.45, 0.55, 0.65]

# Matches standalone numeric amounts like "650", "1,500", "450.50" (and Urdu digits).
# Deliberately does NOT expand "dhai hazar" or "25k" so regex limits appear in benchmarks.
AMOUNT_PATTERN = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")


def extract_amount_regex(text: str) -> float | None:
    """Return a single parsed numeric amount, or None if 0 or 2+ numbers appear."""
    matches = AMOUNT_PATTERN.findall(text)
    if len(matches) != 1:
        return None
    try:
        value = float(matches[0].replace(",", ""))
        return value if value > 0 else None
    except ValueError:
        return None


def build_pipeline() -> Pipeline:
    """Create the TF-IDF (word + char_wb) -> LogisticRegression pipeline."""
    features = FeatureUnion(
        [
            (
                "word_tfidf",
                TfidfVectorizer(
                    analyzer="word",
                    ngram_range=(1, 2),
                    lowercase=True,
                    sublinear_tf=True,
                ),
            ),
            (
                "char_tfidf",
                TfidfVectorizer(
                    analyzer="char_wb",
                    ngram_range=(3, 5),
                    lowercase=True,
                    sublinear_tf=True,
                ),
            ),
        ]
    )
    clf = LogisticRegression(
        max_iter=1000,
        class_weight="balanced",
        random_state=42,
    )
    return Pipeline([("features", features), ("clf", clf)])


def load_training_csv(csv_path: Path) -> tuple[list[str], list[str]]:
    """Load training texts and categories from CSV, validating locked category names."""
    texts: list[str] = []
    labels: list[str] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or not {"text", "category"}.issubset(reader.fieldnames):
            raise ValueError(f"{csv_path} must contain 'text' and 'category' columns.")
        for line_no, row in enumerate(reader, start=2):
            text = (row["text"] or "").strip()
            category = (row["category"] or "").strip()
            if not text or not category:
                continue
            if category not in VALID_CATEGORY_SET:
                raise ValueError(
                    f"Unknown category '{category}' at line {line_no} of {csv_path}. "
                    f"Allowed: {sorted(VALID_CATEGORY_SET)}"
                )
            texts.append(text)
            labels.append(category)

    if len(texts) < 14:
        raise ValueError(f"Training set too small ({len(texts)} rows).")
    return texts, labels


def run_cross_validation(texts: list[str], labels: list[str]) -> dict[str, Any]:
    """Run stratified k-fold CV on train_data.csv to check baseline generalization."""
    min_class_count = min(Counter(labels).values())
    n_splits = min(5, min_class_count)
    if n_splits < 2:
        return {"skipped": True, "reason": "Need >= 2 samples per category for CV."}

    cv = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
    cv_model = build_pipeline()
    acc_scores = cross_val_score(cv_model, texts, labels, cv=cv, scoring="accuracy")
    f1_scores = cross_val_score(cv_model, texts, labels, cv=cv, scoring="f1_macro")
    return {
        "n_splits": n_splits,
        "accuracy_mean": round(float(acc_scores.mean()), 4),
        "accuracy_std": round(float(acc_scores.std()), 4),
        "macro_f1_mean": round(float(f1_scores.mean()), 4),
        "macro_f1_std": round(float(f1_scores.std()), 4),
    }


def predict_one(model: Pipeline, text: str, conf_threshold: float) -> dict[str, Any]:
    """Predict structured transaction JSON for one input sentence."""
    cleaned = (text or "").strip()
    start = time.perf_counter()

    if not cleaned:
        return {
            "type": None,
            "amount": None,
            "category": None,
            "confidence": 0.0,
            "needs_review": True,
            "latency_ms": round((time.perf_counter() - start) * 1000, 3),
        }

    probs = model.predict_proba([cleaned])[0]
    classes = model.named_steps["clf"].classes_
    best_idx = int(np.argmax(probs))
    category = str(classes[best_idx])
    confidence = float(probs[best_idx])
    amount = extract_amount_regex(cleaned)
    latency_ms = (time.perf_counter() - start) * 1000

    txn_type = "income" if category in INCOME_SET else "expense"
    needs_review = (amount is None) or (confidence < conf_threshold)

    return {
        "type": txn_type,
        "amount": amount,
        "category": category,
        "confidence": round(confidence, 4),
        "needs_review": needs_review,
        "latency_ms": round(latency_ms, 3),
    }


def amounts_match(pred: float | None, expected: Any) -> bool:
    if pred is None or expected is None:
        return False
    try:
        return abs(float(pred) - float(expected)) < 0.01
    except (TypeError, ValueError):
        return False


def binary_prf(y_true: list[bool], y_pred: list[bool]) -> dict[str, float]:
    tp = sum(t and p for t, p in zip(y_true, y_pred))
    fp = sum((not t) and p for t, p in zip(y_true, y_pred))
    fn = sum(t and (not p) for t, p in zip(y_true, y_pred))
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def evaluate_test_set(
    model: Pipeline,
    test_cases: list[dict[str, Any]],
    conf_threshold: float,
) -> dict[str, Any]:
    """Evaluate trained baseline on held-out Member 4 test_cases.json."""
    # One warm-up call so first-call overhead does not skew latency percentiles
    predict_one(model, "Warmup lunch 100", conf_threshold)

    records: list[dict[str, Any]] = []
    latencies: list[float] = []

    y_true_review: list[bool] = []
    y_pred_review: list[bool] = []

    parseable_type_ok = 0
    parseable_cat_ok = 0
    parseable_amt_ok = 0
    parseable_count = 0

    y_true_cat: list[str] = []
    y_pred_cat: list[str] = []

    bucket_stats: dict[str, dict[str, int]] = defaultdict(
        lambda: {"total": 0, "parseable": 0, "type_ok": 0, "cat_ok": 0, "amt_ok": 0, "review_ok": 0}
    )
    failures: list[dict[str, Any]] = []

    for case in test_cases:
        text = case.get("input_text", "")
        exp_type = case.get("expected_type")
        exp_amt = case.get("expected_amount")
        exp_cat = case.get("expected_category")
        exp_rev = bool(case.get("expected_needs_review", False))
        bucket = str(case.get("bucket", "unspecified"))

        pred = predict_one(model, text, conf_threshold)
        latencies.append(pred["latency_ms"])

        y_true_review.append(exp_rev)
        y_pred_review.append(bool(pred["needs_review"]))

        b = bucket_stats[bucket]
        b["total"] += 1
        if pred["needs_review"] == exp_rev:
            b["review_ok"] += 1

        row_errors: list[str] = []

        if not exp_rev:
            parseable_count += 1
            b["parseable"] += 1

            t_ok = pred["type"] == exp_type
            c_ok = pred["category"] == exp_cat
            a_ok = amounts_match(pred["amount"], exp_amt)

            parseable_type_ok += int(t_ok)
            parseable_cat_ok += int(c_ok)
            parseable_amt_ok += int(a_ok)

            b["type_ok"] += int(t_ok)
            b["cat_ok"] += int(c_ok)
            b["amt_ok"] += int(a_ok)

            if exp_cat in VALID_CATEGORY_SET and pred["category"] in VALID_CATEGORY_SET:
                y_true_cat.append(exp_cat)
                y_pred_cat.append(pred["category"])

            if not t_ok:
                row_errors.append("type")
            if not c_ok:
                row_errors.append("category")
            if not a_ok:
                row_errors.append("amount")
        if pred["needs_review"] != exp_rev:
            row_errors.append("needs_review")

        record = {
            "id": case.get("id"),
            "bucket": bucket,
            "language": case.get("language", ""),
            "input_text": text,
            "expected": {
                "type": exp_type,
                "amount": exp_amt,
                "category": exp_cat,
                "needs_review": exp_rev,
            },
            "predicted": pred,
            "errors": row_errors,
        }
        records.append(record)
        if row_errors:
            failures.append(record)

    # Threshold sweep for needs_review ablation (uses already-computed probabilities)
    sweep = []
    for thr in THRESHOLD_SWEEP:
        sweep_preds = [
            (r["predicted"]["amount"] is None) or (r["predicted"]["confidence"] < thr)
            for r in records
        ]
        prf = binary_prf(y_true_review, sweep_preds)
        sweep.append({"threshold": thr, **prf})

    present_labels = [c for c in ALL_CATEGORIES if c in set(y_true_cat) | set(y_pred_cat)]
    cm = confusion_matrix(y_true_cat, y_pred_cat, labels=present_labels).tolist() if present_labels else []

    bucket_summary = {}
    for b_name, s in sorted(bucket_stats.items()):
        p = s["parseable"]
        bucket_summary[b_name] = {
            "total": s["total"],
            "parseable": p,
            "type_acc": round(s["type_ok"] / p, 4) if p else None,
            "category_acc": round(s["cat_ok"] / p, 4) if p else None,
            "amount_acc": round(s["amt_ok"] / p, 4) if p else None,
            "review_match_acc": round(s["review_ok"] / s["total"], 4) if s["total"] else None,
        }

    return {
        "model": "sklearn_tfidf_word_char_logreg_regex",
        "conf_threshold": conf_threshold,
        "total_cases": len(test_cases),
        "parseable_cases": parseable_count,
        "review_cases": len(test_cases) - parseable_count,
        "metrics": {
            "type_accuracy": round(parseable_type_ok / parseable_count, 4) if parseable_count else None,
            "category_accuracy": round(parseable_cat_ok / parseable_count, 4) if parseable_count else None,
            "amount_accuracy": round(parseable_amt_ok / parseable_count, 4) if parseable_count else None,
            "needs_review": binary_prf(y_true_review, y_pred_review),
            "avg_latency_ms": round(float(np.mean(latencies)), 3) if latencies else 0.0,
            "p95_latency_ms": round(float(np.percentile(latencies, 95)), 3) if latencies else 0.0,
        },
        "threshold_sweep": sweep,
        "by_bucket": bucket_summary,
        "confusion_matrix": {"labels": present_labels, "matrix": cm},
        "failure_count": len(failures),
        "failures": failures,
    }


def write_failures_markdown(report: dict[str, Any], out_path: Path) -> None:
    """Export failure cases as a Markdown table ready for Viva Slide 10."""
    lines = [
        "# Local Baseline (TF-IDF + LogReg) — Failure Cases",
        "",
        f"Total failures: **{report['failure_count']} / {report['total_cases']}** "
        f"(confidence threshold = `{report['conf_threshold']}`)",
        "",
        "| ID | Bucket | Input | Expected (Type / Amt / Cat / Rev) | Predicted (Type / Amt / Cat / Conf / Rev) | Mismatch |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for f in report["failures"]:
        e = f["expected"]
        p = f["predicted"]
        exp_str = f"{e['type']} / {e['amount']} / {e['category']} / {e['needs_review']}"
        pred_str = f"{p['type']} / {p['amount']} / {p['category']} / {p['confidence']:.2f} / {p['needs_review']}"
        safe_text = str(f["input_text"]).replace("|", "\\|")
        lines.append(
            f"| {f['id']} | {f['bucket']} | {safe_text} | {exp_str} | {pred_str} | {', '.join(f['errors'])} |"
        )
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def print_summary(cv: dict[str, Any], report: dict[str, Any] | None) -> None:
    print("\n=== Training Cross-Validation (train_data.csv) ===")
    if cv.get("skipped"):
        print(f"Skipped: {cv['reason']}")
    else:
        print(
            f"{cv['n_splits']}-Fold Stratified CV | "
            f"Accuracy: {cv['accuracy_mean'] * 100:.1f}% (+/- {cv['accuracy_std'] * 100:.1f}%) | "
            f"Macro F1: {cv['macro_f1_mean'] * 100:.1f}% (+/- {cv['macro_f1_std'] * 100:.1f}%)"
        )

    if report is None:
        print(
            f"\nNo {DEFAULT_TEST_JSON.name} found yet. Drop Member 4's 40-case JSON at:\n"
            f"  {DEFAULT_TEST_JSON}\n"
            "Then re-run this script to generate benchmark metrics and failure analysis."
        )
        return

    m = report["metrics"]
    nr = m["needs_review"]
    print(f"\n=== Held-Out Test Evaluation ({report['total_cases']} cases, thr={report['conf_threshold']}) ===")
    print(f"Parseable cases (n={report['parseable_cases']}):")
    print(f"  Type Accuracy:     {m['type_accuracy'] * 100:.1f}%")
    print(f"  Category Accuracy: {m['category_accuracy'] * 100:.1f}%")
    print(f"  Amount Accuracy:   {m['amount_accuracy'] * 100:.1f}%")
    print(f"needs_review (all {report['total_cases']} cases, {report['review_cases']} expected True):")
    print(
        f"  Precision: {nr['precision'] * 100:.1f}% | "
        f"Recall: {nr['recall'] * 100:.1f}% | F1: {nr['f1'] * 100:.1f}% "
        f"(TP={nr['tp']}, FP={nr['fp']}, FN={nr['fn']})"
    )
    print(f"Latency: Avg {m['avg_latency_ms']:.2f} ms | P95 {m['p95_latency_ms']:.2f} ms")

    print("\n--- Accuracy by Bucket ---")
    for bucket, s in report["by_bucket"].items():
        if s["parseable"]:
            print(
                f"  {bucket:<28} n={s['total']:<2} | "
                f"Type {s['type_acc'] * 100:5.1f}% | "
                f"Cat {s['category_acc'] * 100:5.1f}% | "
                f"Amt {s['amount_acc'] * 100:5.1f}% | "
                f"RevMatch {s['review_match_acc'] * 100:5.1f}%"
            )
        else:
            print(
                f"  {bucket:<28} n={s['total']:<2} | (edge/non-parseable) | "
                f"RevMatch {s['review_match_acc'] * 100:5.1f}%"
            )

    print("\n--- needs_review Threshold Sweep (Ablation) ---")
    for row in report["threshold_sweep"]:
        print(
            f"  thr={row['threshold']:.2f} | P={row['precision'] * 100:5.1f}% | "
            f"R={row['recall'] * 100:5.1f}% | F1={row['f1'] * 100:5.1f}% "
            f"(TP={row['tp']}, FP={row['fp']}, FN={row['fn']})"
        )


def interactive_loop(model: Pipeline, conf_threshold: float) -> None:
    print(f"\nOffline interactive demo (threshold={conf_threshold}). Type 'exit' to quit.")
    while True:
        try:
            text = input("\nSay/type transaction > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text.lower() in {"exit", "quit", "q"}:
            break
        result = predict_one(model, text, conf_threshold)
        print(json.dumps(result, indent=2, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description="Train and benchmark local scikit-learn baseline.")
    parser.add_argument("--train", type=Path, default=DEFAULT_TRAIN_CSV)
    parser.add_argument("--test", type=Path, default=DEFAULT_TEST_JSON)
    parser.add_argument("--model-out", type=Path, default=DEFAULT_MODEL_PATH)
    parser.add_argument("--results-out", type=Path, default=DEFAULT_RESULTS_JSON)
    parser.add_argument("--failures-out", type=Path, default=DEFAULT_FAILURES_MD)
    parser.add_argument("--threshold", type=float, default=DEFAULT_CONF_THRESHOLD)
    parser.add_argument("--interactive", action="store_true", help="Run live offline CLI tester after training.")
    args = parser.parse_args()

    texts, labels = load_training_csv(args.train)
    print(f"Loaded {len(texts)} training rows across {len(set(labels))} categories from {args.train.name}.")

    cv_metrics = run_cross_validation(texts, labels)

    model = build_pipeline()
    fit_start = time.perf_counter()
    model.fit(texts, labels)
    fit_ms = (time.perf_counter() - fit_start) * 1000
    joblib.dump(model, args.model_out)
    print(f"Trained & saved local model to {args.model_out.name} ({fit_ms:.1f} ms).")

    report: dict[str, Any] | None = None
    if args.test.exists():
        test_cases = json.loads(args.test.read_text(encoding="utf-8"))
        if not isinstance(test_cases, list):
            raise ValueError(f"{args.test} must contain a JSON array of test cases.")
        report = evaluate_test_set(model, test_cases, args.threshold)
        report["cross_validation"] = cv_metrics
        report["train_rows"] = len(texts)
        report["fit_time_ms"] = round(fit_ms, 2)

        args.results_out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        write_failures_markdown(report, args.failures_out)
        print(f"Saved metrics to {args.results_out.name} and failures to {args.failures_out.name}.")
    else:
        # Save CV-only metadata so you still have a record before test_cases.json arrives
        args.results_out.write_text(
            json.dumps({"train_rows": len(texts), "fit_time_ms": round(fit_ms, 2), "cross_validation": cv_metrics}, indent=2),
            encoding="utf-8",
        )

    print_summary(cv_metrics, report)

    if args.interactive:
        interactive_loop(model, args.threshold)


if __name__ == "__main__":
    main()