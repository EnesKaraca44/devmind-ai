"""Chunking yöntemlerini SAYIYLA karşılaştırmak için ölçütler.

"Bu yöntem daha iyi görünüyor" yerine "bu yöntem 11 kelimeyi kırıyor, şu 0" diyebilmek için.
Not: bunlar YAPISAL ölçütler (kesim kalitesi). Asıl kalite ölçütü "arama doğru parçayı buluyor mu?"
sorusudur; onu Sprint 6'da (retrieval evaluation) ölçeceğiz.
"""

import re
from dataclasses import dataclass

from app.ingestion.chunkers.base import Chunk
from app.ingestion.parsers.base import ParsedDocument

_WORD = re.compile(r"\w+")


@dataclass(frozen=True)
class ChunkStats:
    chunk_count: int
    average_length: float
    max_length: int
    # Hiçbir parçanın içinde BÜTÜN olarak bulunmayan kelime sayısı
    broken_words: int
    total_words: int
    # Parçaların toplam uzunluğu / orijinal (boşluksuz kenarlı) metin uzunluğu. 1.0 = tekrar yok.
    duplication_ratio: float


def _units(document: ParsedDocument) -> list[tuple[int | None, str]]:
    if document.pages is not None:
        return list(enumerate(document.pages, start=1))
    return [(None, document.text)]


def chunk_stats(document: ParsedDocument, chunks: list[Chunk]) -> ChunkStats:
    broken = total = 0
    source_length = 0
    for page_number, unit_text in _units(document):
        source_length += len(unit_text.strip())
        spans = [(c.start, c.end) for c in chunks if c.page_number == page_number]
        for word in _WORD.finditer(unit_text):
            total += 1
            if not any(start <= word.start() and word.end() <= end for start, end in spans):
                broken += 1

    lengths = [c.char_count for c in chunks]
    return ChunkStats(
        chunk_count=len(chunks),
        average_length=sum(lengths) / len(lengths) if lengths else 0.0,
        max_length=max(lengths, default=0),
        broken_words=broken,
        total_words=total,
        duplication_ratio=sum(lengths) / source_length if source_length else 0.0,
    )
