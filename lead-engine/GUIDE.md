# LEAD ENGINE: ব্যবহারের নির্দেশিকা

LEAD ENGINE হলো Eduvas-এর sales অফিস। বারোজন AI agent lead খোঁজে, যাচাই করে, message লেখে, reply পড়ে। আপনি আর আপনার টিম সিদ্ধান্ত নেন: কোন message যাবে, কাকে call করবেন, কোন প্রস্তাব মানবেন। কেউ approve না করলে কোনো lead-এর কাছে কিছু যায় না।

## ১. শুরু করা

- **চালু করা:** `lead-engine` folder-এ `start.cmd`-এ double-click করুন। দুটো window খুলবে (API আর Web), তারপর browser-এ app খুলবে। বন্ধ করতে window দুটো বন্ধ করুন।
- **Login:** email আর password, তারপর ফোনের authenticator app-এর ছয় অঙ্কের code (2FA)। Admin-এর জন্য 2FA বাধ্যতামূলক।
- **নতুন সদস্য:** login page-এ "Request access" দিয়ে আবেদন করেন; Admin **Users** page থেকে role বেছে approve করেন।
- **ভাষা আর রং:** উপরের বারে বাংলা/English আর light/dark। প্রত্যেকের পছন্দ তার profile-এ থাকে।
- **প্রথমবার:** Command Center-এ একটা ছোট পরিচিতি (tour) দেখাবে। পরে "পরিচিতি দেখুন" দিয়ে আবার দেখা যায়।

**Role:**

| Role | যা পারেন |
| --- | --- |
| Admin | সব: user, API key, agent, model, data |
| Supervisor | Agent চালানো ও settings, approval, পুরো টিমের lead |
| User | নিজের lead, Inbox, WhatsApp, Calls |

## ২. প্রতিদিনের কাজের ধারা

1. **Command Center:** সকালের সারাংশ (গত ২৪ ঘণ্টায় কতগুলো নতুন lead, qualified, approval বাকি, hot reply, আজকের call)। লাল বা নীল বার্তা থাকলে সেখান থেকেই শুরু করুন।
2. **Approvals:** Sadia-র লেখা message পড়ে approve, বদলে approve, বা বাদ।
3. **Inbox:** lead-দের উত্তর। Hot reply আগে।
4. **WhatsApp:** যারা আগ্রহ দেখিয়েছে বা চেয়েছে, তাদের message পাঠানো।
5. **Calls:** আজকের call list, প্রতিটা call-এর ফল লেখা।

## ৩. Agent-রা

Agent Tower-এ প্রতিটা তলায় একজন agent। তলায় click করলে তার room খোলে।

১৮ জনের কাজ, খরচ আর কতক্ষণ পরপর চলে, এক টেবিলে: [AGENT-LIST.md](AGENT-LIST.md)।

| Agent | কাজ | খরচ |
| --- | --- | --- |
| Rafi | Google Maps, Facebook আর bdjobs থেকে নতুন প্রতিষ্ঠান খোঁজে | Apify (মাসিক budget মেনে) |
| Tanvir | প্রতিটা নতুন lead-এর website পড়ে: email, phone, Facebook | নেই |
| Mithila | AI দিয়ে score করে, qualified কিনা ঠিক করে | AI |
| Sadia | প্রথম email, WhatsApp-এর লেখা আর call-এর প্রশ্ন লেখে | 

| Arif | প্রতিটা lead-এর playbook: কোন কথা দিয়ে শুরু, আপত্তি এলে কী বলবেন | AI |
| Imran | Approve হওয়া email পাঠায়, follow-up বানায় | Brevo |
| Rakib | প্রতিদিনের call list | নেই |
| Nusrat | Reply পড়ে ধরন ঠিক করে, জবাব সাজায় | AI |
| Nadia | কোন জেলায় কী খুঁজতে হবে তার প্রস্তাব দেয় | নেই |
| Farhan | সাপ্তাহিক report আর প্রস্তাব | AI (সপ্তাহে একবার) |
| Maya | Penthouse-এ chat, সকালের সারাংশ | AI (chat-এ) |
| Sentinel | Health, খরচ, আটকে থাকা কাজ দেখে; সমস্যা হলে app-এ আর Telegram-এ জানায় | নেই |

- **Mode:** Off (কিছু করে না), মহড়া/Dry run (শুধু দেখায় কী করত আর কত খরচ হতো, কিছু বদলায় না), Live (আসল কাজ)। সবাই Off অবস্থায় শুরু করে।
- **নতুন agent চালুর নিয়ম:** আগে "এখনই মহড়া চালান" দিয়ে plan দেখুন, তারপর batch ছোট রেখে একবার "এখনই আসল কাজ চালান", ফল দেখে তবে Live।
- **Kill switch:** Tower-এর উপরে "সব agent থামান"। চালু থাকলে কোনো agent আসল কাজ করে না।
- **AI খরচ:** AI models page-এ দৈনিক budget (শুরুতে $1)। Budget শেষ হলে মাঝরাত (ঢাকা) পর্যন্ত AI call বন্ধ থাকে।


### 3D অফিস (Agent Tower)

Agent Tower খুললে উপরে **3D অফিস**: প্রত্যেক agent নিজের desk-এ বসে। যে কাজ করছে সে computer-এ টাইপ করে, Rakib phone-এ কথা বলে, Nadia whiteboard-এ লেখে, Maya সবার desk-এ ঘুরে খোঁজ নেয়, Sentinel server-এর পাশে স্ক্রিনে নজর রাখে। কাজ না থাকলে কেউ কেউ চা খেতে, জানালার পাশে বা sofa-য় যায়, তারপর desk-এ ফেরে। Screen বন্ধ মানে agent Off, লাল মানে সমস্যা।

- টেনে ঘোরান, ডান-click করে টেনে সরান, scroll করে zoom।
- কারও ওপর click করলে তার ঘর (settings, run) খোলে।
- "সবাইকে কাজ করতে দেখুন" শুধু ছবিটা দেখায়, কোনো agent চালায় না।
- আগের বিল্ডিং দেখতে উপরের "বিল্ডিং" tab।

## ৪. Approvals

- বাম দিকে অপেক্ষার তালিকা (ভালো lead আগে), ডানে message।
- Email-এর বিষয় আর লেখা সেখানেই বদলানো যায়।
- Shortcut: `A` approve, `S` বাদ, `R` আবার লেখো (কী বদলাতে হবে লিখে দিন), `→` পরেরটা।
- লাল বিন্দু মানে Sadia-র নিজের যাচাইয়ে এখনো কোনো সমস্যা আছে: পড়ে দেখুন।
- Approve করলে email Imran-এর জন্য অপেক্ষা করে। Imran পাঠায় শুধু: sender বসানো থাকলে, পাঠানোর সময়ের মধ্যে (ঢাকার ৯টা–৬টা, শুক্রবার বাদে), আর দৈনিক সীমার মধ্যে।
- Follow-up-ও এখানে আসে (৫ আর ১০ দিনে)। "Follow-up থামান" দিলে সেই lead-কে আর follow-up যায় না।

## ৫. Inbox

- Mailbox (IMAP) বসানো থাকলে email-এর উত্তর নিজে থেকে আসে। WhatsApp বা ফোনে পাওয়া উত্তর **"Reply paste করুন"** দিয়ে বসান।
- Nusrat উত্তরের ধরন ঠিক করে: আগ্রহী, প্রশ্ন, এখন না, আগ্রহী নয়, আর না পাঠাতে বলেছে। Lead-এর stage সেই অনুযায়ী বদলায়, follow-up থেমে যায়।
- ধরন ভুল হলে নিজে বদলে দিন: lead-ও বদলাবে।
- জবাব: Nusrat-এর সাজানো লেখা দেখে "Email-এ পাঠান", অথবা "WhatsApp খুলুন" দিয়ে পাঠিয়ে "পাঠিয়েছি"। কাজ শেষ হলে "সামলানো হয়েছে"।
- কেউ "unsubscribe" বা "আর পাঠাবেন না" লিখলে তার email আর নম্বর নিজে থেকেই যোগাযোগ-নিষেধ তালিকায় যায়।

## ৬. WhatsApp

- **নিয়ম:** ঠান্ডা lead-কে প্রথম যোগাযোগ WhatsApp-এ নয়, email বা call-এ। WhatsApp শুধু তাদের জন্য যারা আগ্রহ দেখিয়েছে, call-এ চেয়েছে, বা নিজে আগে লিখেছে। এতে কোম্পানির নম্বর (01410990637) report বা block হওয়ার ঝুঁকি কমে।
- **পাঠানোর জন্য তৈরি:** লেখা বদলানো যায় → "WhatsApp খুলুন" (লেখা বসানো অবস্থায় খোলে) → WhatsApp-এ Send → এখানে "পাঠিয়েছি"। না পাঠালে "পাঠাইনি"।
- **ঠান্ডা lead (আটকে রাখা):** Sadia লিখে রেখেছে, lead আগ্রহ দেখালে উপরে উঠে আসবে। এখনই পাঠানো আপনার সিদ্ধান্ত, আর শুধু Admin বা Supervisor পারেন।

## ৭. Calls

- Rakib প্রতি কর্মদিবসে সকালে তালিকা বানায়: আগে যারা পরে call করতে বলেছিল, তারপর message পেয়েও উত্তর দেয়নি, শুধু phone আছে এমন lead, আগের বার ধরেনি এমন lead।
- প্রতিটা call-এ কারণ আর বাংলা script থাকে। Phone নম্বরে চাপলে call হয়।
- Call শেষে ফল লিখুন: আগ্রহী, Demo ঠিক হয়েছে, পরে call করতে বলেছে (তারিখসহ), ধরেনি, আগ্রহী নয়, ভুল নম্বর, WhatsApp-এ পাঠাতে বলেছে। Lead নিজে থেকে বদলায়।
- কোনো lead-কে আজ call করতে চাইলে lead-এর page-এ Message tab → "আজ call করুন"।

## ৮. Sequences আর যোগাযোগ-নিষেধ তালিকা

- **ধাপ:** প্রথম email → ৫ দিন পর follow-up ১ → ১০ দিন পর follow-up ২। মাঝে ২ দিন পর call list। Lead উত্তর দিলে বা call-এ বিষয় মিটে গেলে থেমে যায়।
- **নিয়ম:** দিনে সর্বোচ্চ কতগুলো email, পাঠানোর সময় আর দিন, follow-up approval ছাড়া যাবে কিনা, sender-এর নাম আর পদবি (email-এর signature), demo booking link।
- **Template:** প্রতিটা ধাপের লেখা এখানেই বদলানো যায়। `{{name}}`, `{{institution}}`-এর মতো শব্দ প্রতিটা lead-এর জন্য বসানো হয়।
- **যোগাযোগ-নিষেধ তালিকা:** email, phone বা পুরো domain যোগ করুন: সেখানে আর কখনো কিছু যাবে না, অপেক্ষায় থাকা message বাতিল হয়।

## ৮ক. খোঁজ, নিয়ম আর template (Admin/Supervisor)

- **Sources & Strategy:** Rafi কোথায় খুঁজবে: Google Maps (যেমন `school in Sylhet`), Facebook, bdjobs। নতুন খোঁজ যোগ করুন, দরকার না থাকলে বন্ধ রাখুন। Nadia-র প্রস্তাব approve করলেও এখানে যোগ হয়।
- **Pipeline rules:** score-এর সীমা (Hot/Warm, qualified gate), batch, Apify budget, সতর্কবার্তার সময় ইত্যাদি। কলমের পাশের ✏️ চাপুন। সংখ্যা সংখ্যাই থাকবে, yes/no থাকবে yes/no।
- **সিদ্ধান্তদাতার পদ:** কোন পদ P1 (অধ্যক্ষ, চেয়ারম্যান), P2, P3; একই পদের অন্য নাম কমা দিয়ে।
- **Templates:** email, follow-up আর call script-এর লেখা বদলানো, বা কোনোটা বন্ধ রাখা। প্রতিটা বদল Audit log-এ থাকে।

## ৮গ. Templates-এ Tania: knowledge base, style guide, ডিজাইন (Admin/Supervisor)

**Templates** page-এ (Sales মেনু) template-এর পাশে Tania-র তিনটা tab:

- **Knowledge base:** কোম্পানির brochure, product-এর তথ্য, পছন্দের পুরনো email, brand-এর নিয়ম, logo upload করুন (PDF, Word, text, HTML, .eml, ছবি), অথবা লেখা paste করুন। শুধু লেখা পড়া হয়।
- **Style guide:** Tania (১৩তম agent, Email Stylist) সংগ্রহ পড়ে কোম্পানির email লেখার নির্দেশনা লেখে। ইচ্ছেমতো বদলান; আপনার লেখা থাকে। Sadia লেখার সময় এটা মানে।
- **ডিজাইন:** brand-এর রং আর logo; সাজানো email-এর নমুনা।

**Plain না HTML, আপনি বেছে নেন।** প্রতিটা template-এর একটা default থাকে (template-এর Edit), আর চোখের icon-এ template-টা সাজানো রূপে দেখা যায়। Approvals-এ প্রতিটা email-এর নিচে "কীভাবে যাবে: শুধু লেখা / সাজানো (HTML)"। HTML বাছলে নমুনা দেখা যায়; "Tania, সাজাও" দিলে Tania শিরোনাম, মূল কথার box, আর আসল সংখ্যা থাকলে ছোট bar chart দিয়ে সাজায় (একটা AI call)। কোনো সংখ্যা Tania বানায় না: draft, lead-এর তথ্য বা আপনার সংগ্রহে লেখা না থাকলে chart বাদ যায়।

প্রথম ঠান্ডা email সাধারণত plain-এ বেশি inbox-এ পৌঁছায়; সাজানো email follow-up বা আগ্রহী lead-এর জন্য ভালো। Logo পাঠানো email-এ দেখাবে app public address পেলে (Phase 7)।

## ৮খ. Company profile আর agent-দের নাম (Admin)

**Settings > Company**-তে তিনটা tab:

- **কোম্পানির তথ্য:** নাম, ব্যবসার ধরন, "কোম্পানি সম্পর্কে" (দু-তিন বাক্যে কী বিক্রি করেন, কাদের কাছে)। সব agent এটা পড়ে।
- **কাদের কাছে বিক্রি করেন:** ক্রেতাকে কী বলা হয়, ক্রেতার ধরন, search result-এ কোন শব্দ থাকলে রাখবে আর কোন শব্দ থাকলে বাদ দেবে, তারা আগে থেকে কোন system ব্যবহার করতে পারে, কে সিদ্ধান্ত নেন, আর score দেওয়ার নির্দেশনা। "স্কুল-কলেজ" বা "যেকোনো ব্যবসা" template দিয়ে শুরু করা যায়। Eduvas-এর জন্য স্কুল-কলেজের template আগে থেকেই বসানো, তাই agent-রা আগের মতোই কাজ করে।
- **Agent-দের নাম:** প্রত্যেক agent-কে নিজের পছন্দের নাম আর পদ দিন। পুরো app-এ (Tower, Approvals, Maya-র উত্তর, Sentinel-এর সতর্কবার্তা) সেই নাম দেখায়। "আগের নামগুলো ফিরিয়ে আনুন" দিয়ে আগের নামে ফেরা যায়।

কিছু বদলানোর পর কোনো agent-এর মহড়া (dry run) চালিয়ে দেখে নিন।

## ৮ঘ. দেশে-বিদেশে lead খোঁজা আর নতুন চার agent (Admin)

**খোঁজার loop:** Google Maps-ধরনের খোঁজ আগে **Google Places API** দিয়ে হয়; key না থাকলে, ব্যর্থ হলে বা কিছু না পেলে **Apify**। ক্রম বদলাতে Pipeline rules-এ `search_order` (যেমন `apify,google_places`)। সাথে আপনার **Octoparse task** আর **Web Scraper sitemap** প্রতিবার feed হিসেবে পড়া হয়; একটা না চললে বাকিরা চলে। কোনটা কী ফল দিল, Sources page-এ প্রতিটা খোঁজের নিচে লেখা থাকে।

**কোথায় কী বসাবেন:**
- API keys page-এ: Google Places API key, Octoparse API key (op_sk_...), Web Scraper Cloud token।
- Sources page-এ: "বিদেশে খোঁজ (Zara)" বেছে দেশ আর খোঁজার কথা লিখুন (যেমন UAE, "school in Dubai")। Octoparse-এর task ID বা Web Scraper-এর sitemap নম্বর দেশসহ যোগ করুন।
- Instant Data Scraper-এর API নেই: তার CSV Import / Export-এ দিন।

**নতুন চার agent (সবাই Off থেকে শুরু):**
- **Zara (Global Scout):** বাংলাদেশের বাইরের খোঁজ চালায়। Rafi এখন শুধু বাংলাদেশ।
- **Kabir (Enricher):** যাচাই হওয়া lead-এর না থাকা email, phone, সিদ্ধান্তদাতা খুঁজে বসায় (website, Google Places, Hunter)। শুধু যোগাযোগ না থাকায় Needs check-এ থাকা lead আবার Qualified-এ ফেরে।
- **Laila (Compliance Officer):** বিদেশের প্রতিটা email সেই দেশের আইন মিলিয়ে দেখে (ইউরোপ/UK-এ GDPR, আমেরিকায় CAN-SPAM, কানাডায় CASL, অস্ট্রেলিয়ায় Spam Act)। নিষেধ থাকলে আটকে রাখে; Approvals-এ কারণ দেখায়, "আমি দেখেছি: তবুও পাঠাও" দিলে যায়। Laila Off থাকলেও Imran পাঠানোর আগে একই যাচাই করে।
- **Sumon (Data Cleaner):** নাম, phone, email গুছিয়ে রাখে, একই প্রতিষ্ঠান দুবার থাকলে মেলানোর প্রস্তাব দেয় (Penthouse-এ approve করলে মেলে)।

**বিদেশের lead:** phone আর WhatsApp নম্বর সেই দেশের আন্তর্জাতিক রূপে থাকে, email ইংরেজিতে যায়, পাঠানো হয় সেই দেশের অফিস সময়ে (৯টা-৬টা), আর footer-এ কোম্পানির নাম আর ঠিকানা যায়। তাই Company page-এ ঠিকানা অবশ্যই দিন।

## ৮ঙ. Email-এর মান (Rumi, ঠিকানা যাচাই, warm-up)

Approvals-এ প্রতিটা email-এর নিচে একটা "মান" বক্স থাকে:
- **Rumi-র নম্বর (Quality Reviewer, ১৮তম agent, Off থেকে শুরু):** আপনার আগে প্রতিটা draft পড়ে ১০০-তে নম্বর দেয়: প্রতিটা দাবির প্রমাণ আছে কিনা, lead সম্পর্কে একটা নির্দিষ্ট কথা আছে কিনা, একটাই পরিষ্কার অনুরোধ, ছোট আর সহজ, ভদ্র, ভাষা ঠিক। প্রমাণ নেই এমন দাবি লাল দিয়ে দেখায়। নম্বর `review_min`-এর (৭০) নিচে হলে, বা প্রমাণহীন দাবি থাকলে, Sadia-কে নোটসহ একবার নতুন করে লেখাতে ফেরত পাঠায়। প্রতিটা draft-এ একটা ছোট AI call।
- **Inbox নম্বর:** spam-এর মতো শব্দ, বেশি "!", বড় হাতের বিষয়, বেশি link, ছোট করা link, খুব লম্বা বা খুব ছোট লেখা: কোনটার জন্য কত নম্বর কাটা গেল দেখায়। খরচ নেই, প্রতিবার লেখা থেকে নতুন করে হিসাব হয়।
- **ঠিকানা যাচাই:** Kabir Hunter-এর Email Verifier দিয়ে প্রতিটা অপেক্ষমাণ email-এর ঠিকানা যাচাই করে (প্রতিটায় ১ Hunter credit)। ঠিকানা না থাকলে Imran সেটা কখনো পাঠায় না: bounce হলে পরের সব email-এর সুনাম কমে।
- **Warm-up:** নতুন sender প্রথম দিনে ১০টা email পাঠায়, প্রতিটা পাঠানোর দিনে ৫টা করে বাড়ে, দৈনিক সীমা পর্যন্ত। এতে Gmail/Outlook ধীরে ধীরে sender-কে বিশ্বাস করে।

সব নিয়ম Sequences → নিয়ম → "মান"-এ বদলানো যায়: সর্বনিম্ন নম্বর, দুর্বল draft ফেরত যাবে কিনা, কতবার নতুন করে লেখা হবে, ঠিকানা যাচাই, warm-up চালু/বন্ধ, প্রথম দিনের সংখ্যা আর রোজ কত বাড়বে।

## ৯. Penthouse (আপনার অফিস)

- **Maya-কে জিজ্ঞেস করুন** বাংলা বা English-এ: "আজকের অবস্থা কী?", "কোন lead-গুলো hot?", "Tanvir-কে মহড়ায় চালাও", "সিলেটে কোচিং সেন্টার খোঁজার প্রস্তাব দাও"। সে শুধু তা-ই দেখে যা আপনি দেখতে পারেন। আসল run-এর জন্য button দেখায়, আপনি চাপলে তবেই চলে। প্রতি প্রশ্নে প্রায় এক সেন্ট।
- **প্রস্তাব:** Nadia, Farhan আর Maya-র প্রস্তাব (নতুন খোঁজ, setting বদল, ধারণা)। Approve করলে তবেই বদলায়।

## ১০. Insights, report আর model

- **Insights:** funnel, message থেকে meeting পর্যন্ত পথ, কোন ধাপ আর template-এ উত্তর আসে, উত্তর কখন আসে, source, জায়গা, খরচ, agent-দের হিসাব। "Print / PDF" দিয়ে রাখা যায়।
- **Farhan-এর report:** প্রতি সপ্তাহে, Insights-এর উপরে।
- **AI models:** কোন কাজে কোন model, fallback, দৈনিক budget, সপ্তাহের খরচ।
- **Model Lab:** একই কাজ দুই-তিনটা model-এ পাশাপাশি চালিয়ে উত্তর, খরচ আর সময় তুলনা; পছন্দেরটা এক click-এ বসানো। Lead-এ কিছু সেভ হয় না।

## ১১. Settings (Admin)

- **API keys:** OpenRouter (AI), Apify আর Hunter (lead খোঁজা), Brevo (email; **Brevo-তে verified sender email** বসাতে হবে), Mailbox/IMAP (reply পড়া; Gmail-এ IMAP চালু করে app password), Telegram (সতর্কবার্তা), Website form token। প্রতিটার "Test" button আছে। Key কখনো পুরো দেখা যায় না।
- **Company:** নাম, logo, website, WhatsApp নম্বর (email-এর নিচে "WhatsApp-এ কথা বলুন" link এখান থেকে আসে)।

## ১২. নিরাপত্তা আর backup

- কেউ approve না করলে কোনো email যায় না; sender না বসালে কিছুই যায় না।
- প্রতিটা email-এর শেষে unsubscribe-এর লাইন থাকে।
- প্রতিটা গুরুত্বপূর্ণ কাজ Audit log-এ থাকে।
- **Backup:** `backend` folder-এ `.\.venv\Scripts\python -m app.cli backup --note "..."` (app চলার সময়েও)। বড় বদলের আগে নিন।
- **Restore:** আগে LEAD ENGINE API window বন্ধ করুন, তারপর `.\.venv\Scripts\python -m app.cli restore --file data\backups\<file> --yes`। এখনকার database-এর একটা কপি আগে রেখে দেওয়া হয়।
- `backend\.env` file আর `backend\data` folder একসাথে অন্য কোথাও copy করে রাখুন: `.env` ছাড়া সংরক্ষিত API key খোলা যায় না।

## ১৩. সমস্যা হলে

| দেখছেন | করুন |
| --- | --- |
| Approve করা email যাচ্ছে না | API keys > Brevo-তে sender email আছে কিনা, Imran চালু কিনা, এখন পাঠানোর সময় কিনা, আজকের সীমা শেষ কিনা (Sequences) |
| "OpenRouter key বসানো নেই" | API keys-এ OpenRouter key বসিয়ে Test করুন |
| "আজকের AI budget শেষ" | AI models page-এ budget বাড়ান, বা কাল পর্যন্ত অপেক্ষা করুন |
| কোনো agent-এর শেষ run ব্যর্থ | Tower-এ তার room → Recent runs → log পড়ুন |
| Reply নিজে থেকে আসছে না | API keys > Mailbox (IMAP) বসানো কিনা, Nusrat চালু কিনা; না থাকলে reply paste করুন |
| ফোন হারিয়েছেন (2FA) | Admin `app.cli reset-2fa --email ...` চালাবেন |
