import difflib
import json
import os
import re
import unicodedata
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from .taxonomy import categories
from . import classifier_onnx

LANG = {"en": "eng_Latn", "hi": "hin_Deva", "kn": "kan_Knda", "ta": "tam_Taml", "te": "tel_Telu"}
TRANSLATORS = {
    "indic-en": "d66a2122ad6d28184f3dc3797b652bd80ae3f65f",
    "en-indic": "2cfd0a20057756d756bf3e53528f492afc52f91a",
}
DUPLICATES = "sentence-transformers/all-MiniLM-L6-v2"
NLLB = "facebook/nllb-200-distilled-600M"
NLLB_REVISION = "f8d333a098d19b4fd9a8b18f94170487ad3f821d"
RESOURCE_FILE = Path(__file__).resolve().parents[2] / "docs" / "resource-check.json"
RX = {
    "references": r"(?i)\b(?:order|reference|tracking|ref)\b(?:\s*(?:no|number|id))?[\s:#_-]*([A-Z0-9][A-Z0-9_-]{2,31})|\b[A-Z]{2,12}[-_]\d[A-Z0-9-]*\b",
    "amounts": r"(?:₹|\bINR\s*|\bRs\.?\s*)\s*[0-9,]+(?:\.\d+)?",
    "dates": r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b",
}
NEGATION = re.compile(r"\b(?:not|no|never|without|cannot|didn't|haven't|hasn't|wasn't|isn't)\b", re.I)
SECONDARY = {
    "REFUND_DELAY": r"refund.{0,50}(?:not|delay|pending|never|still)|(?:no|still waiting for).{0,20}refund",
    "DAMAGED_PRODUCT": r"\b(?:damaged|broken|cracked)\b",
    "DELIVERY_DELAY": r"\b(?:late delivery|delayed delivery)\b",
    "UNAUTHORIZED_TRANSACTION": r"\b(?:unauthorized|unauthorised|fraudulent) (?:transaction|debit|charge)\b",
}
SAFETY = re.compile(os.getenv("HIGH_PRIORITY_PATTERN", r"\b(?:electric shock|sparking wire|gas leak|"
                               r"unauthori[sz]ed (?:transaction|debit|charge))\b"), re.I)


def normalize(text):
    return " ".join(unicodedata.normalize("NFC", text).split())


def clean_translation(text):
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"\b(didn|doesn|don|hasn|haven|isn|aren|weren|won|can|couldn|shouldn|wouldn)\s+'([a-z])\b", r"\1'\2", text, flags=re.I)
    text = re.sub(r"\b([A-Za-z]+)\s+'([A-Za-z]+)\b", r"\1'\2", text)
    text = re.sub(r"\s+([,.!?;:)])", r"\1", text)
    text = re.sub(r"([(:])\s+", r"\1", text)
    return " ".join(text.split())


def device():
    return os.getenv("NLP_DEVICE", "cpu")


def generation_dtype():
    import torch
    return torch.float32 if os.getenv("NLP_GENERATION_PRECISION") == "float32" else torch.float16


def model_dir():
    return Path(os.getenv("MODEL_DIR", "ml/artifacts"))


@lru_cache
def lid_model():
    from lingua import Language, LanguageDetectorBuilder
    languages = [Language.ENGLISH, Language.HINDI, Language.TAMIL,
                 Language.TELUGU, Language.MARATHI, Language.BENGALI,
                 Language.GUJARATI, Language.PUNJABI, Language.URDU]
    return LanguageDetectorBuilder.from_languages(*languages).with_minimum_relative_distance(.15).build()


@lru_cache
def indic_lid_model(script):
    import fasttext
    return fasttext.load_model(os.environ["INDICLID_" + script])


def detect(text, preferred="auto"):
    if preferred != "auto":
        return preferred, 1.0, "citizen_selected"
    scripts = {"hi": r"[\u0900-\u097f]", "kn": r"[\u0c80-\u0cff]",
               "ta": r"[\u0b80-\u0bff]", "te": r"[\u0c00-\u0c7f]"}
    hits = [code for code, pattern in scripts.items() if re.search(pattern, text)]
    if len(hits) > 1:
        return None, 0.0, "mixed_script_review"
    model_key = "NATIVE" if hits else "ROMAN"
    if os.getenv("INDICLID_" + model_key):
        labels, scores = indic_lid_model(model_key).predict([text.replace("\n", " ")], k=1)
        if not labels[0]:
            return None, 0.0, "IndicLID-" + model_key.lower()
        raw = labels[0][0].removeprefix("__label__")
        reverse = {name: code for code, name in LANG.items()}
        language = "hinglish" if raw == "hin_Latn" else reverse.get(raw)
        score = float(scores[0][0])
        return (language if score >= .65 else None), score, "IndicLID-" + model_key.lower()
    if hits == ["kn"]:
        # Lingua has no Kannada model. Character-script identification is explicitly attributed.
        return "kn", 1.0, "unicode_kannada_script"
    if not hits and re.search(
        r"\b(?:maine|nahi|mujhe|mera|meri|abhi|aaya|mila)\b", text, re.I
    ):
        return "hinglish", 0.0, "romanized_hint"
    model = lid_model()
    scores = model.compute_language_confidence_values(text)
    if not scores:
        return None, 0.0, "lingua"
    best = scores[0]
    found = model.detect_language_of(text)
    return (found.iso_code_639_1.name.lower() if found else None), best.value, "lingua"


@lru_cache
def it2(direction):
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
    from IndicTransToolkit.processor import IndicProcessor
    name = f"ai4bharat/indictrans2-{direction}-dist-200M"
    options = {"revision": TRANSLATORS[direction], "trust_remote_code": True,
               "token": os.getenv("HF_TOKEN") or None}
    tokenizer = AutoTokenizer.from_pretrained(name, **options)
    model = AutoModelForSeq2SeqLM.from_pretrained(
        name, use_safetensors=True, torch_dtype=generation_dtype(), low_cpu_mem_usage=True, **options
    ).to(device()).eval()
    return tokenizer, model, IndicProcessor(inference=True)


def chunks(text, budget=600):
    segments = []
    while len(text) > budget:
        found = max(text.rfind(" ", 0, budget + 1), text.rfind("।", 0, budget))
        offset = found + 1 if found >= budget // 2 else budget
        segments.append(text[:offset].strip())
        text = text[offset:].lstrip()
    if text:
        segments.append(text)
    return segments


def translation_backend():
    return os.getenv("TRANSLATION_MODEL") or ("indictrans2" if os.getenv("HF_TOKEN") else "nllb-ct2")


def translation_provenance():
    backend = translation_backend()
    if backend == "nllb-ct2":
        from .translation_ct2 import REPO, REVISION
        return {"source": REPO, "revision": REVISION, "runtime": "ctranslate2-int8"}
    if backend == "nllb-onnx":
        from .translation_onnx import REPO, REVISION
        return {"source": REPO, "revision": REVISION, "runtime": "onnx-int8"}
    if backend == "nllb":
        return {"source": NLLB, "revision": NLLB_REVISION}
    return {"source": "IndicTrans2", "revision": TRANSLATORS["indic-en"]}


@lru_cache
def nllb_model():
    from transformers import AutoModelForSeq2SeqLM
    return AutoModelForSeq2SeqLM.from_pretrained(
        NLLB, revision=NLLB_REVISION, torch_dtype=generation_dtype(), low_cpu_mem_usage=True
    ).to(device()).eval()


@lru_cache
def nllb_tokenizer(source):
    from transformers import AutoTokenizer
    return AutoTokenizer.from_pretrained(NLLB, revision=NLLB_REVISION, src_lang=LANG[source])


def translate(text, source, target):
    if source == target:
        return clean_translation(text)
    if source not in LANG or target not in LANG or "en" not in {source, target}:
        raise ValueError("Language pair needs manual translation.")
    if translation_backend() == "nllb-ct2":
        from .translation_ct2 import translate_chunks
        return translate_chunks(chunks(text), LANG[source], LANG[target])
    if translation_backend() == "nllb-onnx":
        from .translation_onnx import translate_chunks
        return translate_chunks(chunks(text), LANG[source], LANG[target])
    import torch
    if translation_backend() == "nllb":
        tokenizer = nllb_tokenizer(source)
        encoded = tokenizer(chunks(text), return_tensors="pt", padding=True, truncation=False).to(device())
        if encoded.input_ids.shape[-1] > 512:
            raise ValueError("Translation chunk exceeds the verified token budget.")
        with torch.inference_mode():
            output = nllb_model().generate(**encoded, max_new_tokens=320, num_beams=4,
                                          forced_bos_token_id=tokenizer.convert_tokens_to_ids(LANG[target]))
        if output.shape[-1] >= 320:
            raise ValueError("Translation reached its generation limit.")
        return clean_translation(" ".join(tokenizer.batch_decode(output, skip_special_tokens=True)))
    if translation_backend() != "indictrans2":
        raise ValueError("Unknown translation backend.")
    direction = "en-indic" if source == "en" else "indic-en"
    tokenizer, model, processor = it2(direction)
    batch = processor.preprocess_batch(chunks(text), src_lang=LANG[source], tgt_lang=LANG[target])
    encoded = tokenizer(batch, return_tensors="pt", padding=True, truncation=False).to(device())
    if encoded.input_ids.shape[-1] > 512:
        raise ValueError("Translation chunk exceeds the verified token budget.")
    with torch.inference_mode():
        output = model.generate(**encoded, max_new_tokens=320, num_beams=4)
    if output.shape[-1] >= 320:
        raise ValueError("Translation reached its generation limit.")
    decoded = tokenizer.batch_decode(output, skip_special_tokens=True)
    return clean_translation(" ".join(processor.postprocess_batch(decoded, lang=LANG[target])))


@lru_cache
def transliterator():
    from ai4bharat.transliteration import XlitEngine
    return XlitEngine("hi", beam_width=4, rescore=True)


def transliterate_hinglish(text, protected):
    # Transliterate likely Hindi tokens separately; preserve English and known organization aliases.
    hints = r"\b(?:maine|mujhe|mera|meri|mil[ai]|nahi|abhi|tak|aay[ai]|lekin|se|tha|thi|aur|bhi|kiya|hai|ka|ke|ko)\b"
    def replace(match):
        word = match.group()
        if any(word.casefold() in alias.casefold().split() for alias in protected):
            return word
        return transliterator().translit_word(word, topk=1).get("hi", [word])[0]
    return re.sub(hints, replace, text, flags=re.I)


@lru_cache
def transformer_pipeline(task, model):
    from transformers import pipeline
    resources = json.loads(RESOURCE_FILE.read_text())
    revision = next((v.get("revision") for v in resources.values() if v.get("repo") == model), None)
    options = {"aggregation_strategy": "simple"} if task == "ner" else {}
    if task == "text2text-generation":
        options.update(torch_dtype=generation_dtype(), model_kwargs={"low_cpu_mem_usage": True})
    return pipeline(task, model=model, revision=revision, device=-1, **options)


def fact_spans(text, names=()):
    items = [m.group() for regex in RX.values() for m in re.finditer(regex, text)]
    items.extend(name for name in names if name and name.casefold() in text.casefold())
    return set(items)


def standardize(text, names):
    rewrite = transformer_pipeline("text2text-generation", "google/flan-t5-base")
    output = []
    for part in chunks(text, 450):
        facts = fact_spans(part, names)
        prompt = ("Rewrite this consumer complaint in clear English. Keep every fact, name, amount, "
                  "reference and negation. Return the rewritten complaint only. Complaint: " + part)
        result = rewrite(prompt, max_new_tokens=240, do_sample=False)[0]["generated_text"].strip()
        if (not result or any(x.casefold() not in result.casefold() for x in facts)
                or bool(NEGATION.search(part)) != bool(NEGATION.search(result))
                or fact_spans(result, names) != facts):
            return text, False
        output.append(result)
    return " ".join(output), True


def identify(texts, organizations, ner_spans=()):
    matches = []
    exact_text = " ".join(texts)

    def normalized(value):
        return re.sub(r"[^\w]", "", value.casefold(), flags=re.UNICODE)

    compact_text = normalized(exact_text)
    for org in organizations:
        aliases = [org["name"], *org["aliases"]]
        exact = next((alias for alias in aliases if alias and (
            re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", exact_text, re.I)
            or normalized(alias) in compact_text
        )), None)
        if exact:
            matches.append({"organization_id": org["_id"], "name": org["name"], "sector": org["sector"],
                            "evidence": exact, "score": 1.0, "source": "registry_alias"})
            continue
        spans = list(ner_spans) + re.findall(r"\b[A-Z][A-Za-z]{4,}\b", exact_text)
        score, evidence = max(((difflib.SequenceMatcher(None, alias.casefold(), span.casefold()).ratio(), span)
                               for alias in aliases for span in spans if len(alias) >= 5 and len(span) >= 5),
                              default=(0.0, ""))
        if score >= .88:
            matches.append({"organization_id": org["_id"], "name": org["name"], "sector": org["sector"],
                            "evidence": evidence, "score": round(score, 3), "source": "fuzzy_review_only"})
    return sorted(matches, key=lambda x: (-x["score"], x["name"]))


@lru_cache
def classifier(sector):
    import joblib
    path = model_dir() / f"svm-{sector}.joblib"
    artifact = joblib.load(path)
    artifact["revision"] = sha256(path.read_bytes()).hexdigest()[:16]
    return artifact


def predict(text, sector):
    artifact = classifier(sector)
    model = artifact["model"]
    probabilities = model.predict_proba([text])[0]
    index = int(probabilities.argmax())
    return str(model.classes_[index]), float(probabilities[index]), artifact["threshold"]


@lru_cache
def neural_classifier(family, sector):
    import torch
    from ml.neural import BiLSTM
    if family == "bilstm":
        path = model_dir() / f"bilstm-{sector}.pt"
        artifact = torch.load(path, map_location="cpu", weights_only=True)
        model = BiLSTM(len(artifact["vocabulary"]) + 2, len(artifact["labels"]))
        model.load_state_dict(artifact["state"])
        return model.eval(), None, artifact
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    path = model_dir() / f"distilbert-{sector}"
    artifact = json.loads((path / "calibration.json").read_text())
    return (AutoModelForSequenceClassification.from_pretrained(path, local_files_only=True).eval(),
            AutoTokenizer.from_pretrained(path, local_files_only=True), artifact)


def issue_prediction(text, sector):
    family = os.getenv("ISSUE_MODEL", "svm")
    if family == "svm":
        return (*predict(text, sector), "tfidf-linear-svm", classifier(sector)["revision"])
    if family not in {"bilstm", "distilbert"}:
        raise ValueError("Unknown issue classifier.")
    import torch
    from ml.neural import bilstm_encode
    model, tokenizer, artifact = neural_classifier(family, sector)
    with torch.inference_mode():
        if family == "bilstm":
            ids, mask = bilstm_encode([text], artifact["vocabulary"])
            logits = model(ids, mask)
        else:
            batch = tokenizer([text], max_length=128, truncation=True, return_tensors="pt")
            logits = model(**batch).logits
        p = (logits[0] / artifact["temperature"]).softmax(-1)
        score, index = p.max(0)
    fingerprint = sha256((model_dir() / "metrics.json").read_bytes()).hexdigest()[:16]
    return artifact["labels"][int(index)], float(score), artifact["threshold"], family, fingerprint


@lru_cache
def embeddings():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(DUPLICATES, device=device())


def duplicate_candidates(db, row, text, org_id):
    rows = list(db.tickets.find({"citizen_id": row["citizen_id"], "organization_id": org_id,
        "_id": {"$ne": row["_id"]}, "normalized_english": {"$type": "string"}},
        {"public_id": 1, "normalized_english": 1}).sort("_id", -1).limit(30))
    if not rows:
        return []
    vectors = embeddings().encode([text, *[previous["normalized_english"] for previous in rows]],
                                  normalize_embeddings=True)
    return [{"public_id": previous["public_id"], "similarity": round(float(score), 3)}
            for previous, score in zip(rows, vectors[1:] @ vectors[0]) if score >= .88]


def analyze(db, row):
    if os.getenv("NLP_MODE", "real") == "manual":
        return {"analysis_status": "FAILED", "review_reasons": ["manual_mode"]}
    original = normalize(row["original_text"])
    organizations = list(db.organizations.find({"status": "APPROVED"}))
    names = [name for org in organizations for name in [org["name"], *org["aliases"]]]
    metadata = {}
    reasons = []
    essential_failure = False
    out = {"review_reasons": reasons, "model_metadata": metadata}
    try:
        language, score, source = detect(original, row["preferred_language"])
        out["detected_language"] = language
        metadata["language"] = {"source": source, "score": score}
    except Exception:
        language = None
        reasons.append("language_model_unavailable")
        essential_failure = True
    raw = None
    if language == "en":
        raw = original
        metadata["translation"] = {"source": "english_bypass"}
    elif language in LANG or language == "hinglish":
        try:
            source_text = original
            if language == "hinglish":
                try:
                    source_text = transliterate_hinglish(original, names)
                    metadata["transliteration"] = {"source": "IndicXlit"}
                except Exception:
                    metadata["transliteration"] = {"status": "unavailable",
                                                   "fallback": "direct_romanized_input"}
                    reasons.append("transliteration_unavailable")
            raw = translate(source_text, "hi" if language == "hinglish" else language, "en")
            metadata["translation"] = translation_provenance()
            if language == "hinglish":
                reasons.append("experimental_hinglish")
            if any(item.casefold() not in raw.casefold() for item in fact_spans(original)):
                reasons.append("translation_facts_need_review")
        except Exception:
            reasons.append("translation_model_unavailable")
            essential_failure = True
    else:
        reasons.append("language_uncertain_or_unsupported")
    out["raw_translation"] = raw
    out["normalized_english"] = raw
    out["entities"] = {key: list(dict.fromkeys(re.findall(rx, original + " " + (raw or ""))))
                       for key, rx in RX.items()}
    if not row.get("reference_id"):
        reference_matches = out["entities"]["references"]
        if reference_matches:
            match = reference_matches[0]
            candidates = [value for value in match] if isinstance(match, tuple) else [match]
            out["reference_id"] = next((value for value in candidates if value), None)
    ner_spans = []
    if raw:
        try:
            finds = [entity for part in chunks(raw, 500) for entity in classifier_onnx.entities(part)]
            ner_spans = [entity["word"] for entity in finds if entity["entity_group"] == "ORG"]
            metadata["organization_ner"] = dict(zip(("source", "revision"), classifier_onnx.MODELS["ner"]))
        except Exception:
            metadata["organization_ner"] = {"status": "unavailable"}
        if os.getenv("NLP_NORMALIZE", "false") == "true":
            try:
                out["normalized_english"], kept = standardize(raw, names)
                metadata["normalization"] = {"source": "google/flan-t5-base", "accepted": kept}
                if not kept:
                    reasons.append("normalization_facts_need_review")
            except Exception:
                reasons.append("normalization_model_unavailable")
    candidates = identify([original, raw or ""], organizations, ner_spans)
    out["organization_candidates"] = candidates
    selected = row.get("selected_organization_id")
    selected_org = next((org for org in organizations if org["_id"] == selected), None)
    inferred = candidates[0] if len(candidates) == 1 else None
    org = selected_org or inferred
    if len(candidates) > 1:
        reasons.append("multiple_organizations")
    elif inferred and selected and inferred["organization_id"] != selected:
        reasons.append("organization_conflict")
    elif inferred and inferred["source"] != "registry_alias":
        reasons.append("fuzzy_organization_requires_review")
    elif not inferred and not selected_org:
        reasons.append("organization_unknown")
    registered_names = {name.casefold() for name in names}
    if any(span.casefold() not in registered_names for span in ner_spans):
        reasons.append("unlinked_organization_entity")
    if org:
        out["sector"] = org["sector"]
    english = out["normalized_english"]
    if english and org:
        try:
            category, prob, threshold, family, revision = issue_prediction(english, org["sector"])
            fallback_categories = {
                "ecommerce": (
                    (r"\b(?:damaged|broken|cracked|defective)\b", "DAMAGED_PRODUCT"),
                    (r"\b(?:wrong|incorrect|different) (?:product|item|order)\b", "WRONG_PRODUCT"),
                    (r"\b(?:didn[^a-z]*t (?:come|arrive)|not (?:received|delivered)|missing|late|delayed)\b", "MISSING_ORDER" if re.search(r"(?:didn[^a-z]*t|not|missing)", english, re.I) else "DELIVERY_DELAY"),
                    (r"\b(?:refund|money back|return|replacement)\b", "REFUND_DELAY" if re.search(r"(?:delay|pending|not received|waiting)", english, re.I) else "RETURN_REQUEST"),
                    (r"\b(?:payment|charged|charge)\b", "PAYMENT_FAILURE"),
                ),
                "banking": (
                    (r"\b(?:unauthori[sz]ed|fraud|fraudulent)\b", "UNAUTHORIZED_TRANSACTION"),
                    (r"\b(?:transfer|send|sent)\b", "FAILED_TRANSFER"),
                    (r"\b(?:atm)\b", "ATM_FAILURE"),
                    (r"\b(?:card)\b", "CARD_ISSUE"),
                ),
                "telecom": (
                    (r"\b(?:internet|network|signal|no service)\b", "NETWORK_ISSUE"),
                    (r"\b(?:recharge)\b", "RECHARGE_FAILURE"),
                    (r"\b(?:bill|billing|charged)\b", "BILLING_ISSUE"),
                ),
                "utilities": (
                    (r"\b(?:power|electricity|electric)\b", "POWER_OUTAGE"),
                    (r"\b(?:bill|billing)\b", "BILLING_ISSUE"),
                ),
            }
            for pattern, fallback in fallback_categories.get(org["sector"], ()):
                if re.search(pattern, english, re.I):
                    category = fallback
                    prob = max(prob, 0.55)
                    break
            out["primary_category"] = category
            metadata["primary_category"] = {"source": family, "revision": revision,
                                            "score": prob, "threshold": threshold}
            if prob < threshold:
                reasons.append("category_low_confidence")
            if category == "OTHER":
                reasons.append("category_requires_manual_triage")
            out["secondary_categories"] = [{"category": k, "source": "rule_suggestion"}
                for k, regex in SECONDARY.items() if k != category and re.search(regex, english, re.I)
                and k in categories(org["sector"])]
        except (FileNotFoundError, ValueError):
            reasons.append("category_model_unavailable")
            essential_failure = True
        org_id = org.get("_id", org.get("organization_id"))
        try:
            out["duplicate_candidates"] = duplicate_candidates(db, row, english, org_id)
            metadata["duplicates"] = {"source": DUPLICATES}
        except Exception:
            metadata["duplicates"] = {"status": "unavailable"}
    if english:
        try:
            result = [classifier_onnx.sentiment(part) for part in chunks(english, 500)]
            labels = {}
            for item in result:
                labels[item["label"]] = labels.get(item["label"], 0) + item["score"]
            out["sentiment"] = max(labels, key=labels.get)
            metadata["sentiment"] = {**dict(zip(("source", "revision"), classifier_onnx.MODELS["sentiment"])),
                                     "chunk_count": len(result)}
        except Exception:
            metadata["sentiment"] = {"status": "unavailable"}
        if SAFETY.search(english):
            out.update(priority="high", priority_reason="Safety or unauthorized-transaction rule")
            reasons.append("high_priority_human_review")
        else:
            try:
                priority, score, threshold = predict(english, "urgency")
                out.update(priority=priority, priority_reason="Calibrated urgency classifier")
                metadata["priority"] = {"source": "tfidf-linear-svm", "revision": classifier("urgency")["revision"],
                                        "score": score, "threshold": threshold}
                if score < threshold:
                    reasons.append("urgency_low_confidence")
            except (FileNotFoundError, ValueError):
                essential_failure = True
                reasons.append("urgency_model_unavailable")
    if not reasons and not selected:
        reasons.append("confirm_organization")
    out["analysis_status"] = "FAILED" if essential_failure else ("NEEDS_REVIEW" if reasons else "SUCCEEDED")
    return out
