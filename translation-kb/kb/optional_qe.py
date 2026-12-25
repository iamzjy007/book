"""Optional local E5-style bilingual similarity screening. No downloads.

Supply a trusted local tokenizer.json and a token-embedding ONNX export.
The callback scores paragraph pairs in input order, without comparing titles.
"""
from collections.abc import Mapping
from importlib import import_module
import math
from pathlib import Path


def _libraries():
    try:
        return tuple(import_module(name) for name in ("tokenizers", "numpy", "onnxruntime"))
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        raise RuntimeError("本地语义评分需要可用的 tokenizers、numpy 和 onnxruntime。") from exc


def available() -> bool:
    """Probe only on demand. A CPU model is not required for this check."""
    try:
        _libraries()
    except RuntimeError:
        return False
    return True


def _score(value):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("语义模型返回非有限分值")
    return min(1.0, max(0.0, value))


def make_mock_qe(scores_by_index):
    """Use a sequence of per-pair scores or a sparse zero-based map (default 1)."""
    if isinstance(scores_by_index, Mapping):
        if any(type(k) is not int or k < 0 for k in scores_by_index):
            raise ValueError("模拟评分索引必须是从 0 开始的整数")
        scores = {k: _score(v) for k, v in scores_by_index.items()}
        return lambda pairs: [scores.get(i, 1.0) for i in range(len(pairs))]
    scores = [_score(v) for v in scores_by_index]

    def mock(pairs):
        if len(pairs) != len(scores):
            raise ValueError("模拟评分与输入段数不一致")
        return scores.copy()
    return mock


def _unit(vector):
    length = math.hypot(*vector)
    if not length or not math.isfinite(length):
        raise ValueError("语义向量为空、全零或含无效数值")
    return [value / length for value in vector]


class OnnxBilingualQE:
    """Masked sum pooling over 240-token windows, then L2-normalized cosine."""

    def __init__(self, model_dir: Path, *, threads: int = 4):
        if type(threads) is not int or threads < 1:
            raise ValueError("线程数必须为正整数")
        folder = Path(model_dir)
        if not folder.is_dir():
            raise ValueError("本地语义模型目录不存在")
        tokenizer = folder / "tokenizer.json"
        paths = [folder / name for name in ("model_qint8_avx512_vnni.onnx", "model.onnx")]
        model = next((p for p in paths if p.is_file()), None)
        if not tokenizer.is_file() or model is None:
            raise ValueError("模型目录需要 tokenizer.json 和 model.onnx 或 model_qint8_avx512_vnni.onnx")
        tokenizers, self.np, ort = _libraries()
        try:
            self.tokenizer = tokenizers.Tokenizer.from_file(str(tokenizer))
            self.tokenizer.no_truncation()
            self.tokenizer.no_padding()
            self.start, self.end, self.pad = [self.tokenizer.token_to_id(k) for k in ("<s>", "</s>", "<pad>")]
            if None in (self.start, self.end, self.pad):
                raise ValueError("分词器缺少 E5 所需的特殊词元")
            options = ort.SessionOptions()
            options.intra_op_num_threads = threads
            options.inter_op_num_threads = 1
            self.model = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
            self.inputs = {v.name for v in self.model.get_inputs()}
            required = {"input_ids", "attention_mask"}
            if not required <= self.inputs <= required | {"token_type_ids"}:
                raise ValueError("模型输入不兼容")
        except Exception as exc:
            raise RuntimeError("本地模型或分词器无法加载，请核对 E5 文件和 CPU 支持。") from exc

    def _infer(self, batch):
        np = self.np
        width = max(map(len, batch))
        ids = np.full((len(batch), width), self.pad, dtype=np.int64)
        mask = np.zeros_like(ids)
        for i, tokens in enumerate(batch):
            ids[i, :len(tokens)] = tokens
            mask[i, :len(tokens)] = 1
        feed = dict(input_ids=ids, attention_mask=mask)
        if "token_type_ids" in self.inputs:
            feed["token_type_ids"] = np.zeros_like(ids)
        hidden = self.model.run(None, feed)[0]
        if hidden.ndim != 3 or hidden.shape[:2] != ids.shape:
            raise ValueError("模型须输出逐词向量")
        return np.einsum("ijk,ij->ik", hidden, mask, dtype=np.float64).tolist()

    def _vectors(self, texts):
        encoded = self.tokenizer.encode_batch(["query: " + t for t in texts], add_special_tokens=False)
        chunks = []
        for i, item in enumerate(encoded):
            tokens = item.ids
            if not tokens:
                raise ValueError("分词器未返回词元")
            for j in range(0, len(tokens), 240):
                chunks.append((i, [self.start, *tokens[j:j+240], self.end]))
        chunks.sort(key=lambda item: len(item[1]))
        sums = [None] * len(texts)
        for offset in range(0, len(chunks), 24):
            batch = chunks[offset:offset+24]
            vectors = self._infer([ids for _, ids in batch])
            for (i, _), vector in zip(batch, vectors, strict=True):
                previous = sums[i]
                sums[i] = vector if previous is None else [
                    a + b for a, b in zip(previous, vector, strict=True)]
        return [_unit(vector) for vector in sums]

    def __call__(self, pairs: list[tuple[str, str]]) -> list[float]:
        if not pairs:
            return []
        texts = [text for pair in pairs for text in pair]
        try:
            vectors = self._vectors(texts)
            return [_score(math.fsum(a*b for a, b in zip(left, right, strict=True)))
                    for left, right in zip(vectors[::2], vectors[1::2], strict=True)]
        except Exception as exc:
            raise RuntimeError("本地语义评分失败，请检查输入、模型输出和数值。") from exc
