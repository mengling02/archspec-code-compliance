"""BGE 中文句向量编码器（ONNX / CPU）。

用 Qdrant/bge-small-zh-v1.5 的 ONNX 量化版（约 95MB），
onnxruntime 在 CPU 上推理，不依赖 transformers / torch。
分词用模型自带的 vocab.txt 做简化 WordPiece（纯 Python）。

模型放在 models/bge-small-zh/，随项目自包含；
缺失时 register_bge_encoder() 会安静地退回 None，
系统继续用 n-gram —— 保证他人无模型时也能复现。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from archspec.search.semantic import SentenceEncoder, register_encoder

MODEL_DIR = Path(__file__).resolve().parents[3] / "models" / "bge-small-zh"


def _is_continued(char: str) -> bool:
    """判断字符是否应接到前一个 token（## 前缀）。"""
    return bool(re.match(r"^[a-z0-9]$", char, re.I))


class BertTokenizerLite:
    """简化 WordPiece 分词器，够用且零依赖。

    中文按单字切；英文/数字按词切再按 ## 续接；
    与 BERT 原版行为一致到足以产出正确句向量。
    """

    def __init__(self, model_dir: Path) -> None:
        self.vocab = {}
        with open(model_dir / "vocab.txt", encoding="utf-8") as f:
            for i, line in enumerate(f):
                self.vocab[line.strip()] = i
        self.cls = self.vocab["[CLS]"]
        self.sep = self.vocab["[SEP]"]
        self.pad = self.vocab["[PAD]"]
        self.unk = self.vocab["[UNK]"]
        self.max_len = 512

    def _wordpiece(self, word: str) -> list[int]:
        ids = []
        start = 0
        while start < len(word):
            end = len(word)
            token = None
            while start < end:
                piece = word[start:end]
                cand = piece if start == 0 else "##" + piece
                if cand in self.vocab:
                    token = self.vocab[cand]
                    break
                end -= 1
            if token is None:
                ids.append(self.unk)
                start += 1
            else:
                ids.append(token)
                start = end
        return ids

    def encode(self, text: str):
        tokens = [self.cls]
        for part in re.findall(r"[\u4e00-\u9fff]|[a-zA-Z]+|[0-9]+|\S", text or ""):
            if re.match(r"^[\u4e00-\u9fff]$", part) or part.isalnum():
                tokens.extend(self._wordpiece(part.lower() if part.isascii() else part))
            elif part in self.vocab:
                tokens.append(self.vocab[part])
        tokens.append(self.sep)
        tokens = tokens[: self.max_len]
        mask = [1] * len(tokens)
        while len(tokens) < self.max_len:
            tokens.append(self.pad); mask.append(0)
        return tokens, mask


class BgeOnnxEncoder(SentenceEncoder):
    """BGE-small-zh ONNX 编码器，输出 CLS 向量并 L2 归一。"""
    name = "bge-small-zh-onnx"

    def __init__(self, model_dir: Path = MODEL_DIR, batch_size: int = 16) -> None:
        import numpy as np
        import onnxruntime as ort

        self.np = np
        self.batch_size = batch_size
        self.tok = BertTokenizerLite(model_dir)
        self.session = ort.InferenceSession(
            str(model_dir / "model_optimized.onnx"),
            providers=["CPUExecutionProvider"],
        )

    def encode(self, texts: list[str]) -> list[list[float]]:
        np = self.np
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            batch = texts[i:i + self.batch_size]
            ids, masks = [], []
            for t in batch:
                a, b = self.tok.encode(t)
                ids.append(a); masks.append(b)
            feeds = {
                "input_ids": np.array(ids, dtype=np.int64),
                "attention_mask": np.array(masks, dtype=np.int64),
                "token_type_ids": np.zeros_like(ids, dtype=np.int64),
            }
            hidden = self.session.run(["last_hidden_state"], feeds)[0]
            cls = hidden[:, 0, :]
            norm = np.linalg.norm(cls, axis=1, keepdims=True)
            norm = np.where(norm == 0, 1.0, norm)
            cls = cls / norm
            out.extend(cls.tolist())
        return out


def register_bge_encoder(model_dir: Path = MODEL_DIR) -> BgeOnnxEncoder | None:
    """模型存在则注册并返回，否则返回 None（安静回退 n-gram）。"""
    if not (model_dir / "model_optimized.onnx").exists():
        return None
    try:
        enc = BgeOnnxEncoder(model_dir)
    except Exception:
        return None
    register_encoder(enc)
    return enc