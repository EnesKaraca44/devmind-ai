"""Testler için sahte embedding sağlayıcı: model, GPU ya da ağ gerektirmez.

md: "Gerçek LLM çağrılarını normal unit testlerde çalıştırma; deterministik mock/fake kullan."
Aynı metin her zaman aynı vektörü verir (deterministik), vektörler normalize edilmiştir.
Vektörlerin ANLAMI YOKTUR: benzer cümleler benzer vektör almaz. Anlam gerektiren testler
gerçek modelle, ayrı ve isteğe bağlı test grubunda yapılır.
"""

import hashlib
import math
import random

from app.embeddings.base import EmbeddingModelInfo


class FakeEmbeddingProvider:
    def __init__(self, dimension: int = 8, name: str = "fake"):
        self._info = EmbeddingModelInfo(name=name, dimension=dimension)
        self.calls: list[list[str]] = []  # testler kaç istek yapıldığını görebilsin

    def model_info(self) -> EmbeddingModelInfo:
        return self._info

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [self._vector(text) for text in texts]

    def _vector(self, text: str) -> list[float]:
        seed = int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")
        rng = random.Random(seed)
        raw = [rng.uniform(-1, 1) for _ in range(self._info.dimension)]
        norm = math.sqrt(sum(x * x for x in raw)) or 1.0
        return [x / norm for x in raw]
