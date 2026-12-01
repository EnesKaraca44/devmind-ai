from functools import partial

import pytest

from app.ingestion.chunkers.base import chunk_document
from app.ingestion.chunkers.recursive import recursive_spans
from app.ingestion.cleaners.boilerplate import remove_repeated_lines
from app.ingestion.parsers.base import ParsedDocument

HEADER = "Öğr.Gör. Ad SOYAD"


def paged(pages: list[str]) -> ParsedDocument:
    return ParsedDocument(text="\n\n".join(p for p in pages if p), pages=pages)


def letter(n: int) -> str:
    # İçerikte rakam yerine harf kullanıyoruz: rakam sayfa numarasıyla karışabilir.
    return chr(64 + n)


def slide(number: int, body: str) -> str:
    return f"{HEADER}\n{body}\nDers Adi - 1 {number}"


def visible_lines(page: str) -> list[str]:
    return [line.strip() for line in page.split("\n") if line.strip()]


def test_header_and_footer_with_changing_page_numbers_are_removed():
    document = paged([slide(n, f"Konu {letter(n)} anlatiliyor") for n in range(1, 6)])

    cleaned, report = remove_repeated_lines(document)

    assert [visible_lines(p) for p in cleaned.pages] == [
        [f"Konu {letter(n)} anlatiliyor"] for n in range(1, 6)
    ]
    assert report.removed_lines == [HEADER, "Ders Adi - 1 1"]
    assert report.affected_pages == 5


def test_footer_in_the_middle_of_the_page_is_also_found():
    # PDF metni çizim sırasıyla çıkar: alt bilgi sayfanın ortasında görünebilir.
    pages = [f"ust {letter(n)}\nDers Adi - 1 {n}\nalt {letter(n)}" for n in range(1, 5)]

    cleaned, _ = remove_repeated_lines(paged(pages))

    assert [visible_lines(p) for p in cleaned.pages] == [
        [f"ust {letter(n)}", f"alt {letter(n)}"] for n in range(1, 5)
    ]


def test_content_repeated_on_some_but_not_almost_all_pages_is_kept():
    # Slayt etiketleri gerçek PDF'te 5/8 sayfada tekrar ediyordu: içerik, silinmemeli.
    pages = [
        f"sayfa {letter(n)}\nPre-processor directives" if n <= 5 else f"sayfa {letter(n)}"
        for n in range(1, 9)
    ]

    cleaned, report = remove_repeated_lines(paged(pages))

    assert cleaned.pages == pages
    assert report.removed_lines == []


def test_lines_repeated_within_a_page_are_kept():
    # Kod satırı her sayfada var AMA bazı sayfalarda birden çok kez: üst/alt bilgi değildir.
    pages = [
        "kod bir\nreturn 0;",
        "kod iki\nreturn 0;\nreturn 0;",
        "kod uc\nreturn 0;",
        "kod dort\nreturn 0;",
    ]

    cleaned, _ = remove_repeated_lines(paged(pages))

    assert cleaned.pages == pages


def test_page_number_only_lines_are_removed():
    pages = [f"icerik {letter(n)}\n{n}" for n in range(1, 5)]

    cleaned, report = remove_repeated_lines(paged(pages))

    assert [visible_lines(p) for p in cleaned.pages] == [[f"icerik {letter(n)}"] for n in range(1, 5)]
    assert report.removed_lines == ["1"]


def test_numbered_content_that_is_not_the_page_number_is_kept():
    # 1. sayfada "Ornek 11", 2. sayfada "Ornek 12"...: sayı sayfa numarası değil, içerik.
    pages = [f"Ornek {n + 10}\nicerik {letter(n)}" for n in range(1, 6)]

    cleaned, _ = remove_repeated_lines(paged(pages))

    assert cleaned.pages == pages


def test_known_limitation_content_numbered_like_the_page_is_removed():
    # Bilinen sınır (belgelemek için): n. sayfadaki "Ornek n" bir sayfa numarası satırından
    # ayırt edilemez ve temizlenir. Gerçek PDF'te bu durum görülmedi.
    pages = [f"Ornek {n}\nicerik {letter(n)}" for n in range(1, 5)]

    _, report = remove_repeated_lines(paged(pages))

    assert report.removed_lines == ["Ornek 1"]


def test_punctuation_only_lines_are_never_candidates():
    pages = [f"metin {letter(n)}\n---" for n in range(1, 5)]

    cleaned, _ = remove_repeated_lines(paged(pages))

    assert cleaned.pages == pages


@pytest.mark.parametrize("count", [1, 2])
def test_too_few_pages_are_left_alone(count):
    pages = [slide(n, "icerik") for n in range(1, count + 1)]

    cleaned, report = remove_repeated_lines(paged(pages))

    assert cleaned.pages == pages
    assert report.removed_lines == []


def test_blank_pages_do_not_count_toward_the_ratio():
    # 2. ve 4. sayfa boş: metinli 3 sayfanın hepsinde üst bilgi var. (Sayfa numaraları 1,3,5.)
    pages = [slide(1, "a"), "", slide(3, "b"), "   ", slide(5, "c")]

    cleaned, _ = remove_repeated_lines(paged(pages))

    assert [visible_lines(p) for p in cleaned.pages] == [["a"], [], ["b"], [], ["c"]]


def test_unpaged_documents_are_left_alone():
    document = ParsedDocument(text=f"{HEADER}\nmetin\n{HEADER}")

    cleaned, report = remove_repeated_lines(document)

    assert cleaned is document
    assert report.removed_lines == []


def test_positions_do_not_shift_so_chunk_offsets_match_the_original_pages():
    pages = [slide(n, f"Konu {letter(n)} burada anlatiliyor.") for n in range(1, 5)]

    cleaned, _ = remove_repeated_lines(paged(pages))
    chunks = chunk_document(cleaned, partial(recursive_spans, size=200))

    assert [len(p) for p in cleaned.pages] == [len(p) for p in pages]
    for chunk in chunks:
        # Parça metni ORİJİNAL sayfada aynı konumda duruyor.
        assert pages[chunk.page_number - 1][chunk.start : chunk.end] == chunk.text
    assert [c.text for c in chunks] == [f"Konu {letter(n)} burada anlatiliyor." for n in range(1, 5)]


def test_document_text_and_warning_are_updated():
    cleaned, _ = remove_repeated_lines(paged([slide(n, f"x{letter(n)}") for n in range(1, 5)]))

    assert HEADER not in cleaned.text
    assert "temizlendi" in cleaned.warnings[-1]


def test_page_x_of_n_footer_is_removed():
    # "Sayfa 3 / 5": toplam sayfa (5) değil, sayfa numarası (3) yok sayılmalı.
    pages = [f"icerik {letter(n)}\nSayfa {n} / 5" for n in range(1, 6)]

    cleaned, report = remove_repeated_lines(paged(pages))

    assert [visible_lines(p) for p in cleaned.pages] == [[f"icerik {letter(n)}"] for n in range(1, 6)]
    assert report.removed_lines == ["Sayfa 1 / 5"]
