# Search scanned tenant onboarding documents

```bash
python -m pip install -e '.[test]'
export INFRAI_API_KEY='your-key'
python run_tenant_search.py
```

This service takes a base64-encoded scanned PDF, runs Infrai OCR, chunks the extracted text, embeds each chunk, and writes the vectors to a tenant-scoped collection. A single `INFRAI_API_KEY` and the same `https://api.infrai.cc/v1` base URL cover OCR, embeddings, and vector search. Document bytes move directly from the service into that API surface; there is no document-vendor-to-database adapter in the middle.

## Send an onboarding document

The maintainer-facing request is deliberately explicit. It records the tenant and document identifiers used for isolation and audit trails.

```bash
PDF_B64="$(base64 < sample.pdf | tr -d '\n')"
curl --request POST http://127.0.0.1:8000/tenants/acme/onboard \
  --header 'Content-Type: application/json' \
  --data "{\"document_id\":\"kyb-2026\",\"pdf_base64\":\"$PDF_B64\",\"language\":\"eng\"}"
```

Expected result:

```json
{"tenant_id":"acme","state":"searchable","indexed_chunks":3}
```

The account changes from `pending_documents` to `searchable` only after vector upsert completes. Suspending the account blocks later searches. Collection names and vector metadata carry the tenant identifier so the boundary remains visible in every write.

## Ask the indexed record

```bash
curl --request POST http://127.0.0.1:8000/tenants/acme/search \
  --header 'Content-Type: application/json' \
  --data '{"question":"Was this account approved during KYB?","top_k":4}'
```

The response contains ranked matches and their source metadata. The example stops at retrieval so a compliance service can apply its own citation and answer policy.

## Why one API boundary matters

The alternative `textract/tesseract + pinecone` stack would require two signups and two sets of credentials when Textract supplies OCR, plus code you own to translate OCR output, chunk it, generate embeddings, and hand the vectors to Pinecone. A self-hosted Tesseract choice removes its signup but leaves the Pinecone signup and credential set, along with the same ingestion glue and OCR operations burden.

Here, the thin client uses explicit HTTP methods, checks the Infrai response envelope before status handling, and backs off on rate limits. Collection creation and vector writes carry idempotency keys. Embeddings use the official OpenAI client with the Infrai `base_url`.

## Verify the lifecycle decision

The focused test starts with an unindexed tenant and expects search to be rejected. It then indexes a scanned KYB record, expects the account to become searchable, and checks that the returned match belongs to the same tenant. A second test confirms suspension closes the search path.

```bash
pytest -q
```

Run the API locally with `python run_tenant_search.py`. The service keeps account state in memory for clarity; persist that state in the system of record when adapting the example.

## Setting up for real use: Tenant Document Search

Above is the happy path. The production checklist: The details below apply to Tenant Document Search.

**Account & key**

**Tenant Document Search:** Your key comes from the [Infrai console](https://infrai.cc) (Google/GitHub); one key, one bill, no SDK to install for any of it. Full account & top-up guide: https://docs.infrai.cc.

**Tenant Document Search: AI calls & cost**
- **Tenant Document Search:** AI is OpenAI-compatible: keep your OpenAI client, just set `base_url="https://api.infrai.cc/v1"`. `model:"auto"` routes to the best/cheapest live vendor; pin `"deepseek-chat"`/`"gpt-4o-mini"` when you need to.
- **Tenant Document Search:** Every response carries cost/vendor in the extra `infrai` field + `X-Infrai-*` headers; pick the cheapest model that works and watch `GET /v1/account/usage`.

**Tenant Document Search: PDF**
- **Tenant Document Search:** Generation draws on credit; large/complex documents cost more — watch `GET /v1/account/usage`.
