# AI Job Intelligence

## Release P2.2 + P3 (English)

Production-mode local release: FastAPI, PostgreSQL/pgvector, worker, and an
independent hourly scheduler run as separate non-root containers. Authentication,
profiles, shortlist, evidence-backed matching, opt-in monitoring, local
notification inbox/outbox, source leases, retries, and stale-run recovery are
database-backed. External delivery is intentionally disabled until an authorized
provider and consent are configured.

Architecture: sources → leased ingest queue → worker/extraction → PostgreSQL +
pgvector → rules/embedding hybrid search and profile matching → inbox/outbox.
Rules decide eligibility; embeddings improve retrieval and never override hard
eligibility. `needs_verification` remains separate from `eligible`. Partial
crawls do not close jobs; closure requires the existing consecutive-miss policy.

Quick start:

```bash
cp .env.example .env   # set secrets; never commit .env
docker compose up --build -d
curl http://127.0.0.1:8000/ready
```

The API is bound to localhost by default; set `API_PORT` for another local port.
TLS/reverse-proxy guidance is in [`nginx/README.md`](nginx/README.md). Backup a
volume with `docker compose exec -T db pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" > backup.sql`;
restore only into a stopped disposable target with `psql`, then run migrations.
Rollback is the previous image plus the previous migration; preserve the volume
until verification completes.

## Release P2.2 + P3 (日本語)

FastAPI、PostgreSQL/pgvector、worker、毎時 scheduler を分離した非 root の
production-mode ローカル構成です。認証、プロフィール、shortlist、根拠付き
matching、同意済み monitoring、通知 inbox/outbox、source lease、retry、停止後の
queue 復旧を実装しています。外部通知は、認可された provider と明示的な同意が
設定されるまで無効です。ルールが eligibility を決定し、embedding は検索を改善
するだけです。`needs_verification` は `eligible` と別に扱い、partial crawl では
求人を閉じません。

## Portfolio demo (60 seconds)

1. Open the dashboard and sign in.
2. Search a source-backed vacancy and inspect evidence/eligibility.
3. Save it to the shortlist, edit the profile, and run matching.
4. Opt in to hourly monitoring and show the local inbox/outbox state.
5. Show `/health`, `/ready`, worker heartbeat, and the CI workflow.

Yaponiya vakansiyalarini ochiq manbalardan yig‘ib, stack, maosh, yapon tili, yangi bitiruvchi va xorijdan ishlash shartlarini manba iqtibosi bilan ajratadigan tizim.

UI: [http://localhost:8000](http://localhost:8000)

## Manbalar

- [Japan Dev](https://japan-dev.com) — sitemap va ochiq vakansiya sahifalari
- [TokyoDev](https://www.tokyodev.com) — sitemap ochiq; vakansiya sahifalari Cloudflare challenge qaytarsa, manba o‘tkazib yuboriladi
- [Lever Postings API](https://github.com/lever/postings-api) — e’lon qilingan vakansiyalar uchun rasmiy JSON API
- [Greenhouse Job Board API](https://docs.greenhouse.io/job-board) — ochiq e’lonlar uchun autentifikatsiyasiz GET
- Manual import — URL va foydalanuvchi bergan matn/CSV/JSON; live crawl emas

Wantedly, Green, Findy, HERP Career va HRMOS kiritilmagan: ularning shartlari avtomatik yig‘ishni cheklaydi yoki ruxsat aniq emas.

Yig‘ish qoidalari: `robots.txt`, sekin so‘rov, ochiq User-Agent, login va bot himoyasini aylanib o‘tmaslik.

## Ishga tushirish

```bash
cp .env.example .env
# .env ichida DATABASE_URL, TEST_DATABASE_URL, POSTGRES_* va ADMIN_API_TOKEN ni to‘ldiring
docker compose up -d db
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,ml]"
uvicorn app.main:app --reload
```

API og‘ir yig‘ishni o‘zi bajarmaydi. Alohida worker kerak:

```bash
python -m app.worker
```

Scheduler default o‘chiq. Soatlik navbat uchun worker processida `SCHEDULER_ENABLED=true` qiling. API process scheduler ishga tushirmaydi.


Yoki to‘liq stack:

```bash
cp .env.example .env
docker compose up --build
```

UI: [http://localhost:8000](http://localhost:8000)  
API: [http://localhost:8000/docs](http://localhost:8000/docs)

`OPENAI_API_KEY` bo‘lmasa, tizim qoida asosidagi ekstraksiya bilan ishlaydi. Hash embedding faqat lexical fallback; u semantic embedding hisoblanmaydi.

## Semantic model

- Model: [`intfloat/multilingual-e5-small`](https://huggingface.co/intfloat/multilingual-e5-small)
- Model card: multilingual E5, Japanese va English jumladan 100 til, query/passage prefix
- License: MIT
- Revision: `614241f622f53c4eeff9890bdc4f31cfecc418b3`
- Dimension: 384
- Max tokens: 512
- Device: CPU
- Taxminiy RAM: model card ~449 MB; lokal process ~775 MB RSS
- Pullik embedding API ishlatilmaydi

Query matni `query: ` prefix, vacancy matni `passage: ` prefix bilan encode qilinadi. Model yo‘q bo‘lsa qidiruv lexical/trigram fallback ishlatadi.

Reindex:

```bash
python -m app.search.reindex
```

`POST /ingest/run` admin token talab qiladi va faqat `queued` run yaratadi. Token frontend kodiga yozilmaydi; UI da operator kiritadi.

```bash
curl -X POST "http://localhost:8000/ingest/run?max_jobs=10" \
  -H "Authorization: Bearer $ADMIN_API_TOKEN"
python -m app.worker --once
```

Ochiq o‘qish endpointlari autentifikatsiyasiz qoladi.

## Demo oqimi

```bash
curl -X POST "http://localhost:8000/ingest/run?max_jobs=10" \
  -H "Authorization: Bearer $ADMIN_API_TOKEN"
curl "http://localhost:8000/jobs?overseas_ok=no"
curl "http://localhost:8000/demo/remote-vs-overseas"
```

Demo `Full Remote` / `Apply from Anywhere` yorlig‘i bilan matndagi `must already live in Japan` yoki `anywhere in Japan` farqini ko‘rsatadi.

## Asosiy endpointlar

- `GET /health`
- `POST /ingest/run` — admin token kerak, run `queued` holatida qaytadi
- `POST /ingest/manual` — admin token; URL + matn yoki CSV/JSON; provenance `manual_import`
- `GET /ingest/runs`
- `GET /health` — worker heartbeat va oxirgi muvaffaqiyatli run
- `GET /jobs`
- `GET /jobs/{id}`
- `GET /jobs/search?q=`
- `GET /jobs/search?q=&mode=hybrid|keyword|semantic&limit=&offset=&threshold=`
- `POST /match` — vaqtinchalik candidate profile; profil log qilinmaydi
- `GET /demo/remote-vs-overseas`

## Matching score

Hard eligibility va score alohida. Score og‘irliklari:

- skills 0.30
- role relevance 0.25
- experience 0.15
- language 0.15
- location 0.10
- salary preference 0.05

Yuqori similarity N1, mandatory English, Japan-resident only, closed/expired yoki qat’iy tajriba talabini yengib o‘ta olmaydi. Overseas application O‘zbekistondan remote ish degani emas. Unknown qiymat yes deb olinmaydi.

## Testlar

Testlar faqat `TEST_DATABASE_URL` dagi alohida bazada ishlaydi. `TEST_DATABASE_URL` yo‘q bo‘lsa yoki asosiy `DATABASE_URL` ga ishora qilsa, testlar ishga tushmaydi.

```bash
docker compose up -d db
pytest
```

Lokal bo‘lmagan muhitda default baza login/paroli ishlatilmaydi. `APP_ENV=production` bo‘lsa, `DATABASE_URL` va `ADMIN_API_TOKEN` majburiy.
