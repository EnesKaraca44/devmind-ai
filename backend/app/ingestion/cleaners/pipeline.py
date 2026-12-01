"""Temizlik zinciri: parser'dan çıkan metni chunking'den önce temizler.

Sıra önemlidir:
1. Simge karakterleri: önce bunlar gider; bir başlık satırındaki ikon, satırın sayfalar
   arasında eşleşmesini zorlaştırabilirdi.
2. Tekrarlayan üst/alt bilgi.

İki adım da karakterlerin YERİNİ değiştirmez (silmek yerine boşlukla değiştirir); bu yüzden
temizlenmiş dokümandan çıkan parçaların konumları orijinal sayfalarla hizalı kalır.
"""

from app.ingestion.cleaners.boilerplate import remove_repeated_lines
from app.ingestion.cleaners.icons import remove_icon_characters
from app.ingestion.parsers.base import ParsedDocument


def clean_document(document: ParsedDocument) -> tuple[ParsedDocument, list[str]]:
    """Temizlenmiş dokümanı ve insanın okuyabileceği kısa bir rapor döndürür."""
    report: list[str] = []

    document, icons = remove_icon_characters(document)
    if icons.found and icons.removed:
        report.append(f"{icons.found} simge karakteri temizlendi")
    elif icons.found:
        report.append(f"{icons.found} simge karakteri bulundu ama oran şüpheli, dokunulmadı")

    document, boilerplate = remove_repeated_lines(document)
    if boilerplate.removed_lines:
        report.append(
            f"tekrarlayan satırlar ({boilerplate.affected_pages} sayfa): {boilerplate.removed_lines}"
        )

    return document, report
