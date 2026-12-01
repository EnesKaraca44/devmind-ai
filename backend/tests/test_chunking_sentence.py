from functools import partial

import pytest

from app.ingestion.chunkers.base import ChunkingError, chunk_document
from app.ingestion.chunkers.fixed import fixed_size_spans
from app.ingestion.chunkers.sentence import _sentence_spans, sentence_spans
from app.ingestion.chunkers.stats import chunk_stats
from app.ingestion.parsers.base import ParsedDocument


def sentences(text: str) -> list[str]:
    return [text[s:e] for s, e in _sentence_spans(text)]


def chunks_of(text: str, size: int) -> list[str]:
    return [c.text for c in chunk_document(ParsedDocument(text=text), partial(sentence_spans, size=size))]


# ---------- cümle sınırları ----------


def test_basic_sentence_endings():
    assert sentences("Bir. İki! Üç? Dört… Beş") == [
        "Bir.",
        "İki!",
        "Üç?",
        "Dört…",
        "Beş",
    ]


@pytest.mark.parametrize(
    "text",
    [
        "Öğr.Gör. Ali geldi.",  # unvan
        "Prof. Dr. Ayşe anlattı.",
        "Bkz. ek tablo.",
        "Kalem, defter vb. şeyler alındı.",
        "A. Yılmaz yazdı.",  # baş harf
        "Use e.g. lists here.",
    ],
)
def test_abbreviations_do_not_end_sentences(text):
    assert sentences(text) == [text]


@pytest.mark.parametrize(
    "text",
    [
        "#include <stdio.h> satırı gerekir.",
        "Pi yaklaşık 3.14 olur.",
        "list.sort() yerinde sıralar.",
        "Adres www.selcuk.edu.tr şeklindedir.",
    ],
)
def test_dots_without_following_space_do_not_end_sentences(text):
    assert sentences(text) == [text]


def test_closing_quote_stays_with_its_sentence():
    assert sentences('O "Tamam." dedi. Sonra gitti.') == ['O "Tamam." dedi.', "Sonra gitti."]


def test_known_tradeoff_lowercase_start_is_not_a_new_sentence():
    # Bilinen bedel (hata değil, bilinçli tercih): küçük harfle başlayan cümle öncekine eklenir.
    assert sentences("Bitti. sonra gitti.") == ["Bitti. sonra gitti."]


# ---------- toplama ----------


def test_sentences_are_grouped_up_to_size_and_never_split_when_they_fit():
    text = "Kisa bir. Ikinci cumle. Ucuncu cumle burada."
    # 9 + 1 + 14 = 24 karakter: ilk ikisi birlikte 24'e sığar, üçüncü sığmaz
    assert chunks_of(text, 24) == ["Kisa bir. Ikinci cumle.", "Ucuncu cumle burada."]


def test_sentence_longer_than_size_falls_back_to_hard_cut():
    long_sentence = "a" * 25 + "."

    assert chunks_of(long_sentence, 10) == ["a" * 10, "a" * 10, "a" * 5 + "."]


def test_text_without_punctuation_degrades_to_fixed_size():
    # Bilinen zayıflık: slayt maddeleri/kod gibi noktalamasız metinde "cümle" yoktur.
    text = "madde bir\nmadde iki\nmadde uc\nmadde dort"

    assert chunks_of(text, 15) == [
        c.text for c in chunk_document(ParsedDocument(text=text), partial(fixed_size_spans, size=15))
    ]


def test_invalid_size_is_rejected():
    with pytest.raises(ChunkingError):
        sentence_spans("metin", 0)


@pytest.mark.parametrize("size", [5, 20, 60, 500])
def test_invariants(size):
    text = ("Öğr.Gör. Ali geldi. Bu bir deneme cümlesidir! Gerçekten mi? "
            "Evet, list.sort() çalışır.\n\n") * 4
    document = ParsedDocument(text=text)
    chunks = chunk_document(document, partial(sentence_spans, size=size))

    for position, chunk in enumerate(chunks):
        assert chunk.index == position
        assert 0 < chunk.char_count <= size
        assert text[chunk.start : chunk.end] == chunk.text
    visible = lambda s: "".join(s.split())  # noqa: E731
    assert visible("".join(c.text for c in chunks)) == visible(text)  # kayıp/tekrar yok


# ---------- ölçütler ----------


def test_stats_count_broken_words_and_duplication():
    document = ParsedDocument(text="abcdef ghij")
    no_overlap = chunk_document(document, partial(fixed_size_spans, size=4))  # abcd|ef g|hij
    with_overlap = chunk_document(document, partial(fixed_size_spans, size=8, overlap=4))

    plain = chunk_stats(document, no_overlap)
    assert plain.total_words == 2
    assert plain.broken_words == 2  # "abcdef" ve "ghij" ikisi de bölündü
    # "abcd" + "ef g" + "hij" = 11 = kaynak uzunluğu ("ef g"deki boşluk ORTADA, kırpılmaz)
    assert plain.duplication_ratio == pytest.approx(1.0)

    overlapped = chunk_stats(document, with_overlap)  # "abcdef g" | "ef ghij"
    assert overlapped.broken_words == 0  # her kelime en az bir parçada bütün
    assert overlapped.duplication_ratio > 1.0  # bedeli: tekrar


def test_stats_respect_pages():
    document = ParsedDocument(text="ab\n\ncd", pages=["ab", "cd"])
    chunks = chunk_document(document, partial(fixed_size_spans, size=10))

    stats = chunk_stats(document, chunks)

    assert (stats.chunk_count, stats.broken_words, stats.total_words) == (2, 0, 2)
