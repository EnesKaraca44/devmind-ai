"""Tekrarlayan üst/alt bilgi (boilerplate) temizleme.

Sorun: "Öğr.Gör. Mustafa GÖKMEN" ya da "Computer Programming - 1 7" gibi satırlar HER sayfada
geçer. Aramada gürültü yapar (her parça eşleşir), embedding'leri birbirine benzetir, yer kaplar.

Kurallar (gerçek bir ders notu PDF'inde ölçülerek seçildi):
1. Satır, metin içeren sayfaların neredeyse HEPSİNDE geçmeli (varsayılan ≥ %85).
   Slayt etiketleri gibi gerçek içerik 5/8 sayfada tekrar edebiliyordu: elenir.
2. Satır her sayfada EN FAZLA BİR KEZ geçmeli. Kod satırları ("}", "return 0;") bir sayfada
   birden çok kez geçebilir: elenir. Gerçek üst/alt bilgi sayfada bir kez yer alır.
3. KONUMA bakılmaz: PDF metni çizim sırasıyla çıktığı için alt bilgi sayfanın ortasında
   (ör. 9. satır) görünebiliyor.
Karşılaştırmada yalnızca SAYFA NUMARASI yok sayılır: 2. sayfadaki "... - 1 2" ile 7. sayfadaki
"... - 1 7" aynı satır sayılır. Bilinen sınır: basılı sayfa numarası PDF'in sayfa sırasından
farklıysa (ör. kapak sayılmamışsa) bu tür alt bilgiler yakalanmaz.

Tasarım: satır SİLİNMEZ, aynı uzunlukta BOŞLUKLA değiştirilir. Böylece hiçbir karakterin yeri
kaymaz; chunk konumları (start/end) ORİJİNAL sayfaya göre geçerli kalır (kaynağı PDF'te
vurgulamak için). Bedeli: satır sayfanın ortasındaysa parça içinde boşluk dizisi kalır;
embedding'den önce boşlukları sadeleştirmek gerekir (Sprint 4).
"""

import math
import re
from collections import Counter
from dataclasses import dataclass, replace

from app.ingestion.parsers.base import ParsedDocument

_DIGITS = re.compile(r"\d+")


@dataclass(frozen=True)
class CleaningReport:
    # Temizlenen her satır türünden bir örnek (orijinal yazımıyla)
    removed_lines: list[str]
    affected_pages: int


def _keys(line: str, page_number: int) -> set[str]:
    """Bir satırın karşılaştırma anahtar ADAYLARI.

    Boşluklar sadeleşir, büyük/küçük harf yok sayılır ve o sayfanın numarasına eşit sayılardan
    BİRİ '#' olur. Hangisinin sayfa numarası olduğunu TAHMİN ETMEYİZ; her olasılık ayrı bir aday
    olur, veriyi sayınca hangisi neredeyse her sayfada geçiyorsa o kazanır:
      1. sayfada "Ders - 1 1"   -> {"ders - # 1", "ders - 1 #"}   (ders no da 1)
      5. sayfada "Sayfa 5 / 5"  -> {"sayfa # / 5", "sayfa 5 / #"} (toplam da 5)
    (İki sabit kural denendi: "tüm rakamlar" numaralı içeriği siliyordu, "sonuncu rakam"
    "Sayfa 5 / 5"i kaçırıyordu; ikisini de testler yakaladı.)

    Sayfa numarası içermeyen satırın tek adayı kendisidir. Harf/rakam içermeyen satırlar
    ("}", "---") hiç aday üretmez.
    """
    stripped = line.strip()
    if not any(ch.isalnum() for ch in stripped):
        return set()
    normalized = " ".join(stripped.split())
    matches = [m for m in _DIGITS.finditer(normalized) if int(m.group()) == page_number]
    if not matches:
        return {normalized.casefold()}
    return {
        (normalized[: m.start()] + "#" + normalized[m.end() :]).casefold() for m in matches
    }


def remove_repeated_lines(
    document: ParsedDocument, *, min_pages: int = 3, min_ratio: float = 0.85
) -> tuple[ParsedDocument, CleaningReport]:
    unchanged = (document, CleaningReport(removed_lines=[], affected_pages=0))
    if document.pages is None:
        return unchanged  # sayfasız formatlarda (txt, md) "her sayfada tekrar" kavramı yok

    numbered = list(enumerate(document.pages, start=1))
    text_pages = [(number, page) for number, page in numbered if page.strip()]
    if len(text_pages) < min_pages:
        return unchanged  # 2 sayfada "çoğunluk" anlamsız: yanlış pozitif riski çok yüksek

    pages_containing: Counter[str] = Counter()
    repeated_within_a_page: set[str] = set()
    for number, page in text_pages:
        counts = Counter(key for line in page.split("\n") for key in _keys(line, number))
        pages_containing.update(counts.keys())
        repeated_within_a_page.update(k for k, n in counts.items() if n > 1)

    needed = math.ceil(min_ratio * len(text_pages))
    boilerplate = {
        key
        for key, count in pages_containing.items()
        if count >= needed and key not in repeated_within_a_page
    }
    if not boilerplate:
        return unchanged

    examples: dict[str, str] = {}
    cleaned_pages: list[str] = []
    affected = 0
    for number, page in numbered:
        lines = page.split("\n")
        changed = False
        for i, line in enumerate(lines):
            matched = sorted(_keys(line, number) & boilerplate)
            if matched:
                examples.setdefault(matched[0], line.strip())
                lines[i] = " " * len(line)  # aynı uzunluk: konumlar kaymaz
                changed = True
        cleaned_pages.append("\n".join(lines))
        affected += changed

    cleaned = replace(
        document,
        pages=cleaned_pages,
        text="\n\n".join(page.strip() for page in cleaned_pages if page.strip()),
        warnings=[
            *document.warnings,
            f"{len(boilerplate)} tekrarlayan satır türü {affected} sayfadan temizlendi.",
        ],
    )
    return cleaned, CleaningReport(removed_lines=list(examples.values()), affected_pages=affected)
