// FONAT Verify – forrás újraellenőrzése a felhasználó saját böngészőjében.
// Ha egy oldal letiltja az automatikus letöltést, vagy csak böngészőben tölt be, a felhasználó kérésére (gombnyomás)
// a bővítmény háttérlapon megnyitja, kiolvassa a látható szöveget, majd bezárja. Ez rendes oldalmegnyitás: hozzáférési
// tiltást, belépést vagy fizetőfalat nem kerül meg. Az engedélyt csak az érintett webhelyekre, csak ekkor kéri.
// Az idézetegyeztetés a segédprogram validator.py-jának pontos megfelelője (a tests/test_parity.py ellenőrzi).

const BC_QUOTES = { "“": '"', "”": '"', "„": '"', "‟": '"', "’": "'", "‘": "'", "‚": "'", "–": "-", "—": "-", " ": " " };

function bcNormalize(text) {
  let s = (text || "").normalize("NFKC").replace(/[“”„‟’‘‚–— ]/g, (c) => BC_QUOTES[c]);
  s = s.toLowerCase().replace(/ß/g, "ss").replace(/ς/g, "σ");  // a Python casefold() két gyakori eltérése
  s = s.replace(/[^\p{L}\p{N}_]+/gu, " ");
  return s.replace(/\s+/g, " ").trim();
}

function bcMatchQuote(quote, pageText) {
  const q = bcNormalize(quote), page = bcNormalize(pageText);
  if (q.length < 12) return !q || !page.includes(q) ? "not_found" : "found";
  if (page.includes(q)) return "found";
  const words = q.split(" ");
  if (words.length < 6) return "not_found";
  const size = Math.max(3, Math.floor(words.length / 3));
  const chunks = [];
  for (let i = 0; i < words.length && chunks.length < 3; i += size) chunks.push(words.slice(i, i + size).join(" "));
  const hits = chunks.filter((c) => c.length >= 15 && page.includes(c)).length;
  return hits >= 2 ? "partial" : "not_found";
}

function bcClaimConfirmation(claim) {
  const v = claim.verdict;
  if (v === "unverifiable" || v === "opinion_not_checkable") return "not_applicable";
  const wanted = { supported: ["supports"], partially_supported: ["supports", "contradicts"], contradicted: ["contradicts"] }[v] || [];
  const states = (claim.evidence || []).filter((e) => wanted.includes(e.relationship)).map((e) => e.fonat_access);
  if (states.includes("found")) return "confirmed";
  if (states.includes("partial")) return "weak";
  return "unconfirmed";
}

function bcPublicHttpUrl(url) {
  try {
    const u = new URL(url);
    if (u.protocol !== "https:" && u.protocol !== "http:") return null;
    const h = u.hostname;
    // helyi/privát gépnevek és címek (100.64/10: CGNAT, megosztott címtér) – ezeket nem nyitjuk meg
    if (h === "localhost" || /\.(local|localhost|internal|lan|home\.arpa)$/.test(h)
        || /^(127\.|10\.|192\.168\.|169\.254\.|172\.(1[6-9]|2\d|3[01])\.|0\.|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.)/.test(h)
        || h.includes(":")) return null;
    return u;
  } catch (_) { return null; }
}

// Mely forrásokat érdemes a böngészőben újraellenőrizni: letiltott letöltés, elérhetetlen oldal, vagy JavaScriptes oldal.
function bcCandidates(result) {
  const out = [];
  (result.claims || []).forEach((c, ci) => (c.evidence || []).forEach((e, ei) => {
    if (e.fonat_checked_in_browser || !bcPublicHttpUrl(e.url)) return;
    // 404/410: nincs oldal; 401/402/407/451: belépés, fizetés vagy jogi tiltás – ezeket nem próbáljuk böngészőben sem
    const blockedFetch = e.fonat_access === "fetch_failed" && ![401, 402, 404, 407, 410, 451].includes(e.fonat_http_status);
    const scriptPage = e.fonat_access === "not_found" && /JavaScript/.test(e.fonat_note || "");
    if (blockedFetch || scriptPage) out.push({ ci, ei, url: e.url });
  }));
  return out;
}

function bcOrigins(cands) {
  return [...new Set(cands.map((c) => { const u = bcPublicHttpUrl(c.url); return `${u.protocol}//${u.hostname}/*`; }))];
}

function bcWaitComplete(tabId, ms) {
  return new Promise((resolve, reject) => {
    const done = (fn) => { clearTimeout(timer); chrome.tabs.onUpdated.removeListener(listener); fn(); };
    const listener = (id, info) => { if (id === tabId && info.status === "complete") done(resolve); };
    const timer = setTimeout(() => done(() => reject(new Error("timeout"))), ms);
    chrome.tabs.onUpdated.addListener(listener);
    chrome.tabs.get(tabId).then((t) => { if (t.status === "complete") done(resolve); }).catch(() => {});
  });
}

async function bcReadInTab(url) {
  const tab = await chrome.tabs.create({ url, active: false });
  try {
    await bcWaitComplete(tab.id, 25000);
    await new Promise((r) => setTimeout(r, 1500));  // a JavaScriptes oldalaknak idő kell a tartalomhoz
    const [res] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => ({ text: document.body ? document.body.innerText.slice(0, 3000000) : "", url: location.href, type: document.contentType }),
    });
    return res && res.result;
  } finally {
    chrome.tabs.remove(tab.id).catch(() => {});
  }
}

// A gomb kattintáskezelőjéből hívandó, elsőként (az engedélykérés felhasználói műveletet igényel).
async function bcRecheck(result, onProgress) {
  const cands = bcCandidates(result);
  if (!cands.length) return { checked: 0, granted: true };
  const granted = await chrome.permissions.request({ permissions: ["scripting"], origins: bcOrigins(cands) });
  if (!granted) return { checked: 0, granted: false };
  let n = 0;
  for (const c of cands) {
    onProgress && onProgress(++n, cands.length, c.url);
    const ev = result.claims[c.ci].evidence[c.ei];
    ev.fonat_checked_in_browser = true;
    try {
      const page = await bcReadInTab(c.url);
      if (!page || !page.text || bcNormalize(page.text).length < 50) {
        ev.fonat_browser_note = "empty";
      } else {
        ev.fonat_access = bcMatchQuote(ev.quote || "", page.text);
        ev.fonat_final_url = page.url;
        ev.fonat_browser_note = "read";
      }
    } catch (e) {
      ev.fonat_browser_note = /Cannot access|permission/i.test(String(e && e.message)) ? "elsewhere" : "failed";
    }
  }
  (result.claims || []).forEach((c) => { c.fonat_confirmation = bcClaimConfirmation(c); });
  return { checked: cands.length, granted: true };
}

if (typeof module !== "undefined") module.exports = { bcNormalize, bcMatchQuote, bcClaimConfirmation, bcCandidates, bcOrigins, bcPublicHttpUrl };
