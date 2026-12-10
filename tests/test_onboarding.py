import pytest

from tenant_document_search.onboarding import AccountNotSearchable, TenantDocumentService


class RecordingBackend:
    def __init__(self) -> None:
        self.upserted: list[dict[str, object]] = []

    def ocr_pdf(self, pdf: bytes, language: str) -> str:
        return "KYB approval: Northwind LLC. Account review status: approved."

    def create_collection(self, collection: str, dimension: int) -> None:
        assert collection == "tenant-acme"
        assert dimension == 1536

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.25, 0.75] for _ in texts]

    def upsert(self, collection: str, vectors: list[dict[str, object]], operation_id: str) -> None:
        self.upserted = vectors
        assert operation_id.startswith("index:acme:kyb-2026:")

    def query(self, collection: str, embedding: list[float], top_k: int) -> list[dict[str, object]]:
        return [{"score": 0.98, "metadata": self.upserted[0]["metadata"]}]


def test_account_becomes_searchable_only_after_document_indexing() -> None:
    backend = RecordingBackend()
    service = TenantDocumentService(backend)

    with pytest.raises(AccountNotSearchable):
        service.ask("acme", "Was the account approved?", 3)

    indexed = service.onboard("acme", "kyb-2026", b"scanned-pdf", "eng")
    matches = service.ask("acme", "Was the account approved?", 3)

    assert indexed == 1
    assert matches[0]["metadata"]["tenant_id"] == "acme"
    assert "approved" in matches[0]["metadata"]["text"]


def test_suspended_account_cannot_be_searched() -> None:
    service = TenantDocumentService(RecordingBackend())
    service.onboard("acme", "kyb-2026", b"scanned-pdf", "eng")
    service.suspend("acme")

    with pytest.raises(AccountNotSearchable):
        service.ask("acme", "Was the account approved?", 3)
