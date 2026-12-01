"""Chunking yöntemlerini bir dosya üzerinde karşılaştıran komut.

Kullanım (backend klasöründe):
    .venv\\Scripts\\python.exe -m app.ingestion.chunkers.compare DOSYA.pdf --size 200 [--size 400 ...]

Dosya yalnızca bu bilgisayarda okunur; hiçbir yere gönderilmez ve veritabanına yazılmaz.
"""

import argparse
import sys
from functools import partial
from pathlib import Path

from app.ingestion.chunkers.base import Splitter, chunk_document
from app.ingestion.chunkers.fixed import fixed_size_spans
from app.ingestion.chunkers.recursive import recursive_spans
from app.ingestion.chunkers.sentence import sentence_spans
from app.ingestion.chunkers.stats import ChunkStats, chunk_stats
from app.ingestion.cleaners.boilerplate import remove_repeated_lines
from app.ingestion.parsers.base import ParsedDocument
from app.ingestion.parsers.pdf import PdfParser
from app.ingestion.parsers.text import TextParser

_PARSERS = {".pdf": PdfParser(), ".txt": TextParser(), ".md": TextParser()}


def strategies(size: int) -> list[tuple[str, Splitter]]:
    overlap = max(1, size // 7)  # ~%15 örtüşme
    return [
        ("sabit", partial(fixed_size_spans, size=size)),
        (f"sabit+örtüşme {overlap}", partial(fixed_size_spans, size=size, overlap=overlap)),
        ("cümle", partial(sentence_spans, size=size)),
        ("özyinelemeli", partial(recursive_spans, size=size)),
    ]


def compare(document: ParsedDocument, size: int) -> list[tuple[str, ChunkStats]]:
    return [
        (name, chunk_stats(document, chunk_document(document, splitter)))
        for name, splitter in strategies(size)
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Chunking yöntemlerini karşılaştır")
    parser.add_argument("file", type=Path)
    parser.add_argument("--size", type=int, action="append", help="karakter cinsinden boyut")
    parser.add_argument(
        "--clean", action="store_true", help="önce tekrarlayan üst/alt bilgiyi temizle"
    )
    args = parser.parse_args(argv)

    extension = args.file.suffix.lower()
    if extension not in _PARSERS:
        print(f"Desteklenmeyen uzantı: {extension}", file=sys.stderr)
        return 2
    document = _PARSERS[extension].parse(args.file.read_bytes())

    if args.clean:
        document, report = remove_repeated_lines(document)
        print(f"Temizlenen satırlar ({report.affected_pages} sayfa): {report.removed_lines or 'yok'}")

    for size in args.size or [200]:
        print(f"\nboyut = {size} karakter")
        print(f"{'yöntem':22} | parça | ort.uzun | en uzun | kırık kelime | tekrar")
        for name, s in compare(document, size):
            print(
                f"{name:22} | {s.chunk_count:5} | {s.average_length:8.0f} | {s.max_length:7} |"
                f" {s.broken_words:4} / {s.total_words:<5} | {s.duplication_ratio:.2f}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
