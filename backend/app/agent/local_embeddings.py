"""A local embedding model for the benchmark (decision 0029), never used in operation.

fastembed runs it with ONNX Runtime on the CPU. The model files are downloaded once from Hugging
Face at a fixed revision. The packages exist only in the benchmark image.
"""

import asyncio
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final

from app.agent.embeddings import EmbedKind
from app.agent.types import AgentStep, RecordStep

LOCAL_MODEL: Final = "jinaai/jina-embeddings-v2-base-de"
LOCAL_REVISION: Final = "3f9eede875721714945b6a99a3198299243cf2be"
_FILES: Final = [
    "config.json",
    "special_tokens_map.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "onnx/model.onnx",
]


class LocalEmbedder:
    def __init__(self, cache_dir: Path) -> None:
        self._cache_dir = cache_dir
        self._model: Any = None

    @property
    def model(self) -> str:
        # Only letters, digits and ".:-": the same rules as model names in the history.
        return f"local:{LOCAL_MODEL.replace('/', '.')}:{LOCAL_REVISION[:7]}"

    def _load(self) -> Any:
        if self._model is None:
            # Imported here: the packages are installed in the benchmark image only.
            from fastembed import TextEmbedding  # noqa: PLC0415
            from huggingface_hub import snapshot_download  # noqa: PLC0415

            path = snapshot_download(
                LOCAL_MODEL,
                revision=LOCAL_REVISION,
                allow_patterns=_FILES,
                cache_dir=str(self._cache_dir),
            )
            self._model = TextEmbedding(
                LOCAL_MODEL, cache_dir=str(self._cache_dir), specific_model_path=path
            )
        return self._model

    def _embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [[float(value) for value in vector] for vector in self._load().embed(list(texts))]

    async def embed(
        self, texts: Sequence[str], kind: EmbedKind, record: RecordStep | None = None
    ) -> list[list[float]]:
        del kind  # the model needs no prefixes for queries or documents
        vectors = await asyncio.to_thread(self._embed, texts)
        if record is not None:
            await record(AgentStep(kind="model", model=self.model, code="ok", duration_ms=0))
        return vectors
