# LEAD ENGINE: Frontend + Backend Plan (v2)

তারিখ: 2026-12-04 · অবস্থা: সিদ্ধান্ত নেওয়া হয়েছে (§16)। **Phase 0 শেষ (2026-12-04)**, পরের কাজ Phase 1।

---

## 0. এক নজরে

- **কী বানাচ্ছি:** একটা web app। এখানে আপনি supervisor, আর AI agent-রা একটা অফিস বিল্ডিং-এর আলাদা আলাদা ফ্লোরে কাজ করে: lead খোঁজা, যাচাই, score করা, message লেখা, পাঠানো, reply সামলানো আর report দেওয়া।
- **Google Sheet বাদ যাবে:** সব data নিজের database-এ থাকবে। Excel (.xlsx) দিয়ে import/export হবে। পুরনো Sheet-এর workbook এক click-এ import করা যাবে।
- **n8n বাদ যাবে ধাপে ধাপে:** ৮টা workflow-এর logic Python agent-এ যাবে। নতুন agent চালু না হওয়া পর্যন্ত পুরনো workflow চলতে থাকবে। `fetcher` আর `obscura` container যেমন আছে তেমনই থাকবে।
- **Stack:** React + TypeScript (frontend), FastAPI + SQLite (backend), Docker Compose। প্রথমে চলবে আপনার PC-তে, পরে VPS-এ।
- **SaaS-ready:** প্রথমে Eduvas নিজে ব্যবহার করবে। পরে অন্য কোম্পানির কাছেও বিক্রি করা যাবে, কারণ প্রতিটা data কোন কোম্পানির (org) সেটা শুরু থেকেই আলাদা রাখা হবে।
- **Access:** কেউ নিজে register করলে তার account `pending` থাকবে, Admin approve করে role দিলে তবেই ঢুকতে পারবে।

### 0.1 নেওয়া সিদ্ধান্ত (2026-12-04)

| বিষয় | সিদ্ধান্ত |
| --- | --- |
| n8n | Python-এ port করা হবে, শেষে n8n বন্ধ |
| কোথায় চলবে | প্রথমে নিজের PC, পরে VPS যোগ হবে |
| AI model profile | Quality, Balanced আর Economy তিনটাই বানানো হবে। খরচ dashboard-এ দেখে পরে বাছবেন। শুরুতে চলবে এখনকার setup (Economy) |
| AI provider | শুধু OpenRouter (এখনকার মতো) |
| WhatsApp | API নয়, শুধু click-to-chat link। কোম্পানির নম্বর `01410990637` |
| ব্যবসার ধরন | নিজের কোম্পানি + পরে SaaS, দুটোই |
| Agent-দের নাম | §3-এর নামগুলো থাকবে, dashboard থেকে বদলানো যাবে |
| UI-এর ভাষা | বাংলা আর English দুটোই, এক click-এ বদলানো যাবে |

---

## 1. Brand: নাম, logo, রং, font

**নাম:** LEAD ENGINE · tagline (প্রস্তাব): *"Your AI sales floor"* / *"আপনার AI সেলস টিম"*

এটা product-এর নাম। Eduvas হবে এর প্রথম customer (org)। পরে অন্য কোম্পানিও নিজের logo আর নাম বসিয়ে ব্যবহার করতে পারবে।

**Logo:** ৩টা concept বানিয়ে `brand/` folder-এ রাখা হবে, আপনি একটা বেছে নেবেন।

| Concept | ধারণা | কেন |
| --- | --- | --- |
| A. Funnel-E | "E" অক্ষরের তিনটা হাত উপর থেকে নিচে ছোট হতে হতে funnel হয়ে যায়, নিচে একটা spark (converted lead) | নাম, funnel আর ফলাফল এক চিহ্নে আসে |
| B. Tower | তিনটা ফ্লোর-bar ধাপে ধাপে উঠে উপরে arrow হয়ে যায় | agent building আর growth, দুটোই বোঝায় |
| C. Engine-hex | hexagon (engine-এর nut) এর ভেতরে "LE" monogram | যন্ত্রের মতো, শক্ত, B2B ধাঁচের |

প্রতিটা logo-র শর্ত: এক রঙেও কাজ করবে, 16px favicon থেকে বড় banner পর্যন্ত পরিষ্কার দেখাবে, light আর dark দুই version থাকবে, app icon (PWA) হিসেবেও চলবে।

**রং (design tokens):** 2026-12-05-এ পুরো UI নতুন করে সাজানো হয়েছে (centralai.daffodil-bd.com-কে মানের নমুনা ধরে)। আসল মান `frontend/src/styles/index.css`-এ।

| Token | Dark | Light | ব্যবহার |
| --- | --- | --- | --- |
| `bg` | `#0B0F1E` | `#F6F6FC` (উপরে হালকা বেগুনি আভা) | পেছনের রং |
| `surface` | `#121731` | `#FFFFFF` | card, panel |
| `primary` | `#8F85FF` | `#5B4CF0` | brand, মূল button (indigo-violet) |
| `accent-2` | `#B08CFF` | `#8B5CF6` | gradient, avatar |
| `muted` | `#98A0BF` | `#5A677D` | ছোট লেখা (সব surface-এ contrast 4.5:1-এর বেশি) |
| `live` | `#22D3EE` | `#0891B2` | agent কাজ করছে, live data |
| `success` / `warning` / `danger` | `#22C55E` / `#F59E0B` / `#EF4444` | একই, light-এ একটু গাঢ় | status |

Agent status-এর রং: কাজ করছে = cyan glow, idle = ধূসর, approval-এর অপেক্ষায় = amber, error = লাল।

**Font:** Outfit (heading আর বড় সংখ্যা), Plus Jakarta Sans (UI), Anek Bangla (বাংলা), Geist Mono (শুধু model ID, template key-এর মতো code)। সবগুলো free (OFL)।

**চেহারার নিয়ম:** card-এ হালকা border আর বেগুনি-ছোঁয়া নরম shadow; প্রতিটা জিনিসের নিজস্ব রঙের icon tile; pill badge; tab গুলো segmented pill; সব বড় লেখা sentence case (ALL CAPS label নেই); ফোন নম্বর সাধারণ font-এ tabular সংখ্যা; প্রতিটা page-এ নিচে-ডানে "Maya-কে জিজ্ঞেস করুন" button (Penthouse আর Approvals ছাড়া)।

---

## 2. Users, login, roles

### 2.1 Login pages

- **Login:** (2026-12-05-এ বদলানো, Central AI-এর home page-এর ধাঁচে; building সরানো হয়েছে) মাঝখানে বড় headline, তার নিচে login card। বড় screen-এ বাঁদিকে lead-এর উৎস (Google Maps, Facebook, bdjobs, website form) আর ডানদিকে ফলাফল (lead যাচাই, message, call list, reply) রেখা দিয়ে card-এর সাথে জোড়া, রেখা ধরে ছোট বিন্দু চলে (motion কমানোর setting থাকলে চলে না)। নিচে চার ধাপের card (খোঁজা, যাচাই, লেখা, follow up)। উপরে বাংলা/English আর theme toggle।
- **Request access:** দুই ধরনের।
  - (ক) "আমার কোম্পানিতে যোগ দিতে চাই": org-এর Admin approve করবেন।
  - (খ) "নতুন কোম্পানি হিসেবে শুরু করতে চাই" (SaaS, Phase 7): Platform Owner approve করবেন।
- **Pending screen:** "Admin approve করলে email পাবেন"।
- **Forgot / reset password:** email link, যা ৩০ মিনিটে expire হয়।
- **2FA (TOTP):** Admin আর Platform Owner-এর জন্য বাধ্যতামূলক, বাকিদের জন্য optional।

### 2.2 Roles ও permission

দুই স্তরে role থাকবে:

- **Platform Owner** (আপনি): সব কোম্পানির উপরে। নতুন কোম্পানি approve করেন, plan আর limit ঠিক করেন, system health দেখেন। কোনো কোম্পানির lead দেখতে হলে সেটা audit log-এ লেখা থাকে।
- **প্রতিটা কোম্পানির (org) ভেতরে তিনটা role: Admin, Supervisor, User।** Org-এর প্রথম Admin সেই org-এর Owner, তাঁকে মুছে ফেলা যাবে না।

Code-এ permission string ব্যবহার হবে (যেমন `agents.control`), তাই পরে Admin প্রয়োজনমতো permission বদলাতে পারবেন।

| কাজ (org-এর ভেতরে) | Admin | Supervisor | User |
| --- | --- | --- | --- |
| User approve, role দেওয়া, deactivate | ✅ | ❌ (নিজের team দেখতে পারেন) | ❌ |
| API key, integration, model, budget | ✅ | শুধু দেখতে পারেন (masked) | ❌ |
| Agent চালু/বন্ধ, "Run now" | ✅ | ✅ | ❌ |
| Agent prompt/config বদলানো | ✅ | ✅ (version history-সহ) | ❌ |
| Lead দেখা | সব | সব | নিজের assigned + unassigned pool |
| Outreach approve করা | ✅ | ✅ | নিজের lead (Admin চালু করলে) |
| Inbox-এ email reply, WhatsApp link খোলা | ✅ | ✅ | নিজের assigned lead |
| Call log করা | ✅ | ✅ | ✅ |
| Excel import | ✅ | ✅ | ❌ |
| Excel export | ✅ | ✅ | নিজের scope-এর data |
| Delete / bulk delete | ✅ | ❌ | ❌ |
| Insights | সব | সব | নিজের stats |
| Audit log | ✅ | team | ❌ |
| 🛑 "Stop all outreach" kill switch | ✅ | ✅ | ❌ |

### 2.3 Profile (professional)

Profile-এ থাকবে: ছবি, পুরো নাম, পদবি, department, phone, WhatsApp নম্বর, timezone, ভাষা (বাংলা/English), theme। সাথে **email signature**: Dispatcher যখন আপনার নামে mail পাঠাবে, তখন এই signature বসবে। আরও থাকবে notification preference, security (password, 2FA, active session/device, "সব device থেকে logout"), আর "My activity" (আমার approval, আমার call, আমার result)।

**Users page (Admin):** pending request (approve বা reject, approve করার সময় role বাছাই), active user-দের তালিকা, last login, role বদলানো, deactivate, password reset link। User-কে Supervisor-এর team-এ assign করা যাবে।

**Company page (Admin):** কোম্পানির নাম, logo, ঠিকানা, website, WhatsApp নম্বর (Eduvas: `01410990637`), default ভাষা, timezone।

---

## 3. অফিস: Agent Tower 🏢

Dashboard-এর মাঝখানে একটা 3D বিল্ডিং থাকবে। প্রতিটা ফ্লোরে একজন agent তার কাজ করে। Lead-গুলো আলো জ্বলা ছোট "packet" হয়ে lift দিয়ে এক ফ্লোর থেকে পরের ফ্লোরে ওঠে। কোথায় কী হচ্ছে, এক নজরেই দেখা যায়।

| ফ্লোর | বিভাগ | Agent (নাম বদলানো যাবে) | দায়িত্ব | এখন যেটা করে |
| --- | --- | --- | --- | --- |
| 🏙 Penthouse | আপনার অফিস | **আপনি** + **Maya** (Chief of Staff) | Approval, নির্দেশ, পুরো control। Maya-কে বাংলা/ইংরেজিতে বললেই সে ঠিক agent-কে কাজ দেয় | 05 digest |
| 9 | Intelligence | **Farhan**, Insights Analyst | Funnel, কোন source/template ভালো কাজ করছে, সাপ্তাহিক report, উন্নতির প্রস্তাব | নতুন |
| 8 | Call Center | **Rakib**, Call Coordinator | প্রতিদিনের call list, call script, call-এর ফলাফল sync | 06 |
| 7 | Outreach | **Imran**, Dispatcher | Approve হওয়া email পাঠানো, follow-up, send window, daily limit। WhatsApp-এর জন্য message আর link তৈরি করে রাখে | 03 |
| 6 | Creative | **Sadia**, Copywriter | First line, email, WhatsApp message (বাংলা/EN), A/B variant, নিজের লেখা নিজে যাচাই | 02-এর অংশ + নতুন |
| 5 | Advisory | **Arif**, Sales Guide | প্রতিটা lead-এর জন্য playbook: কোন কথা বলতে হবে, কোন channel, কখন, আপত্তি এলে কী উত্তর | নতুন |
| 4 | Analysis | **Mithila**, Qualifier | AI score, qualified gate, কোন product মিলছে | 02 |
| 3 | Research | **Tanvir**, Investigator | Website crawl, email (Hunter), decision maker, MX check, dedupe | 02 |
| 2 | Strategy | **Nadia**, Search Strategist | পরের বার কোন জেলা/keyword/source-এ খোঁজা উচিত তা প্রস্তাব করে, Apify budget-এর ভেতরে থেকে | নতুন |
| 1 | Scouting | **Rafi**, Lead Scout | Google Maps, Facebook pages, bdjobs, website form, Excel import | 01, 01b |
| G | Reception | **Nusrat**, Inbox Manager | Email reply পড়ে, ধরন ঠিক করে, উত্তর সাজিয়ে দেয়, hot lead হলে সাথে সাথে আপনাকে জানায়। WhatsApp-এ আসা reply আপনি paste করলে সেটাও পড়ে উত্তর সাজায় | 04 |
| B1 | Engine Room | **Sentinel**, Ops Guard | System health, খরচ (OpenRouter/Apify/Hunter), error, alert, budget অনুযায়ী agent-এর গতি কমানো | 07 |

**3D-তে যা থাকবে:**

- বিল্ডিং কাটা-অংশ (cutaway) ভঙ্গিতে দেখাবে: প্রতিটা ফ্লোরের ভেতর দেখা যাবে, desk, screen আর avatar-সহ।
- Avatar-এর animation status অনুযায়ী বদলাবে: কাজ করলে টাইপ করছে, idle হলে চা খাচ্ছে, approval লাগলে amber আলো আর হাত তোলা, error হলে লাল আলো।
- Lift-এ lead packet ওঠে। Reply এলে Reception-এ ঘণ্টি বাজে, আর Penthouse-এ notification যায়।
- Dark mode-এ রাতের শহর, light mode-এ দিনের আকাশ।
- কোনো ফ্লোরে click করলে camera zoom হয়ে **Agent Room panel** খোলে: এখন কী কাজ করছে, queue, আজকের output, success rate, আজকের খরচ, কোন model চলছে, schedule, শেষ ১০টা কাজ (input → output), log। সাথে button: ▶ Run now / ⏸ Pause / ⚙ Settings / 📝 Prompt (role অনুযায়ী দেখাবে)।
- দুর্বল কম্পিউটার বা মোবাইলের জন্য **2D isometric view** থাকবে। `prefers-reduced-motion` চালু থাকলে animation কমে যাবে।
- Avatar-এর 3D model আসবে CC0 (free, license-safe) asset pack থেকে অথবা নিজে বানানো হবে। Card-এর 2D portrait নিজেদের illustration।

**Daily briefing:** সকালে login করলে Maya একটা ছোট animated সারাংশ দেখাবে: "রাতে টিম ৪২টা lead খুঁজেছে, ৯টা qualified, ৩টা approval অপেক্ষায়, ১টা hot reply।"

---

## 4. Pages (sitemap)

| # | Page | কী থাকবে |
| --- | --- | --- |
| 1 | **Command Center** (Home) | KPI tile (আজকের নতুন lead, qualified, approval অপেক্ষায়, sent, reply, hot, meeting), funnel, ৩০ দিনের trend, source-wise ফলাফল, আজকের খরচ, agent status strip, live activity feed, "আজ আপনার কাজ" (approval, hot reply, call, WhatsApp-এ পাঠানোর তালিকা) |
| 2 | **Agent Tower** | §3-এর 3D/2D অফিস + Agent Room panel |
| 3 | **Workflow Map** | পুরো pipeline একটা flow diagram হিসেবে (React Flow): প্রতিটা stage-এ এখন কয়টা lead, loop-এর তীর (follow-up, retry)। প্রতিটা stage on/off করা যায়, limit আর schedule বদলানো যায় (role অনুযায়ী) |
| 4 | **Leads** | বড় টেবিল: filter, saved view, কোন column দেখাবে তা বাছাই, bulk action (assign, approve, stage বদল, export)। Lead-এ click করলে detail drawer খোলে: profile, score breakdown (radar chart), AI-র কারণ, contacts, **communication timeline**, Guide-এর পরামর্শ, notes, tasks, 🟢 WhatsApp button |
| 5 | **Pipeline** | Kanban: New → Enriched → Scored → Qualified → Approval → Contacted → Replied → Meeting → Won/Lost। Drag করে stage বদলানো যায় |
| 6 | **Approvals** | Email digest-এর জায়গায় আসবে। Message preview, সেখানেই edit, Approve / Skip / "আবার লেখো" (Copywriter-কে feedback দিয়ে)। Keyboard shortcut: `A` approve, `S` skip, `R` regenerate, `→` পরেরটা |
| 7 | **Inbox** | Email thread, AI-এর সাজানো reply, template, assign, label |
| 8 | **WhatsApp** | Click-to-chat কাজের তালিকা (§7) |
| 9 | **Sequences** | Follow-up builder (Day 0 email → Day 5 email → Day 10 WhatsApp/call)। Product অনুযায়ী, A/B variant, কোন ধাপে কত reply এল |
| 10 | **Templates Studio** | Copywriter দিয়ে template বানানো, preview, variable, বাংলা/EN, version history, rollback |
| 11 | **Calls** | আজকের call list, script, ফলাফল লেখা, callback calendar |
| 12 | **Sources & Strategy** | Source টেবিল (Maps query, FB search, bdjobs, import), Nadia-র প্রস্তাব ("সিলেটে কোচিং সেন্টার খুঁজুন, আগের হিসাবে আনুমানিক ১২টা qualified"), Apify budget gauge |
| 13 | **Insights** | Funnel, communication pathway (Sankey: sent → opened → replied → interested), কোন জেলায় কত lead (বাংলাদেশের map), reply পাওয়ার সেরা সময় (heatmap), source ROI, template leaderboard, cost per qualified lead, agent scorecard। Farhan-এর সাপ্তাহিক AI report, PDF export |
| 14 | **Products** | Product catalog (এখনকার `products` tab) |
| 15 | **Data** | Excel import wizard, export, backup (§8) |
| 16 | **Model Lab** | একই input ২-৩টা model-এ চালিয়ে পাশাপাশি তুলনা (output, খরচ, সময়)। পছন্দেরটা এক click-এ agent-এ বসানো যায় (§6) |
| 17 | **Settings** | Company profile, API keys ও integration (প্রতিটার "Test connection"), model profile ও routing, budget, scoring weight ও gate rule, decision-maker roles, schedule, notification rule, kill switch |
| 18 | **Users & Audit** | §2 |
| 19 | **Platform** (শুধু Platform Owner) | সব কোম্পানি, নতুন কোম্পানির request, plan/limit, usage, system health (Phase 7) |
| ＋ | সবখানে | `Ctrl+K` command palette, notification bell, guided tour (প্রথম login-এ প্রতিটা ফ্লোর চিনিয়ে দেবে), help center (animated how-to), বাংলা/English toggle, light/dark toggle |

Mobile-এ app PWA হিসেবে install করা যাবে। মোবাইল থেকেই approval, hot reply আর WhatsApp link সামলানো যাবে।

---

## 5. Workflow loop (agent-রা কীভাবে ঘুরে ঘুরে কাজ করে)

পাঁচ ধরনের loop থাকবে। প্রতিটার limit Workflow Map থেকে বদলানো যাবে।

1. **Pipeline loop.** Scheduler প্রতি কয়েক মিনিটে tick দেয়। প্রতিটা agent নিজের stage-এর queue থেকে কাজ নেয়, শেষ হলে lead-কে পরের stage-এ পাঠায় (3D-তে তখন lift চলে)। ব্যর্থ হলে backoff দিয়ে আবার চেষ্টা করে। ৩ বার ব্যর্থ হলে lead যায় **"Needs attention"** তালিকায়।
2. **Self-check loop** (প্রতিটা agent-এর ভেতরে): কাজ করে, তারপর rule দিয়ে যাচাই করে (যেমন JSON ঠিক আছে কিনা, email-এ ভুল নাম আছে কিনা, দৈর্ঘ্য ঠিক আছে কিনা, product মিলছে কিনা), দরকার হলে আরেকটা model দিয়ে review করায়, তারপর ঠিক করে। এটা সর্বোচ্চ ২ বার চলে। তারপরও না মিললে মানুষের কাছে পাঠায়।
3. **Conversation loop:** message পাঠানো হয়, তারপর reply-এর অপেক্ষা। Reply এলে classify হয় → উত্তর সাজানো হয় (অনুমতি থাকলে email-এ auto-reply) → follow-up। এটা চলতে থাকে যতক্ষণ না ফল আসে: meeting, interested নয়, অথবা unsubscribe। Reply এলে follow-up নিজে থেকে থেমে যায়।
4. **Learning loop** (সাপ্তাহিক): ফলাফল দেখে Farhan **প্রস্তাব** লেখে (নতুন source, template variant, scoring weight)। এগুলো আপনার Penthouse inbox-এ আসে, আপনি approve করলে তবেই config বদলায়। Agent নিজে নিজে নিয়ম বদলাতে পারে না।
5. **Budget loop** (প্রতি ঘণ্টায়): Sentinel খরচ মেলায় (মাসের বাকি দিন অনুযায়ী pacing)। Budget-এর ৮০% খরচ হলে agent-এর গতি কমায়, ১০০% হলে pause করে আর alert দেয়। Apify-এর বর্তমান budget guard এখানে চলে আসবে।

সব agent-এ থাকবে **Dry-run mode** (পাঠাবে না, শুধু দেখাবে কী পাঠাত) আর **kill switch**।

---

## 6. AI model: কাজ অনুযায়ী আলাদা model (OpenRouter দিয়ে)

**ধারণা:** একটা **Model Router** থাকবে। প্রতিটা agent-এর প্রতিটা কাজের (task) জন্য Settings থেকে model বাছাই করা যাবে, আর একটা fallback chain থাকবে। প্রতিটা call-এর token, খরচ আর সময় database-এ লেখা হবে। Agent Room আর Insights-এ খরচ দেখা যাবে।

**Provider: OpenRouter** (এখন যেটা চলছে, credit কেনা আছে)। Code-এ provider একটা adapter-এর পেছনে থাকবে। তাই পরে চাইলে Anthropic বা অন্য provider যোগ করা যাবে, agent-এর code বদলাতে হবে না। SaaS-এ প্রতিটা কোম্পানি নিজের OpenRouter key বসাতে পারবে।

**Claude model (দাম প্রতি ১০ লাখ token; OpenRouter-এ সাধারণত provider-এর দামই থাকে, credit কেনার সময় একটা ছোট fee কাটে):**

| Model | OpenRouter ID* | Input | Output | কোথায় মানায় |
| --- | --- | --- | --- | --- |
| Claude Opus 5.5 | `anthropic/claude-opus-5.5` | $4 | $20 | সবচেয়ে ভালো লেখা, strategy, কঠিন reply, সাপ্তাহিক বিশ্লেষণ |
| Claude Sonnet 5.5 | `anthropic/claude-sonnet-5.5` | $2 | $10 | ভালো মান, মাঝারি খরচ |
| Claude Haiku 5.5 | `anthropic/claude-haiku-5.5` | $0.10 | $0.50 | বেশি সংখ্যায় classify/extract, দ্রুত। এখনকার n8n-এ এটাই চলছে |

\*ID-গুলো implement করার সময় OpenRouter-এর model list থেকে যাচাই করা হবে। OpenRouter-এর অন্য কোম্পানির model-ও Model Lab-এ পরীক্ষা করা যাবে।

**Model Profile (তিনটাই বানানো হবে। এক click-এ সব agent-এ বসানো যায়, পরে আলাদা আলাদাও বদলানো যায়):**

| Profile | Scoring/classify (Mithila, Nusrat-এর classify) | লেখা ও পরামর্শ (Sadia, Arif, Nusrat-এর reply) | বিশ্লেষণ (Farhan, Nadia, Maya) | প্রতি qualified lead-এ আনুমানিক AI খরচ** |
| --- | --- | --- | --- | --- |
| **Quality** | Opus 5.5 | Opus 5.5 | Opus 5.5 | ~$0.05–0.07 |
| **Balanced** | Haiku 5.5 | Sonnet 5.5 | Opus 5.5 | ~$0.02 |
| **Economy** (শুরুতে চালু) | Haiku 5.5 | Haiku 5.5 | Sonnet 5.5 | ~$0.002–0.005 |

\*\*এগুলো মোটা দাগের হিসাব: প্রতি lead-এ মোট ~৮–৯ হাজার input token আর ~২ হাজার output token ধরে। শুরুতে Economy চালু থাকবে, যা এখনকার setup-এর কাছাকাছি, তাই বিল এখনকার মতোই থাকবে। Settings → Models-এ প্রতিটা profile-এর **আসল খরচ** (গত ৭ দিনের call থেকে) আর আনুমানিক মাসিক খরচ পাশাপাশি দেখা যাবে। দেখে আপনি বাছবেন।

**মান ভালো রাখার নিয়ম:**

- Score আর classification আসবে JSON হিসেবে। প্রতিটা উত্তর schema (pydantic) দিয়ে যাচাই হবে। ভুল হলে self-check loop আবার চাওয়াবে।
- প্রতিটা agent-এর নির্দিষ্ট system prompt, product catalog আর scoring rubric **cache** হবে (OpenRouter দিয়ে Claude-এর prompt caching চলে)। এতে বারবার পাঠানোর খরচ কমে। কতটা কাজ করছে তা usage থেকে যাচাই করা হবে।
- Fallback chain: model ব্যর্থ বা বন্ধ হলে পরের model (OpenRouter-এর `models` list)। n8n-এ এখন `ai_model` → `ai_model_fallback` যেভাবে চলছে, এটা তারই উন্নত রূপ।
- OpenRouter-এর credit কতটা বাকি, Sentinel প্রতি ঘণ্টায় দেখবে। কমে গেলে alert দেবে।
- Model Lab-এ নতুন model পরীক্ষা করে তবেই agent-এ বসানো হবে।
- Prompt-এর version history থাকবে, যাতে কোন prompt কোন result দিয়েছে তা বোঝা যায় আর পুরনোটায় ফেরা যায়।

**Maya (Chief of Staff)** হলো একমাত্র "খোলা" agent: আপনার কথা বুঝে tool ব্যবহার করে কাজ ভাগ করে দেয়, যেমন "সিলেটের ২০টা কোচিং সেন্টার খোঁজো", "গত সপ্তাহে reply rate কেন কমলো?"। তার loop আমাদের FastAPI-তেই চলবে (OpenRouter-এর tool calling দিয়ে)। তার প্রতিটা tool-এ user-এর role অনুযায়ী permission check হবে। বাকি agent-রা code-নিয়ন্ত্রিত workflow, যাতে খরচ আর আচরণ নিশ্চিতভাবে জানা থাকে।

---

## 7. WhatsApp: click-to-chat link

**সিদ্ধান্ত:** WhatsApp-এর কোনো API বা app-এর ভেতরে chat থাকবে না। Link-এ click করলে WhatsApp (ফোনের app বা WhatsApp Web) খুলে যাবে। পাঠানো হবে কোম্পানির নম্বর `01410990637` থেকে, মানুষ নিজে পাঠাবে। এতে ban-এর ঝুঁকি নেই, Meta-র verification বা খরচও লাগে না।

**দুই দিকের link:**

1. **আমরা → lead:** প্রতিটা lead-এর পাশে 🟢 **WhatsApp** button। Click করলে `https://wa.me/8801XXXXXXXXX?text=…` খোলে, যেখানে Sadia-র লেখা message আগে থেকেই বসানো থাকে। আপনি দেখে শুধু Send চাপবেন।
2. **Lead → আমরা:** Email-এর footer আর template-এ "WhatsApp-এ কথা বলুন" link: `https://wa.me/8801410990637`। এতে lead নিজেই আমাদের message করতে পারে। এই নম্বর Company page থেকে বদলানো যাবে (SaaS-এ প্রতিটা কোম্পানির নিজের নম্বর)।

**WhatsApp page (কাজের তালিকা):**

- কাদের আজ WhatsApp-এ message পাঠানো উচিত: follow-up-এর ধাপ, call-এ যারা "WhatsApp-এ পাঠান" বলেছে, যারা email-এ আগ্রহ দেখিয়েছে।
- প্রতিটা row-তে থাকে lead, কেন পাঠাতে হবে, তৈরি message (বাংলা/EN), 🟢 Open WhatsApp button।
- Button চাপলে timeline-এ "WhatsApp খোলা হয়েছে" লেখা হয়। তারপর "পাঠিয়েছি ✓" বা "পাঠাইনি" চাপলে follow-up loop ঠিক থাকে।
- **Reply এলে:** WhatsApp-এ আসা উত্তর copy করে lead-এর "Reply paste করুন" বক্সে বসালে Nusrat সেটা পড়ে classify করে, পরের উত্তর সাজিয়ে দেয়, আর আবার 🟢 button দিয়ে পাঠানো যায়।
- Phone নম্বর `+880`/`01…` যে রূপেই থাকুক, link-এর জন্য নিজে থেকে `8801…` রূপে বদলাবে। ভুল নম্বর হলে button ধূসর থাকবে।

**নিয়ম:** cold lead-এর প্রথম যোগাযোগ email বা call দিয়ে হবে। WhatsApp থাকবে তাদের জন্য যারা আগ্রহ দেখিয়েছে বা নিজে নম্বর দিয়েছে। এতে কোম্পানির নম্বর report বা block হওয়ার ঝুঁকি কমে।

পরে চাইলে Phase 7-এর পর WhatsApp Business API যোগ করা যাবে। তখন app-এর ভেতরেই chat হবে। এর জন্য design-এ জায়গা রাখা থাকবে।

---

## 8. Excel import / export

- **এক click-এ পুরনো Sheet import:** Google Sheet থেকে `.xlsx` download করে upload করলেই হবে। এখনকার ১০টা tab (`leads, contacts, roles, settings, sources, templates, products, calls, import, how_to_use`) নিজে থেকে চেনা যাবে।
- **Import wizard:** file upload → sheet বাছাই → column mapping (নাম মিললে auto, না মিললে dropdown) → preview (নতুন / duplicate / ভুল row আলাদা রঙে) → import। এরপর রিপোর্ট আসবে: কয়টা যোগ হলো, কয়টা update হলো, কয়টা বাদ গেল আর কেন। ভুল row আলাদা `.xlsx` হিসেবে download করা যায়।
- Phone নম্বর সবসময় text হিসেবে থাকবে (Sheet-এ `+880` formula হয়ে `#ERROR!` দেখানোর পুরনো সমস্যা আর হবে না)।
- **Export:** যেকোনো টেবিল বা filter করা view `.xlsx` বা `.csv` হিসেবে। চাইলে পুরো workbook পুরনো Sheet-এর layout-এই, যাতে দরকার হলে Google Sheet-এ ফেরত নেওয়া যায়।
- Import আর export দুটোই role অনুযায়ী (§2.2) এবং audit log-এ লেখা থাকবে। প্রতিটা কোম্পানি শুধু নিজের data দেখে আর export করে।

---

## 9. Backend architecture

### 9.1 Stack


| অংশ | পছন্দ | কেন |
| --- | --- | --- |
| API | **FastAPI** (Python 3.13) + Uvicorn | দ্রুত, async, নিজে থেকে API docs তৈরি করে |
| Database | **SQLite** (WAL mode) + SQLAlchemy 2 + Alembic | হালকা, আলাদা server লাগে না, একটা file-এ সব থাকে। FTS5 দিয়ে দ্রুত search। SaaS চালু হলে শুধু `DATABASE_URL` বদলে PostgreSQL-এ যাওয়া যায় |
| Multi-tenant | প্রতিটা টেবিলে `org_id` + প্রতিটা query-তে নিজে থেকে org filter | এক কোম্পানির data অন্য কোম্পানি কখনো দেখবে না। এর জন্য আলাদা test থাকবে |
| Job queue | Database-ভিত্তিক job table + asyncio worker | Redis লাগে না। কাজ crash করলেও হারায় না |
| Schedule | APScheduler | প্রতিটা agent-এর cron/interval dashboard থেকে বদলানো যায় |
| Realtime | WebSocket (`/ws`) | 3D tower, activity feed, inbox সব live থাকে |
| LLM | OpenRouter (httpx) + provider adapter | §6 |
| HTTP | httpx | Apify, Hunter, Brevo, Gmail, fetcher |
| Excel | openpyxl | import/export |
| Security | argon2 (password), JWT, Fernet (secret encryption), slowapi (rate limit) | §13 |
| Test | pytest (backend), Vitest + Playwright (frontend) | |

### 9.2 Frontend stack

React + TypeScript + Vite · Tailwind CSS + shadcn/ui (নিজস্ব token দিয়ে সাজানো, যাতে template-এর মতো না দেখায়) · TanStack Query (server data) · Zustand (UI state) · TanStack Table (বড় টেবিল, virtual scroll) · ECharts (funnel, Sankey, map, heatmap) · three.js + React Three Fiber + drei (3D tower) · Motion (animation) · React Flow (Workflow Map) · react-hook-form + zod · i18next (বাংলা/English)।

**ভাষা:** সব লেখা দুই ভাষায় (`bn.json`, `en.json`)। প্রথমবার browser-এর ভাষা দেখে ঠিক হয়, তারপর প্রতিটা user-এর নিজের পছন্দ মনে রাখা হয়। Org Admin কোম্পানির default ভাষা ঠিক করতে পারেন। সংখ্যা আর তারিখও ভাষা অনুযায়ী দেখাবে (১২৩ / 123)।

### 9.3 Agent framework

প্রতিটা agent একই base class থেকে তৈরি:

```text
Agent: code, name, floor, avatar, tasks[], model_per_task, prompt_version, schedule, limits
  run_cycle(org):  queue থেকে কাজ নাও → act (tools + LLM) → self-check (≤2 বার)
                   → hand off (stage বদলাও, event পাঠাও) → run log + খরচ লেখো
```

প্রতিটা কোম্পানির agent আলাদা config আর budget নিয়ে চলে। Event bus থেকে `agent.status`, `lead.stage_changed`, `message.inbound`, `approval.created`, `alert`, `budget.updated` event WebSocket দিয়ে frontend-এ যায়।

### 9.4 Integrations

Apify (Maps, FB pages, FB search), Hunter, bdjobs (fetcher দিয়ে), fetcher/Obscura (website crawl, `/site`, MX check), Brevo (email পাঠানো + open/click webhook), Gmail (reply পড়া, polling, তাই public URL লাগে না), WhatsApp (`wa.me` link, কোনো API নয়), Telegram (alert), website form webhook (01b-এর জায়গায়)।

### 9.5 কোথায় চলবে

#### এখন: আপনার PC (Docker Desktop)

- `docker-compose`-এ দুটো নতুন service আসবে: `api` আর `web` (nginx-এ build করা React)। পুরনো `fetcher` আর `obscura` পাশে থাকবে। Migration চলাকালীন n8n-ও থাকবে।
- Browser-এ `http://localhost:8080`। একই Wi‑Fi-তে থাকা মোবাইল থেকে PC-র IP দিয়ে খোলা যাবে।
- Docker Desktop-এর Settings-এ "Start Docker Desktop when you sign in" চালু রাখতে হবে, নইলে PC restart-এর পর সব বন্ধ থাকবে। PC ঘুমিয়ে (sleep) থাকলে agent-রাও থামবে। জেগে উঠলে বাকি কাজ ধরবে, কারণ queue database-এ থাকে।
- Gmail থেকে reply আনা polling দিয়ে হয়, তাই এর জন্য public URL লাগে না। শুধু website form বা বাইরে থেকে মোবাইলে খুলতে চাইলে **Cloudflare Tunnel** (free) লাগবে, এটা পরে optional।
- প্রতি রাতে database backup হবে `backups/` folder-এ।

**পরে: VPS।** একই `docker-compose` আর data volume copy করলেই হবে। SaaS (অন্য কোম্পানি) চালু করার আগে VPS বা cloud লাগবেই, কারণ বাইরের কোম্পানি আপনার PC-তে ঢুকতে পারবে না।

---

## 10. Data model (মূল টেবিল)

**প্রতিটা টেবিলে `org_id` থাকবে** (SaaS)। Platform-এর টেবিলগুলোতে থাকবে না।

| গ্রুপ | টেবিল |
| --- | --- |
| Platform | `organizations` (নাম, logo, plan, status, default ভাষা, WhatsApp নম্বর), `org_requests` |
| মানুষ ও নিরাপত্তা | `users` (org_id, role, status), `sessions`, `audit_logs`, `notifications` |
| Lead | `leads` (এখনকার Sheet-এর ৬১টা column, গুছিয়ে), `contacts`, `lead_events` (timeline/pathway), `dm_roles`, `suppression` |
| যোগাযোগ | `conversations` (email; WhatsApp-এর জন্য জায়গা রাখা), `messages` (draft → pending_approval → approved → sent → delivered → replied/failed; channel = email / whatsapp_link), `templates` (version-সহ), `sequences`, `sequence_enrollments`, `calls` |
| ব্যবসা | `products`, `sources` (+ ফলাফলের হিসাব) |
| Agent | `agents`, `agent_prompts` (version), `agent_runs`, `jobs` (queue), `llm_calls` (token/খরচ/সময়), `proposals` (learning loop) |
| কনফিগ | `settings`, `integrations` (secret encrypted), `budgets`, `import_jobs` |

প্রতিটা lead-এর `stage` একটা নির্দিষ্ট state machine মেনে চলে। প্রতিটা বদল `lead_events`-এ লেখা হয় (কে বদলালো: agent না মানুষ, কখন, কেন)। এখান থেকেই timeline আর Sankey তৈরি হয়।

---

## 11. API (মূল route)

`/auth` (login, refresh, logout, register-request, reset, 2fa) · `/users` (approve, role, deactivate) · `/me` (profile) · `/org` (company profile) · `/leads` (list/filter/detail/bulk/assign/stage) · `/contacts` · `/pipeline` · `/approvals` · `/conversations`, `/messages` (inbox, send, whatsapp-link, paste-reply) · `/templates`, `/sequences` · `/calls` · `/sources`, `/products` · `/agents` (status, run, pause, config, prompts, runs, logs) · `/models` (registry, profiles, routing, lab, cost) · `/insights/*` · `/data/import`, `/data/export` · `/settings`, `/integrations/{kind}/test` · `/audit` · `/webhooks/{brevo,form}` · `/platform/*` (শুধু Platform Owner) · `/ws`

প্রতিটা route-এ permission check আর org filter আছে (§2.2)। API docs নিজে থেকে `/docs`-এ পাওয়া যাবে (শুধু Admin)।

---

## 12. n8n থেকে নতুন app-এ যাওয়া

| n8n workflow | নতুন জায়গা | কখন |
| --- | --- | --- |
| 01 Lead Collector + 01b Website Form | Rafi (Scout) + `/webhooks/form` | Phase 2 |
| 02 Lead Processor | Tanvir + Mithila (+ Sadia-র first line) | Phase 2–3 |
| 03 Outreach Sender | Imran (Dispatcher) + Sequences | Phase 3 |
| 04 Reply Handler | Nusrat (Inbox Manager) | Phase 3 |
| 05 Daily approvals | Approvals page + mobile PWA | Phase 3 |
| 06 Call list | Rakib + Calls page | Phase 4 |
| 07 Alerts | Sentinel (Ops Guard) | Phase 2 |

**নিয়ম:**

- নতুন agent-কে ছোট sample-এ (যেমন ২০টা lead) চালিয়ে n8n-এর ফলাফলের সাথে মেলানো হবে। মিললে তবেই পুরনো workflow বন্ধ হবে।
- Lead Collector (Apify-তে টাকা লাগে) দুই জায়গায় একসাথে চলবে না: আগে n8n-এর 01 বন্ধ, তারপর Rafi চালু।
- এখনকার Code node-গুলোর logic (dedupe, phone normalize, listing gate, budget pacing, scoring) Python-এ port হবে, আর প্রতিটার জন্য test লেখা হবে।

---

## 13. নিরাপত্তা

- Password argon2 দিয়ে hash হবে। Access token স্বল্পমেয়াদি (১৫ মিনিট), refresh token httpOnly + SameSite cookie-তে।
- ৫ বার ভুল login করলে ১৫ মিনিট lock, আর login endpoint-এ rate limit।
- API key database-এ **encrypted** (Fernet) থাকবে, master key থাকবে `.env`-এ। UI-তে masked (`sk-…a9F2`) দেখাবে। শুধু Admin বদলাতে পারবেন, আর বদল audit log-এ লেখা হবে। প্রতিটা কোম্পানির key আলাদা।
- **Tenant isolation:** প্রতিটা query নিজে থেকে `org_id` দিয়ে filter হয়। এক org-এর user অন্য org-এর কোনো id দিয়ে request করলে 404 পাবে। এর জন্য আলাদা test থাকবে।
- Webhook-এর signature যাচাই হবে (Brevo, website form-এর secret)।
- প্রতিটা গুরুত্বপূর্ণ কাজ audit log-এ থাকবে (কে, কী, আগে কী ছিল, পরে কী)।
- Unsubscribe link, suppression list আর opt-out handling থাকবে। Email-এ বাধ্যতামূলক unsubscribe footer।

---

## 14. Folder structure

```text
lead-engine/
  PLAN.md
  docker-compose.yml          # api, web + পুরনো fetcher, obscura
  brand/                      # logo SVG, favicon, app icon
  backend/
    app/
      main.py
      core/        config, security, rbac, tenancy, deps
      db/          models, session
      api/v1/      auth, users, org, leads, agents, inbox, data, settings, platform, …
      agents/      base.py, registry.py, scout.py, investigator.py, …
      llm/         router.py, providers/openrouter.py, profiles.py, cost.py
      integrations/ apify, hunter, brevo, gmail, fetcher, whatsapp_link
      workers/     scheduler, queue, loops
      services/    excel_io, insights, scoring, dedupe, phone
      realtime/    ws manager, event bus
    alembic/  tests/  pyproject.toml
  frontend/
    src/
      app/         router, providers, layout
      pages/       login, command-center, tower, leads, inbox, whatsapp, …
      features/    leads, agents, inbox, approvals, data, settings, …
      three/       tower scene, floors, avatars, elevator
      components/  ui (shadcn), charts, data-table
      lib/         api client, ws, i18n, rbac
      locales/     bn.json, en.json
      styles/      tokens (light/dark)
```

---

## 15. Phase অনুযায়ী কাজ

প্রতিটা phase শেষে app চালানো যাবে এবং দেখা যাবে। "শেষ ধরা হবে যখন" কলামটা হলো ওই phase-এর পরীক্ষা।

| Phase | কী বানানো হবে | শেষ ধরা হবে যখন |
| --- | --- | --- |
| **0. ভিত ও brand** | Logo (৩টা concept → ১টা), design tokens, light/dark, বাংলা/English, app shell (sidebar, topbar, `Ctrl+K`), Login / Request access / Pending / Reset, Users admin, Profile, Company page, RBAC + org (tenant), audit log, Settings-এ encrypted API key। Backend skeleton, DB, Docker | নতুন user request করে → Admin approve করে → role অনুযায়ী menu দেখা যায়, দুই ভাষাতেই |
| **1. Data ও প্রথম Insights** | Leads/contacts/products/sources/templates/calls টেবিল, Excel import wizard (পুরনো Sheet এক click-এ), export, Leads টেবিল + detail + timeline, Pipeline kanban, Command Center v1 | পুরনো Sheet-এর সব data নতুন app-এ দেখা যায়, export করে খুললে সব column ঠিক থাকে |
| **2. Agent runtime + Tower** | Agent framework, queue, scheduler, loop, event bus। Model Router (OpenRouter) + ৩টা profile + খরচের হিসাব। Rafi, Tanvir, Mithila, Sentinel (01, 01b, 02, 07)। 3D Agent Tower v1 + 2D view, Workflow Map, live activity feed | n8n ছাড়াই একটা lead "collected → qualified" পর্যন্ত যায় এবং tower-এ live দেখা যায়। n8n-এর ফলাফলের সাথে মেলে |
| **3. Outreach ও Email inbox** | Arif (Guide), Sadia (Copywriter + self-check loop), Approvals page, Imran (Brevo) + Sequences/follow-up loop, Nusrat (Gmail reply), Inbox, suppression | Approve → email যায় → reply inbox-এ AI-এর সাজানো উত্তরসহ আসে → follow-up নিজে থেকে থেমে যায় |
| **4. WhatsApp link + Calls** | 🟢 WhatsApp button (lead, approval, call list), WhatsApp page, paste-reply → Nusrat, email-এ "WhatsApp-এ কথা বলুন" link। Rakib + Calls page | Button চাপলে message-সহ WhatsApp খোলে, timeline-এ লেখা হয়, call-এর ফল lead-এ ওঠে |
| **5. Intelligence ও polish** | Nadia (Strategist), Farhan (Insights + learning loop/proposals), Maya (Chief of Staff), Model Lab, Insights page (Sankey, map, heatmap), daily briefing, guided tour, PWA + push | সাপ্তাহিক report আসে, প্রস্তাব approve করলে config বদলায়, মোবাইল থেকে approval করা যায় |
| **6. Go-live (PC)** | Test (pytest, Playwright), security review, backup + restore পরীক্ষা, n8n workflow বন্ধ, ব্যবহারের নির্দেশিকা (বাংলা/EN) | সব workflow নতুন app-এ চলে, n8n বন্ধ, backup থেকে restore পরীক্ষা পাস করে |
| **7. VPS + SaaS** | VPS-এ deploy, PostgreSQL, Cloudflare/HTTPS domain, নতুন কোম্পানি sign-up + Platform Owner approval, Platform page, প্রতিটা কোম্পানির নিজের logo/ভাষা/key, plan আর usage limit (billing পরে ঠিক হবে) | দ্বিতীয় একটা test কোম্পানি sign-up করে নিজের data নিয়ে কাজ করে, Eduvas-এর কিছুই দেখতে পায় না |

**Phase 0-এর ফল (2026-12-04):** পরীক্ষাটা পাস করেছে। নতুন user request করেছে, Admin approve করেছে, আর user শুধু নিজের role-এর menu দেখেছে। Admin page খুলতে গেলে 404 পেয়েছে। বাংলা আর English, light আর dark, desktop আর mobile, সব অবস্থাতেই দেখা হয়েছে (Edge-এ end-to-end)। Backend-এ 19টা test পাস।

- **Docker পিছিয়েছে:** এখন PC-তে `start.ps1` দিয়ে চলে। Docker Phase 7-এ (VPS) যোগ হবে।
- **নিরাপত্তায় যোগ হয়েছে:** access token-এর ভেতরে session id থাকে। কোনো device sign out করলে, password বদলালে বা user deactivate করলে সেটা সঙ্গে সঙ্গে কার্যকর হয়, token-এর মেয়াদ (15 মিনিট) শেষ হওয়ার অপেক্ষা করতে হয় না।
- **ভাষা:** কেউ নিজে English না বাছলে UI বাংলায় খোলে। Browser-এর ভাষা দেখা হয় না। যার যা পছন্দ, সেটা তার profile-এ সেভ থাকে।

**Phase 1-এর ফল (2026-12-04):** পরীক্ষাটা পাস করেছে। পুরনো Sheet-এর শেষ snapshot (n8n বন্ধের আগে নেওয়া) আসল database-এ import হয়েছে: 108টা lead, 184টা contact, 25টা source, 16টা সিদ্ধান্তদাতার পদ, 62টা setting, 5টা template, 1টা product, 5টা call। প্রতিটা contact আর call তার lead-এর সাথে যুক্ত, সব phone নম্বর `880…` আকারে। Export করা workbook-এ পুরনো Sheet-এর সব tab আর column আছে। Edge-এ বাংলা/English, light/dark, desktop/mobile-এ চালিয়ে দেখা হয়েছে। Backend-এ 48টা test পাস।

- **যা বানানো হয়েছে:** Leads টেবিল (filter, search, column বাছাই, bulk কাজ, export), lead-এর drawer (সারাংশ, contacts, timeline-এ নোট, message, calls, WhatsApp/call/email button), Pipeline kanban (টেনে বা menu দিয়ে stage বদল), Products, Import/Export (preview, কোন column কোথায় যাবে, "ফাঁকা ঘর ভরুন / file-এরটা নিন / যেমন আছে থাক", ভুল row-এর আলাদা file), Command Center-এর সংখ্যা আর chart।
- **পরিকল্পনা থেকে যা আলাদা:** "Enriched" আর "Scored" আলাদা stage নয়; stage-গুলো হলো নতুন, যাচাই দরকার, qualified, approval-এর অপেক্ষায়, যোগাযোগ হয়েছে, reply এসেছে, meeting, জেতা, হাতছাড়া, পরে আবার, ঠান্ডা। Sources, Templates, Calls আর Pipeline-এর নিয়ম আপাতত শুধু দেখা যায়; বদলানো আসবে যার যার agent-এর সাথে (Phase 2–4)।
- **নিরাপত্তা:** Sheet-এর settings tab-এ থাকা API key কখনো setting হিসেবে রাখা হয় না (চেনা key শুধু encrypted অবস্থায় API keys-এ যায়, তাও আগে কোনো key না থাকলে)। Excel export-এ কোনো ঘর formula হয় না। Sources/Templates/নিয়মের export শুধু যাদের agent config-এর অনুমতি আছে তারা পারে।
- **Backup:** `python -m app.cli backup --note "..."` database-এর একটা যাচাই করা কপি `backend/data/backups/`-এ রাখে (app চলার সময়েও)। Import-এর আগে একটা নেওয়া হয়েছে।

**Phase 2-এর ফল (2026-12-04):** বানানো আর পরীক্ষা শেষ, কিন্তু আসল টাকা খরচ করে n8n-এর সাথে মিলিয়ে দেখা বাকি (নিচে "যা বাকি")। Backend-এ 73টা test পাস। Database-এর একটা কপিতে Edge দিয়ে পুরো app চালিয়ে দেখা হয়েছে, শুধু মহড়া (dry run) দিয়ে: Rafi, Tanvir, Mithila আর Sentinel-এর মহড়া চলেছে, একটাও live run হয়নি, কোনো টাকা খরচ হয়নি।

- **যা বানানো হয়েছে:** agent চালানোর ব্যবস্থা (scheduler, প্রতিটা agent-এর নিজের queue আর batch, একসাথে একটাই run, kill switch, Off / মহড়া / চালু mode, প্রতিটা run-এর plan, log, খরচ)। Model Router: ৩টা profile, কাজের দল অনুযায়ী model pin, fallback model, দৈনিক AI budget (শুরুতে $1), ভুল উত্তর এলে একবার নিজে শুধরে নেওয়া, প্রতিটা AI call-এর হিসাব। চারটা agent, n8n থেকে Python-এ আনা: Rafi (01 + 01b: Google Maps, Facebook, bdjobs, rotation, Apify-র মাসিক budget মেনে খরচ), Tanvir (website পড়া: contact/principal/about page, email + mail server যাচাই, phone, Facebook), Mithila (02: AI score, stack/decay/size bonus, Hunter, qualified gate), Sentinel (07: AI credit, Apify/Hunter সীমা, আটকে থাকা lead, ব্যর্থ run, AI খরচ; Telegram আর app-এর notification)। Website form webhook (নতুন lead সরাসরি app-এ)।
- **নতুন page:** Agent Tower (১২ তলার ভবন, প্রতিটা তলায় একজন agent, lift দিয়ে lead ওঠে, জানালার আলো দেখায় কে কাজ করছে), প্রতিটা agent-এর ঘর (mode, এখনই মহড়া/আসল run, কতক্ষণ পরপর, এক run-এ কয়টা lead, আজকের হিসাব, সাম্প্রতিক run-এর plan আর log), live activity feed, Sentinel-এর সতর্কতা, Workflow Map (৭টা ধাপ, প্রতিটায় কে কাজ করে আর কয়টা অপেক্ষায়, loop-এর নিয়ম), AI models page (profile, pin, fallback, budget, ৭ দিনের খরচ model আর agent অনুযায়ী)। Command Center-এর agent তালিকায় এখন আসল অবস্থা দেখায়। API keys-এ website form-এর token বানানো যায়।
- **নিরাপত্তা:** প্রতিটা agent Off অবস্থায় শুরু হয়। মহড়া কোনো paid service ডাকে না (test দিয়ে যাচাই করা)। Live চালু করতে বা live run দিতে আগে নিশ্চিত করতে হয়, আর কোন paid service খরচ করবে তা লেখা থাকে। Kill switch চালু থাকলে কোনো live run হয় না। Website পড়ার সময় private/local ঠিকানায় যাওয়া বন্ধ, আর bot-protection থাকা page ছেড়ে দেওয়া হয় (ফাঁকি দেওয়ার চেষ্টা নেই)।
- **পরিকল্পনা থেকে যা আলাদা:** Tower 3D নয়, 2D (3D পরে polish-এ)। Live update WebSocket দিয়ে নয়, প্রতি 2.5–6 সেকেন্ডে নতুন করে পড়ে। bdjobs-এর page browser ছাড়া খুললে কিছু না-ও পাওয়া যেতে পারে; তখন Rafi log-এ সতর্কতা লেখে। Sadia-র প্রথম লাইন লেখা Phase 3-এ গেছে। Model Lab Phase 5-এ। Website form বাইরে থেকে কাজ করবে শুধু app internet-এ পৌঁছালে (Phase 7, বা এখন একটা tunnel)। Run-এর সারাংশ আর log আপাতত শুধু English-এ।
- **যা বাকি (আপনার হাতে):** n8n-এর সাথে মেলানো। Tower-এ Tanvir আর Mithila-কে একবার মহড়ায় চালিয়ে দেখুন, তারপর batch ১ করে একবার "এখনই আসল কাজ চালান" দিন (খরচ এক সেন্টেরও কম), আর ফলটা n8n-এর আগের ফলের সাথে মিলিয়ে দেখুন।
- **Backup:** migration-এর আগে আসল database-এর কপি নেওয়া হয়েছে: `backend/data/backups/lead_engine_2026-12-04_215431_before-phase-2.db`।

**Phase 3-এর ফল (2026-12-04):** বানানো আর পরীক্ষা শেষ; আসল email পাঠিয়ে দেখা বাকি, কারণ sender email এখনো বসানো হয়নি (নিচে "যা বাকি")। Backend-এ 100টা test পাস, তার 27টা Phase 3-এর (Brevo, OpenRouter, Telegram আর mailbox নকল করে)। Database-এর একটা কপিতে Edge দিয়ে পুরো flow চালানো হয়েছে। সেই কপি থেকে আগেই সব API key মুছে ফেলা হয়েছিল, তাই সেখান থেকে কোনো email, AI খরচ বা Telegram message সম্ভব ছিল না।

- **যা বানানো হয়েছে:**
  - **Sadia (Copywriter):** n8n 02-এর message prompt হুবহু রাখা হয়েছে। Company-র template ভরাট করে (নাম, personal line, pitch, মৌসুমের লাইন, demo-র কথা, signature), সাথে WhatsApp-এর লেখা আর call-এর একটা প্রশ্ন। নিজের লেখা নিয়ম দিয়ে যাচাই করে: personal line-এ product-এর নাম নেই, "I hope" দিয়ে শুরু নয়, Google Maps/listing/review-এর কথা নেই, দাম নেই, WhatsApp ৪৫০ অক্ষরের মধ্যে, call-এর প্রশ্ন বাংলায়। ভুল পেলে সর্বোচ্চ ২ বার ঠিক করায়। n8n যেসব lead-এর message আগেই লিখেছিল (আসল database-এ ৪৫টা), সেগুলো AI ছাড়া, খরচ ছাড়া খসড়া হিসেবে নেয়।
  - **Approvals page:** এক এক করে lead দেখায়। Email আর WhatsApp-এর খসড়া সেখানেই বদলানো যায়। Shortcut: Approve (`A`), বাদ (`S`), আবার লেখো (`R`, কী বদলাতে হবে বলে দেওয়া যায়), পরেরটা (`→`)। WhatsApp-এর জন্য "WhatsApp খুলুন" (লেখাসহ wa.me) আর "পাঠিয়েছি"।
  - **Imran (Dispatcher):** approve হওয়া email Brevo দিয়ে পাঠায়। দৈনিক সীমা (`daily_email_cap`), পাঠানোর সময় (ঢাকার ৯টা–৬টা, শুক্রবার বাদে) আর যোগাযোগ-নিষেধ তালিকা মানে। Follow-up (৫ আর ১০ দিনে) template থেকে বানায়, আর সেগুলোও approval-এর অপেক্ষা করে (Sequences-এ বদলানো যায়)। Lead reply দিলে বা call-এ বিষয়টা মিটে গেলে sequence থেমে যায়। প্রতিটা email-এর শেষে unsubscribe-এর লাইন আর List-Unsubscribe header থাকে।
  - **Nusrat (Inbox Manager):** n8n 04-এর prompt দিয়ে উত্তরের ধরন ঠিক করে (আগ্রহী / প্রশ্ন / এখন না / আগ্রহী নয় / unsubscribe), সারাংশ লেখে আর জবাব সাজায়। তারপর lead-এর stage, intent আর notes বদলায়, follow-up থামায়, unsubscribe হলে যোগাযোগ-নিষেধ তালিকায় রাখে। Hot reply হলে app-এ notification যায়, Telegram-এও। Reply আসে দুইভাবে: company-র mailbox থেকে (IMAP, শুধু পড়ে, mail read হিসেবে চিহ্নিত করে না, আর শুধু যাদের email করা হয়েছে তাদের mail খোলে), অথবা কেউ paste করলে।
  - **Arif (Sales Guide):** প্রতিটা চলমান lead-এর জন্য একটা playbook: কোন কথা দিয়ে শুরু, কোন channel, বলার কথা, কী জিজ্ঞেস করবেন, আপত্তি এলে কী বলবেন, পরের কাজ।
  - **নতুন page আর অংশ:** Inbox, Sequences (ধাপ, নিয়ম, template বদলানো, যোগাযোগ-নিষেধ তালিকা), lead drawer-এ message-এর পুরো ইতিহাস আর Playbook tab, menu-তে approval আর reply-এর সংখ্যা, Command Center-এ hot reply আর approval-এর বার্তা, API keys-এ Mailbox (IMAP)। Sentinel নতুন দুটো জিনিস দেখে: approve হওয়া email আটকে আছে কিনা (sender নেই বা Imran বন্ধ), আর উত্তর না পাওয়া hot reply।
- **নিরাপত্তা:** নতুন চারজন agent Off অবস্থায় আছে। কোনো email যাবে না যতক্ষণ না তিনটা জিনিস হয়: Brevo-তে verified sender বসানো, কেউ approve করা, আর Imran চালু থাকা। Imran-কে চালু করার সময় আলাদা সতর্কবার্তা আসে ("approve করা email lead-দের কাছে যাবে")। Approval ছাড়া পাঠানো (`auto_send`, `followup_auto`, `auto_reply`) চালু করতে আগে নিশ্চিত করতে হয়, আর তিনটাই এখন বন্ধ। Unsubscribe link খুললে আগে জিজ্ঞেস করে, তারপর তালিকায় রাখে।
- **পরিকল্পনা থেকে যা আলাদা:** Gmail সংযোগের বদলে সাধারণ IMAP mailbox (Gmail-এ app password দিয়ে চলে)। A/B variant আর sequence-এর ধাপে WhatsApp বা call রাখা পরে (Phase 4-5)। Inbox-এ আলাদা assign বা label নেই: lead-এর owner দিয়েই চলে। Unsubscribe link কাজ করবে app internet-এ এলে (Phase 7); এখন email-এ লেখা থাকে "unsubscribe লিখে উত্তর দিন", আর Nusrat সেটা পড়ে তালিকায় রাখে।
- **যা বাকি (আপনার হাতে):**
  1. Brevo-তে sender email verify করে API keys > Brevo-তে sender email, নাম আর reply-to বসান। Sequences > লেখা-তে sender-এর নাম আর পদবি দিন (না দিলে email-এর signature ফাঁকা থাকে)।
  2. Reply নিজে থেকে আসার জন্য: Gmail-এ IMAP চালু করে একটা app password বানান, API keys > Mailbox (IMAP)-এ বসান। না চাইলে reply Inbox-এ paste করলেই চলবে।
  3. Tower-এ Sadia-কে একবার চালান: n8n-এর লেখা খসড়াগুলো খরচ ছাড়াই Approvals-এ আসবে (একবারে ১০টা)।
  4. Approvals-এ দেখে approve করুন। তারপর Imran-কে আগে মহড়ায় চালিয়ে দেখুন কী পাঠাবে, তারপর আসল run দিন।
- **Backup:** migration-এর আগে আসল database-এর কপি: `backend/data/backups/lead_engine_2026-12-04_225524_before-phase-3.db`।

**Phase 4-এর ফল (2026-12-04):** বানানো আর পরীক্ষা শেষ। Backend-এ 107টা test পাস। Key-মুক্ত database কপিতে Edge দিয়ে চালিয়ে দেখা হয়েছে: call list, call-এর ফল লেখা, আর WhatsApp খোলা ও "পাঠিয়েছি" (browser থেকে কোনো WhatsApp পাঠানো হয়নি)।

- **WhatsApp-এর নিয়ম (§7) মানা হয়েছে:** ঠান্ডা lead-এর জন্য Sadia WhatsApp-এর লেখা তৈরি রাখে, কিন্তু সেটা "পরের জন্য রাখা" থাকে, Approvals-এ আসে না। Lead আগ্রহ নিয়ে উত্তর দিলে, call-এ WhatsApp চাইলে, বা নিজে আগে লিখলে (website form) তবেই লেখাটা WhatsApp page-এ "পাঠানোর জন্য তৈরি" হয়। ঠান্ডা lead-কে তবুও পাঠাতে চাইলে আলাদা সতর্কবার্তা আসে, আর শুধু Admin বা Supervisor সেটা পারেন।
- **WhatsApp page:** তৈরি message (লেখা বদলানো যায়), "WhatsApp খুলুন" (timeline-এ "WhatsApp খোলা হয়েছে" লেখা হয়), তারপর "পাঠিয়েছি" বা "পাঠাইনি"। যারা WhatsApp চেয়েছে কিন্তু কোনো লেখা নেই, তাদের জন্য একটা ছোট লেখা সাজানো থাকে (AI ছাড়া)। WhatsApp-এ আসা উত্তর Inbox-এ যায়। Land line নম্বরে (02…) WhatsApp খোলা যায় না, তাই সেখানে button থাকে না।
- **Rakib (Caller):** n8n 06-এর নিয়মে প্রতিদিনের call list বানায়। ক্রম: আগে যারা পরে call করতে বলেছিল, তারপর message পাওয়ার পর উত্তর না দেওয়া lead, শুধু phone আছে এমন qualified lead, আগের বার ধরেনি এমন lead (সর্বোচ্চ ৩ বার), আর যাচাই দরকার এমন ভালো lead। প্রতিটার সাথে কারণ আর বাংলা script থাকে। কর্মদিবসে সকাল ৬টা থেকে রাত ৮টার মধ্যে তালিকা বানায়, দিনে সর্বোচ্চ `calls_per_day`টা। খরচ নেই, আর Rakib নিজে কাউকে call করে না।
- **Calls page:** আজকের তালিকা, script copy করা, এক চাপে call। Call-এর ফল লেখা যায়: আগ্রহী, demo ঠিক, পরে call, ধরেনি, আগ্রহী নয়, ভুল নম্বর, WhatsApp-এ পাঠাতে বলেছে। সাথে পরের call-এর তারিখ আর নোট। ফল লিখলে lead-এর stage, call-এর সংখ্যা, পরের call আর notes বদলায়, আর দরকার হলে follow-up email থামে। আগের সব call আলাদা tab-এ। Lead-এর page থেকে "আজ call করুন" দিয়ে হাতে যোগ করা যায়।
- **Email-এ "WhatsApp-এ কথা বলুন":** প্রতিটা email-এর শেষে কোম্পানির WhatsApp link থাকে (Company page-এর নম্বর থেকে, এখন 8801410990637)। Template-এ `{{whatsapp_link}}` দিয়েও বসানো যায়। Setting `whatsapp_in_email = no` দিলে বন্ধ হয়।
- **পরিকল্পনা থেকে যা আলাদা:** Call list email-এ যায় না: app-এ notification আসে আর Calls page-এ দেখা যায়। Sequence-এর ধাপে নিজে থেকে WhatsApp রাখা হয়নি, কারণ সেটা ঠান্ডা WhatsApp-এর নিয়ম ভাঙত।
- **Database:** নতুন table লাগেনি, তাই migration নেই। শুধু API নতুন code-এ আবার চালু করা হয়েছে।

**Phase 5-এর ফল (2026-12-05):** বানানো আর পরীক্ষা শেষ। Backend-এ 113টা test পাস। Key-মুক্ত database কপিতে Edge দিয়ে চালিয়ে দেখা হয়েছে (সেখানে কোনো AI call সম্ভব ছিল না, তাই Maya আর Model Lab-এর "key নেই" পথটা দেখা হয়েছে; আসল AI দিয়ে test-এ নকল OpenRouter ব্যবহার হয়েছে)।

- **Nadia (Search Strategist):** কোন ধরনের প্রতিষ্ঠান খুঁজলে lead আসছে আর কোন জেলায় এখনো খোঁজা হয়নি তা দেখে নতুন Google Maps search-এর প্রস্তাব দেয় (বড় জেলা আগে), প্রতি search-এর আনুমানিক Apify খরচসহ। খরচ নেই (AI বা paid service লাগে না)। প্রস্তাব approve করলে তবেই source যোগ হয়; একই প্রস্তাব দুবার আসে না।
- **Farhan (Insights Analyst):** সপ্তাহে একবার আগের সপ্তাহের সাথে তুলনা করে report লেখে: মূল কথা, সংখ্যাসহ ৩–৫টা পর্যবেক্ষণ, পরের সপ্তাহে কী চেষ্টা করবেন। সংখ্যা থেকে setting বদলের প্রস্তাবও দেয় (যেমন কোনো follow-up-এ ১০টা email-এ একটাও উত্তর না এলে "follow-up কমান")। এক সপ্তাহে একটা AI call।
- **Maya (Chief of Staff):** Penthouse page-এ chat: বাংলা বা English-এ জিজ্ঞেস করলে tool দিয়ে আসল সংখ্যা দেখে উত্তর দেয় (pipeline-এর হিসাব, lead খোঁজা, একটা lead-এর বিস্তারিত, agent-দের অবস্থা)। নিজে শুধু মহড়া চালাতে পারে; আসল run-এর জন্য button দেখায়, আপনি চাপলে তবেই চলে। নতুন খোঁজের কথা বললে সেটা প্রস্তাব হয়। যে জিজ্ঞেস করছে তার অনুমতির বাইরে কিছু দেখে না। প্রতি প্রশ্নে প্রায় এক সেন্ট। সকালে (৬টা–১১টা) সবাইকে app-এ সারাংশ পাঠায় (খরচ নেই)।
- **Penthouse page:** Maya-র chat, agent-দের প্রস্তাব (approve বা বাদ), সকালের সারাংশ। Command Center-এও সারাংশ দেখায়।
- **Insights page:** funnel, message থেকে meeting পর্যন্ত পথ, sequence-এর কোন ধাপে উত্তর এল, template-এর তুলনা, উত্তর কখন আসে (বার আর ঘণ্টার heatmap), উত্তরের ধরন, source, জায়গা, প্রতি qualified lead-এ খরচ, agent-দের হিসাব, Farhan-এর সর্বশেষ report। Print/PDF।
- **Model Lab:** একই আসল কাজ (message লেখা, score, উত্তর পড়া, playbook) দুই-তিনটা model-এ পাশাপাশি: উত্তর, খরচ, সময়। আগে খরচের আন্দাজ দেখায়। পছন্দেরটা এক click-এ কাজের দলে বসানো যায়। Lead-এ কিছু সেভ হয় না।
- **সাথে:** প্রথমবার login-এ ছোট পরিচিতি (tour), app install করা যায় (PWA: service worker শুধু app-এর খোলসটা রাখে, কোনো data cache করে না)।
- **পরিকল্পনা থেকে যা আলাদা:** Push notification নেই (internet-এ থাকা ঠিকানা লাগে, Phase 7)। বাংলাদেশের map-এর বদলে জায়গার তালিকা। Sankey-এর বদলে ধাপে ধাপে পথ। Nadia AI ব্যবহার করে না (নিয়ম দিয়েই যথেষ্ট, খরচও শূন্য)।
- **Backup:** migration-এর আগে আসল database-এর কপি: `backend/data/backups/lead_engine_2026-12-05_012103_before-phase-5.db`।

**Phase 6-এর ফল (2026-12-05):** পরীক্ষা পাস করেছে, শুধু দুটো জিনিস আপনার হাতে (নিচে)।

- **Test:** Backend-এ 120টা test পাস। প্রতিটা phase-এর flow Edge দিয়ে database-এর কপিতে চালানো হয়েছে (বাংলা/English, light/dark, desktop/phone)।
- **নিরাপত্তা যাচাই:**
  - ১২৫টা API route-এর মধ্যে login ছাড়া খোলা শুধু ১৩টা (login, password reset, health, website form, unsubscribe link)। একটা test এই তালিকা পাহারা দেয়: নতুন কোনো route ভুল করে খোলা থাকলে test ব্যর্থ হবে।
  - অন্য কোম্পানির lead, message, reply, call, প্রস্তাব, report বা তালিকার id দিয়ে ২২টা কাজের চেষ্টা: সবগুলো "পাওয়া যায়নি" ফেরত দেয়, কিছুই বদলায় না।
  - সাধারণ User approve করতে, settings বা model বদলাতে, Model Lab বা agent চালাতে, kill switch ছুঁতে পারে না।
  - Email-এর HTML-এ lead বা AI-এর লেখা কখনো code হিসেবে যায় না (escape করা)। Unsubscribe link জাল করা যায় না (signature যাচাই)।
  - Package-এর জানা দুর্বলতা: Python-এ নেই (pip-audit), web-এ নেই (npm audit)।
  - জানা ঝুঁকি: auto_reply চালু করলে কোনো lead চতুর প্রশ্ন লিখে AI-কে দিয়ে অদ্ভুত উত্তর বের করাতে পারে, আর সেটা কেউ না পড়েই চলে যাবে। তাই auto_reply বন্ধ রাখার পরামর্শ (এখন বন্ধ)।
- **Backup আর restore:** নতুন `app.cli restore` command: API চলার সময় থামিয়ে দেয়, আর বদলানোর আগে এখনকার database-এর কপি রাখে। আসল Phase 5-এর backup একটা আলাদা folder-এ ফিরিয়ে এনে মিলিয়ে দেখা হয়েছে: সব table-এর সংখ্যা এক (108 lead, 184 contact…), আর নতুন schema-তে তোলাও কাজ করেছে।
- **গতি:** প্রতিটা page এখন আলাদা file, প্রথমবার খুললে তবেই আসে। Library-গুলো আলাদা file-এ, তাই নতুন version এলেও browser-এ আগের কপি কাজে লাগে।
- **আগে শুধু দেখা যেত, এখন বদলানো যায়:** Sources (নতুন খোঁজ যোগ, চালু/বন্ধ, মোছা), Pipeline rules (প্রতিটা নিয়মের মান; সংখ্যা সংখ্যাই থাকে, yes/no থাকে yes/no; key-এর মতো কিছু এখানে বদলানো যায় না), সিদ্ধান্তদাতার পদ (যোগ, বদল, মোছা), Templates (লেখা বদলানো, চালু/বন্ধ)। প্রতিটা বদল Audit log-এ থাকে।
- **নির্দেশিকা:** [GUIDE.md](GUIDE.md) (বাংলা): চালু করা, role, প্রতিদিনের কাজ, প্রতিটা agent, Approvals, Inbox, WhatsApp-এর নিয়ম, Calls, Sequences, Penthouse, Insights, settings, backup, সমস্যা হলে।
- **n8n:** আগেই বন্ধ (2026-12-04)। সব workflow-এর কাজ এখন LEAD ENGINE-এ।
- **যা বাকি (আপনার হাতে):**
  1. আসল টাকায় একবার মিলিয়ে দেখা: Tanvir আর Mithila-কে batch ১ দিয়ে একবার আসল run (এক সেন্টেরও কম), Sadia-কে একবার (n8n-এর খসড়া বিনা খরচে আসবে)।
  2. Brevo-তে verified sender বসিয়ে একটা email approve করে Imran-কে একবার চালানো: তার আগে পর্যন্ত কোনো email যাবে না।

**Phase 7-এর প্রস্তুতি (2026-12-05):** Server আর domain না থাকায় Phase 7 শুরু হয়নি, তবে server-এ বসানোর kit তৈরি: API আর web-এর Docker image, Caddy (নিজে থেকে HTTPS, `/api` API-তে পাঠায়, page-এর জন্য cache নিয়ম), `docker-compose.yml`, আর বাংলায় [DEPLOY.md](DEPLOY.md)। এই PC-তে খালি database আর আলাদা key দিয়ে পুরোটা চালিয়ে দেখা হয়েছে: health, login (proxy-র ভেতর দিয়ে), page, PWA file, production-এ API docs বন্ধ। পরীক্ষায় একটা আসল সমস্যা ধরা পড়েছে: নতুন install-এ একটা লুকানো package (opentelemetry-api) নতুন version-এ এসে প্রতিটা request ভেঙে দিচ্ছিল। এখন সব package-এর version `backend/constraints.txt`-এ আটকানো (`pip install -r requirements.txt -c constraints.txt`)। SaaS অংশ (নতুন কোম্পানি sign-up, Platform page, plan/limit) আপনার সিদ্ধান্তের অপেক্ষায় (§16: দাম, key-র নিয়ম, domain)।

---

## 16. সিদ্ধান্ত (2026-12-04)

| প্রশ্ন | উত্তর |
| --- | --- |
| n8n | Python-এ port, শেষে বন্ধ |
| কোথায় চলবে | প্রথমে PC, পরে VPS (Phase 7) |
| Model profile | তিনটাই, খরচ দেখে পরে বাছবেন। শুরুতে Economy |
| AI provider | OpenRouter |
| Maya-র loop | নিজেদের FastAPI-তে (OpenRouter-এর tool calling) |
| WhatsApp | `wa.me` click-to-chat link, নম্বর `01410990637`, API নয় |
| SaaS | নিজের কোম্পানি + পরে SaaS: শুরু থেকেই `org_id` |
| Agent-দের নাম | থাকছে, পরে বদলানো যাবে |
| ভাষা | বাংলা + English toggle |

**পরে ঠিক করতে হবে (Phase 7-এর আগে):** SaaS-এর দাম ও plan, প্রতিটা কোম্পানি নিজের AI key দেবে নাকি আপনার key-র উপর usage-ভিত্তিক bill হবে, domain নাম।

## 17. যা আপনার কাছ থেকে লাগবে (যখন সেই phase আসবে)

- Phase 0: logo বাছাই, আর প্রথম Admin-এর email (Owner)।
- Phase 1: শেষ (2026-12-04)। n8n বন্ধের আগে Sheet-এর শেষ snapshot নেওয়া হয়েছিল, সেটাই import হয়েছে।
- Phase 2: API key বসানো হয়ে গেছে (2026-12-04)। আপনার কথামতো OpenRouter, Apify, Hunter আর Brevo key n8n-এর `CONFIG` থেকে আনা হয়েছে। Telegram bot (@LeadEngineAIBot)-ও বসানো হয়েছে, chat যুক্ত। বাকি: agent-গুলো চালু করা (সব এখন Off) আর n8n-এর সাথে একবার মেলানো।
- Phase 3: বানানো শেষ (2026-12-04)। বাকি শুধু আপনার হাতে: Brevo-তে verified sender আর তার নাম/পদবি/reply-to, আর চাইলে Gmail-এর app password (IMAP)। Sender ছাড়া কোনো email যাবে না, আর এটাই এখন outreach-এর প্রধান বাধা।
- Phase 4: বানানো শেষ (2026-12-04)। আপনার হাতে: Rakib-কে চালু করা (খরচ নেই), আর Calls page-এ প্রতিটা call-এর ফল লেখা।
- Phase 5: বানানো শেষ (2026-12-05)। আপনার হাতে: Nadia, Farhan আর Maya-কে চালু করা, আর Penthouse-এ প্রস্তাবগুলোতে সিদ্ধান্ত দেওয়া।
- Phase 6: শেষ (2026-12-05)। আপনার হাতে: আসল টাকায় একবার মিলিয়ে দেখা, আর Brevo sender বসানো।
- Phase 7: VPS, domain।
