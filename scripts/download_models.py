"""Warm the Hugging Face cache without downloading duplicate weight formats."""
import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from huggingface_hub import snapshot_download
from huggingface_hub.utils import disable_progress_bars

from backend.app.nlp import translation_backend


def main():
    disable_progress_bars()
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-normalizer", action="store_true")
    parser.add_argument("--training", action="store_true", help="Also cache the base DistilBERT checkpoint.")
    args = parser.parse_args()
    results = json.loads(Path("docs/resource-check.json").read_text())
    selected = ["sentiment_onnx", "ner_onnx", "duplicates_model"]
    selected += {"nllb-ct2": ["nllb_ct2"], "nllb-onnx": ["nllb_onnx"], "nllb": ["nllb"],
                 "indictrans2": ["it2", "reverse"]}[translation_backend()]
    if not args.skip_normalizer:
        selected.append("flan")
    if args.training:
        selected.append("distilbert")

    def acquire(key):
        resource = results[key]
        weights = resource["files"] if key in {"nllb_onnx", "nllb_ct2"} else [resource["weight_filename"]]
        path = snapshot_download(resource["repo"], revision=resource["revision"],
                                 token=os.getenv("HF_TOKEN") or None,
                                 allow_patterns=["*.json", "*.model", "*.txt", "*.py", "*.SRC", "*.TGT",
                                                 *weights], max_workers=2)
        return key, path

    with ThreadPoolExecutor(max_workers=3) as pool:
        for key, path in pool.map(acquire, selected):
            print(key, path, flush=True)


if __name__ == "__main__":
    main()
