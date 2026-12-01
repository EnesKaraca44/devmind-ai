"""Simge (ikon) karakteri temizleme.

Web sayfalarındaki ikonlar (ok, yıldız, telefon...) genelde ikon yazı tipleriyle çizilir ve Unicode'un
ÖZEL KULLANIM ALANI'nı (Private Use Area) kullanır. Bu bölgedeki karakterlerin evrensel bir anlamı
yoktur: aynı kod bir yazı tipinde ok, diğerinde yıldızdır. PDF'ten çıkan metinde anlamsız çöp olarak
kalırlar, embedding'i kirletir ve token bütçesini boşa harcarlar.

Tasarım (boilerplate.py ile aynı): her simge karakteri TEK BİR BOŞLUKLA değiştirilir. Python'da her
karakter tek bir kod noktası olduğu için uzunluk değişmez; parça konumları orijinal sayfayla hizalı kalır.

Güvenlik: Bazı bozuk PDF'ler NORMAL HARFLERİ de bu bölgeye yerleştirir (hatalı yazı tipi eşlemesi).
Simge oranı şüpheli derecede yüksekse metne DOKUNMAYIZ, yalnızca uyarı veririz: sessizce silmek,
kullanıcının gerçek metnini fark ettirmeden yok etmek olurdu.
"""

import re
from dataclasses import dataclass, replace

from app.ingestion.parsers.base import ParsedDocument

# Temel düzlemdeki alan + iki ek düzlemdeki alan (emojiler bu bölgede DEĞİL, onlara dokunulmaz)
PRIVATE_USE = re.compile("[-\U000f0000-\U000ffffd\U00100000-\U0010fffd]")


@dataclass(frozen=True)
class IconReport:
    found: int  # bulunan simge karakteri sayısı
    ratio: float  # simge / boşluk olmayan karakter
    removed: bool  # metin değiştirildi mi? (oran şüpheliyse False)


def _visible_count(text: str) -> int:
    return sum(1 for ch in text if not ch.isspace())


def remove_icon_characters(
    document: ParsedDocument, *, suspicious_ratio: float = 0.05, suspicious_min_count: int = 20
) -> tuple[ParsedDocument, IconReport]:
    source = "".join(document.pages) if document.pages is not None else document.text
    found = len(PRIVATE_USE.findall(source))
    if found == 0:
        return document, IconReport(found=0, ratio=0.0, removed=False)

    ratio = found / max(1, _visible_count(source))
    # Şüpheli saymak için İKİ koşul: oran yüksek VE adet kayda değer. Kısa bir notta 1-2 ikon
    # oranı kolayca %5'i aşar ama bozuk yazı tipi belirtisi değildir (testler yakaladı).
    if ratio > suspicious_ratio and found >= suspicious_min_count:
        warning = (
            f"Metnin %{ratio * 100:.0f}'i özel kullanım alanı karakteri: yazı tipi eşlemesi bozuk "
            "olabilir. Metin değiştirilmedi; çıkarılan metin güvenilir olmayabilir."
        )
        return (
            replace(document, warnings=[*document.warnings, warning]),
            IconReport(found=found, ratio=ratio, removed=False),
        )

    blank = lambda text: PRIVATE_USE.sub(" ", text)  # noqa: E731  1 karakter -> 1 boşluk
    cleaned = replace(
        document,
        text=blank(document.text),
        pages=[blank(page) for page in document.pages] if document.pages is not None else None,
        warnings=[*document.warnings, f"{found} simge (ikon) karakteri temizlendi."],
    )
    return cleaned, IconReport(found=found, ratio=ratio, removed=True)
