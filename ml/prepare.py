import csv
import hashlib
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path
from urllib.request import urlretrieve

from sklearn.model_selection import StratifiedGroupKFold

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed" / "split.jsonl"
SOURCES = {
    "nandi": ("LatentAILabs/nandi-grievance-synthetic", "cf76fd674a7bf03c770a92eaca0e81825cb949fc",
              "train.jsonl", "apache-2.0"),
    "bitext": ("bitext/Bitext-customer-support-llm-chatbot-training-dataset",
               "430d1a89bd93bd1fa23c16f29dd53e73f0087443",
               "Bitext_Sample_Customer_Support_Training_Dataset_27K_responses-v11.csv", "cdla-sharing-1.0"),
}


def download():
    RAW.mkdir(parents=True, exist_ok=True)
    for name, (repo, revision, filename, _) in SOURCES.items():
        path = RAW / (name + Path(filename).suffix)
        if not path.exists():
            tmp = path.with_suffix(".partial")
            urlretrieve(f"https://huggingface.co/datasets/{repo}/resolve/{revision}/{filename}", tmp)
            tmp.replace(path)


def redact(text):
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"https?://\S+|[\w.+-]+@[\w.-]+\.[a-z]{2,}", " [CONTACT] ", text, flags=re.I)
    text = re.sub(r"(?<!\w)\+?\d[\d ().-]{7,}\d(?!\w)|\d{5,}", " [NUMBER] ", text)
    return " ".join(text.split())


def canonical(text):
    baseline = re.sub(r"\d+|\b(?:bank|telco|company)\s+[a-z]\b", " ", text.lower())
    return " ".join(re.findall(r"\w+", baseline))


def load_records():
    with (ROOT / "ml/mapping.csv").open() as stream:
        mapping = list(csv.DictReader(stream))
    seen = set()
    for source, (_, revision, file, license_name) in SOURCES.items():
        with (RAW / (source + Path(file).suffix)).open() as stream:
            rows = map(json.loads, stream) if source == "nandi" else csv.DictReader(stream)
            for index, row in enumerate(rows):
                if source == "nandi" and row["language"] != "en":
                    continue
                raw = row["text"] if source == "nandi" else row["instruction"]
                original = row["category"] if source == "nandi" else row["intent"]
                label = next((m for m in mapping if m["source"] == source and m["original_label"] == original
                              and (not m["filter"] or re.search(m["filter"], raw, re.I))), None)
                if not label:
                    continue
                text = redact(raw)
                base = canonical(text)
                key = hashlib.sha256(base.encode()).hexdigest()
                if key in seen or len(text) < 10:
                    continue
                seen.add(key)
                group = hashlib.sha256(" ".join(base.split()[:12]).encode()).hexdigest()
                priority = {"P1": "high", "P2": "medium", "P3": "low"}.get(row.get("urgency"))
                if row.get("p1_consistent") is False:
                    priority = None
                yield dict(text=text, sector=label["sector"], category=label["category"], urgency=priority,
                           source=source, revision=revision, license=license_name, synthetic=True, language="en",
                           original_label=original, group_id=group, sample_id=row.get("id", f"bitext-{index}"))


def main():
    download()
    rows = list(load_records())
    labels = [f"{r['sector']}:{r['category']}" for r in rows]
    groups = [r["group_id"] for r in rows]
    folds = list(StratifiedGroupKFold(n_splits=20, shuffle=True, random_state=42).split(rows, labels, groups))
    validation = {int(i) for _, val in folds[:3] for i in val}
    test = {int(i) for _, val in folds[3:6] for i in val}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w") as stream:
        for index, row in enumerate(rows):
            row["split"] = "validation" if index in validation else "test" if index in test else "train"
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(Counter((r["sector"], r["category"]) for r in rows))
    print(Counter(r["split"] for r in rows))


if __name__ == "__main__":
    main()
