import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.embeddings.base import EmbeddingError, EmbeddingModelInfo
from app.infrastructure.database import Base

DOCUMENT_STATUSES = ("pending", "processing", "ready", "failed")

# VERİTABANI sütununun boyutu. Hızlı arama indeksleri (HNSW) sabit boyut istediği için migration'da
# yazılmak ZORUNDA. Modelin boyutu ise ÖLÇÜLÜYOR (embeddings/ollama.py); ikisi
# `check_embedding_compatibility` ile her yazmadan önce karşılaştırılır. Model değişirse: yeni migration.
STORED_EMBEDDING_DIMENSION = 1024


def check_embedding_compatibility(info: EmbeddingModelInfo) -> None:
    """Modelin ölçülen boyutu, sütunun boyutuyla uyuşmuyorsa HİÇBİR ŞEY yazmadan durdurur.

    Uyuşmazlık sessizce geçseydi ya veritabanı hata verirdi ya da (daha kötüsü) farklı
    modellerin vektörleri aynı sütunda karışırdı; md bunu açıkça yasaklıyor.
    """
    if info.dimension != STORED_EMBEDDING_DIMENSION:
        raise EmbeddingError(
            f"'{info.name}' modeli {info.dimension} boyutlu vektör üretiyor, veritabanı sütunu "
            f"{STORED_EMBEDDING_DIMENSION} boyutlu. Model değiştiyse yeni bir migration gerekir."
        )


class Collection(Base):
    """Dokümanları gruplayan klasör gibi bir kavram.

    NOT: md şemasında collections.user_id de var. Kimlik doğrulama Sprint 9'da gelecek;
    user_id'yi o zaman migration ile EKLEYECEĞİZ. Sprint 5'ten (RAG) önce eklenmeli,
    çünkü kullanıcılar arası veri izolasyonu ona bağlı.
    """

    __tablename__ = "collections"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    # passive_deletes: koleksiyon silinince dokümanları Python tek tek silmesin,
    # veritabanındaki ON DELETE CASCADE kuralı halletsin (daha hızlı ve tutarlı).
    documents: Mapped[list["Document"]] = relationship(
        back_populates="collection", passive_deletes=True
    )


class Document(Base):
    """Yüklenen bir dosyanın BİLGİ KARTI. Dosyanın içeriği burada değil, storage'da durur."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'ready', 'failed')", name="status"
        ),
        # Aynı koleksiyona aynı içerik (aynı checksum) iki kez eklenemesin.
        # Açık ad veriyoruz: otomatik ad yalnızca ilk sütunu içerip yanıltıcı olurdu.
        UniqueConstraint("collection_id", "checksum", name="uq_documents_collection_id_checksum"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    collection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE")
    )
    filename: Mapped[str] = mapped_column(String(255))  # temizlenmiş orijinal ad (etiket)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)  # diskteki rastgele ad
    mime_type: Mapped[str] = mapped_column(String(100))
    file_size: Mapped[int] = mapped_column(BigInteger)
    checksum: Mapped[str] = mapped_column(String(64))  # SHA-256 hex
    status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending")
    error_message: Mapped[str | None] = mapped_column(Text)
    page_count: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    collection: Mapped[Collection] = relationship(back_populates="documents")
    # passive_deletes: doküman silinince parçaları veritabanındaki ON DELETE CASCADE silsin.
    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document", passive_deletes=True, order_by="DocumentChunk.chunk_index"
    )


class DocumentChunk(Base):
    """Bir dokümanın arama için ayrılmış PARÇASI ve onun embedding'i (anlam koordinatı).

    Ad notu: chunker'ın bellek içi sonucu `chunkers.base.Chunk`; bu sınıf onun veritabanı karşılığı.
    """

    __tablename__ = "chunks"
    __table_args__ = (
        # Bir dokümanda her sıra numarası bir kez: aynı doküman iki kez parçalanırsa çakışma fark edilir.
        UniqueConstraint("document_id", "chunk_index", name="uq_chunks_document_id_chunk_index"),
        CheckConstraint("start_offset >= 0 AND end_offset > start_offset", name="offsets"),
        CheckConstraint("page_number IS NULL OR page_number >= 1", name="page_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE")  # doküman silinince parçaları da gider
    )
    chunk_index: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)  # parçanın metni (kaynak gösterirken bu gösterilir)
    page_number: Mapped[int | None] = mapped_column(Integer)  # sayfasız formatlarda (txt, md) boş
    # Parçanın, geldiği sayfanın (ya da sayfasız dokümanın) ORİJİNAL metnindeki yeri.
    start_offset: Mapped[int] = mapped_column(Integer)
    end_offset: Mapped[int] = mapped_column(Integer)
    char_count: Mapped[int] = mapped_column(Integer)
    # Modelin gerçekten işlediği token sayısı (Ollama söylüyor). Bilinmiyorsa boş.
    token_count: Mapped[int | None] = mapped_column(Integer)
    embedding: Mapped[list[float]] = mapped_column(Vector(STORED_EMBEDDING_DIMENSION))
    # Vektörün hangi "uzaydan" geldiği: farklı modellerin vektörleri karşılaştırılamaz.
    embedding_model: Mapped[str] = mapped_column(String(100))
    # Ek bilgiler (ör. başlık yolu). "metadata" adı SQLAlchemy'de ayrılmış olduğu için Python'da "extra".
    extra: Mapped[dict] = mapped_column("metadata", JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    document: Mapped["Document"] = relationship(back_populates="chunks")
