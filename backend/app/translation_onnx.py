"""Greedy CPU decoding for the quantized NLLB encoder and merged decoder."""
from functools import lru_cache

import numpy as np

REPO = "Xenova/nllb-200-distilled-600M"
REVISION = "261c31d1a5732c67cdd16d80e8d6088507c7ccea"
FILES = ("onnx/encoder_model_quantized.onnx", "onnx/decoder_model_merged_quantized.onnx")


@lru_cache
def sessions():
    from huggingface_hub import hf_hub_download
    from onnxruntime import InferenceSession, SessionOptions, GraphOptimizationLevel

    options = SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    options.graph_optimization_level = GraphOptimizationLevel.ORT_DISABLE_ALL
    options.enable_cpu_mem_arena = False
    options.enable_mem_pattern = False
    options.add_session_config_entry("session.disable_prepacking", "1")
    return tuple(InferenceSession(hf_hub_download(REPO, file, revision=REVISION),
                                 sess_options=options, providers=["CPUExecutionProvider"]) for file in FILES)


@lru_cache
def tokenizer_for():
    from huggingface_hub import hf_hub_download
    from tokenizers import Tokenizer
    return Tokenizer.from_file(hf_hub_download(REPO, "tokenizer.json", revision=REVISION))


def initial_cache(inputs):
    return {item.name: np.zeros([size if isinstance(size, int) else 1 if i == 0 else 0
                                 for i, size in enumerate(item.shape)],
                                dtype=np.float16 if item.type == "tensor(float16)" else np.float32)
            for item in inputs if item.name.startswith("past_key_values.")}


def translate_chunks(texts, source, target):
    encoder, decoder = sessions()
    decoder_inputs = {item.name for item in decoder.get_inputs()}
    output_names = [item.name for item in decoder.get_outputs()]
    tokenizer = tokenizer_for()
    target_id = tokenizer.token_to_id(target)
    source_id = tokenizer.token_to_id(source)
    eos = tokenizer.token_to_id("</s>")
    translated = []
    for text in texts:
        sequence = [source_id, *tokenizer.encode(text, add_special_tokens=False).ids, eos]
        if len(sequence) > 512:
            raise ValueError("Translation chunk exceeds the verified token budget.")
        ids = np.array([sequence], dtype=np.int64)
        mask = np.ones_like(ids)
        context = encoder.run(None, {"input_ids": ids, "attention_mask": mask})[0]
        past = initial_cache(decoder.get_inputs())
        token = eos
        output_ids = []
        for step in range(240):
            feeds = {"input_ids": np.array([[token]], dtype=np.int64), "encoder_hidden_states": context,
                     "encoder_attention_mask": mask, "use_cache_branch": np.array([step > 0], dtype=np.bool_),
                     **past}
            result = dict(zip(output_names, decoder.run(None, {k: v for k, v in feeds.items() if k in decoder_inputs})))
            token = target_id if step == 0 else int(result["logits"][0, -1].argmax())
            if token == eos:
                break
            if step:
                output_ids.append(token)
            for key in past:
                value = result.get(key.replace("past_key_values.", "present.", 1))
                if value is not None and value.size:
                    past[key] = value
        else:
            raise ValueError("Translation reached its generation limit.")
        sentence = tokenizer.decode(output_ids, skip_special_tokens=True).strip()
        if not sentence:
            raise ValueError("Translation model returned empty text.")
        translated.append(sentence)
    return " ".join(translated)
