"""Pinned CPU exports of the pretrained English sentiment and NER models."""
import json
from functools import lru_cache

import numpy as np

MODELS = {
    "ner": ("Xenova/bert-base-NER", "8e892123e8b7c2c0c2bd1dcb598b7d244c4e53aa"),
    "sentiment": ("Xenova/twitter-roberta-base-sentiment-latest", "f3ec4d0925f90c3ca7ee7814f52d6ee7cf180445"),
}


@lru_cache
def load(task):
    from huggingface_hub import hf_hub_download
    from onnxruntime import InferenceSession, SessionOptions
    from tokenizers import Tokenizer

    repo, revision = MODELS[task]
    options = SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = False
    options.add_session_config_entry("session.disable_prepacking", "1")
    session = InferenceSession(hf_hub_download(repo, "onnx/model_quantized.onnx", revision=revision),
                               sess_options=options, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(hf_hub_download(repo, "tokenizer.json", revision=revision))
    with open(hf_hub_download(repo, "config.json", revision=revision)) as handle:
        labels = json.load(handle)["id2label"]
    return session, tokenizer, labels


def scores(task, text):
    session, tokenizer, labels = load(task)
    encoded = tokenizer.encode(text)
    if len(encoded.ids) > 512:
        raise ValueError("Input exceeds the pretrained classifier token limit.")
    available = {"input_ids": encoded.ids, "attention_mask": encoded.attention_mask,
                 "token_type_ids": encoded.type_ids}
    batch = {item.name: np.array([available[item.name]], dtype=np.int64) for item in session.get_inputs()}
    logits = session.run(None, batch)[0][0]
    shifted = logits - logits.max(axis=-1, keepdims=True)
    probabilities = np.exp(shifted)
    return encoded, labels, probabilities / probabilities.sum(axis=-1, keepdims=True)


def sentiment(text):
    _, labels, probabilities = scores("sentiment", text)
    index = int(probabilities.argmax())
    return {"label": labels[str(index)], "score": float(probabilities[index])}


def entities(text):
    encoded, labels, probabilities = scores("ner", text)
    output = []
    for offset, probability in zip(encoded.offsets, probabilities):
        start, end = offset
        if start == end:
            continue
        tag = labels[str(int(probability.argmax()))]
        if tag == "O":
            continue
        prefix, group = tag.split("-", 1)
        if prefix == "I" and output and output[-1]["entity_group"] == group and (
            start <= output[-1]["end"] or text[output[-1]["end"]:start].isspace()
        ):
            output[-1]["end"] = end
            output[-1]["word"] = text[output[-1]["start"]:end]
        else:
            output.append({"entity_group": group, "word": text[start:end], "start": start, "end": end})
    return output
