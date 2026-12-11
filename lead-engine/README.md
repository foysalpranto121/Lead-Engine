# LEAD ENGINE

এটা Eduvas-এর AI sales office। Lead খোঁজা থেকে reply পর্যন্ত প্রতিটা floor-এ একজন AI agent কাজ করবে, আর আপনি supervise করবেন। পুরো পরিকল্পনা [PLAN.md](PLAN.md)-এ আছে।

**এখনকার অবস্থা: Phase 0–6 শেষ (2026-12-05)।** Phase 7 (VPS আর SaaS) বাকি, তার জন্য server আর domain লাগবে; server-এ বসানোর kit তৈরি আর এই PC-তে পরীক্ষা করা ([DEPLOY.md](DEPLOY.md))। কীভাবে ব্যবহার করবেন তা [GUIDE.md](GUIDE.md)-এ আছে।

যা কাজ করে:

- Login, 2FA, access request, Admin approval, password reset; Admin / Supervisor / User role; audit log; বাংলা/English, light/dark
- Leads, contacts, Pipeline kanban, Products, Excel/CSV import-export, Command Center আর সকালের সারাংশ
- বারোজন agent, সবাই Off অবস্থায় শুরু করে; প্রত্যেকের মহড়া (dry run), আসল run, schedule, খরচের হিসাব, kill switch
  - Rafi (lead খোঁজা), Tanvir (website পড়া), Mithila (score), Sadia (message লেখা), Arif (playbook), Imran (email পাঠানো), Rakib (call list), Nusrat (reply পড়া), Nadia (নতুন খোঁজের প্রস্তাব), Farhan (সাপ্তাহিক report), Maya (chat আর সারাংশ), Sentinel (health আর খরচ)
- Approvals, Inbox, WhatsApp (শুধু wa.me link, ঠান্ডা lead-কে নয়), Calls, Sequences আর যোগাযোগ-নিষেধ তালিকা, Insights, Penthouse, AI models আর Model Lab
- App install করা যায় (PWA)
- নতুন চেহারা (2026-12-05): নতুন font আর রং, Command Center নতুন করে সাজানো (আজকের কাজ, setup, activity), সব page-এ একই ধাঁচ, light/dark আর ফোনে পরীক্ষা করা
- যেকোনো কোম্পানির জন্য (2026-12-05): Company profile (কাদের কাছে বিক্রি, খোঁজার শব্দ, score-এর নির্দেশনা) থেকে agent-রা কাজ করে; প্রত্যেক কোম্পানি agent-দের নাম আর পদ বদলাতে পারে
- Agent Tower-এ 3D অফিস: agent-রা desk-এ কাজ করে, call করে, হাঁটে, বিরতি নেয়; আসল অবস্থা অনুযায়ী (ধারণা: [Claw3D](https://github.com/iamlukethedev/Claw3D), MIT; code আমাদের নিজের)
- Templates-এ Tania (১৩তম agent, Email Stylist): কোম্পানির নিজের লেখার knowledge base, email style guide, আর plain অথবা সাজানো HTML email (layout: [responsive-html-email-template](https://github.com/leemunroe/responsive-html-email-template), MIT)
- দেশে-বিদেশে lead: Google Places → Apify খোঁজার chain, Octoparse আর Web Scraper feed; নতুন agent Zara (Global Scout), Kabir (Enricher), Laila (Compliance Officer), Sumon (Data Cleaner): মোট ১৭ জন
- Email-এর মান: Rumi (Quality Reviewer, ১৮তম agent) প্রতিটা draft-এ নম্বর দেয় আর দুর্বলটা একবার নতুন করে লেখায়; inbox নম্বর (spam-এর লক্ষণ); Kabir Hunter দিয়ে ঠিকানা যাচাই করে, না থাকা ঠিকানায় পাঠানো হয় না; নতুন sender-এর warm-up
- Email পাঠানো নিজের mailbox (Gmail / Outlook, app password) দিয়ে: DNS লাগে না; Brevo বিকল্প হিসেবে থাকল

## চালানো (Windows)

`lead-engine` folder-এ **`start.cmd`-এ double-click** করুন। PowerShell থেকে চালাতে চাইলে `.\start.ps1`।

দুটো window খুলবে, API আর Web। App চালু হওয়া পর্যন্ত script অপেক্ষা করে, তারপর browser-এ <http://localhost:5173> খোলে। আগে থেকে চালু থাকলে আবার চালু করে না, শুধু browser খুলে দেয়। বন্ধ করতে window দুটো বন্ধ করে দিন।

### হাতে চালাতে চাইলে

```powershell
# API (port 8000)
cd backend
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m uvicorn app.main:app --port 8000

# Web (port 5173), আরেকটা window-এ
cd frontend
npm run dev
```

## প্রথম login

1. Owner account আর CLI থেকে পাওয়া অস্থায়ী password দিয়ে login করুন।
2. App প্রথমেই নিজের password বসাতে বলবে।
3. তারপর 2FA চালু করতে হবে। Admin-এর জন্য এটা বাধ্যতামূলক। ফোনে Google Authenticator বা Microsoft Authenticator দিয়ে QR scan করুন।
4. Command Center-এর **শুরুর ধাপ** checklist ধরে বাকি setup শেষ করুন।

## দরকারি command (backend folder থেকে)

| কাজ | Command |
| --- | --- |
| নতুন `.env` (secret key) | `.\.venv\Scripts\python -m app.cli init-env` |
| Owner তৈরি | `.\.venv\Scripts\python -m app.cli create-owner --email ... --name ... --org-name ...` |
| কারও password reset (অস্থায়ী password) | `.\.venv\Scripts\python -m app.cli reset-password --email ...` |
| ফোন হারালে 2FA বন্ধ (পরের login-এ নতুন ফোনে আবার চালু) | `.\.venv\Scripts\python -m app.cli reset-2fa --email ...` |
| Database backup (app চলার সময়েও নেওয়া যায়) | `.\.venv\Scripts\python -m app.cli backup --note "..."` |
| Backup থেকে ফেরত আনা (আগে API window বন্ধ করুন; এখনকার database-এর কপি আগে রাখা হয়) | `.\.venv\Scripts\python -m app.cli restore --file data\backups\... --yes` |
| Sheet-এর কপি বা Excel/CSV import (Data page-এর মতোই) | `.\.venv\Scripts\python -m app.cli import-sheet --file ...` |
| Test চালানো | `.\.venv\Scripts\python -m pytest -q` |
| Code-এর মান আর package-এর জানা দুর্বলতা | `.\.venv\Scripts\python -m ruff check app tests` · `.\.venv\Scripts\python -m pip_audit` · `npm audit --omit=dev` (frontend) |

App-এর ভেতর থেকেও reset করা যায়: Admin **Users → … → Password reset link** দিয়ে একবার-ব্যবহারযোগ্য link বানিয়ে WhatsApp-এ পাঠাতে পারেন।

## গোপন জিনিস

- `backend/.env`-এ সব secret key থাকে। এই key দিয়েই API key-গুলো encrypt করা হয়। File-টা হারালে বা বদলে গেলে সংরক্ষিত সব API key আবার বসাতে হবে। কাউকে পাঠাবেন না, git-এও দেবেন না।
- `backend/data/`-এ database আর upload করা ছবি থাকে। নিয়মিত backup নিন: `app.cli backup` database-এর যাচাই করা কপি `backend/data/backups/`-এ রাখে। পুরো backup মানে এই folder আর `.env` একসাথে অন্য কোথাও copy করা।

## Folder

```text
lead-engine/
  PLAN.md       পরিকল্পনা (phase, agent, data model) আর প্রতিটা phase-এর ফল
  GUIDE.md      ব্যবহারের নির্দেশিকা (টিমের জন্য)
  DEPLOY.md     server-এ বসানো (Docker + HTTPS), Phase 7-এর জন্য
  docker-compose.yml, backend/Dockerfile, frontend/Dockerfile, frontend/Caddyfile
  brand/        logo, favicon, app icon
  backend/      FastAPI + SQLite (app/, alembic/, tests/)
  frontend/     React + Vite + Tailwind (src/pages, src/components, src/locales)
  start.ps1     এক click-এ চালানো
```
