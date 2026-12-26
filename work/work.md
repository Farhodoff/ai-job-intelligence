# AI Job Intelligence — Keyingi ishlar

## Maqsad

Bu hujjat P2.2 + P3 release’dan keyingi ishlarni tartibga soladi. Hozirgi
release mavjud ma’lumot, eligibility qoidalari, source’lar va dashboard’ni
saqlaydi. Yangi ishlar shu asosga quriladi; mavjud eligibility qarorlarini
embedding yoki UI o‘zgarishlari bilan buzmaslik kerak.

## Keyingi funksional ishlar

### 1. Monitoring va notification’ni production provider bilan ulash

- Faqat foydalanuvchi aniq opt-in qilganda email yoki Telegram provider ulash.
- Provider credential’larini environment secret sifatida saqlash.
- Outbox idempotency key orqali duplicate alert’larni oldini olish.
- Retry, backoff, dead-letter/failed holatlarini dashboard’da ko‘rsatish.
- `eligible`, `needs_verification` va `rejected` alert’larini alohida saqlash.

### 2. Profile matching’ni yaxshilash

- Bir nechta named profile qo‘llab-quvvatlash.
- Match sabablarini evidence bilan ko‘rsatish.
- Qoidaviy eligibility’ni hard gate sifatida saqlash.
- Embedding’ni faqat semantic retrieval va ranking uchun ishlatish.
- Synthetic test fixtures bilan regression test qo‘shish; real job data’ni
  test uchun uydirmaslik.

### 3. Ingestion reliability

- Har bir source uchun success/error, latency, retry va crawl completeness
  metrikalarini saqlash.
- Partial crawl bo‘lsa mavjud job’larni avtomatik yopmaslik.
- Source lease va stale worker recovery testlarini kengaytirish.
- Backup/restore jarayonini periodik staging database’da tekshirish.

### 4. Portfolio va UX

- Dashboard’da source provenance, evidence quote va verification status’ni
  ko‘proq ajratib ko‘rsatish.
- Desktop/mobile smoke testlarni CI yoki preview environment’da ishlatish.
- Japanese va English README, architecture diagram va 60-second demo flow’ni
  yangilab borish.
- Faqat real o‘lchangan metric’larni ko‘rsatish.

## Deployment nima uchun kerak?

Deployment loyihani faqat lokal kompyuterda emas, doimiy HTTPS manzilda
ishlatish uchun kerak. Bu quyidagilarni beradi:

- foydalanuvchi login/profile/shortlist ma’lumotlari uchun doimiy server;
- source’larni soatlik tekshiradigan doimiy worker va scheduler;
- PostgreSQL + pgvector database’ning persistent storage’i;
- HTTPS orqali xavfsiz dashboard va API;
- restart, health check, backup va monitoring;
- portfolio uchun real ishlaydigan demo URL.

## Tavsiya etilgan deployment tartibi

1. GitHub Student Pack orqali Azure kreditini faollashtirish.
2. PostgreSQL + pgvector uchun managed yoki himoyalangan VM database yaratish.
3. API, worker va scheduler’ni alohida process/container sifatida ishga
   tushirish.
4. PostgreSQL portini public internetga chiqarmaslik.
5. Reverse proxy va HTTPS certificate ulash.
6. `APP_ENV=production`, kuchli `SESSION_SECRET`, `ADMIN_API_TOKEN` va
   `COOKIE_SECURE=true` sozlash.
7. GitHub Actions’da test, migration, Docker build va smoke test ishlatish.
8. Backup/restore rehearsal va monitoring alert’larini tekshirish.
9. Tashqi notification provider’ni faqat consent va credential’lar tayyor
   bo‘lgandan keyin yoqish.

## Hozirgi chegaralar

- Authorized production host hali tanlanmagan.
- Tashqi email/Telegram delivery o‘chiq.
- Vercel to‘liq stack uchun mos emas, chunki worker va scheduler doimiy
  process sifatida ishlashi kerak.
- Deployment’dan oldin real secrets, domain va monitoring konfiguratsiyasi
  alohida tasdiqlanishi kerak.
