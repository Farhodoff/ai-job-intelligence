# AI Job Intelligence

Yaponiya vakansiyalarini ochiq manbalardan yig‘ib, stack, maosh, yapon tili, yangi bitiruvchi va xorijdan ishlash shartlarini manba iqtibosi bilan ajratadigan tizim.

UI: [http://localhost:8000](http://localhost:8000)

## Manbalar

- [Japan Dev](https://japan-dev.com) — sitemap va ochiq vakansiya sahifalari
- [TokyoDev](https://www.tokyodev.com) — sitemap ochiq; vakansiya sahifalari Cloudflare challenge qaytarsa, manba o‘tkazib yuboriladi

Wantedly, Green va Findy kiritilmagan: ularning shartlari avtomatik yig‘ishni cheklaydi.

Yig‘ish qoidalari: `robots.txt`, sekin so‘rov, ochiq User-Agent, login va bot himoyasini aylanib o‘tmaslik.

## Ishga tushirish

```bash
cp .env.example .env
# .env ichida DATABASE_URL, TEST_DATABASE_URL, POSTGRES_* va ADMIN_API_TOKEN ni to‘ldiring
docker compose up -d db
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

Yoki to‘liq stack:

```bash
cp .env.example .env
docker compose up --build
```

UI: [http://localhost:8000](http://localhost:8000)  
API: [http://localhost:8000/docs](http://localhost:8000/docs)

`OPENAI_API_KEY` bo‘lmasa, tizim qoida asosidagi ekstraksiya va lokal hash embedding bilan ishlaydi.

`POST /ingest/run` admin token talab qiladi. Token frontend kodiga yozilmaydi; UI da operator kiritadi.

```bash
curl -X POST "http://localhost:8000/ingest/run?max_jobs=10" \
  -H "Authorization: Bearer $ADMIN_API_TOKEN"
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
- `POST /ingest/run` — admin token kerak
- `GET /ingest/runs`
- `GET /jobs`
- `GET /jobs/{id}`
- `GET /jobs/search?q=`
- `GET /demo/remote-vs-overseas`

## Testlar

Testlar faqat `TEST_DATABASE_URL` dagi alohida bazada ishlaydi. `TEST_DATABASE_URL` yo‘q bo‘lsa yoki asosiy `DATABASE_URL` ga ishora qilsa, testlar ishga tushmaydi.

```bash
docker compose up -d db
pytest
```

Lokal bo‘lmagan muhitda default baza login/paroli ishlatilmaydi. `APP_ENV=production` bo‘lsa, `DATABASE_URL` va `ADMIN_API_TOKEN` majburiy.
