import argparse
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
from time import perf_counter

import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.frozen import FrozenEstimator
from sklearn.metrics import classification_report, confusion_matrix, recall_score
from sklearn.pipeline import FeatureUnion, make_pipeline
from sklearn.svm import LinearSVC

from .prepare import OUT

SEED = 42


def report(truth, prediction, labels, times):
    result = classification_report(truth, prediction, labels=labels, output_dict=True, zero_division=0)
    return {"macro_f1": result["macro avg"]["f1-score"], "weighted_f1": result["weighted avg"]["f1-score"],
            "labels": labels, "confusion_matrix": confusion_matrix(truth, prediction, labels=labels).tolist(),
            "per_label": result, "n": len(truth), "latency_ms": {
                "p50": float(np.percentile(times, 50)), "p95": float(np.percentile(times, 95))}}


def split(rows, target):
    return [[r for r in rows if r["split"] == key and r[target]] for key in ("train", "validation", "test")]


def labelset(sets, target):
    labels = set.intersection(*[{r[target] for r in part} for part in sets])
    if len(labels) < 2:
        raise ValueError(f"Need at least two labels represented across all splits for {target}")
    return sorted(labels)


def svm(parts, target, path):
    labels = labelset(parts, target)
    train, validation, test = [[r for r in part if r[target] in labels] for part in parts]
    features = FeatureUnion([
        ("word", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
        ("character", TfidfVectorizer(analyzer="char", ngram_range=(3, 5), min_df=2,
                                      max_features=65000, sublinear_tf=True)),
    ])
    pipeline = make_pipeline(features, LinearSVC(random_state=SEED, class_weight="balanced"))
    pipeline.fit([r["text"] for r in train], [r[target] for r in train])
    model = CalibratedClassifierCV(FrozenEstimator(pipeline), method="sigmoid")
    model.fit([r["text"] for r in validation], [r[target] for r in validation])
    probabilities = model.predict_proba([r["text"] for r in validation])
    truth = np.asarray([r[target] for r in validation])
    choices = []
    for threshold in np.arange(.50, .96, .05):
        mask = probabilities.max(axis=1) >= threshold
        if mask.sum() >= 10 and np.mean(model.classes_[probabilities.argmax(axis=1)][mask] == truth[mask]) >= .80:
            choices.append(float(threshold))
    threshold = min(choices, default=1.01)
    joblib.dump({"model": model, "threshold": threshold, "classes": labels, "target": target}, path, compress=3)
    prediction = []
    times = []
    scores = []
    for row in test:
        start = perf_counter()
        probs = model.predict_proba([row["text"]])[0]
        times.append((perf_counter() - start) * 1000)
        scores.append(float(probs.max()))
        prediction.append(model.classes_[probs.argmax()])
    truth_test = [r[target] for r in test]
    result = report(truth_test, prediction, labels, times)
    result.update(threshold=threshold, manual_review_rate=float(np.mean(np.asarray(scores) < threshold)),
                  class_counts={name: dict(Counter(r[target] for r in part))
                                for name, part in zip(("train", "validation", "test"), (train, validation, test))})
    if target == "urgency":
        result["high_recall"] = recall_score(truth_test, prediction, labels=["high"], average="macro",
                                             zero_division=0)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=["svm", "bilstm", "distilbert"], default="svm")
    parser.add_argument("--model-dir", type=Path, default=Path(os.getenv("MODEL_DIR", "ml/artifacts")))
    parser.add_argument("--epochs", type=int, default=4)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--freeze-distilbert-layers", type=int, choices=range(7), default=0)
    parser.add_argument("--distilbert-batch-size", type=int, default=16)
    parser.add_argument("--sector", choices=["banking", "ecommerce", "telecom", "utilities"])
    parser.add_argument("--evaluate-export", action="store_true",
                        help="Measure a previously exported DistilBERT model without retraining.")
    args = parser.parse_args()
    args.model_dir.mkdir(parents=True, exist_ok=True)
    fingerprint = hashlib.sha256(OUT.read_bytes()).hexdigest()
    report_path = args.model_dir / "metrics.json"
    output = json.loads(report_path.read_text()) if report_path.exists() else {}
    if output and output.get("split_sha256") != fingerprint:
        raise ValueError("Use a new model directory when the training split changes.")
    rows = [json.loads(line) for line in OUT.read_text().splitlines()]
    output.update(status="trained", seed=SEED, split_sha256=fingerprint,
                  dataset="Synthetic, English, weak taxonomy mapping")
    results = output.setdefault("models", {}).setdefault(args.model, {})
    sectors = sorted({r["sector"] for r in rows if not args.sector or r["sector"] == args.sector})
    if args.model == "svm":
        for sector in sectors:
            results[sector] = svm(split([r for r in rows if r["sector"] == sector], "category"), "category",
                                  args.model_dir / f"svm-{sector}.joblib")
        results["urgency"] = svm(split(rows, "urgency"), "urgency", args.model_dir / "svm-urgency.joblib")
    else:
        from .neural import evaluate_distilbert_export, train_neural
        for sector in sectors:
            parts = split([r for r in rows if r["sector"] == sector], "category")
            results[sector] = (evaluate_distilbert_export(parts, args, sector) if args.evaluate_export else
                               train_neural(parts, args, sector))
            save_report(report_path, output)
    save_report(report_path, output)
    print({sector: round(data["macro_f1"], 4) for sector, data in results.items()})


def save_report(path, output):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(output, indent=2))
    temp.replace(path)


if __name__ == "__main__":
    main()
