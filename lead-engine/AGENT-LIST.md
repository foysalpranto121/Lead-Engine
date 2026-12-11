# LEAD ENGINE: কোন agent কী কাজ করে

মোট ১৮ জন agent। কাজের ক্রম অনুযায়ী সাজানো। বন্ধনীতে Tower-এর floor। যাদের নাম Company page থেকে বদলানো হয়েছে, তাদের আসল নাম পাশে দেওয়া আছে।

| ক্রম | Agent (Floor) | পদ | কী কাজ করে | খরচ | Live থাকলে কতক্ষণ পরপর চলে |
|---|---|---|---|---|---|
| 1 | **Nadia** (2) | Search Strategist | পরের বার কোথায় খুঁজতে হবে (কোন জেলা, কোন শব্দ) তার প্রস্তাব দেয় | বিনামূল্যে | রোজ একবার |
| 2 | **Rafi** (1) | Lead Scout | বাংলাদেশে Google Maps, Facebook আর bdjobs থেকে নতুন lead খোঁজে, আগে পাওয়া lead বাদ দেয় | Apify / Google Places | ৬ ঘণ্টা |
| 3 | **Zara** (1A) | Global Scout | বাংলাদেশের বাইরে, যেকোনো দেশে lead খোঁজে | Google Places / Apify | ৬ ঘণ্টা |
| 4 | **Tanvir** (3) | Investigator | নতুন lead-এর website পড়ে email, phone, পরিচালকের তথ্য আর Facebook খুঁজে বের করে | বিনামূল্যে | ৩০ মিনিট |
| 5 | **Mithila** (4) | Qualifier | AI দিয়ে প্রতিটা lead-কে নম্বর দেয়, তারপর Qualified, Nurture বা Cold-এ ভাগ করে আর কোন product মানাবে তা বাছে | AI + Hunter | ৩০ মিনিট |
| 6 | **Kabir** (3A) | Enricher | যা নেই তা খোঁজে: email, phone, প্রধান ব্যক্তি। পাঠানোর আগে email ঠিকানা আসল কিনা যাচাইও করে | Hunter / Google Places | ২ ঘণ্টা |
| 7 | **Sumon** (B2) | Data Cleaner | নাম, phone, email গুছিয়ে রাখে। একই প্রতিষ্ঠান দুবার থাকলে মেলানোর প্রস্তাব দেয় | বিনামূল্যে | রোজ একবার |
| 8 | **Araf** (আসল নাম Sadia, 6) | Copywriter | Qualified lead-দের জন্য email আর WhatsApp-এর লেখা তৈরি করে | AI | ৩০ মিনিট |
| 9 | **Rumi** (6B) | Quality Reviewer | প্রতিটা email draft পড়ে ১০০-তে নম্বর দেয়। দুর্বল হলে Araf-কে আবার লিখতে ফেরত পাঠায় | AI | ৩০ মিনিট |
| 10 | **Tania** (6A) | Email Stylist | কোম্পানির নিজের লেখা পড়ে email-এর style guide বানায়, plain email-কে সাজানো HTML email বানায় | AI | ৩০ মিনিট |
| 11 | **Laila** (7A) | Compliance Officer | বিদেশে পাঠানো email সেই দেশের আইন মানছে কিনা দেখে (GDPR, CAN-SPAM ইত্যাদি), আইন না মানলে আটকে রাখে | বিনামূল্যে | ৩০ মিনিট |
| 12 | **আপনি** | Approvals | Email পড়বেন, দরকার হলে বদলাবেন, তারপর Approve করবেন | — | — |
| 13 | **Imran** (7) | Dispatcher | Approve করা email পাঠায়, follow-up-ও পাঠায়। পাঠানোর সময়সীমা, দিনের সীমা আর warm-up মেনে চলে | Brevo | ১৫ মিনিট |
| 14 | **Arif** (5) | Sales Guide | প্রতিটা lead-এর জন্য playbook লেখে: কী বলবেন, কোন পথে যোগাযোগ করবেন, আপত্তি এলে কী উত্তর দেবেন | AI | ঘণ্টায় একবার |
| 15 | **Rohan** (আসল নাম Rakib, 8) | Call Coordinator | রোজ কাকে call করবেন তার তালিকা বানায়, আর প্রতিটা call-এর ফল lead-এ লিখে রাখে | বিনামূল্যে | রোজ একবার |
| 16 | **Nusrat** (G) | Inbox Manager | Lead-দের উত্তর পড়ে ভাগ করে, উত্তরের খসড়া লেখে, আগ্রহী lead এলে সাথে সাথে জানায় | AI | ১৫ মিনিট |
| 17 | **Orin** (আসল নাম Farhan, 9) | Insights Analyst | সপ্তাহের report দেয়: কোন খোঁজ আর কোন email কাজ করছে, কী বদলানো দরকার | AI | সপ্তাহে একবার |
| 18 | **Pranto** (আসল নাম Maya, PH) | Chief of Staff | Penthouse-এ আপনার সাথে chat করে, সকালের briefing দেয়, কাজ ঠিক agent-কে ভাগ করে দেয় | AI | রোজ একবার |
| — | **Sentinel** (B1) | Ops Guard | সব ঠিকমতো চলছে কিনা পাহারা দেয়: AI credit, Apify আর Hunter-এর সীমা, আটকে থাকা lead, ব্যর্থ run | বিনামূল্যে | ঘণ্টায় একবার |

## Mode মানে কী

| Mode | মানে |
|---|---|
| **Off** | Agent চলবে না |
| **মহড়া** (Dry run) | কী করবে আর কত খরচ হবে শুধু দেখায়, আসল কিছু করে না |
| **Live** | ওপরের সময় অনুযায়ী নিজে নিজে চলতে থাকে |

**"এখনই আসল কাজ চালান"** বোতাম Mode না বদলে একবার চালায়। Test-এর জন্য এটাই ব্যবহার করবেন।

খরচ "বিনামূল্যে" মানে কোনো paid সেবা লাগে না, তাই এরা Live থাকলেও টাকা কাটবে না।

## একবার পুরো ধারা হাতে চালানোর ক্রম

Rafi → Tanvir → Mithila → Kabir → Araf → Rumi → Kabir (ঠিকানা যাচাই) → Approvals-এ আপনি → Imran

প্রতিটা agent: **Agent Tower → agent-এর নামে click → "এখনই আসল কাজ চালান" → confirm।**

Imran email পাঠানোর আগে Brevo-তে sender আর domain যাচাই করা থাকতে হবে (GUIDE.md দেখুন)।
