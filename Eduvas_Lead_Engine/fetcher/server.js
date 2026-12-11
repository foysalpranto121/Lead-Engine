// Small bridge between n8n and the Obscura headless browser (Playwright over the Chrome DevTools Protocol).
//   GET /html?url=...   -> rendered HTML of one page (kept for older workflows)
//   GET /site?url=...   -> JSON: readable text of the homepage + contact/about/principal pages,
//                          emails (with a mail-server check), phones, Facebook/LinkedIn links, "powered by" hints
//   GET /text?url=...&wait=6000 -> JSON: { ok, lines[] } readable text of one rendered page (job boards)
//   GET /health         -> { ok, cdp }
// If the browser cannot load a page, it falls back to a plain HTTP fetch so the workflow never stops.
const http = require('http');
const dns = require('dns').promises;
const { chromium } = require('playwright-core');

const CDP_URL = process.env.CDP_URL || 'ws://obscura:9222';
// Obscura only accepts its token as an "Authorization: Bearer" header (not as a query parameter).
const CDP_HEADERS = process.env.CDP_TOKEN ? { Authorization: `Bearer ${process.env.CDP_TOKEN}` } : {};
const PORT = Number(process.env.PORT || 3000);
const TIMEOUT = Number(process.env.PAGE_TIMEOUT_MS || 30000);     // Bangladeshi school sites are often slow
const PLAIN_TIMEOUT = Number(process.env.PLAIN_TIMEOUT_MS || 20000);
const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36';
let browser = null;

async function getBrowser() {
  if (browser && browser.isConnected()) return browser;
  browser = await chromium.connectOverCDP(CDP_URL, { timeout: 10000, headers: CDP_HEADERS });
  browser.on('disconnected', () => { browser = null; });
  return browser;
}

async function viaBrowser(url, waitMs = 1500) {
  const b = await getBrowser();
  const ctx = b.contexts()[0] || await b.newContext();
  const page = await ctx.newPage();
  try {
    try {
      await page.goto(url, { waitUntil: 'domcontentloaded', timeout: TIMEOUT });
      await page.waitForTimeout(waitMs);        // let client-side scripts fill the page (job boards need longer)
    } catch (e) {
      // A slow page often has most of its HTML already: keep it instead of failing.
      const partial = await page.content().catch(() => '');
      if (partial.length < 2000) throw e;
    }
    return { html: await page.content(), final_url: page.url() };
  } finally {
    await page.close().catch(() => {});
  }
}

async function viaPlainFetch(url, timeout = PLAIN_TIMEOUT) {
  const r = await fetch(url, { signal: AbortSignal.timeout(timeout), redirect: 'follow',
    headers: { 'user-agent': UA, 'accept-language': 'en,bn;q=0.8' } });
  return { html: await r.text(), final_url: r.url || url };
}

// Bot-protection pages (Cloudflare "Just a moment...") are not the site's content.
const BLOCKED = /<title>\s*(just a moment|attention required|access denied|checking your browser|ddos-guard)|performing security verification|cf-browser-verification/i;

// Browser first, plain fetch second. Returns { html, final_url, via }.
async function getPage(url, { preferPlain = false, waitMs = 1500 } = {}) {
  const order = preferPlain ? ['plain', 'browser'] : ['browser', 'plain'];
  let lastErr = null;
  for (const how of order) {
    try {
      const r = how === 'browser' ? await viaBrowser(url, waitMs) : await viaPlainFetch(url);
      if (r.html && BLOCKED.test(r.html.slice(0, 20000))) { lastErr = new Error('blocked by bot protection'); continue; }
      if (r.html && r.html.length > 300) return { ...r, via: how };
    } catch (e) { lastErr = e; console.log(`[${how} failed] ${url}: ${String(e.message).split('\n')[0]}`); }
  }
  return { html: '', final_url: url, via: 'failed', error: lastErr ? String(lastErr.message).split('\n')[0] : 'empty page' };
}

// ---------- text and contact extraction ----------
const ENT = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ', copy: '©' };
const decode = s => s.replace(/&(#x?[0-9a-f]+|\w+);/gi, (m, e) => {
  if (e[0] === '#') { const n = e[1] === 'x' || e[1] === 'X' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10); return Number.isFinite(n) ? String.fromCodePoint(n) : m; }
  return ENT[e.toLowerCase()] ?? m;
});
function htmlToText(html) {
  return decode(String(html)
    .replace(/<(script|style|noscript|svg|iframe|template)[\s\S]*?<\/\1>/gi, ' ')
    .replace(/<!--[\s\S]*?-->/g, ' ')
    .replace(/<(br|\/p|\/div|\/li|\/h\d|\/tr|\/section|\/footer|\/header)[^>]*>/gi, '\n')
    .replace(/<[^>]+>/g, ' '))
    .replace(/[ \t\r\f\v]+/g, ' ').replace(/\s*\n\s*/g, '\n').replace(/\n{2,}/g, '\n').trim();
}

const JUNK_EMAIL = /(example\.|domain\.com|email\.com|yourdomain|sentry|wixpress|godaddy|\.png|\.jpe?g|\.gif|\.webp|\.svg|@2x|@3x|noreply|no-reply|webmaster@|privacy@|u00|placeholder|test@)/i;
function extractEmails(html, text) {
  const raw = [
    ...(String(html).match(/mailto:([^"'?\s>]+)/gi) || []).map(m => m.slice(7)),
    ...(String(text).match(/[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/gi) || []),
    ...(String(html).match(/[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/gi) || []),
  ];
  return [...new Set(raw.map(e => decodeURIComponent(e).toLowerCase().replace(/^[^a-z0-9]+|[^a-z]+$/g, '')))]
    .filter(e => /^[^@\s]+@[^@\s]+\.[a-z]{2,}$/.test(e) && !JUNK_EMAIL.test(e)).slice(0, 15);
}

// Bangladesh numbers: mobiles (01XXXXXXXXX) and landlines (02-..., 031-..., etc.), with or without +880 / 880.
function normPhone(p) {
  let d = String(p || '').replace(/[^\d+]/g, '');
  if (!d) return '';
  if (d.startsWith('+')) d = d.slice(1);
  if (d.startsWith('00')) d = d.slice(2);
  if (/^0\d{8,10}$/.test(d)) d = '88' + d;               // local format -> 880...
  return /^\d{9,15}$/.test(d) ? d : '';
}
const isBdMobile = d => /^8801[3-9]\d{8}$/.test(d);
function extractPhones(html, text) {
  const raw = [
    ...(String(html).match(/tel:([^"'\s>]+)/gi) || []).map(m => m.slice(4)),
    ...(String(text).match(/(?:\+?880[\s-]?|0)1[3-9]\d{2}[\s-]?\d{3}[\s-]?\d{3}/g) || []),          // mobiles
    ...(String(text).match(/(?:\+?880[\s-]?|0)(?:2|[3-9]\d{1,2})[\s-]?\d{6,8}/g) || []),            // landlines
  ];
  const all = [...new Set(raw.map(normPhone).filter(Boolean))];
  return [...all.filter(isBdMobile), ...all.filter(p => !isBdMobile(p))].slice(0, 8);
}

function extractSocial(html) {
  const fb = [...new Set((String(html).match(/https?:\/\/(?:www\.|m\.|web\.)?facebook\.com\/[^"'\s<>)]+/gi) || [])
    .map(u => u.replace(/[?#].*$/, '').replace(/\/+$/, ''))
    .filter(u => !/facebook\.com\/(sharer|share|plugins|tr|dialog|login|policy|privacy|help|watch|groups\/?$)/i.test(u)))].slice(0, 3);
  const li = [...new Set((String(html).match(/https?:\/\/(?:[a-z]{2,3}\.)?linkedin\.com\/(?:company|school|in)\/[^"'\s<>)]+/gi) || [])
    .map(u => u.replace(/[?#].*$/, '')))].slice(0, 3);
  return { facebook: fb, linkedin: li };
}

// Signs of an existing school system or how old the site is.
const SYSTEM_WORDS = /(eduman|netizen|school ?360|edupro|edu ?soft|ems portal|managebac|powerschool|gradelink|fedena|openeduca|alpha ?school|schoolerp|school erp|ishikkha|shikkha ?pro|edufy|classter|moodle|google classroom|student portal|parent portal|guardian portal|student login|teacher login|parents login|online result|result portal|online admission|pay fees online|online payment)/gi;
function extractHints(html, text) {
  const powered = [...new Set((String(text).match(/(?:powered|developed|designed|maintained|technical support)\s+by\s*:?\s*[^\n|©]{2,50}/gi) || [])
    .map(s => s.trim()))].slice(0, 4);
  const systems = [...new Set((String(text + ' ' + html.slice(0, 200000)).match(SYSTEM_WORDS) || []).map(s => s.toLowerCase()))].slice(0, 10);
  const years = (String(text).match(/(?:©|copyright)\s*(?:\d{4}\s*[-–]\s*)?((?:19|20)\d{2})/gi) || [])
    .map(s => Number(s.match(/((?:19|20)\d{2})(?!.*(?:19|20)\d{2})/)?.[1])).filter(Boolean);
  return { powered_by: powered, system_hints: systems, copyright_year: years.length ? Math.max(...years) : null };
}

// Which internal links are worth reading: contact, principal's message, about, administration ...
const LINK_RULES = [
  [/contact|যোগাযোগ/i, 'contact', 1],
  [/principal|head ?master|head ?teacher|headmistress|chairman|founder|director|message|বাণী|অধ্যক্ষ|প্রধান শিক্ষক|চেয়ারম্যান/i, 'leadership', 2],
  [/administration|management|governing|committee|board|leadership|our team|staff|faculty|teachers|শিক্ষক|পরিচালনা/i, 'people', 3],
  [/about|history|introduction|at a glance|overview|পরিচিতি|আমাদের/i, 'about', 4],
];
function pickLinks(html, baseUrl, max) {
  let base; try { base = new URL(baseUrl); } catch { return []; }
  const host = base.hostname.replace(/^www\./, '');
  const found = new Map();
  const re = /<a\b[^>]*href\s*=\s*["']([^"'#]+)["'][^>]*>([\s\S]*?)<\/a>/gi;
  let m;
  while ((m = re.exec(html))) {
    let u; try { u = new URL(decode(m[1]), base); } catch { continue; }
    if (!/^https?:$/.test(u.protocol) || u.hostname.replace(/^www\./, '') !== host) continue;
    if (/\.(pdf|jpe?g|png|gif|docx?|xlsx?|zip|rar|mp4)$/i.test(u.pathname)) continue;
    u.hash = '';
    const href = u.toString();
    if (href.replace(/\/+$/, '') === base.toString().replace(/\/+$/, '')) continue;
    const label = htmlToText(m[2]).slice(0, 80) + ' ' + decodeURIComponent(u.pathname);
    for (const [rx, kind, rank] of LINK_RULES) {
      if (rx.test(label)) { const old = found.get(href); if (!old || rank < old.rank) found.set(href, { url: href, kind, rank }); break; }
    }
  }
  // one link per kind first, then fill up by rank
  const sorted = [...found.values()].sort((a, b) => a.rank - b.rank);
  const out = []; const kinds = new Set();
  for (const l of sorted) if (!kinds.has(l.kind) && out.length < max) { out.push(l); kinds.add(l.kind); }
  for (const l of sorted) if (!out.includes(l) && out.length < max) out.push(l);
  return out;
}

// Does the email's domain accept mail? (cached; free check that catches dead domains)
const mxCache = new Map();
async function hasMx(domain) {
  if (mxCache.has(domain)) return mxCache.get(domain);
  const p = Promise.race([
    dns.resolveMx(domain).then(r => r.length > 0).catch(e => (e.code === 'ENOTFOUND' || e.code === 'ENODATA') ? false : null),
    new Promise(res => setTimeout(() => res(null), 5000)),
  ]);
  mxCache.set(domain, p);
  return p;
}

async function readSite(target, maxPages) {
  const home = await getPage(target);
  const result = { ok: !!home.html, url: target, final_url: home.final_url, via: home.via, error: home.error || '',
    title: '', meta_description: '', pages: [], text: '', emails: [], phones: [], facebook: [], linkedin: [],
    powered_by: [], system_hints: [], copyright_year: null };
  if (!home.html) return result;
  result.title = decode((home.html.match(/<title[^>]*>([\s\S]*?)<\/title>/i)?.[1] || '').trim()).slice(0, 200);
  result.meta_description = decode(home.html.match(/<meta[^>]+name=["']description["'][^>]+content=["']([^"']*)/i)?.[1] || '').slice(0, 300);

  const pages = [{ url: home.final_url, kind: 'home', html: home.html, via: home.via }];
  const links = pickLinks(home.html, home.final_url, maxPages);
  // Sub-pages: plain fetch first (fast); the browser only if that returns nothing.
  const subs = await Promise.all(links.map(async l => ({ ...l, ...(await getPage(l.url, { preferPlain: true })) })));
  for (const s of subs) if (s.html) pages.push({ url: s.url, kind: s.kind, html: s.html, via: s.via });

  // Text order matters: the AI reads the most useful pages first.
  const order = { contact: 1, leadership: 2, people: 3, about: 4, home: 5 };
  pages.sort((a, b) => order[a.kind] - order[b.kind]);
  let allHtml = '', allText = '', budget = 16000;
  for (const p of pages) {
    const t = htmlToText(p.html);
    allHtml += p.html; allText += '\n' + t;
    // the homepage keeps its start (name, tagline) and its end (footer: address, phone, "powered by")
    const piece = p.kind === 'home' && t.length > 5000 ? t.slice(0, 3000) + '\n...\n' + t.slice(-2000) : t.slice(0, 4000);
    const take = piece.slice(0, Math.max(0, budget));
    if (take) { result.text += `\n### [${p.kind}] ${p.url}\n${take}`; budget -= take.length; }
    result.pages.push({ url: p.url, kind: p.kind, via: p.via, chars: t.length });
  }
  result.text = result.text.trim();
  const emails = extractEmails(allHtml, allText);
  result.emails = await Promise.all(emails.map(async e => ({ email: e, mx: await hasMx(e.split('@')[1]) })));
  result.phones = extractPhones(allHtml, allText);
  Object.assign(result, extractSocial(allHtml), extractHints(allHtml, allText));
  return result;
}

const send = (res, code, body, headers = {}) => {
  res.writeHead(code, { 'content-type': typeof body === 'string' ? 'text/html; charset=utf-8' : 'application/json', ...headers });
  res.end(typeof body === 'string' ? body : JSON.stringify(body));
};

http.createServer(async (req, res) => {
  const u = new URL(req.url, 'http://x');
  if (u.pathname === '/health') {
    let cdp = 'down';
    try { await getBrowser(); cdp = 'up'; } catch (e) { cdp = 'down: ' + e.message.split('\n')[0]; }
    return send(res, 200, { ok: true, cdp });
  }
  const target = (u.searchParams.get('url') || '').trim();
  if (u.pathname === '/site') {
    // Never an HTTP error: n8n gets a JSON answer with ok=false and the reason.
    if (!/^https?:\/\//i.test(target)) return send(res, 200, { ok: false, url: target, error: target ? 'bad url' : 'no website' });
    const maxPages = Math.min(Number(u.searchParams.get('pages') || 4), 8);
    const started = Date.now();
    try {
      const r = await readSite(target, maxPages);
      console.log(`site ${target} via=${r.via} pages=${r.pages.length} emails=${r.emails.length} phones=${r.phones.length} ${Date.now() - started}ms`);
      return send(res, 200, r);
    } catch (e) {
      console.log(`[site failed] ${target}: ${e.message}`);
      return send(res, 200, { ok: false, url: target, error: String(e.message).split('\n')[0] });
    }
  }
  if (u.pathname === '/text') {
    // Readable text of one rendered page, one line per block (used for job boards). &wait=ms gives slow apps time to render.
    if (!/^https?:\/\//i.test(target)) return send(res, 200, { ok: false, url: target, error: 'bad url', lines: [] });
    const waitMs = Math.min(Number(u.searchParams.get('wait') || 1500), 15000);
    const r = await getPage(target, { waitMs });
    const lines = htmlToText(r.html).split('\n').map(s => s.trim()).filter(Boolean);
    console.log(`text ${target} via=${r.via} lines=${lines.length}`);
    return send(res, 200, { ok: !!r.html, url: target, via: r.via, error: r.error || '', lines });
  }
  if (u.pathname !== '/html') return send(res, 404, 'use /site?url=..., /text?url=... or /html?url=...');
  if (!/^https?:\/\//i.test(target)) return send(res, 400, 'url must start with http:// or https://');
  const r = await getPage(target, { waitMs: Math.min(Number(u.searchParams.get('wait') || 1500), 15000) });
  console.log(`${r.via} ${target} ${r.html.length} chars`);
  send(res, 200, r.html, { 'x-fetched-via': r.via });
}).listen(PORT, () => console.log(`fetcher on :${PORT}, browser at ${CDP_URL}`));
