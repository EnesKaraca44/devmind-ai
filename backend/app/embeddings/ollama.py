"""Ollama üzerinden embedding üreten sağlayıcı.

Ölçülerek öğrenilen davranışlar (Ollama 0.40, bge-m3):
- Varsayılan ayarda sınırı aşan metin SESSİZCE KESİLİYOR (~6000 token gönderildi, 2048'i işlendi).
  Bu yüzden "truncate": False gönderiyoruz: sessiz bilgi kaybı yerine görünür bir hata.
- Sınır aşımında hata kodu tutarsız (413 ya da 400); bu yüzden kodlara değil MESAJA bakıyoruz.
- Olmayan model: HTTP 404.
- Bu kurulumda tek bir metin için sınır ~2048 token (Türkçe ≈ 3,5 karakter/token ≈ 7000 karakter).
"""

import math

import httpx

from app.embeddings.base import EmbeddingError, EmbeddingModelInfo

_PROBE_TEXT = "boyut ölçümü"


class OllamaEmbeddingProvider:
    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        batch_size: int = 32,
        timeout: float = 120.0,
        client: httpx.Client | None = None,
    ):
        if batch_size <= 0:
            raise ValueError("batch_size 0'dan büyük olmalı.")
        self._model = model
        self._batch_size = batch_size
        # client parametresi testler için: sahte bir HTTP katmanı (MockTransport) verilebilsin.
        self._client = client or httpx.Client(base_url=base_url, timeout=timeout)
        self._info: EmbeddingModelInfo | None = None

    def model_info(self) -> EmbeddingModelInfo:
        """Boyutu AYARDAN değil, modele bir deneme metni göndererek ölçer (bir kez, sonra önbellek)."""
        if self._info is None:
            vector = self._request([_PROBE_TEXT])[0]
            self._info = EmbeddingModelInfo(name=self._model, dimension=len(vector))
        return self._info

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        dimension = self.model_info().dimension
        vectors: list[list[float]] = []
        # Toplu (batch) gönderim: 7 cümle tek istekte ~50 ms, tek tek göndermekten çok daha hızlı.
        # Ama tek dev istek de belleği zorlar ve bir hata hepsini düşürür; bu yüzden parçalara bölüyoruz.
        for start in range(0, len(texts), self._batch_size):
            batch = texts[start : start + self._batch_size]
            for vector in self._request(batch):
                if len(vector) != dimension:
                    raise EmbeddingError(
                        f"Model beklenmeyen boyutta vektör döndürdü ({len(vector)}, beklenen {dimension})."
                    )
                vectors.append(vector)
        return vectors

    def _request(self, texts: list[str]) -> list[list[float]]:
        try:
            response = self._client.post(
                "/api/embed",
                json={"model": self._model, "input": texts, "truncate": False},
            )
        except httpx.ConnectError:
            raise EmbeddingError(
                "Embedding sunucusuna (Ollama) ulaşılamadı. Ollama çalışıyor mu?"
            ) from None
        except httpx.TimeoutException:
            raise EmbeddingError("Embedding sunucusu zamanında cevap vermedi.") from None
        except httpx.HTTPError:
            raise EmbeddingError("Embedding sunucusuyla iletişim hatası.") from None

        if response.status_code != 200:
            raise EmbeddingError(self._error_message(response))

        try:
            vectors = response.json()["embeddings"]
        except (ValueError, KeyError, TypeError):
            raise EmbeddingError("Embedding sunucusu beklenmeyen bir cevap döndürdü.") from None

        if not isinstance(vectors, list) or len(vectors) != len(texts):
            raise EmbeddingError("Gönderilen metin sayısı ile dönen vektör sayısı uyuşmuyor.")
        for vector in vectors:
            if not vector or not all(isinstance(x, (int, float)) and math.isfinite(x) for x in vector):
                raise EmbeddingError("Embedding sunucusu geçersiz bir vektör döndürdü.")
        return vectors

    def _error_message(self, response: httpx.Response) -> str:
        try:
            detail = str(response.json().get("error", ""))
        except ValueError:
            detail = ""
        if response.status_code == 404:
            return f"Embedding modeli bulunamadı: '{self._model}'. Kurmak için: ollama pull {self._model}"
        if "exceeds the context length" in detail:
            return "Metin, modelin tek seferde okuyabileceği uzunluğu aşıyor; daha küçük parçalara bölünmeli."
        # Sunucunun hata metnini AYNEN geçirmiyoruz: içinde gönderdiğimiz metinden parça olabilir.
        return f"Embedding sunucusu hata döndürdü (HTTP {response.status_code})."
