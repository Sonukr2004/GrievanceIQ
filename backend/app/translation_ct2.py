"""Memory-efficient int8 NLLB translation using CTranslate2."""
from functools import lru_cache

REPO = "JustFrederik/nllb-200-distilled-600M-ct2-int8"
REVISION = "302d78f00e6fdb50a1064059df7c392b735e9d05"
FILES = ("model.bin", "shared_vocabulary.txt")


@lru_cache
def runtime():
    from ctranslate2 import Translator
    from huggingface_hub import snapshot_download
    from tokenizers import Tokenizer

    path = snapshot_download(REPO, revision=REVISION, allow_patterns=[*FILES, "*.json", "*.model"])
    return (Translator(path, device="cpu", compute_type="int8", inter_threads=1, intra_threads=2),
            Tokenizer.from_file(path + "/tokenizer.json"))


def translate_chunks(texts, source, target):
    translator, tokenizer = runtime()
    batch = [[source, *tokenizer.encode(text, add_special_tokens=False).tokens, "</s>"] for text in texts]
    if any(len(tokens) > 512 for tokens in batch):
        raise ValueError("Translation chunk exceeds the verified token budget.")
    predictions = translator.translate_batch(batch, target_prefix=[[target] for _ in batch],
                                             beam_size=3, max_decoding_length=240)
    sentences = []
    for prediction in predictions:
        hypothesis = prediction.hypotheses[0]
        if len(hypothesis) >= 240:
            raise ValueError("Translation reached its generation limit.")
        tokens = [tokenizer.token_to_id(token) for token in hypothesis if token != target]
        decoded = tokenizer.decode([token for token in tokens if token is not None], skip_special_tokens=True).strip()
        if not decoded:
            raise ValueError("Translation model returned empty text.")
        decoded = decoded.replace(" didn 't ", " didn't ").replace(" doesn't ", " doesn't ")
        decoded = decoded.replace(" didn 't", " didn't").replace(" don 't", " don't")
        decoded = decoded.replace(" can 't", " can't").replace(" won 't", " won't")
        decoded = decoded.replace(" isn 't", " isn't").replace(" hasn 't", " hasn't")
        sentences.append(" ".join(decoded.split()))
    return " ".join(sentences)
