from __future__ import annotations

import base64
import time
from typing import Any

import httpx
from openai import OpenAI


class InfraiError(Exception):
    def __init__(self, code: str, detail: dict[str, Any], status_code: int) -> None:
        super().__init__(detail.get("message", code))
        self.code = code
        self.detail = detail
        self.status_code = status_code


class InfraiClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.infrai.cc/v1",
        http: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._http = http or httpx.Client()
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._openai = OpenAI(api_key=api_key, base_url=base_url)

    def _post(
        self,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        data: dict[str, str] | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        headers = dict(self._headers)
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        for attempt in range(4):
            response = self._http.request(
                method="POST",
                url=f"{self._base_url}{path}",
                headers=headers,
                json=json,
                data=data,
            )
            if response.status_code == 429 and attempt < 3:
                delay = float(response.headers.get("Retry-After", 2**attempt))
                time.sleep(delay)
                continue

            try:
                envelope = response.json()
            except ValueError:
                response.raise_for_status()
                raise RuntimeError("Infrai returned a non-JSON response")

            if not envelope.get("ok"):
                error = envelope.get("error") or {}
                raise InfraiError(
                    str(error.get("code", "INFRAI_REQUEST_REJECTED")),
                    error,
                    response.status_code,
                )
            response.raise_for_status()
            return envelope["data"]

        raise RuntimeError("retry loop exited unexpectedly")

    def ocr_pdf(self, pdf: bytes, language: str) -> str:
        data = self._post(
            "/pdf/ocr",
            json={
                "pdf": base64.b64encode(pdf).decode("ascii"),
                "lang": language,
                "quality": "quality",
            },
        )
        return str(data["text"])

    def create_collection(self, collection: str, dimension: int) -> None:
        self._post(
            "/vector/collection/create",
            json={
                "collection": collection,
                "dimension": dimension,
                "metric": "cosine",
                "metadata": {"purpose": "tenant-compliance-documents"},
            },
            idempotency_key=f"collection:{collection}",
        )

    def embed(self, texts: list[str]) -> list[list[float]]:
        result = self._openai.embeddings.create(
            model="text-embedding-3-small",
            input=texts,
            dimensions=1536,
        )
        return [item.embedding for item in result.data]

    def upsert(self, collection: str, vectors: list[dict[str, Any]], operation_id: str) -> None:
        self._post(
            "/vector/upsert",
            json={"collection": collection, "vectors": vectors},
            idempotency_key=operation_id,
        )

    def query(self, collection: str, embedding: list[float], top_k: int) -> list[dict[str, Any]]:
        data = self._post(
            "/vector/query",
            json={
                "collection": collection,
                "embedding": embedding,
                "top_k": top_k,
                "filter": {},
                "include_metadata": True,
            },
        )
        return list(data["matches"])
