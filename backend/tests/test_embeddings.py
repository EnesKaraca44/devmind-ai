"""Embedding birim testleri: GERÇEK MODEL YOK.

Ollama adaptörü, httpx.MockTransport ile kurulan sahte bir HTTP sunucusuna karşı sınanır. Böylece
gerçekte oluşturması zor durumları (404, bozuk cevap, eksik vektör, bağlantı hatası) test edebiliyoruz.
"""

import json
import math

import httpx
import pytest

from app.embeddings.base import EmbeddingError, normalize_for_embedding
from app.embeddings.fake import FakeEmbeddingProvider
from app.embeddings.ollama import OllamaEmbeddingProvider

DIM = 4


def fake_ollama(handler) -> tuple[OllamaEmbeddingProvider, list[dict]]:
    """Sahte Ollama: her isteği kaydeder, cevabı `handler` üretir."""
    requests: list[dict] = []

    def transport(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append(body)
        return handler(body)

    client = httpx.Client(base_url="http://ollama.test", transport=httpx.MockTransport(transport))
    return OllamaEmbeddingProvider("http://ollama.test", "bge-m3", batch_size=3, client=client), requests


def ok(body: dict) -> httpx.Response:
    # Her metin için, metnin uzunluğunu içeren 4 boyutlu bir vektör: sırayı doğrulayabilelim.
    return httpx.Response(200, json={"embeddings": [[float(len(t)), 0.0, 0.0, 1.0] for t in body["input"]]})


# ---------- başarılı yol ----------


def test_model_info_measures_dimension_once_and_caches_it():
    provider, requests = fake_ollama(ok)

    assert provider.model_info().dimension == DIM
    assert provider.model_info().name == "bge-m3"
    assert len(requests) == 1  # ikinci çağrı önbellekten


def test_embed_keeps_order_and_splits_into_batches():
    provider, requests = fake_ollama(ok)
    texts = ["a", "bb", "ccc", "dddd", "eeeee", "ffffff", "g"]

    vectors = provider.embed(texts)

    assert [v[0] for v in vectors] == [1, 2, 3, 4, 5, 6, 1]  # sıra korundu
    embed_calls = [r["input"] for r in requests[1:]]  # ilk istek boyut ölçümü
    assert embed_calls == [["a", "bb", "ccc"], ["dddd", "eeeee", "ffffff"], ["g"]]  # batch_size=3


def test_every_request_disables_silent_truncation():
    provider, requests = fake_ollama(ok)

    provider.embed(["metin"])

    assert all(r["truncate"] is False and r["model"] == "bge-m3" for r in requests)


def test_empty_input_makes_no_request():
    provider, requests = fake_ollama(ok)

    assert provider.embed([]) == []
    assert requests == []


# ---------- hatalı cevaplar ----------


def test_missing_model_gives_a_helpful_message():
    provider, _ = fake_ollama(lambda b: httpx.Response(404, json={"error": "model 'bge-m3' not found"}))

    with pytest.raises(EmbeddingError) as error:
        provider.embed(["x"])

    assert "ollama pull bge-m3" in str(error.value)


@pytest.mark.parametrize("status", [400, 413])
def test_too_long_input_is_reported_whatever_the_status_code(status):
    # Gerçek Ollama aynı durum için bazen 413, bazen 400 döndürdü: mesaja bakıyoruz.
    provider, _ = fake_ollama(
        lambda b: httpx.Response(status, json={"error": "the input length exceeds the context length"})
    )

    with pytest.raises(EmbeddingError) as error:
        provider.embed(["x"])

    assert "küçük parçalara" in str(error.value)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, json={"embeddings": [[1.0, 2.0, 3.0, 4.0]]}),  # 2 metin, 1 vektör
        httpx.Response(200, json={"yanlis_alan": []}),
        httpx.Response(200, content=b"json degil"),
        # NaN, standart JSON'da yok ama ham metin olarak gelebilir ve Python'un json okuyucusu kabul eder
        httpx.Response(200, content=b'{"embeddings": [[1.0, NaN, 0, 0], [1.0, 0, 0, 0]]}'),
        httpx.Response(200, json={"embeddings": [[], [1.0, 0, 0, 0]]}),
        httpx.Response(500, json={"error": "ic hata"}),
    ],
)
def test_malformed_responses_become_embedding_errors(response):
    calls = []

    def handler(body):
        calls.append(body)
        return ok(body) if len(calls) == 1 else response  # boyut ölçümü başarılı, sonrası bozuk

    provider, _ = fake_ollama(handler)

    with pytest.raises(EmbeddingError):
        provider.embed(["bir", "iki"])


def test_inconsistent_dimension_is_detected():
    calls = []

    def handler(body):
        calls.append(body)
        if len(calls) == 1:
            return ok(body)  # boyut 4 olarak ölçüldü
        return httpx.Response(200, json={"embeddings": [[1.0, 2.0] for _ in body["input"]]})  # boyut 2!

    provider, _ = fake_ollama(handler)

    with pytest.raises(EmbeddingError) as error:
        provider.embed(["x"])

    assert "boyut" in str(error.value)


def test_connection_failure_and_timeout_are_reported():
    for exception in (httpx.ConnectError("baglanamadi"), httpx.ReadTimeout("zaman asimi")):

        def handler(body, exc=exception):
            raise exc

        provider, _ = fake_ollama(handler)
        with pytest.raises(EmbeddingError):
            provider.embed(["x"])


def test_error_messages_do_not_leak_the_text_or_server_details():
    provider, _ = fake_ollama(
        lambda b: httpx.Response(500, json={"error": f"failed on input: {b['input'][0]}"})
    )

    with pytest.raises(EmbeddingError) as error:
        provider.embed(["GIZLI-ICERIK"])

    assert "GIZLI" not in str(error.value)


def test_invalid_batch_size_is_rejected():
    with pytest.raises(ValueError):
        OllamaEmbeddingProvider("http://x", "m", batch_size=0)


# ---------- sahte sağlayıcı ve metin sadeleştirme ----------


def test_fake_provider_is_deterministic_normalized_and_counts_calls():
    provider = FakeEmbeddingProvider(dimension=16)

    first, second = provider.embed(["merhaba", "dünya"])
    again = provider.embed(["merhaba"])[0]

    assert first == again  # aynı metin, aynı vektör
    assert first != second
    assert len(first) == 16 == provider.model_info().dimension
    assert math.isclose(math.sqrt(sum(x * x for x in first)), 1.0)
    assert provider.calls == [["merhaba", "dünya"], ["merhaba"]]


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("  int main() {\n                    \n  return 0;  ", "int main() { return 0;"),
        ("Başlık\n\n\tmetin", "Başlık metin"),
        ("   ", ""),
    ],
)
def test_normalize_for_embedding_collapses_whitespace(raw, expected):
    assert normalize_for_embedding(raw) == expected
