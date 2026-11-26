from functools import partial

import pytest

from app.ingestion.chunkers.base import ChunkingError, chunk_document
from app.ingestion.chunkers.fixed import fixed_size_spans
from app.ingestion.parsers.base import ParsedDocument

TURKISH_TEXT = (
    "Python'da liste sıralamak için sorted() kullanılır. "
    "Yerinde sıralama için list.sort() vardır.\n\n"
    "İkincisi yeni liste üretmez; bellek açısından daha ucuzdur.   \n"
) * 5


def doc(text: str) -> ParsedDocument:
    return ParsedDocument(text=text)


def paged(*pages: str) -> ParsedDocument:
    return ParsedDocument(text="\n\n".join(p for p in pages if p), pages=list(pages))


def unit_text(document: ParsedDocument, chunk) -> str:
    return document.text if chunk.page_number is None else document.pages[chunk.page_number - 1]


# ---------- strateji: fixed_size_spans ----------


def test_spans_without_overlap():
    assert fixed_size_spans("abcdefghijk", 5) == [(0, 5), (5, 10), (10, 11)]


def test_spans_with_overlap():
    assert fixed_size_spans("abcdefghijk", 5, overlap=2) == [(0, 5), (3, 8), (6, 11)]


def test_overlap_does_not_create_a_useless_last_chunk():
    # Son parça metnin sonuna ulaştıysa, tamamen onun içinde kalan bir parça daha üretilmemeli.
    assert fixed_size_spans("abcdef", 5, overlap=3) == [(0, 5), (2, 6)]


def test_short_text_is_a_single_span():
    assert fixed_size_spans("kisa", 100) == [(0, 4)]


def test_empty_text_has_no_spans():
    assert fixed_size_spans("", 10) == []


@pytest.mark.parametrize("size, overlap", [(0, 0), (-5, 0), (10, -1), (10, 10), (10, 15)])
def test_invalid_settings_are_rejected(size, overlap):
    with pytest.raises(ChunkingError):
        fixed_size_spans("metin", size, overlap)


# ---------- değişmez kurallar: her ayarda doğru olmalı ----------

SETTINGS = [(10, 0), (25, 5), (50, 0), (50, 49), (7, 3), (1000, 0)]


@pytest.mark.parametrize("size, overlap", SETTINGS)
def test_invariants(size, overlap):
    document = doc(TURKISH_TEXT)
    chunks = chunk_document(document, partial(fixed_size_spans, size=size, overlap=overlap))

    assert chunks, "en az bir parça üretilmeli"
    for position, chunk in enumerate(chunks):
        assert chunk.index == position  # sıra korunur, numaralar ardışık
        assert chunk.text.strip() == chunk.text != ""  # boş ya da kenarı boşluklu parça yok
        assert chunk.char_count <= size  # sınır aşılmaz
        assert unit_text(document, chunk)[chunk.start : chunk.end] == chunk.text  # konumlar doğru
    starts = [c.start for c in chunks]
    assert starts == sorted(starts)  # parçalar metindeki sırayla gelir


@pytest.mark.parametrize("size", [10, 33, 1000])
def test_without_overlap_no_visible_character_is_lost_or_duplicated(size):
    chunks = chunk_document(doc(TURKISH_TEXT), partial(fixed_size_spans, size=size))

    visible = lambda s: "".join(s.split())  # noqa: E731  boşluk dışındaki her karakter
    assert visible("".join(c.text for c in chunks)) == visible(TURKISH_TEXT)


def test_same_input_and_settings_give_same_chunks():
    splitter = partial(fixed_size_spans, size=40, overlap=10)

    assert chunk_document(doc(TURKISH_TEXT), splitter) == chunk_document(doc(TURKISH_TEXT), splitter)


def test_turkish_characters_are_never_split_into_bytes():
    # Python str karakter (kod noktası) üzerinden dilimlenir, byte değil: "ş" ikiye bölünemez.
    chunks = chunk_document(doc("ş" * 25), partial(fixed_size_spans, size=7))

    assert all(set(c.text) == {"ş"} for c in chunks)


# ---------- sayfa sınırları ----------


def test_chunks_never_cross_page_boundaries():
    document = paged("A" * 12, "B" * 12)

    chunks = chunk_document(document, partial(fixed_size_spans, size=10))

    assert [(c.page_number, c.text) for c in chunks] == [
        (1, "A" * 10),
        (1, "AA"),
        (2, "B" * 10),
        (2, "BB"),
    ]


def test_blank_pages_produce_no_chunks_but_keep_page_numbers():
    document = paged("birinci", "", "   ", "dorduncu")

    chunks = chunk_document(document, partial(fixed_size_spans, size=100))

    assert [(c.page_number, c.text) for c in chunks] == [(1, "birinci"), (4, "dorduncu")]
    assert [c.index for c in chunks] == [0, 1]  # boş sayfalar numaralamada boşluk bırakmaz


def test_unpaged_document_has_no_page_numbers():
    chunks = chunk_document(doc("txt ya da md"), partial(fixed_size_spans, size=100))

    assert chunks[0].page_number is None


def test_whitespace_only_document_gives_no_chunks():
    assert chunk_document(doc(" \n\t \n"), partial(fixed_size_spans, size=3)) == []


def test_broken_strategy_is_detected():
    def bad_splitter(text):
        return [(0, len(text) + 5)]  # metnin dışına taşıyor

    with pytest.raises(ChunkingError):
        chunk_document(doc("abc"), bad_splitter)
