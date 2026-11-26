from app.ingestion.chunkers.base import ChunkingError


def fixed_size_spans(text: str, size: int, overlap: int = 0) -> list[tuple[int, int]]:
    """Her `size` karakterde bir keser. En basit strateji.

    `overlap`: ardışık parçaların ortak karakter sayısı. Adım = size - overlap.
    Örnek (size=5, overlap=2) için "abcdefghijk":  abcde / defgh / ghijk

    DİKKAT: boyutu KARAKTER olarak sayıyoruz, token olarak değil (token'ı Sprint 4'te,
    embedding modelini seçince gerçek tokenizer'la ölçeceğiz). Bilinçli bir basitleştirme.
    Strateji yalnızca sayar: kelimenin, cümlenin ya da kodun ortasından kesebilir. Bu kusuru
    görmek için yazıyoruz; sonraki stratejiler bunu düzeltmeye çalışacak.
    """
    if size <= 0:
        raise ChunkingError("size 0'dan büyük olmalı.")
    if overlap < 0:
        raise ChunkingError("overlap negatif olamaz.")
    if overlap >= size:
        # overlap >= size olursa adım 0 ya da negatif olur: sonsuz döngü.
        raise ChunkingError("overlap, size'dan küçük olmalı.")

    step = size - overlap
    spans: list[tuple[int, int]] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        spans.append((start, end))
        if end == len(text):  # metnin sonuna ulaştık; fazladan, tamamen içeride kalan parça üretme
            break
        start += step
    return spans
