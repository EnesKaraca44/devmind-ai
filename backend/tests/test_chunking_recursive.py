from functools import partial

import pytest

from app.ingestion.chunkers.base import ChunkingError, chunk_document
from app.ingestion.chunkers.recursive import recursive_spans, separator
from app.ingestion.chunkers.stats import chunk_stats
from app.ingestion.parsers.base import ParsedDocument


def chunks_of(text: str, size: int, **kwargs) -> list[str]:
    splitter = partial(recursive_spans, size=size, **kwargs)
    return [c.text for c in chunk_document(ParsedDocument(text=text), splitter)]


def test_text_that_fits_is_one_chunk():
    assert chunks_of("Kisa metin.\n\nIki paragraf.", 100) == ["Kisa metin.\n\nIki paragraf."]


def test_paragraphs_are_preferred_over_lines():
    text = "Birinci paragraf.\nDevami.\n\nIkinci paragraf.\nDevami."
    # Her paragraf 25 karaktere sığar, ikisi birlikte sığmaz: paragraf sınırından kesilmeli
    assert chunks_of(text, 30) == ["Birinci paragraf.\nDevami.", "Ikinci paragraf.\nDevami."]


def test_long_paragraph_is_split_at_lines_not_mid_line():
    text = "satir bir\nsatir iki\nsatir uc\nsatir dort"

    assert chunks_of(text, 20) == ["satir bir\nsatir iki", "satir uc\nsatir dort"]


def test_long_line_falls_back_to_sentences_then_words_then_characters():
    assert chunks_of("Bir cumle. Iki cumle.", 12) == ["Bir cumle.", "Iki cumle."]  # cümle
    assert chunks_of("kelime kelime kelime", 13) == ["kelime kelime", "kelime"]  # kelime
    assert chunks_of("a" * 12, 5) == ["aaaaa", "aaaaa", "aa"]  # karakter (son çare)


def test_sentence_level_respects_abbreviations():
    text = "Öğr.Gör. Ali anlatti. Sonra bitti."

    assert chunks_of(text, 25) == ["Öğr.Gör. Ali anlatti.", "Sonra bitti."]


def test_code_line_is_not_split_like_a_sentence():
    # 3.2'de cümle yöntemi bu satırı "World!" sonrasında bölmüştü; satır sığdığı sürece bölünmemeli.
    code = '#include <stdio.h>\nint main() {\nprintf( "Hello, World!" );\nreturn 0;\n}'

    assert 'printf( "Hello, World!" );' in chunks_of(code, 40)[1]


def test_small_pieces_are_merged_up_to_size():
    assert chunks_of("a\nb\nc\nd\ne\nf", 5) == ["a\nb\nc", "d\ne\nf"]


def test_no_word_is_broken_when_every_word_fits():
    text = ("Python'da sıralama için sorted() kullanılır. "
            "Yerinde sıralama list.sort() ile yapılır.\n") * 6
    document = ParsedDocument(text=text)

    chunks = chunk_document(document, partial(recursive_spans, size=40))

    assert chunk_stats(document, chunks).broken_words == 0


def test_custom_levels_can_be_given():
    # Ayırıcı SOLDAKİ parçada kalır: "a|" + "b|" = 4 > 3 birleşemez, "b|" + "c" = 3 birleşir.
    assert chunks_of("a|b|c", 3, levels=[separator("|")]) == ["a|", "b|c"]


def test_trailing_separator_does_not_count_toward_size():
    # "kelime kelime " 14 karakter ama sondaki boşluk kırpılır: 13 = sınıra sığar.
    assert chunks_of("kelime kelime kelime", 13) == ["kelime kelime", "kelime"]


def test_invalid_size_is_rejected():
    with pytest.raises(ChunkingError):
        recursive_spans("metin", 0)


def test_empty_text():
    assert recursive_spans("", 10) == []


@pytest.mark.parametrize("size", [3, 10, 25, 80, 1000])
def test_invariants(size):
    text = (
        "Öğr.Gör. Ali geldi. Bu bir cümle!\n"
        "#include <stdio.h>\nprintf( \"Hello, World!\" );\n\n"
        "Çok uzunbirkelimeburadadurmaktadirveboluneceksonunda tamam.\n"
    ) * 3
    document = ParsedDocument(text=text)

    chunks = chunk_document(document, partial(recursive_spans, size=size))

    for position, chunk in enumerate(chunks):
        assert chunk.index == position
        assert 0 < chunk.char_count <= size
        assert text[chunk.start : chunk.end] == chunk.text
    starts = [c.start for c in chunks]
    assert starts == sorted(starts)
    visible = lambda s: "".join(s.split())  # noqa: E731
    assert visible("".join(c.text for c in chunks)) == visible(text)  # kayıp/tekrar yok


def test_compare_command_prints_all_strategies(tmp_path, capsys):
    from app.ingestion.chunkers.compare import main

    sample = tmp_path / "not.md"
    sample.write_text("# Başlık\n\nBir paragraf. İkinci cümle.\n", encoding="utf-8")

    assert main([str(sample), "--size", "20"]) == 0
    output = capsys.readouterr().out
    for name in ("sabit", "örtüşme", "cümle", "özyinelemeli"):
        assert name in output


def test_compare_command_rejects_unknown_extension(tmp_path):
    from app.ingestion.chunkers.compare import main

    sample = tmp_path / "resim.png"
    sample.write_bytes(b"x")

    assert main([str(sample)]) == 2


def test_same_input_gives_same_chunks():
    text = "Bir.\nIki.\n\nUc dort bes alti yedi."

    assert chunks_of(text, 10) == chunks_of(text, 10)
