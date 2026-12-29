# Contabo VPS'ga deploy

Bu yo'riqnoma `docker-compose.yml` bilan birga ishlaydi: TLS compose'dan **tashqarida**,
serverdagi nginx tomonidan tugatiladi, barcha konteyner portlari esa `127.0.0.1` ga
bog'langan.

```
Internet ──TLS──> nginx (host) ──HTTP──> 127.0.0.1:8000  quiz_back    (API + WebSocket + /media)
                               └─fayl──> /var/www/myedunova.uz        (veb va Mini App)
```

Misol domenlar (o'zingiznikiga almashtiring):

| Domen | Nima |
|---|---|
| `api.myedunova.uz` | API, WebSocket, `/media` |
| `myedunova.uz` | Veb frontend va Telegram Mini App (bitta build, 11-bo'lim) |
| `app.myedunova.uz` | Eski Mini App manzili — `myedunova.uz` ga yo'naltiradi |

---

## 0. Oldindan kerak bo'ladi

- Contabo VPS, Ubuntu 22.04 yoki 24.04, **kamida 8 GB RAM**
- Ikkita domen (yoki subdomen) DNS'i serverning IP'siga qaragan
- Telegram bot tokeni, Gemini va Mistral API kalitlari

**DNS.** Deploydan oldin ikkala `A` yozuvni ham qo'ying va tarqalishini kuting —
Let's Encrypt sertifikat olishda DNS allaqachon ishlayotgan bo'lishi shart:

```
api.myedunova.uz.   A   <SERVER_IP>
app.myedunova.uz.   A   <SERVER_IP>
```

Tekshirish: `dig +short api.myedunova.uz` serverning IP'sini qaytarishi kerak.

---

## 1. Server tayyorlash

`root` bilan kiring, so'ng ishchi foydalanuvchi yarating — konteynerlarni `root`
ostida ishlatmang.

```bash
adduser deploy
usermod -aG sudo deploy
rsync --archive --chown=deploy:deploy ~/.ssh /home/deploy/
```

Endi `deploy` bilan qayta kiring va tizimni yangilang:

```bash
sudo apt update && sudo apt upgrade -y
sudo timedatectl set-timezone Asia/Tashkent
```

### Firewall

Faqat SSH va HTTP(S) ochiq bo'lsin. Postgres va Redis portlari compose'da
`127.0.0.1` ga bog'langan, shuning uchun tashqaridan ko'rinmaydi.

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
sudo ufw status
```

### Swap

Contabo'ning ba'zi tariflarida swap yo'q. AI/PDF ishlari xotira tepasini urganda
bu OOM'ga olib keladi:

```bash
sudo fallocate -l 4G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
free -h
```

### Docker

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker deploy
newgrp docker
docker compose version    # v2 bo'lishi kerak
```

---

## 2. Kod va media katalogi

```bash
sudo mkdir -p /home/quiz_app/media
sudo chown -R 1000:1000 /home/quiz_app/media    # image ichidagi appuser uid=1000

sudo mkdir -p /srv && sudo chown deploy:deploy /srv
cd /srv
git clone <repo-url> quiz_app
cd quiz_app
```

> `/home/quiz_app/media` — `quiz_back`, `quiz_bot` va `quiz_celery` uchun **umumiy**
> katalog. Celery PDF'dan chiqargan rasmlarni shu yerga yozadi, API esa shu yerdan
> `/media` orqali beradi. Egalik `1000:1000` bo'lmasa, konteyner yoza olmaydi.

---

## 3. `.env`

`.env` ni serverda yarating — repoga **hech qachon** qo'ymang.

```bash
cd /srv/quiz_app
nano .env
```

Domenga bog'liq ikkita qiymat eng muhimi:

```bash
# --- domenlar ---
BASE_URL=https://api.myedunova.uz
# asosiy sayt; o'tkazish tartibi 11.9 da
TELEGRAM_WEBAPP_URL=https://myedunova.uz/

# --- Postgres ---
POSTGRES_USER=quiz
POSTGRES_PASSWORD=<kuchli-parol>
POSTGRES_DB=quiz
DATABASE_URL=postgresql+asyncpg://quiz:<kuchli-parol>@quiz-db:5432/quiz

# --- Redis / Celery ---
REDIS_URL=redis://quiz-redis:6379/0
REDIS_DSN=redis://quiz-redis:6379/0
CELERY_BROKER_URL=redis://quiz-redis:6379/1
CELERY_RESULT_BACKEND=redis://quiz-redis:6379/2

# Mongo'ning o'zi stackdan olib tashlandi, shuning uchun MONGO_* o'zgaruvchilari
# endi kerak emas: config.py ularga standart qiymat beradi. Agar eski .env'da
# qolgan bo'lsa, o'chirib tashlasa ham bo'ladi.

# --- JWT ---
SECRET_KEY=<openssl rand -hex 32>
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=10080

# --- tashqi xizmatlar ---
TELEGRAM_BOT_TOKEN=<BotFather tokeni>
GEMINI_API_KEY=...
MISTRAL_API_KEY=...

APP_TIME_ZONE=Asia/Tashkent
DATABASE_TIME_ZONE=UTC
```

```bash
chmod 600 .env
```

Hostnomlar (`quiz-db`, `quiz-redis`) — compose tarmog'idagi servis nomlari,
`localhost` emas.

---

## 4. Image'larni qurish va ishga tushirish

```bash
cd /srv/quiz_app
docker compose build
docker compose up -d
docker compose ps
```

Hammasi `healthy` yoki `running` bo'lishi kerak. Bir necha daqiqa kuting — Postgres
birinchi ishga tushishda bazani yaratadi.

### Migratsiyalar

```bash
docker compose exec quiz_back alembic upgrade head
```

Zanjir bo'sh bazadan boshlanadi: `20260901_0000` barcha jadvallarni yaratadi,
qolganlari ustiga qo'shiladi. Alembic baza manzilini `.env` dagi `DATABASE_URL`
dan oladi — `alembic.ini` ga parol yozish shart emas.

### Fanlar va boshlang'ich testlar

```bash
docker compose exec quiz_back python tool/seed_subjects.py
```

8 ta fan va 24 ta test yoziladi. Skript idempotent: qayta yurgizsangiz hech narsa
o'zgarmaydi, mavjud testlarga tegmaydi.

### Kitoblardan yig'ilgan testlar (Test_baza)

Lokal kompyuterda, `quiz_app` papkasida (yonida `Test_baza` turishi kerak):

```bash
tool/upload_quizzes.sh deploy@<SERVER_IP>
```

Parol bir marta so'raladi. Skript zaxira oladi, rasmlarni va JSON'ni yuklaydi,
`--dry-run` qiladi, import qiladi va natijani tekshiradi. JSON'ni `media/` ga
**qo'ymang**: u ochiq, ichida javoblar bor.

Nomi bazada bor test o'tkazib yuboriladi. Bu testlar Bellashuvga tushmaydi, lekin
buning uchun **avval yangi kod deploy qilingan** (7-bo'lim) bo'lishi kerak.

---

## 5. Nginx va SSL

```bash
sudo apt install -y nginx certbot python3-certbot-nginx
```

### WebSocket upgrade xaritasi

Buni alohida faylga qo'ying — u `http {}` blokiga tushadi:

```bash
sudo tee /etc/nginx/conf.d/upgrade.conf >/dev/null <<'EOF'
map $http_upgrade $connection_upgrade {
    default upgrade;
    ''      close;
}
EOF
```

### API sayti

```bash
sudo tee /etc/nginx/sites-available/api.myedunova.uz >/dev/null <<'EOF'
server {
    listen 80;
    server_name api.myedunova.uz;

    # PDF yuklash uchun (ilovadagi chegara 5 MB, bu esa zaxira bilan)
    client_max_body_size 20m;

    # Ilovadagi BARCHA WebSocket'lar /ws/ ostida:
    #   /ws/chat  /ws/notifications/{id}  /ws/jobs/{id}/
    #   /ws/quiz/sessions/{id}  /ws/quiz-sessions/{id}[/participant]
    location /ws/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $connection_upgrade;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # Uzoq yashaydigan ulanish: buferlash o'chirilgan, taymaut uzun.
        proxy_buffering off;
        proxy_read_timeout 3600s;
        proxy_send_timeout 3600s;
    }

    # Qolgan hammasi. /api/ dan tashqari /chats, /messages va /media ham bor,
    # shuning uchun yo'llar sanab chiqilmaydi.
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # AI/PDF so'rovlari sekin bo'lishi mumkin.
        proxy_read_timeout 300s;
    }
}
EOF
```

### Eski Mini App manzili

Chatlarda yuborilgan tugmalar `app.myedunova.uz` ga qaraydi va o'zgarmaydi, shuning
uchun bu domen, sertifikati va yo'naltirish **o'chirilmaydi**.

```bash
sudo tee /etc/nginx/sites-available/app.myedunova.uz >/dev/null <<'EOF'
server {
    listen 80;
    server_name app.myedunova.uz;

    location / {
        add_header Cache-Control "no-store" always;
        return 302 https://myedunova.uz$request_uri;
    }
}
EOF
```

### Yoqish va sertifikat olish

```bash
sudo ln -sf /etc/nginx/sites-available/api.myedunova.uz /etc/nginx/sites-enabled/
sudo ln -sf /etc/nginx/sites-available/app.myedunova.uz /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx

sudo certbot --nginx -d api.myedunova.uz -d app.myedunova.uz --redirect --agree-tos -m siz@example.com
```

Certbot server bloklariga TLS'ni o'zi qo'shadi va HTTP'dan HTTPS'ga yo'naltirishni
sozlaydi. Avtomatik yangilanish `certbot.timer` orqali ishlaydi:

```bash
sudo systemctl status certbot.timer
sudo certbot renew --dry-run
```

---

## 6. Tekshirish ro'yxati

```bash
# 1. API
curl -s https://api.myedunova.uz/ | jq .
# {"status": "API running"}

# 2. HTTPS majburiymi
curl -sI http://api.myedunova.uz/ | head -1        # 301

# 3. Eski Mini App manzili (asosiy sayt 11.6 da tekshiriladi)
curl -sI "https://app.myedunova.uz/?quiz_id=1" | grep -i '^location'   # https://myedunova.uz/?quiz_id=1

# 5. WebSocket. Tokensiz 403 qaytadi va bu TO'G'RI: so'rov ilovagacha yetgan,
#    ilova esa avtorizatsiya yo'qligi uchun rad etgan. 502/504 bo'lsa — nginx
#    xato sozlangan. (-I ishlatmang: HEAD upgrade qilmaydi.)
curl -s -o /dev/null -w "HTTP %{http_code}\n" \
  -H "Connection: Upgrade" -H "Upgrade: websocket" \
  -H "Sec-WebSocket-Version: 13" -H "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==" \
  https://api.myedunova.uz/ws/chat

# 5b. Root'dagi yo'llar ham o'tyaptimi (chat /api ostida emas)
curl -s -o /dev/null -w "HTTP %{http_code}\n" https://api.myedunova.uz/chats          # 401
curl -s -o /dev/null -w "HTTP %{http_code}\n" https://api.myedunova.uz/api/v1/subject/list/   # 200

# 6. Media
docker compose exec quiz_back sh -c 'echo ok > media/_probe.txt'
curl -s https://api.myedunova.uz/media/_probe.txt      # ok
docker compose exec quiz_back rm media/_probe.txt

# 7. Celery navbatlari
docker compose logs --tail=30 quiz_celery | grep -E "celery@|\. telegram\."

# 8. Bot
docker compose logs --tail=30 quiz_bot
```

**Telegramda:** botga `/start` yozing → ro'yxatdan o'ting → `➕ Test yaratish` →
`✨ AI orqali` → fan, mavzu, savol soni. Test tayyor bo'lgach
`🔍 Savollarni tekshirish` tugmasi Mini App'ni ochishi kerak. Ochilmasa — 99%
hollarda `TELEGRAM_WEBAPP_URL` HTTPS emas yoki noto'g'ri.

---

## 7. Yangilanish

```bash
cd /srv/quiz_app
git pull
docker compose build
docker compose up -d
docker compose exec quiz_back alembic upgrade head
```

Mini App — bu veb frontend, u alohida yangilanadi (11.7).

Orqaga qaytarish:

```bash
git checkout <oldingi-commit>
docker compose build && docker compose up -d
# Migratsiya qaytarish kerak bo'lsa: alembic downgrade -1
```

---

## 8. Zaxira nusxa

```bash
sudo mkdir -p /srv/backups && sudo chown deploy:deploy /srv/backups
cd /srv/quiz_app

# Postgres
docker compose exec -T quiz-db pg_dump -U quiz quiz | gzip > /srv/backups/pg-$(date +%F).sql.gz

# Media
tar czf /srv/backups/media-$(date +%F).tar.gz -C /home/quiz_app media
```

Kunlik cron:

```bash
crontab -e
# 0 3 * * * cd /srv/quiz_app && docker compose exec -T quiz-db pg_dump -U quiz quiz | gzip > /srv/backups/pg-$(date +\%F).sql.gz
```

---

## 9. Muhim sozlamalar

### Celery concurrency

Workerlar ikkiga bo'lingan: `quiz_celery` (prefork, `CELERY_FAST_CONCURRENCY`,
standart 4) qisqa vazifalarni, `quiz_celery_ai` (threads, `CELERY_AI_CONCURRENCY`,
standart 40) esa AI/PDF vazifalarini bajaradi. Prefork slotlari alohida Python
jarayoni, shuning uchun qimmat; threadlar esa deyarli bepul, chunki ular faqat
Anthropic javobini kutadi.

`CELERY_AI_CONCURRENCY` ni Anthropic rate limitidan oshirmang — undan keyin
navbat kutishi 429 xatolarga aylanadi.

VPS hajmiga qarab kamaytiring:

| RAM | Tavsiya |
|---|---|
| 8 GB | `--concurrency=6` |
| 16 GB | `--concurrency=12` |
| 32 GB | `24` qolsa bo'ladi |

Ishlar asosan AI javobini kutish bilan o'tadi, shuning uchun kam concurrency
o'tkazuvchanlikni deyarli kamaytirmaydi.

### `--workers 1` ni oshirmang

`quiz_back` bitta gunicorn worker bilan ishlaydi. Bu ataylab: chat, bildirishnoma
va jonli sessiya WebSocket ro'yxatlari **jarayon xotirasida** saqlanadi. Ikkinchi
worker o'z ulanishlarini ushlaydi va boshqa workerdagi foydalanuvchiga xabar
jimgina yetmaydi. Ko'proq worker kerak bo'lsa, avval barcha WebSocket
broadcast'larini Redis orqali o'tkazish kerak.

### Postgres `max_connections`

`200` ga qo'yilgan. Celery concurrency'ni oshirsangiz, ulanishlar soni ham ortadi —
`max_connections` ni ham mos ravishda tekshiring.

---

## 10. Nosozliklar

| Belgi | Sabab | Yechim |
|---|---|---|
| Mini App tugmasi chiqmaydi | `TELEGRAM_WEBAPP_URL` bo'sh yoki HTTPS emas | `.env` ni to'g'rilang va `docker compose up -d` qiling (`restart` yangi `.env` ni o'qimaydi) |
| Mini App ochiladi, lekin "So'rov bajarilmadi" | `VITE_API_BASE_URL` noto'g'ri yoki CORS | Frontendni 11.2 bo'yicha qayta build qilib, yuklang |
| WebSocket 502/504 | nginx'da `/ws/` bloki yo'q yoki `upgrade.conf` qo'yilmagan | 5-bo'limni qayta bajaring, `nginx -t` |
| WebSocket 1 daqiqada uziladi | `proxy_read_timeout` kichik | `/ws/` blokida `3600s` ekanini tekshiring |
| Savol rasmlari ko'rinmaydi | media katalogi mos emas yoki egalik xato | `ls -ld /home/quiz_app/media` → `1000:1000` bo'lsin |
| Chat ishlamaydi | Kutilgan holat: Mongo stackdan olib tashlangan, chat kodi esa saqlab qo'yilgan. Chat ikkala mijozda ham o'chirilgan | Chatni qaytarish uchun xabarlarni Postgresga ko'chirish kerak |
| `relation "..." does not exist` | Image eski — boshlang'ich migratsiyasiz | `git pull && docker compose build quiz_back` |
| `Can't load plugin: sqlalchemy.dialects` | `DATABASE_URL` da noto'g'ri drayver | `postgresql+asyncpg://...` shaklida bo'lsin; alembic uni o'zi psycopg2 ga o'giradi |
| Celery ish bajarmaydi | Navbat nomi mos emas | `docker compose logs quiz_celery | grep "\. telegram\."` — vazifalar ro'yxatda bormi |

Loglar:

```bash
docker compose logs -f --tail=100 quiz_back
docker compose logs -f --tail=100 quiz_bot
docker compose logs -f --tail=100 quiz_celery
sudo tail -f /var/log/nginx/error.log
```

---

## 11. Veb frontend (alohida React ilova)

Bu ilova shu repoda emas — lokal kompyuterda build qilinadi, `dist/` server ga
yuklanadi va nginx uni to'g'ridan-to'g'ri beradi. Serverda Node kerak emas.

```
myedunova.uz       ->  /var/www/myedunova.uz   (statik fayllar, Docker'siz)
api.myedunova.uz   ->  127.0.0.1:8000
app.myedunova.uz   ->  302 myedunova.uz
```

### 11.1 DNS

Apex domen va `www` uchun yozuvlar:

```
myedunova.uz.       A   <SERVER_IP>
www.myedunova.uz.   A   <SERVER_IP>
```

### 11.2 Lokalda build

Frontend API manzilini qayerdan olishini avval tekshiring:

```bash
grep -rn "VITE_API\|REACT_APP_API\|API_BASE\|baseURL" src/ | head
```

So'ng shu o'zgaruvchi bilan build qiling — **manzil build paytida bundle ichiga
kiritiladi**, keyin o'zgartirib bo'lmaydi:

```bash
# Vite bo'lsa
VITE_API_BASE_URL=https://api.myedunova.uz npm run build

# Create React App bo'lsa
REACT_APP_API_BASE_URL=https://api.myedunova.uz npm run build
```

Manzil kodda qattiq yozilgan bo'lsa, avval uni env o'zgaruvchisiga chiqaring —
aks holda har deployda kodni tahrirlashga to'g'ri keladi.

Build natijasini tekshiring:

```bash
grep -ro "https://api\.myedunova\.uz" dist/ | head -1    # topilishi kerak
grep -ro "localhost:8000" dist/ | head -1                  # topilmasligi kerak
```

### 11.3 Serverga yuklash

Katalogni bir marta yarating:

```bash
sudo mkdir -p /var/www/myedunova.uz
sudo chown -R $USER:$USER /var/www/myedunova.uz
```

Lokal kompyuterdan:

```bash
rsync -avz --delete dist/ deploy@<SERVER_IP>:/var/www/myedunova.uz/
```

`--delete` eski fayllarni tozalaydi — hash nomli assetlar to'planib qolmaydi.

### 11.4 Nginx

Nginx'da `add_header` merosi "hammasi yoki hech nima": o'z `add_header` i bor
`location` server blokidagi barcha sarlavhalarni **tushirib qoldiradi**. Shuning
uchun xavfsizlik sarlavhalari alohida snippet'ga chiqarilib, har bir blokka
qo'shiladi.

```bash
sudo mkdir -p /etc/nginx/snippets
sudo tee /etc/nginx/snippets/myedunova-headers.conf >/dev/null <<'EOF'
# X-Frame-Options emas: Telegram Web Mini App'ni iframe ichida ochadi, u esa
# faqat o'z domenimizga ruxsat bera oladi. Boshqa saytlar baribir bloklanadi.
add_header Content-Security-Policy "frame-ancestors 'self' https://*.telegram.org" always;
add_header X-Content-Type-Options "nosniff" always;
add_header Referrer-Policy "strict-origin-when-cross-origin" always;
EOF

sudo tee /etc/nginx/sites-available/myedunova.uz >/dev/null <<'EOF'
server {
    listen 80;
    server_name myedunova.uz www.myedunova.uz;

    root /var/www/myedunova.uz;
    index index.html;

    gzip on;
    gzip_types text/css application/javascript application/json image/svg+xml;
    gzip_min_length 1024;

    # Fayl nomida hash bor - mazmuni hech qachon eskirmaydi.
    location /assets/ {
        include /etc/nginx/snippets/myedunova-headers.conf;
        add_header Cache-Control "public, immutable, max-age=31536000";
        try_files $uri =404;
    }

    # index.html kesh qilinmaydi: u joriy asset nomlarini ko'rsatadi, eski
    # nusxa deployni ko'rinmas qiladi.
    location = /index.html {
        include /etc/nginx/snippets/myedunova-headers.conf;
        add_header Cache-Control "no-store";
        try_files $uri =404;
    }

    # SPA: noma'lum yo'l - bu marshrut, yo'qolgan fayl emas.
    location / {
        include /etc/nginx/snippets/myedunova-headers.conf;
        try_files $uri $uri/ /index.html;
    }
}
EOF

sudo ln -sf /etc/nginx/sites-available/myedunova.uz /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

### 11.5 Sertifikat

```bash
sudo certbot --nginx -d myedunova.uz -d www.myedunova.uz --redirect --agree-tos -m siz@example.com
```

### 11.6 Tekshirish

```bash
curl -sI https://myedunova.uz/ | head -1                         # 200
curl -sI https://myedunova.uz/qandaydir/yolak | head -1           # 200 (SPA)
curl -s https://myedunova.uz/ | grep -o '/assets/[^"]*\.js' | head -1

# Bundle to'g'ri backendni ko'rsatyaptimi
curl -s "https://myedunova.uz$(curl -s https://myedunova.uz/ \
  | grep -o '/assets/index-[^"]*\.js' | head -1)" \
  | grep -o 'https://api\.myedunova\.uz' | head -1
```

Brauzerda oching va **konsolni tekshiring**: CORS yoki `mixed content` xatosi
bo'lmasligi kerak. WebSocket ishlatilsa, manzil `wss://api.myedunova.uz/ws/...`
bo'lishi shart — `ws://` HTTPS sahifadan bloklanadi.

### 11.7 Keyingi deploylar

Bir buyruq yetarli:

```bash
VITE_API_BASE_URL=https://api.myedunova.uz npm run build \
  && rsync -avz --delete dist/ deploy@<SERVER_IP>:/var/www/myedunova.uz/
```

Nginx'ni qayta yuklash shart emas — statik fayllar har so'rovda diskdan o'qiladi.

### 11.8 Nosozliklar

| Belgi | Sabab | Yechim |
|---|---|---|
| Sahifa ochiladi, so'rovlar ishlamaydi | Bundle'da eski/lokal API manzili | 11.2 dagi `grep` bilan tekshiring, qayta build qiling |
| Konsolda CORS xatosi | API `Access-Control-Allow-Origin` bermayapti | `curl -sI -H "Origin: https://myedunova.uz" https://api.myedunova.uz/` |
| Ichki yo'lda 404 (masalan `/dashboard`) | `try_files` yo'q | 11.4 dagi `location /` blokini tekshiring |
| `mixed content` | Bundle'da `http://` manzil | HTTPS ga o'tkazing va qayta build qiling |
| Eski versiya ko'rinaveradi | `index.html` keshlangan | `location = /index.html` da `no-store` borligini tekshiring |
| Xavfsizlik sarlavhalari yo'q | `location` o'z `add_header` i bilan meros uzilgan | Har bir blokda `include .../myedunova-headers.conf` borligini tekshiring |
| Telegram Web'da Mini App bo'sh, telefonda esa ishlaydi | `X-Frame-Options` iframe'ni bloklayapti | 11.4 dagi snippet'ni yangilang, `nginx -t`, reload |

### 11.9 Telegramni asosiy saytga o'tkazish

Bot tugmalari `TELEGRAM_WEBAPP_URL` ga qaraydi. **Tartib muhim:** manzil saytdan
oldin almashsa, o'quvchi Telegramda login sahifasini ko'radi.

1. Frontendni deploy qiling (11.7) va Telegram qismi borligini tekshiring:

```bash
curl -s https://myedunova.uz/ | grep -o 'telegram-web-app.js'        # topilishi kerak
curl -s https://myedunova.uz/qollanma.html | grep -o '<title>.*</title>'  # qo'llanma, ilova sarlavhasi emas
```

2. Serverda `/etc/nginx/snippets/myedunova-headers.conf` ni 11.4 dagi holatga
   keltiring, so'ng:

```bash
sudo nginx -t && sudo systemctl reload nginx
curl -sI https://myedunova.uz/ | grep -iE 'x-frame|frame-ancestors'   # faqat frame-ancestors
```

3. Serverdagi `.env` da `TELEGRAM_WEBAPP_URL=https://myedunova.uz/` qiling va
   konteynerlarni qayta yarating (`restart` yetmaydi, u eski qiymatni saqlaydi):

```bash
# --no-deps: aks holda .env o'zgargani uchun quiz-db ham qayta yaratiladi
docker compose up -d --no-deps quiz_back quiz_bot quiz_celery quiz_celery_ai quiz_celery_beat
docker compose exec quiz_bot printenv TELEGRAM_WEBAPP_URL
```

4. Telefonda botdan testni, savollar ro'yxatini, tahlilni va qo'llanmani oching.
   BotFather'da Mini App yoki menyu tugmasi manzili qo'lda kiritilgan bo'lsa,
   uni ham almashtiring: kod uni boshqarmaydi.

5. Eski `quiz_webapp` konteyneri compose'dan olib tashlangan. Serverda bir marta:

```bash
docker rm -f quiz_webapp
```
