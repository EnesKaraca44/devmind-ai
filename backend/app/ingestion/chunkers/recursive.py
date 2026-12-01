"""Özyinelemeli (recursive) chunking: en kaba anlamlı sınırdan kesmeye çalışır.

Sıra: paragraf ("\\n\\n") -> satır ("\\n") -> cümle -> kelime (" ") -> karakter (son çare).

Bir parça sınırdan uzunsa, bir SONRAKİ (daha ince) seviyeyle kendini tekrar çağırır; adı buradan
gelir. Kesildikten sonra küçük komşu parçalar sınır aşılmadan yeniden birleştirilir, böylece
çok küçük parçacıklar oluşmaz.

Cümle seviyesinde basit ". " yerine 3.2'deki `sentence_boundaries` kullanılır: kısaltmalar
("Öğr.Gör.") ve "stdio.h" gibi noktalar cümle sonu sayılmaz.
"""

import re
from collections.abc import Callable

from app.ingestion.chunkers.base import ChunkingError
from app.ingestion.chunkers.fixed import fixed_size_spans
from app.ingestion.chunkers.sentence import sentence_boundaries

# Bir seviye: metin -> kesim konumları (her konum, bir parçanın BİTTİĞİ yer)
Level = Callable[[str], list[int]]


def separator(sep: str) -> Level:
    """Ayırıcıyı soldaki parçaya bırakarak keser: "a\\nb" -> "a\\n" | "b"."""
    pattern = re.compile(re.escape(sep))
    return lambda text: [m.end() for m in pattern.finditer(text)]


DEFAULT_LEVELS: list[Level] = [
    separator("\n\n"),  # paragraf
    separator("\n"),  # satır
    sentence_boundaries,  # cümle
    separator(" "),  # kelime
]


def recursive_spans(
    text: str, size: int, levels: list[Level] | None = None
) -> list[tuple[int, int]]:
    if size <= 0:
        raise ChunkingError("size 0'dan büyük olmalı.")
    if not text:
        return []
    return _split(text, 0, len(text), size, DEFAULT_LEVELS if levels is None else levels)


def _visible_length(text: str, start: int, end: int) -> int:
    """Kenar boşlukları atılmış uzunluk. Parçanın sonundaki ayırıcı (boşluk, satır sonu) zaten
    kırpılacağı için boyuta SAYILMAMALI; sayılırsa sığan parçalar gereksiz yere bölünür."""
    return len(text[start:end].strip())


def _split(
    text: str, start: int, end: int, size: int, levels: list[Level]
) -> list[tuple[int, int]]:
    # Temel durum: zaten sığıyor.
    if _visible_length(text, start, end) <= size:
        return [(start, end)]

    # Son çare: ayırıcı kalmadı, sabit boyutla kes (kelime/karakter ortası olabilir).
    if not levels:
        return [(start + s, start + e) for s, e in fixed_size_spans(text[start:end], size)]

    level, finer = levels[0], levels[1:]
    region = text[start:end]
    cuts = sorted({c for c in level(region) if 0 < c < len(region)})
    if not cuts:
        # Bu seviyenin ayırıcısı bu bölgede yok: bir ince seviyeyi dene.
        return _split(text, start, end, size, finer)

    bounds = [0, *cuts, len(region)]
    pieces: list[tuple[int, int]] = []
    for piece_start, piece_end in zip(bounds, bounds[1:]):
        absolute = (start + piece_start, start + piece_end)
        if _visible_length(text, *absolute) <= size:
            pieces.append(absolute)
        else:
            # Parça hâlâ büyük: daha ince seviyeyle özyinelemeli olarak böl.
            pieces.extend(_split(text, *absolute, size, finer))

    return _merge(text, pieces, size)


def _merge(text: str, pieces: list[tuple[int, int]], size: int) -> list[tuple[int, int]]:
    """Ardışık küçük parçaları, sınır aşılmadan birleştirir (açgözlü: soldan sağa doldur)."""
    merged: list[tuple[int, int]] = []
    for piece_start, piece_end in pieces:
        if merged and _visible_length(text, merged[-1][0], piece_end) <= size:
            merged[-1] = (merged[-1][0], piece_end)
        else:
            merged.append((piece_start, piece_end))
    return merged
