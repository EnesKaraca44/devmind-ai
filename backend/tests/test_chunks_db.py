"""chunks tablosu: GERÇEK PostgreSQL + pgvector'e karşı entegrasyon testleri.

DATABASE_URL yoksa atlanır. Her test bir işlem içinde çalışır ve sonunda geri alınır.
Vektörler sahte sağlayıcıdan gelir (gerçek model gerekmez); anlam gerektiren arama testinde
vektörleri elle kuruyoruz ki sonucu önceden bilelim.
"""

import math
import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from app.core.config import DATABASE_URL
from app.embeddings.base import EmbeddingError, EmbeddingModelInfo
from app.embeddings.fake import FakeEmbeddingProvider
from app.infrastructure.database import get_engine
from app.infrastructure.models import (
    STORED_EMBEDDING_DIMENSION,
    Collection,
    Document,
    DocumentChunk,
    check_embedding_compatibility,
)

DIM = STORED_EMBEDDING_DIMENSION
db = pytest.mark.skipif(not DATABASE_URL, reason="DATABASE_URL tanımlı değil")


@pytest.fixture
def session():
    engine = get_engine()
    connection = engine.connect()
    transaction = connection.begin()
    s = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield s
    finally:
        s.close()
        transaction.rollback()
        connection.close()
        engine.dispose()


@pytest.fixture
def document(session) -> Document:
    collection = Collection(name="Deneme")
    session.add(collection)
    session.flush()
    doc = Document(
        collection_id=collection.id,
        filename="not.txt",
        storage_key=f"{uuid.uuid4().hex}.txt",
        mime_type="text/plain",
        file_size=10,
        checksum="a" * 64,
    )
    session.add(doc)
    session.flush()
    return doc


def make_chunk(document, index, vector, **overrides) -> DocumentChunk:
    values = dict(
        document_id=document.id,
        chunk_index=index,
        content=f"parca {index}",
        page_number=None,
        start_offset=index * 10,
        end_offset=index * 10 + 7,
        char_count=7,
        token_count=3,
        embedding=vector,
        embedding_model="fake",
    )
    values.update(overrides)
    return DocumentChunk(**values)


def unit(axis: int, second: int | None = None, weight: float = 0.0) -> list[float]:
    """Elle kurulmuş vektör: bir eksende 1 (isteğe bağlı ikinci eksende `weight`), normalize."""
    v = [0.0] * DIM
    v[axis] = 1.0
    if second is not None:
        v[second] = weight
    norm = math.sqrt(sum(x * x for x in v))
    return [x / norm for x in v]


# ---------- uyumluluk kontrolü (veritabanı gerekmez) ----------


def test_compatible_model_passes():
    check_embedding_compatibility(EmbeddingModelInfo(name="bge-m3", dimension=DIM))


def test_incompatible_model_is_stopped_before_anything_is_written():
    with pytest.raises(EmbeddingError) as error:
        check_embedding_compatibility(EmbeddingModelInfo(name="baska-model", dimension=768))

    assert "migration" in str(error.value) and "768" in str(error.value)


# ---------- veritabanı ----------


@db
def test_chunk_with_embedding_round_trips(session, document):
    vector = FakeEmbeddingProvider(dimension=DIM).embed(["merhaba"])[0]
    session.add(make_chunk(document, 0, vector))
    session.flush()
    session.expire_all()  # bellekteki nesneyi unut: değeri gerçekten veritabanından oku

    stored = session.scalar(select(DocumentChunk).where(DocumentChunk.document_id == document.id))

    assert len(stored.embedding) == DIM
    assert all(math.isclose(a, b, rel_tol=1e-6) for a, b in zip(stored.embedding, vector))
    assert stored.embedding_model == "fake"
    assert stored.extra == {}  # metadata varsayılanı


@db
def test_vector_with_wrong_dimension_is_rejected(session, document):
    session.add(make_chunk(document, 0, [0.1] * 8))

    with pytest.raises(StatementError):  # sürücü ya da veritabanı reddeder; sessizce yazılmaz
        session.flush()


@db
def test_chunk_index_is_unique_within_a_document(session, document):
    session.add(make_chunk(document, 0, unit(0)))
    session.flush()
    session.add(make_chunk(document, 0, unit(1)))

    with pytest.raises(IntegrityError):
        session.flush()


@db
@pytest.mark.parametrize(
    "overrides",
    [
        {"start_offset": 10, "end_offset": 10},  # boş aralık
        {"start_offset": -1, "end_offset": 5},
        {"page_number": 0},  # sayfalar 1'den başlar
    ],
)
def test_invalid_offsets_and_page_numbers_are_rejected(session, document, overrides):
    session.add(make_chunk(document, 0, unit(0), **overrides))

    with pytest.raises(IntegrityError):
        session.flush()


@db
def test_deleting_a_document_deletes_its_chunks(session, document):
    session.add_all([make_chunk(document, i, unit(i)) for i in range(3)])
    session.flush()
    count = select(func.count()).select_from(DocumentChunk).where(
        DocumentChunk.document_id == document.id
    )
    assert session.scalar(count) == 3

    session.delete(document)
    session.flush()

    assert session.scalar(count) == 0  # ON DELETE CASCADE


@db
def test_nearest_chunks_by_cosine_distance(session, document):
    # İlk "anlamsal arama": soruya en yakın parçaları veritabanı sıralıyor (<=> operatörü).
    session.add_all(
        [
            make_chunk(document, 0, unit(0), content="tam eslesme"),
            make_chunk(document, 1, unit(0, 1, 0.5), content="yakin"),
            make_chunk(document, 2, unit(1), content="ilgisiz"),
        ]
    )
    session.flush()
    query_vector = unit(0)
    distance = DocumentChunk.embedding.cosine_distance(query_vector)

    rows = session.execute(
        select(DocumentChunk.content, distance.label("distance"))
        .where(DocumentChunk.document_id == document.id)
        .order_by(distance)
    ).all()

    assert [r.content for r in rows] == ["tam eslesme", "yakin", "ilgisiz"]
    assert math.isclose(rows[0].distance, 0.0, abs_tol=1e-6)  # aynı yön = 0
    assert math.isclose(rows[2].distance, 1.0, abs_tol=1e-6)  # dik = 1
