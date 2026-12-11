"""Probe pinned repository metadata and verify model files can be accessed."""
import json
import os
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from pathlib import Path

SOURCES = {
    "nllb": "facebook/nllb-200-distilled-600M",
    "sentiment_model": "cardiffnlp/twitter-roberta-base-sentiment-latest",
    "ner_model": "dslim/bert-base-NER",
    "duplicates_model": "sentence-transformers/all-MiniLM-L6-v2",
    "it2": "ai4bharat/indictrans2-indic-en-dist-200M",
    "reverse": "ai4bharat/indictrans2-en-indic-dist-200M",
    "flan": "google/flan-t5-base",
    "distilbert": "distilbert/distilbert-base-uncased",
}


def main():
    path = Path("docs/resource-check.json")
    results = json.loads(path.read_text()) if path.exists() else {}
    for key, model in SOURCES.items():
        endpoint = f"https://huggingface.co/api/models/{model}"
        try:
            with urlopen(endpoint, timeout=15) as response:
                metadata = json.load(response)
            revision = results.get(key, {}).get("revision") or metadata["sha"]
            files = [x["rfilename"] for x in metadata["siblings"]]
            filename = "model.safetensors" if "model.safetensors" in files else "pytorch_model.bin"
            headers = {"Range": "bytes=0-0"}
            if os.getenv("HF_TOKEN"):
                headers["Authorization"] = "Bearer " + os.environ["HF_TOKEN"]
            uri = f"https://huggingface.co/{model}/resolve/{revision}/{filename}"
            try:
                with urlopen(Request(uri, headers=headers), timeout=15) as response:
                    access = response.status
                    response.read(1)
            except HTTPError as error:
                access = error.code
            results[key] = {"url": endpoint, "repo": model, "revision": revision, "gated": metadata.get("gated"),
                            "license": (metadata.get("cardData") or {}).get("license"), "weight_http": access,
                            "weight_filename": filename}
            print(model, revision, access, flush=True)
        except Exception as error:
            print(model, type(error).__name__, flush=True)
    path.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
