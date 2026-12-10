from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class AccountState(StrEnum):
    PENDING_DOCUMENTS = "pending_documents"
    SEARCHABLE = "searchable"
    SUSPENDED = "suspended"


class DocumentBackend(Protocol):
    def ocr_pdf(self, pdf: bytes, language: str) -> str:
        """Extract text from a scanned PDF."""

    def create_collection(self, collection: str, dimension: int) -> None:
        """Create the tenant vector collection."""

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed document chunks or a question."""

    def upsert(self, collection: str, vectors: list[dict[str, object]], operation_id: str) -> None:
        """Write vectors under an idempotent operation identifier."""

    def query(self, collection: str, embedding: list[float], top_k: int) -> list[dict[str, object]]:
        """Return matching chunks."""


@dataclass
class TenantAccount:
    tenant_id: str
    state: AccountState = AccountState.PENDING_DOCUMENTS


class AccountNotSearchable(ValueError):
    pass


def split_document(text: str, size: int = 900, overlap: int = 120) -> list[str]:
    normalized = " ".join(text.split())
    if not normalized:
        return []
    step = size - overlap
    return [normalized[start : start + size] for start in range(0, len(normalized), step)]


class TenantDocumentService:
    dimension = 1536

    def __init__(self, backend: DocumentBackend) -> None:
        self.backend = backend
        self.accounts: dict[str, TenantAccount] = {}

    def onboard(self, tenant_id: str, document_id: str, pdf: bytes, language: str) -> int:
        account = self.accounts.setdefault(tenant_id, TenantAccount(tenant_id))
        collection = f"tenant-{tenant_id}"
        text = self.backend.ocr_pdf(pdf, language)
        chunks = split_document(text)
        embeddings = self.backend.embed(chunks)
        self.backend.create_collection(collection, self.dimension)
        vectors: list[dict[str, object]] = []
        for index, (chunk, embedding) in enumerate(zip(chunks, embeddings, strict=True)):
            vectors.append(
                {
                    "id": f"{document_id}:{index}",
                    "values": embedding,
                    "metadata": {"tenant_id": tenant_id, "document_id": document_id, "text": chunk},
                }
            )
        digest = hashlib.sha256(pdf).hexdigest()
        self.backend.upsert(collection, vectors, f"index:{tenant_id}:{document_id}:{digest}")
        account.state = AccountState.SEARCHABLE
        return len(vectors)

    def ask(self, tenant_id: str, question: str, top_k: int) -> list[dict[str, object]]:
        account = self.accounts.get(tenant_id)
        if account is None or account.state is not AccountState.SEARCHABLE:
            raise AccountNotSearchable("tenant documents are not searchable")
        question_embedding = self.backend.embed([question])[0]
        return self.backend.query(f"tenant-{tenant_id}", question_embedding, top_k)

    def suspend(self, tenant_id: str) -> None:
        account = self.accounts.setdefault(tenant_id, TenantAccount(tenant_id))
        account.state = AccountState.SUSPENDED
