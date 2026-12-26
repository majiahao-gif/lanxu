"""Offline quantized CPU inference. No remote code, API keys or network requests."""

import os
from functools import lru_cache
import threading
from pathlib import Path

ROOT = Path(os.environ.get("LAN_MODELS", "/lan_models"))
_lock = threading.RLock()
_models = {}


@lru_cache(maxsize=1)
def enabled():
    return (ROOT / "zh/model.onnx").is_file()


def _load(name):
    import onnxruntime as ort
    from tokenizers import Tokenizer

    if name not in _models:
        options = ort.SessionOptions()
        options.intra_op_num_threads = max(1, int(os.getenv("LAN_THREADS", "3")))
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        options.add_session_config_entry("session.inter_op.allow_spinning", "0")
        session = ort.InferenceSession(
            str(ROOT / name / "model.onnx"),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        tok = Tokenizer.from_file(str(ROOT / name / "tokenizer.json"))
        tok.enable_truncation(max_length=192 if name == "zh" else 224)
        pad = "[PAD]" if name == "zh" else "<pad>"
        tok.enable_padding(pad_token=pad, pad_id=tok.token_to_id(pad))
        _models[name] = (tok, session)
    return _models[name]


def _batch(name, texts):
    import numpy as np

    with _lock:
        tok, session = _load(name)
        tokens = tok.encode_batch(texts)
        arrays = {
            "input_ids": [t.ids for t in tokens],
            "attention_mask": [t.attention_mask for t in tokens],
            "token_type_ids": [t.type_ids for t in tokens],
        }
        inputs = {
            arg.name: np.asarray(arrays[arg.name], dtype=np.int64) for arg in session.get_inputs()
        }
        output = session.run(None, inputs)[0]
        if name == "zh":
            v = output[:, 0, :] if output.ndim == 3 else output
            assert v.shape[1] == 512
            output = v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
        else:
            output = output.reshape(-1)
        if not np.isfinite(output).all() or len(output) != len(texts):
            raise ValueError("unexpected inference output")
        return output.tolist()


def encode(texts, query=False):
    if query:
        texts = ["为这个句子生成表示以用于检索相关文章：" + t for t in texts]
    return [x for i in range(0, len(texts), 16) for x in _batch("zh", texts[i : i + 16])]


def score(query, texts):
    return [
        x
        for i in range(0, len(texts), 8)
        for x in _batch("rank", [(query, t) for t in texts[i : i + 8]])
    ]
