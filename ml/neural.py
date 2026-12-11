import re
import json
from collections import Counter
from time import perf_counter

import numpy as np
import torch
from torch import nn
from torch.nn.utils.rnn import pack_padded_sequence
from torch.utils.data import DataLoader, TensorDataset

from .train import SEED, labelset, report

DISTIL = "distilbert/distilbert-base-uncased"
REVISION = "12040accade4e8a0f71eabdb258fecc2e7e948be"
LENGTH = 128


def tokens(text):
    return re.findall(r"\w+|[^\w\s]", text.casefold())[:LENGTH]


class BiLSTM(nn.Module):
    def __init__(self, size, labels):
        super().__init__()
        self.embedding = nn.Embedding(size, 64, padding_idx=0)
        self.encoder = nn.LSTM(64, 48, bidirectional=True, batch_first=True)
        self.head = nn.Linear(96, labels)

    def forward(self, ids, mask):
        packed = pack_padded_sequence(self.embedding(ids), mask.sum(1).clamp(min=1).cpu(),
                                      batch_first=True, enforce_sorted=False)
        _, (hidden, _) = self.encoder(packed)
        return self.head(torch.cat([hidden[-2], hidden[-1]], dim=-1))


def bilstm_encode(texts, vocabulary):
    rows = []
    for text in texts:
        row = [vocabulary.get(word, 1) for word in tokens(text)] or [1]
        rows.append(row + [0] * (LENGTH - len(row)))
    tensor = torch.tensor(rows)
    return tensor, tensor.ne(0).long()


def train_neural(parts, args, sector):
    torch.manual_seed(SEED)
    device = torch.device(args.device)
    if device.type == "cpu":
        torch.set_num_threads(2)
    labels = labelset(parts, "category")
    labels_idx = {label: i for i, label in enumerate(labels)}
    train, val, test = [[r for r in part if r["category"] in labels] for part in parts]
    if args.model == "bilstm":
        counts = Counter(word for row in train for word in tokens(row["text"]))
        vocabulary = {word: i + 2 for i, (word, _) in enumerate(counts.most_common(20000))}
        model = BiLSTM(len(vocabulary) + 2, len(labels))

        def encode(texts):
            return bilstm_encode(texts, vocabulary)

        def logits(ids, mask):
            return model(ids, mask)

        lr = .002
    else:
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        tokenizer = AutoTokenizer.from_pretrained(DISTIL, revision=REVISION)
        model = AutoModelForSequenceClassification.from_pretrained(
            DISTIL, revision=REVISION, num_labels=len(labels), id2label=dict(enumerate(labels)),
            label2id=labels_idx, use_safetensors=True)
        if args.freeze_distilbert_layers:
            for module in [model.distilbert.embeddings,
                           *model.distilbert.transformer.layer[:args.freeze_distilbert_layers]]:
                for parameter in module.parameters():
                    parameter.requires_grad_(False)

        def encode(texts):
            batch = tokenizer(texts, truncation=True, padding="max_length", max_length=LENGTH,
                              return_tensors="pt")
            return batch.input_ids, batch.attention_mask

        def logits(ids, mask):
            return model(input_ids=ids, attention_mask=mask).logits

        lr = 2e-5
    model.to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr)
    counts = Counter(row["category"] for row in train)
    weights = torch.tensor([len(train) / (len(labels) * counts[label]) for label in labels], device=device)
    loss_fn = nn.CrossEntropyLoss(weight=weights)

    def loader(rows, shuffle=False, batch_size=32):
        ids, mask = encode([r["text"] for r in rows])
        truth = torch.tensor([labels_idx[r["category"]] for r in rows])
        return DataLoader(TensorDataset(ids, mask, truth), batch_size=batch_size, shuffle=shuffle,
                          generator=torch.Generator().manual_seed(SEED))

    train_loader = loader(train, True, args.distilbert_batch_size if args.model == "distilbert" else 32)
    losses = []
    for epoch in range(args.epochs):
        model.train()
        batch_losses = []
        for ids, mask, truth in train_loader:
            optimizer.zero_grad()
            loss = loss_fn(logits(ids.to(device), mask.to(device)), truth.to(device))
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            batch_losses.append(loss.item())
        losses.append(float(np.mean(batch_losses)))
        print(f"{args.model} {sector} epoch {epoch + 1} loss={losses[-1]:.4f}", flush=True)
    model.eval()
    with torch.inference_mode():
        val_logits = torch.cat([logits(ids.to(device), mask.to(device)).cpu() for ids, mask, _ in loader(val)])
    val_labels = torch.tensor([labels_idx[r["category"]] for r in val])
    temperatures = torch.logspace(-.6, .8, 45)
    temperature = min(temperatures, key=lambda t: nn.functional.cross_entropy(val_logits / t, val_labels)).item()
    val_probs = (val_logits / temperature).softmax(-1)
    scores, predicted = val_probs.max(-1)
    cutoffs = []
    for threshold in np.arange(.50, .96, .05):
        keep = scores >= threshold
        if keep.sum() >= 10 and (predicted[keep] == val_labels[keep]).float().mean() >= .80:
            cutoffs.append(float(threshold))
    threshold = min(cutoffs, default=1.01)
    times, guesses, uncertain = [], [], 0
    model.to("cpu")
    with torch.inference_mode():
        for row in test:
            start = perf_counter()
            ids, mask = encode([row["text"]])
            p = (logits(ids, mask) / temperature).softmax(-1)[0]
            times.append((perf_counter() - start) * 1000)
            guesses.append(labels[int(p.argmax())])
            uncertain += int(p.max().item() < threshold)
    metadata = {"labels": labels, "temperature": temperature, "threshold": threshold}
    if args.model == "bilstm":
        torch.save({"state": model.state_dict(), "vocabulary": vocabulary, **metadata},
                   args.model_dir / f"bilstm-{sector}.pt")
    else:
        path = args.model_dir / f"distilbert-{sector}"
        model.save_pretrained(path, safe_serialization=True)
        tokenizer.save_pretrained(path)
        (path / "calibration.json").write_text(json.dumps(metadata))
    metrics = report([r["category"] for r in test], guesses, labels, times)
    return {**metrics, "temperature": temperature, "threshold": threshold, "epochs": args.epochs,
            "train_loss": losses, "manual_review_rate": uncertain / len(test),
            "frozen_encoder_layers": args.freeze_distilbert_layers if args.model == "distilbert" else 0}


def evaluate_distilbert_export(parts, args, sector):
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    if args.model != "distilbert":
        raise ValueError("--evaluate-export requires --model distilbert")
    torch.set_num_threads(2)
    path = args.model_dir / f"distilbert-{sector}"
    metadata = json.loads((path / "calibration.json").read_text())
    labels = labelset(parts, "category")
    if metadata["labels"] != labels:
        raise ValueError("Artifact vocabulary does not match the held-out split.")
    model = AutoModelForSequenceClassification.from_pretrained(path, local_files_only=True).eval()
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
    test = [r for r in parts[2] if r["category"] in labels]
    predictions, times, uncertain = [], [], 0
    with torch.inference_mode():
        for row in test:
            start = perf_counter()
            tokenized = tokenizer(row["text"], truncation=True, padding="max_length", max_length=LENGTH,
                                  return_tensors="pt")
            probs = (model(**tokenized).logits[0] / metadata["temperature"]).softmax(-1)
            score, index = probs.max(-1)
            times.append((perf_counter() - start) * 1000)
            predictions.append(labels[int(index)])
            uncertain += int(score.item() < metadata["threshold"])
    metrics = report([r["category"] for r in test], predictions, labels, times)
    return {**metrics, "temperature": metadata["temperature"], "threshold": metadata["threshold"],
            "manual_review_rate": uncertain / len(test), "evaluation": "existing CPU export"}
