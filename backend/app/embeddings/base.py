"""Embedding sözleşmesi: kodun geri kalanı "metni vektöre çeviren bir şey var" diye bilir.

Ollama mı, başka bir yerel sunucu mu, testteki sahte sağlayıcı mı: fark etmez. Model ya da sağlayıcı
değişirse yalnızca bu sözleşmeye uyan yeni bir sınıf yazılır (md: "sağlayıcılar arayüz arkasında").
"""

import re
from dataclasses import dataclass
from typing import Protocol

_WHITESPACE = re.compile(r"\s+")


class EmbeddingError(Exception):
    """Embedding üretilemedi. Mesaj kullanıcıya/loga gidebilir: gönderilen METNİ İÇERMEZ."""


@dataclass(frozen=True)
class EmbeddingModelInfo:
    """Vektörlerin hangi "uzaydan" geldiği. Farklı modellerin (hatta aynı modelin farklı
    boyutlarının) vektörleri birbiriyle KARŞILAŞTIRILAMAZ; bu bilgi her vektörle saklanacak."""

    name: str
    dimension: int


class EmbeddingProvider(Protocol):
    def model_info(self) -> EmbeddingModelInfo:
        """Model adı ve GERÇEK vektör boyutu (tahmin değil, ölçülmüş)."""
        ...

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Her metin için bir vektör, AYNI SIRAYLA."""
        ...


def normalize_for_embedding(text: str) -> str:
    """Embedding'e gitmeden önce boşlukları sadeleştirir.

    Temizleyiciler (Sprint 3) konumları korumak için satırları SİLMEDEN boşlukla değiştiriyordu;
    bu yüzden parçalarda uzun boşluk dizileri kalabiliyor. Bunlar anlam taşımaz, token harcar.
    Saklanan parça metni DEĞİŞMEZ; yalnızca modele giden kopya sadeleşir.
    """
    return _WHITESPACE.sub(" ", text).strip()
