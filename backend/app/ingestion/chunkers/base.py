"""Chunking iskeleti: strateji (nereden keseriz?) ile sarmalayıcı (geri kalan her şey) ayrı.

Bir STRATEJİ şudur: metni alır, kesim aralıklarını [(başlangıç, bitiş), ...] döndürür.
Sabit boyutlu, cümle farkındalıklı, özyinelemeli... hepsi sadece bu fonksiyonun farklı yazımıdır.
`chunk_document` ise hepsi için ortak işi yapar: sayfaları dolaşır, boş parçaları eler,
numaralandırır, sayfa numarasını ekler.
"""

from collections.abc import Callable
from dataclasses import dataclass

from app.ingestion.parsers.base import ParsedDocument

# metin -> [(başlangıç, bitiş), ...]   (bitiş dahil DEĞİL; Python dilimleme gibi: text[b:e])
Splitter = Callable[[str], list[tuple[int, int]]]


class ChunkingError(Exception):
    """Geçersiz ayar (ör. negatif boyut) ya da hatalı çalışan bir strateji."""


@dataclass(frozen=True)
class Chunk:
    index: int  # tüm doküman boyunca 0'dan başlayan sıra numarası
    text: str
    # 1'den başlar. Sayfası olmayan formatlarda (txt, md) None.
    page_number: int | None
    # Konumlar, parçanın geldiği BİRİMİN metnine göre: sayfalı dokümanda o SAYFANIN metni,
    # sayfasız dokümanda tüm metin. Değişmez kural: unit_text[start:end] == text
    start: int
    end: int

    @property
    def char_count(self) -> int:
        return len(self.text)


def chunk_document(document: ParsedDocument, splitter: Splitter) -> list[Chunk]:
    """Dokümanı, verilen stratejiyle parçalara böler.

    Sayfalı dokümanlarda her sayfa AYRI işlenir: bir parça asla iki sayfaya taşmaz
    (kaynak gösterirken "sayfa 7" diyebilmek için).
    """
    if document.pages is not None:
        units: list[tuple[int | None, str]] = [
            (number, text) for number, text in enumerate(document.pages, start=1)
        ]
    else:
        units = [(None, document.text)]

    chunks: list[Chunk] = []
    for page_number, unit_text in units:
        for start, end in splitter(unit_text):
            if not (0 <= start < end <= len(unit_text)):
                raise ChunkingError(f"Strateji geçersiz aralık döndürdü: ({start}, {end})")

            # Kenardaki boşlukları at ama konumları da buna göre daralt:
            # böylece unit_text[start:end] == text kuralı bozulmaz.
            piece = unit_text[start:end]
            start += len(piece) - len(piece.lstrip())
            end -= len(piece) - len(piece.rstrip())
            if start >= end:  # yalnızca boşluktan oluşuyordu: boş parça üretme
                continue

            chunks.append(
                Chunk(
                    index=len(chunks),
                    text=unit_text[start:end],
                    page_number=page_number,
                    start=start,
                    end=end,
                )
            )
    return chunks
