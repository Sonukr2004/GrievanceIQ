"""Evaluate actual NLP behavior on authored cases; missing outputs remain in the denominator."""
import argparse
import json
import os
from collections import defaultdict
from pathlib import Path
from time import perf_counter

import numpy as np
from bson import ObjectId

from backend.app.nlp import NEGATION, analyze, detect, fact_spans, translate, translation_provenance
from backend.app.taxonomy import TAXONOMY

ORGS = [
    ("ShopKart", "ecommerce", ["shop kart", "शॉपकार्ट"]),
    ("QuickBuy", "ecommerce", ["quick buy", "क्विकबाय"]),
    ("NovaBank", "banking", ["nova bank", "नोवा बैंक"]),
    ("ConnectTel", "telecom", ["connect tel", "ಕನೆಕ್ಟ್‌ಟೆಲ್"]),
    ("CityPower", "utilities", ["city power"]),
]


class RegistryFixture:
    """Fictional organization registry with no complaint history."""

    def __init__(self):
        self.rows = [{"name": name, "sector": sector, "aliases": aliases, "_id": ObjectId()}
                     for name, sector, aliases in ORGS]
        self.organizations = self
        self.tickets = self

    def find(self, filt, projection=None):
        return self.rows if "status" in filt else self

    def sort(self, *args):
        return self

    def limit(self, n):
        return []


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--languages", nargs="*")
    parser.add_argument("--lid-only", action="store_true")
    parser.add_argument("--translation-only", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("ml/reports/pipeline.json"))
    args = parser.parse_args()
    if not args.lid_only and not args.translation_only and os.getenv("NLP_NORMALIZE", "false") == "true":
        import torch
        torch.set_num_threads(2)
    rows = [json.loads(line) for line in Path("ml/benchmark.jsonl").read_text().splitlines()]
    registry = RegistryFixture()
    per_lang = defaultdict(list)
    report = []
    refs, translated = [], []
    tp, fp, fn = 0, 0, 0
    for index, row in enumerate(rows):
        if args.languages and row["language"] not in args.languages:
            continue
        start = perf_counter()
        language, _, source = detect(row["text"])
        # A romanized hint is recorded separately from the native-script classifier.
        per_lang[row["language"]].append(language == row["language"])
        result = {"case": index + 1, "language": row["language"], "detected": language, "lid_source": source}
        if args.translation_only and row["language"] != "en":
            try:
                source_lang = "hi" if row["language"] == "hinglish" else row["language"]
                raw = translate(row["text"], source_lang, "en")
            except Exception as error:
                raw = ""
                result["failure"] = type(error).__name__
            refs.append(row["reference"])
            translated.append(raw)
            result["translation_returned"] = bool(raw)
            result["output"] = raw
        elif not args.lid_only and not args.translation_only:
            output = analyze(registry, {"_id": ObjectId(), "citizen_id": ObjectId(), "original_text": row["text"],
                                       "preferred_language": row["language"]})
            expected = set(row.get("organizations", [row["organization"]] if "organization" in row else []))
            found = {match["name"] for match in output.get("organization_candidates", [])}
            tp += len(expected & found)
            fp += len(found - expected)
            fn += len(expected - found)
            category = output.get("primary_category")
            department = next((key for key, values in TAXONOMY.get(output.get("sector"), {}).items()
                               if category in values.split()), None)
            raw = output.get("raw_translation")
            result.update(organizations=sorted(found), expected_organizations=sorted(expected), category=category,
                          expected_category=row.get("category"), department=department,
                          expected_department=row.get("department"), review=bool(output.get("review_reasons")),
                          reasons=output.get("review_reasons"), translation_returned=bool(raw),
                          facts_preserved=bool(raw) and fact_spans(row["reference"]).issubset(fact_spans(raw))
                          and bool(NEGATION.search(row["reference"])) == bool(NEGATION.search(raw)))
            if row["language"] != "en":
                refs.append(row["reference"])
                translated.append(raw or "")
        result["latency_ms"] = (perf_counter() - start) * 1000
        print(result, flush=True)
        report.append(result)
    if not report:
        raise ValueError("No benchmark examples matched the requested languages.")
    summary = {"source": "18 authored multilingual fixtures, pending independent human adequacy review",
               "mode": "lid_only" if args.lid_only else "translation_only" if args.translation_only else "pipeline",
               "normalization_enabled": os.getenv("NLP_NORMALIZE", "false") == "true",
               "language_accuracy": {lang: {"n": len(values), "accuracy": sum(values) / len(values)}
                                     for lang, values in per_lang.items()},
               "latency_ms": {f"p{p}": float(np.percentile([x["latency_ms"] for x in report], p))
                              for p in (50, 95)}, "cases": report}
    if not args.lid_only and not args.translation_only:
        denominators = [x for x in report if x["expected_department"]]
        unknowns = [x for x in report if not x["expected_organizations"]]
        summary.update(linking={"precision": tp / max(1, tp + fp), "recall": tp / max(1, tp + fn),
                               "unknown_rejection": sum(not x["organizations"] for x in unknowns) / max(1, len(unknowns))},
                       manual_review_rate=sum(x["review"] for x in report) / len(report),
                       department_suggestion_accuracy=sum(x["department"] == x["expected_department"]
                                                          for x in denominators) / max(1, len(denominators)),
                       fact_check_rate=sum(x["facts_preserved"] for x in report) / len(report))
    if refs:
        import sacrebleu
        summary["translation"] = {"pairs": len(refs), "missing_outputs": translated.count(""),
                                  "bleu": sacrebleu.corpus_bleu(translated, [refs]).score,
                                  "chrf": sacrebleu.corpus_chrf(translated, [refs]).score,
                                  "model": translation_provenance()}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
