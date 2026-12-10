from __future__ import annotations

import base64
import os
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .infrai_client import InfraiClient, InfraiError
from .onboarding import AccountNotSearchable, TenantDocumentService


class OnboardTenantRequest(BaseModel):
    document_id: str = Field(min_length=1)
    pdf_base64: str = Field(min_length=1)
    language: str = "eng"


class SearchTenantRequest(BaseModel):
    question: str = Field(min_length=1)
    top_k: int = Field(default=4, ge=1, le=20)


class OnboardTenantResponse(BaseModel):
    tenant_id: str
    state: str
    indexed_chunks: int


class SearchTenantResponse(BaseModel):
    tenant_id: str
    matches: list[dict[str, Any]]


def create_app(service: TenantDocumentService | None = None) -> FastAPI:
    app = FastAPI(title="Tenant document search")
    runtime_service = service

    def active_service() -> TenantDocumentService:
        nonlocal runtime_service
        if runtime_service is None:
            api_key = os.environ["INFRAI_API_KEY"]
            runtime_service = TenantDocumentService(InfraiClient(api_key))
        return runtime_service

    @app.post("/tenants/{tenant_id}/onboard", response_model=OnboardTenantResponse)
    def onboard(tenant_id: str, request: OnboardTenantRequest) -> OnboardTenantResponse:
        try:
            pdf = base64.b64decode(request.pdf_base64, validate=True)
            count = active_service().onboard(tenant_id, request.document_id, pdf, request.language)
            return OnboardTenantResponse(tenant_id=tenant_id, state="searchable", indexed_chunks=count)
        except (ValueError, InfraiError) as exc:
            status = exc.status_code if isinstance(exc, InfraiError) and exc.status_code < 500 else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc

    @app.post("/tenants/{tenant_id}/search", response_model=SearchTenantResponse)
    def search(tenant_id: str, request: SearchTenantRequest) -> SearchTenantResponse:
        try:
            matches = active_service().ask(tenant_id, request.question, request.top_k)
            return SearchTenantResponse(tenant_id=tenant_id, matches=matches)
        except AccountNotSearchable as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except InfraiError as exc:
            status = exc.status_code if exc.status_code < 500 else 502
            raise HTTPException(status_code=status, detail=str(exc)) from exc

    @app.post("/tenants/{tenant_id}/suspend")
    def suspend(tenant_id: str) -> dict[str, str]:
        active_service().suspend(tenant_id)
        return {"tenant_id": tenant_id, "state": "suspended"}

    return app


app = create_app()
