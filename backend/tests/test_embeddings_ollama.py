"""GERÇEK model testleri: ayrı ve isteğe bağlı (md: "Gerçek model testlerini ayrı tut").

Normalde ATLANIR. Çalıştırmak için (Ollama açık ve `ollama pull bge-m3` yapılmışken):
    $env:RUN_OLLAMA_TESTS = "1"; .\\.venv\\Scripts\\python.exe -m pytest -m ollama -q
"""

import math
import os

import pytest

from app.core.config import EMBEDDING_MODEL, OLLAMA_BASE_URL
from app.embeddings.base import EmbeddingError
from app.embeddings.ollama import OllamaEmbeddingProvider

pytestmark = [
    pytest.mark.ollama,
    pytest.mark.skipif(os.getenv("RUN_OLLAMA_TESTS") != "1", reason="RUN_OLLAMA_TESTS=1 değil"),
]


@pytest.fixture(scope="module")
def provider():
    return OllamaEmbeddingProvider(OLLAMA_BASE_URL, EMBEDDING_MODEL)


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b)) / (
        math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    )


def test_dimension_is_measured_from_the_model(provider):
    info = provider.model_info()
    vector = provider.embed(["merhaba"])[0]

    assert info.dimension > 0
    assert len(vector) == info.dimension  # ölçülen boyut, gerçek çıktıyla tutarlı


def test_meaning_beats_shared_words(provider):
    question, related, unrelated = provider.embed(
        [
            "Bir listeyi küçükten büyüğe nasıl sıralarım?",
            "Python'da sorted() fonksiyonu elemanları artan sırada döndürür.",
            "Konya'da yarın hava güneşli olacak.",
        ]
    )

    assert cosine(question, related) > cosine(question, unrelated) + 0.1


def test_too_long_text_is_rejected_instead_of_silently_truncated(provider):
    with pytest.raises(EmbeddingError) as error:
        provider.embed(["kelime " * 5000])

    assert "küçük parçalara" in str(error.value)
