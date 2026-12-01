"""Cümle farkındalıklı chunking: cümleyi ortasından kesmemeye çalışır.

1) Cümle sınırlarını bul: noktalama (. ! ? …) + ardından BOŞLUK.
   - Noktadan sonra boşluk yoksa sınır değildir: "stdio.h", "3.14", "list.sort()".
   - Nokta bir kısaltmaya aitse sınır değildir: "Dr.", "Öğr.Gör.", "vb.", "e.g.".
2) Cümleleri boyut sınırına kadar art arda topla.
   - Tek bir cümle sınırdan uzunsa, mecburen sabit boyutla kesilir (sınır hiç aşılmasın diye).

Bilinen zayıflık: noktalama olmayan metin (slayt maddeleri, kod) için "cümle" yoktur; bu durumda
tüm metin tek dev "cümle" olur ve yöntem sabit boyutlu kesime düşer. Özyinelemeli yöntem (3.3)
satır/paragraf sınırlarını da kullanarak bunu çözmeye çalışacak.
"""

import re

from app.ingestion.chunkers.base import ChunkingError
from app.ingestion.chunkers.fixed import fixed_size_spans

# Noktalama dizisi (+ kapanan tırnak/parantez), ARDINDAN boşluk (boşluk eşleşmeye dahil değil)
_SENTENCE_END = re.compile(r"[.!?…]+[\"'”’)\]]*(?=\s)")
_WORD_BEFORE_DOT = re.compile(r"([\w.]+)$")

# Noktası cümle sonu OLMAYAN yaygın kısaltmalar (küçük harfle). Eksiksiz değildir.
ABBREVIATIONS = {
    # Türkçe
    "dr", "prof", "doç", "doc", "öğr", "ogr", "gör", "gor", "yrd", "arş", "ars", "av", "müh",
    "sn", "vb", "vs", "örn", "orn", "bkz", "no", "tel", "s", "sf", "yy", "çev", "ed",
    # İngilizce
    "mr", "mrs", "ms", "st", "vs", "etc", "fig", "eq", "approx",
}


def _is_abbreviation(text: str, dot_index: int) -> bool:
    match = _WORD_BEFORE_DOT.search(text, 0, dot_index)
    if not match:
        return False
    # "Öğr.Gör" -> son parça "Gör";  "e.g" -> "g"
    last = match.group(1).rsplit(".", 1)[-1].lower()
    # Tek harf + nokta genelde baş harf ya da kısaltmadır: "A. Yılmaz", "e.g."
    return last in ABBREVIATIONS or (len(last) == 1 and last.isalpha())


def _next_visible_char(text: str, position: int) -> str:
    rest = text[position:].lstrip()
    return rest[0] if rest else ""


def sentence_boundaries(text: str) -> list[int]:
    """Cümle SONU konumları (noktalamadan hemen sonrası)."""
    ends: list[int] = []
    for match in _SENTENCE_END.finditer(text):
        if match.group().startswith(".") and _is_abbreviation(text, match.start()):
            continue
        # Sonraki harf KÜÇÜKSE cümle büyük ihtimalle devam ediyordur: 'O "Tamam." dedi.'
        # Bedeli: küçük harfle başlatılmış (özensiz yazılmış) yeni cümleler öncekine eklenir.
        if _next_visible_char(text, match.end()).islower():
            continue
        ends.append(match.end())
    return ends


def _sentence_spans(text: str) -> list[tuple[int, int]]:
    """Cümleleri (kenar boşlukları atılmış) aralıklar olarak döndürür."""
    cuts = [0, *sentence_boundaries(text), len(text)]
    spans: list[tuple[int, int]] = []
    for start, end in zip(cuts, cuts[1:]):
        piece = text[start:end]
        stripped_start = start + (len(piece) - len(piece.lstrip()))
        stripped_end = end - (len(piece) - len(piece.rstrip()))
        if stripped_start < stripped_end:
            spans.append((stripped_start, stripped_end))
    return spans


def sentence_spans(text: str, size: int) -> list[tuple[int, int]]:
    if size <= 0:
        raise ChunkingError("size 0'dan büyük olmalı.")

    spans: list[tuple[int, int]] = []
    current: tuple[int, int] | None = None

    for start, end in _sentence_spans(text):
        if end - start > size:
            # Cümle tek başına sınırdan uzun: elimizdekini kapat, cümleyi mecburen sabit boyutla kes.
            if current:
                spans.append(current)
                current = None
            spans.extend((start + s, start + e) for s, e in fixed_size_spans(text[start:end], size))
        elif current is None:
            current = (start, end)
        elif end - current[0] <= size:
            current = (current[0], end)  # cümle mevcut parçaya sığıyor: ekle
        else:
            spans.append(current)  # sığmıyor: parçayı kapat, yenisini bu cümleyle başlat
            current = (start, end)

    if current:
        spans.append(current)
    return spans
