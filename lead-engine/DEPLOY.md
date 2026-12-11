# LEAD ENGINE server-এ বসানো (Phase 7-এর প্রস্তুতি)

এই PC-তে Docker দিয়ে পুরো ব্যবস্থাটা পরীক্ষা করা হয়েছে (2026-12-05, খালি database আর আলাদা key দিয়ে): API, web app, login, PWA file সব চলেছে। আসল server আর domain এখনো নেই, তাই নিচের ধাপগুলো server পাওয়ার পর।

## কী লাগবে

- একটা Linux VPS (2 GB RAM যথেষ্ট), Docker আর Docker Compose সহ।
- একটা domain বা subdomain, যেমন `leads.eduvas.com`, যার DNS A record ওই VPS-এর IP-তে।
- এই PC-র `lead-engine` folder (code), `backend/.env` (secret key), আর database (`backend/data`)।

## প্রথমবার বসানো

1. `lead-engine` folder server-এ copy করুন (`backend/.venv`, `frontend/node_modules`, `backend/data` বাদে)।
2. `backend/.env` এই PC থেকে copy করুন। **এটা ছাড়া সংরক্ষিত API key খোলা যাবে না।** নতুন শুরু করলে: `docker compose run --rm api python -m app.cli init-env` দিয়ে নতুন বানানো যায়, তবে তখন সব API key আবার বসাতে হবে।
3. `lead-engine` folder-এ `.env` file বানান (Compose এটা পড়ে):

   ```env
   LE_SITE=leads.eduvas.com
   LE_PUBLIC_BASE_URL=https://leads.eduvas.com
   ```

4. চালু করুন: `docker compose up -d --build`। Caddy নিজে থেকেই HTTPS certificate নেবে (port 80 আর 443 খোলা থাকতে হবে)।
5. **এই PC-র data নিয়ে যেতে:** PC-তে `app.cli backup --note "to-server"` নিন। Server-এ API container একবার চালু হয়ে থামার পর backup file-টা volume-এ `lead_engine.db` নামে বসান:

   ```bash
   docker compose stop api
   docker compose cp lead_engine_....db api:/data/lead_engine.db
   docker compose start api
   ```

   (নতুন করে শুরু করলে: `docker compose exec api python -m app.cli create-owner --email ... --name ... --org-name ...`)

6. `https://leads.eduvas.com`-এ login করুন।

## Server-এ যা নিজে থেকেই ঠিক হবে

- Website form webhook (`/api/v1/webhooks/form/<company>`) বাইরে থেকে কাজ করবে।
- প্রতিটা email-এ আসল unsubscribe link যাবে (app-এর ঠিকানা এখন public)।
- Telegram আর app-এর notification আগের মতোই।

## রক্ষণাবেক্ষণ

| কাজ | Command |
| --- | --- |
| Backup | `docker compose exec api python -m app.cli backup --note "..."` (কপি থাকে volume-এর `/data/backups`-এ) |
| Backup server-এর বাইরে নেওয়া | `docker compose cp api:/data/backups ./backups` |
| নতুন version | code বদলে `docker compose up -d --build` (database schema নিজে থেকে update হয়) |
| Log দেখা | `docker compose logs -f api` |
| Restore | `docker compose stop api`, তারপর backup file `/data/lead_engine.db`-এ copy, তারপর `docker compose start api` |

## খেয়াল রাখুন

- Python package-এর version `backend/constraints.txt`-এ আটকানো। এটা ছাড়া নতুন install-এ একটা লুকানো package নতুন version-এ এসে app ভেঙে যায় (পরীক্ষায় ধরা পড়েছে)।
- Server-এ `LE_ENV=prod`: API docs বন্ধ, cookie শুধু HTTPS-এ।
- SQLite এক server-এ ভালো চলে। অনেক কোম্পানি (SaaS) হলে PostgreSQL-এ যাওয়ার কথা PLAN-এ আছে; তার আগে আলাদা করে পরীক্ষা লাগবে।
- n8n-এর পুরনো workflow আর Google Sheet আর দরকার নেই।
