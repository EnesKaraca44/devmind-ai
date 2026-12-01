from functools import partial

from app.ingestion.chunkers.base import chunk_document
from app.ingestion.chunkers.recursive import recursive_spans
from app.ingestion.cleaners.icons import PRIVATE_USE, remove_icon_characters
from app.ingestion.cleaners.pipeline import clean_document
from app.ingestion.parsers.base import ParsedDocument

ICON = ""  # Özel Kullanım Alanı: ikon yazı tiplerinin kullandığı bölge
ICON_SUPPLEMENTARY = "\U000f0001"  # ek düzlemdeki özel kullanım alanı


def paged(pages: list[str]) -> ParsedDocument:
    return ParsedDocument(text="\n\n".join(p.strip() for p in pages if p.strip()), pages=pages)


def test_icons_are_replaced_with_spaces_and_lengths_are_kept():
    pages = [f"{ICON} Telefon: 0332 {ICON}", f"Adres {ICON_SUPPLEMENTARY}Konya"]

    cleaned, report = remove_icon_characters(paged(pages))

    assert cleaned.pages == ["  Telefon: 0332  ", "Adres  Konya"]
    assert [len(p) for p in cleaned.pages] == [len(p) for p in pages]
    assert ICON not in cleaned.text and ICON_SUPPLEMENTARY not in cleaned.text
    assert (report.found, report.removed) == (3, True)
    assert "temizlendi" in cleaned.warnings[-1]


def test_turkish_letters_emoji_and_symbols_are_not_touched():
    text = "çğıöşü İ € © → \U0001f642 ★"  # emoji, ok, yıldız: anlamlı
    document = ParsedDocument(text=text)

    cleaned, report = remove_icon_characters(document)

    assert cleaned is document
    assert report.found == 0


def test_unpaged_documents_are_cleaned_too():
    cleaned, _ = remove_icon_characters(ParsedDocument(text=f"md {ICON}notu"))

    assert cleaned.text == "md  notu"
    assert cleaned.pages is None


def test_document_without_icons_is_returned_unchanged():
    document = paged(["temiz sayfa", "yine temiz"])

    cleaned, report = remove_icon_characters(document)

    assert cleaned is document
    assert report == report.__class__(found=0, ratio=0.0, removed=False)


def test_suspiciously_many_private_use_characters_are_left_alone_with_a_warning():
    # Bozuk yazı tipi eşlemesi: gerçek harfler bu bölgeye düşmüş olabilir. Sessizce silmemeliyiz.
    pages = [ICON * 30 + " az metin"]

    cleaned, report = remove_icon_characters(paged(pages))

    assert cleaned.pages == pages  # metin DEĞİŞMEDİ
    assert report.removed is False and report.ratio > 0.05
    assert "bozuk" in cleaned.warnings[-1]


def test_a_few_icons_in_a_short_text_are_not_suspicious():
    # 2 simge / 9 görünür karakter = %22, ama sadece 2 adet: bozuk yazı tipi değil, normal ikon.
    cleaned, report = remove_icon_characters(ParsedDocument(text=f"{ICON} not {ICON}"))

    assert report.removed is True
    assert cleaned.text == "  not  "


def test_chunk_offsets_stay_aligned_with_the_original_pages():
    pages = [f"Başlık {ICON}\nBirinci paragraf burada.\n\n{ICON} İkinci kısım."]

    cleaned, _ = remove_icon_characters(paged(pages))
    chunks = chunk_document(cleaned, partial(recursive_spans, size=30))

    assert chunks
    for chunk in chunks:
        original = pages[chunk.page_number - 1][chunk.start : chunk.end]
        # Aynı aralık, orijinalde simgeler boşluğa çevrilince parça metnine birebir eşit.
        assert PRIVATE_USE.sub(" ", original) == chunk.text
        assert ICON not in chunk.text


def test_pipeline_runs_icons_first_then_boilerplate():
    # Üst bilgi satırında simge var: sayfalar arasında aynı satır, simge temizlenince de aynı kalır.
    pages = [f"{ICON} Kurum Adı\nicerik {chr(64 + n)}" for n in range(1, 5)]

    cleaned, report = clean_document(paged(pages))

    assert [[line.strip() for line in p.split("\n") if line.strip()] for p in cleaned.pages] == [
        [f"icerik {chr(64 + n)}"] for n in range(1, 5)
    ]
    assert any("simge" in line for line in report)
    assert any("tekrarlayan" in line for line in report)


def test_pipeline_report_is_empty_for_a_clean_document():
    cleaned, report = clean_document(paged(["bir", "iki", "uc"]))

    assert report == []
    assert cleaned.pages == ["bir", "iki", "uc"]
