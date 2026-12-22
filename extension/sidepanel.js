// FONAT Verify (áruházi változat) – oldalpanel. A modell és a weboldalak szövege mindig textContent-ként kerül a felületre.
const HOST = "com.fonat.verify.web";
// A megosztott szöveg végén ez a cím szerepel: a FONAT Verify oldala, ahonnan bármely támogatott böngészőhöz telepíthető
// (nem függ az áruházi azonosítótól, ezért az áruházi megjelenés után sem kell miatta új verzió).
const STORE_URL = "https://verify.fonat.dev/";
// Első használati tájékoztató (OpenAI SIWC UI/UX: „You're using your ChatGPT plan” + adatkezelés). Új változatnál újra megjelenik.
const CONSENT_VERSION = 1;
const $ = (id) => document.getElementById(id);

const state = {
  settings: { mode: "quick", task: "verify", model: "", lang: "auto", sendPage: false, keepLog: true },
  lang: "en",
  page: null,
  result: null,
  running: false,
  chatgpt: null,
  models: null,
  consent: false,
  autoRunAfterConsent: false,
};

let msgSeq = 0;

// ── Native Messaging ────────────────────────────────────────────────────────────────────────────────
function callHost(message, onProgress) {
  return new Promise((resolve, reject) => {
    let port;
    try {
      port = chrome.runtime.connectNative(HOST);
    } catch (e) {
      reject(new Error(t(state.lang, "hostMissing")));
      return;
    }
    const id = ++msgSeq;
    let done = false;
    port.onMessage.addListener((msg) => {
      if (msg.id !== id) return;
      if (msg.type === "progress") { onProgress && onProgress(msg); return; }
      done = true;
      port.disconnect();
      if (msg.type === "error") reject(Object.assign(new Error(msg.message), { code: msg.code }));
      else resolve(msg);
    });
    port.onDisconnect.addListener(() => {
      if (done) return;
      const err = chrome.runtime.lastError && chrome.runtime.lastError.message;
      reject(new Error(err && /not found|forbidden/i.test(err) ? t(state.lang, "hostMissing") : `${t(state.lang, "hostError")}${err ? ": " + err : ""}`));
    });
    port.postMessage({ id, ...message });
  });
}

// ── Beállítások ─────────────────────────────────────────────────────────────────────────────────────
async function loadSettings() {
  const s = await chrome.storage.sync.get(state.settings);
  state.settings = { ...state.settings, ...s };
  state.lang = resolveLang(state.settings.lang);
}

function saveSettings() {
  chrome.storage.sync.set(state.settings);
}

function renderControls() {
  applyI18n(state.lang);
  document.querySelectorAll("#modeSeg button").forEach((b) => b.classList.toggle("active", b.dataset.mode === state.settings.mode));
  document.querySelectorAll("#taskSeg button").forEach((b) => b.classList.toggle("active", b.dataset.task === state.settings.task));
  $("lang").value = state.settings.lang;
  $("sendPage").checked = !!state.settings.sendPage;
  $("keepLog").checked = state.settings.keepLog !== false;
  $("model").value = state.settings.model || "";
  $("model").placeholder = t(state.lang, "modelDefault");
  $("modelHints").replaceChildren(...(state.models || []).map((m) => { const o = document.createElement("option"); o.value = m; return o; }));
  renderChatGPT();
  updateCount();
}

function bindControls() {
  document.querySelectorAll("#modeSeg button").forEach((b) => b.addEventListener("click", () => {
    state.settings.mode = b.dataset.mode; saveSettings(); renderControls();
  }));
  document.querySelectorAll("#taskSeg button").forEach((b) => b.addEventListener("click", () => {
    state.settings.task = b.dataset.task; saveSettings(); renderControls();
  }));
  $("model").addEventListener("change", (e) => { state.settings.model = e.target.value.trim(); saveSettings(); });
  $("lang").addEventListener("change", (e) => {
    state.settings.lang = e.target.value; state.lang = resolveLang(e.target.value); saveSettings(); renderControls();
    if (state.result) renderResult(state.result);
  });
  $("sendPage").addEventListener("change", (e) => { state.settings.sendPage = e.target.checked; saveSettings(); });
  $("keepLog").addEventListener("change", (e) => { state.settings.keepLog = e.target.checked; saveSettings(); });
  $("runlogClear").addEventListener("click", async () => {
    try { await callHost({ type: "runlog_clear" }); $("runlogInfo").textContent = t(state.lang, "runlogCleared"); } catch (e) { showError(e); }
  });
  $("settingsToggle").addEventListener("click", () => {
    const box = $("settings"); box.hidden = !box.hidden; $("settingsToggle").setAttribute("aria-expanded", String(!box.hidden));
    if (!box.hidden) { refreshHostStatus(); refreshRunlog(); }
  });
  $("consentOk").addEventListener("click", acceptConsent);
  $("chatgptLogin").addEventListener("click", chatgptLogin);
  $("chatgptLogout").addEventListener("click", async () => {
    try { await callHost({ type: "chatgpt_logout" }); } catch (e) { showError(e); }
    refreshChatGPT();
  });
  $("text").addEventListener("input", updateCount);
  $("verify").addEventListener("click", runVerify);
  $("shareBtn").addEventListener("click", () => copy(shareText(state.result), $("shareBtn")));
  $("recheckBtn").addEventListener("click", runRecheck);
  $("copyMd").addEventListener("click", () => copy(toMarkdown(state.result), $("copyMd")));
}

function updateCount() {
  $("charCount").textContent = `${$("text").value.length} ${t(state.lang, "chars")}`;
  $("verify").textContent = t(state.lang, { analyze: "btnAnalyze", both: "btnBoth" }[state.settings.task] || "verify");
  $("verify").disabled = state.running || !(state.chatgpt && state.chatgpt.logged_in);
}

async function refreshRunlog() {
  try {
    const info = await callHost({ type: "runlog_info" });
    $("runlogInfo").textContent = t(state.lang, "runlogCount").replace("{n}", info.entries);
  } catch (_) { $("runlogInfo").textContent = ""; }
}

// ── Első használati tájékoztató ──────────────────────────────────────────────────────────────────
async function loadConsent() {
  const { consentVersion } = await chrome.storage.local.get("consentVersion");
  state.consent = consentVersion === CONSENT_VERSION;
}

function maybeShowConsent() {
  $("consent").hidden = state.consent || !(state.chatgpt && state.chatgpt.logged_in);
}

async function acceptConsent() {
  await chrome.storage.local.set({ consentVersion: CONSENT_VERSION });
  state.consent = true;
  $("consent").hidden = true;
  if (state.autoRunAfterConsent && $("text").value.trim()) { state.autoRunAfterConsent = false; runVerify(); }
}

async function refreshHostStatus() {
  const box = $("hostStatus");
  box.textContent = "…";
  try {
    const pong = await callHost({ type: "ping" });
    box.textContent = `${t(state.lang, "hostOk")} ${pong.version}`;
  } catch (e) { box.textContent = e.message; }
}

// ── ChatGPT-előfizetés („Sign in with ChatGPT”): a belépés és a tokenek a helyi segédprogramban maradnak ──
function renderChatGPT() {
  const st = state.chatgpt;
  if (!st) return;
  $("chatgptState").textContent = st.logged_in ? t(state.lang, "chatgptOn").replace("{email}", st.email || "") : t(state.lang, "chatgptOff");
  $("chatgptUsage").hidden = !st.logged_in;
  $("chatgptLogout").hidden = !st.logged_in;
  $("chatgptLogin").hidden = !!st.logged_in;
  $("chatgptWhy").hidden = !!st.logged_in;
  maybeShowConsent();
}

async function refreshChatGPT() {
  try {
    state.chatgpt = await callHost({ type: "chatgpt_status" });
    if (state.chatgpt.logged_in && !state.models) {
      callHost({ type: "chatgpt_models" }).then((r) => {
        state.models = (r.models || []).map((m) => m.slug);
        renderControls();
      }).catch(() => {});
    }
  } catch (e) {
    state.chatgpt = { logged_in: false };
    $("chatgptState").textContent = e.message;
  }
  renderControls();
}

async function chatgptLogin() {
  $("chatgptLogin").disabled = true;
  $("chatgptState").textContent = t(state.lang, "chatgptWaiting");
  try {
    await callHost({ type: "chatgpt_login" }, (p) => {
      if (p.stage === "login_url" && /^https:\/\/auth\.openai\.com\//.test(p.message || "")) chrome.tabs.create({ url: p.message });
    });
    showError("");
  } catch (e) { showError(e); }
  $("chatgptLogin").disabled = false;
  refreshChatGPT();
}

// ── Kijelölés átvétele ───────────────────────────────────────────────────────────────────────────────
async function takePending() {
  const { pending } = await chrome.storage.session.get("pending");
  if (!pending || !pending.text) return;
  await chrome.storage.session.remove("pending");
  $("text").value = pending.text;
  state.page = { url: pending.url, title: pending.title };
  updateCount();
  if (state.running || !(state.chatgpt && state.chatgpt.logged_in)) return;
  if (!state.consent) { state.autoRunAfterConsent = true; maybeShowConsent(); return; }
  runVerify();
}

// ── Ellenőrzés ──────────────────────────────────────────────────────────────────────────────────────
function setStatus(text) {
  $("status").hidden = !text;
  $("status").textContent = text || "";
}

// A segédprogram hibakódjából a felhasználó nyelvén; a magyar részlet csak magyar felületen és csak ahol hasznos.
const DETAIL_CODES = ["openai_error", "auth_error", "login_failed", "provider_error", "invalid_request"];

function errorText(e) {
  if (!e) return "";
  if (typeof e === "string") return e;
  const key = e.code && `err_${e.code}`;
  const known = key && t(state.lang, key) !== key;
  if (!known) return e.message || "";
  const detail = state.lang === "hu" && DETAIL_CODES.includes(e.code) && e.message ? `\n${e.message}` : "";
  return t(state.lang, key) + detail;
}

function showError(e) {
  const text = errorText(e);
  $("error").hidden = !text;
  $("errorText").textContent = text;
  $("errorAction").hidden = !(e && e.code === "usage_limit");
}

async function runVerify() {
  const text = $("text").value.trim();
  if (!text || state.running) return;
  if (!state.consent) { state.autoRunAfterConsent = true; maybeShowConsent(); return; }
  state.running = true;
  updateCount();
  showError("");
  $("results").hidden = true;
  const started = Date.now();
  let stage = t(state.lang, state.settings.task === "analyze" ? "stageAnalyze" : "stageModel");
  const tick = setInterval(() => setStatus(`${t(state.lang, "working")} · ${stage} · ${Math.round((Date.now() - started) / 1000)} ${t(state.lang, "seconds")}`), 500);
  try {
    const res = await callHost({
      type: "verify", text, task: state.settings.task, mode: state.settings.mode, provider: "chatgpt",
      model: state.settings.model || "", lang: state.lang, send_page: !!state.settings.sendPage, page: state.page,
      keep_log: state.settings.keepLog !== false,
    }, (p) => {
      stage = t(state.lang, p.stage === "validate" ? "stageValidate" : p.stage === "analyze" ? "stageAnalyze" : "stageModel");
    });
    state.result = res.result;
    renderResult(state.result);
  } catch (e) {
    showError(e);
  } finally {
    clearInterval(tick);
    setStatus("");
    state.running = false;
    updateCount();
  }
}

// ── Megjelenítés ────────────────────────────────────────────────────────────────────────────────────
function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function safeUrl(url) {
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:" ? u.href : null;
  } catch (_) { return null; }
}

function renderAnalysis(a) {
  const L = state.lang;
  const box = $("analysis");
  box.replaceChildren();
  box.hidden = !a;
  if (!a) return;
  box.append(el("h3", null, t(L, "analysisTitle")));
  const chips = el("div", "chips");
  chips.append(el("span", "chip", t(L, `ct_${a.content_type}`)), el("span", `chip risk-${a.risk}`, t(L, `risk_${a.risk}`)));
  box.append(chips, el("p", null, a.summary));
  if (a.purpose) box.append(el("p", "small", `${t(L, "aPurpose")}: ${a.purpose}`));
  if (a.assessment) box.append(el("p", "explanation", a.assessment));
  box.append(el("p", "label", t(L, "aTechniques")));
  const list = el("ul", "techs");
  if (!a.techniques || !a.techniques.length) list.append(el("li", "muted", t(L, "aNone")));
  for (const tq of a.techniques || []) {
    const li = el("li", `tech s-${tq.strength}`);
    const head = el("div");
    head.append(el("span", "tech-name", t(L, `tq_${tq.technique}`)), el("span", "muted small", ` · ${t(L, `s_${tq.strength}`)}`));
    if (tq.fonat_quote_match) head.append(el("span", `tmatch t-${tq.fonat_quote_match}`, t(L, `q_${tq.fonat_quote_match}`)));
    li.append(head);
    if (tq.quote) li.append(el("blockquote", "quote", `„${tq.quote}”`));
    li.append(el("div", "small", tq.explanation));
    list.append(li);
  }
  box.append(list);
  for (const [key, label] of [["missing_context", "aMissing"], ["interests", "aInterests"], ["strengths", "aStrengths"],
    ["to_check", "aToCheck"], ["limitations", "limitations"]]) {
    if (!a[key] || !a[key].length) continue;
    const ul = el("ul", "plain");
    a[key].forEach((x) => ul.append(el("li", null, x)));
    box.append(el("p", "label", t(L, label)), ul);
  }
}

function renderResult(result) {
  const L = state.lang;
  const claims = result.claims || [];
  renderAnalysis(result.analysis);
  const factCheck = (result.meta || {}).task !== "analyze";
  $("summary").hidden = !factCheck;
  const by = [(result.meta || {}).provider_label, (result.meta || {}).model_used].filter(Boolean).join(" · ");
  $("summary").textContent = (claims.length ? `${claims.length} ${t(L, "claimsCount")}` : t(L, "noClaims")) + (by ? ` – ${t(L, "verdictsBy")}: ${by}` : "");
  const list = $("claims");
  list.replaceChildren();
  for (const c of claims) {
    const li = el("li", "claim");
    const head = el("div", "claim-head");
    head.append(el("span", `verdict v-${c.verdict}`, t(L, `v_${c.verdict}`)));
    li.append(head, el("p", "claim-text", c.claim));
    if (c.claim_original && c.claim_original.trim() !== (c.claim || "").trim()) {
      li.append(el("p", "claim-original", `${t(L, "original")}: „${c.claim_original}”`));
    }
    li.append(el("p", "explanation", c.explanation));
    if (c.fonat_confirmation && c.fonat_confirmation !== "not_applicable") {
      li.append(el("p", `confirmation c-${c.fonat_confirmation}`, t(L, `c_${c.fonat_confirmation}`)));
    }
    const ev = el("ul", "evidence");
    if (!c.evidence || !c.evidence.length) ev.append(el("li", "muted", t(L, "noSources")));
    for (const e of c.evidence || []) {
      const item = el("li", "source");
      const top = el("div", "source-top");
      const href = safeUrl(e.url);
      const link = href ? el("a", "source-link", e.title || e.url) : el("span", "source-link", e.title || e.url);
      if (href) { link.href = href; link.target = "_blank"; link.rel = "noopener noreferrer"; link.title = href; }
      top.append(link, el("span", `badge a-${e.fonat_access}`, t(L, `a_${e.fonat_access}`)));
      item.append(top);
      const tags = [t(L, `r_${e.relationship}`), t(L, `s_${e.source_type}`)];
      if (href) tags.push(new URL(href).hostname.replace(/^www\./, ""));
      if (e.published_at) tags.push(e.published_at);
      item.append(el("div", "source-tags muted", tags.join(" · ")));
      if (e.quote) item.append(el("blockquote", "quote", e.quote));
      const note = accessNote(e);
      if (note) item.append(el("div", "muted small", note));
      ev.append(item);
    }
    li.append(el("p", "label", t(L, "sources")), ev);
    if (c.limitations && c.limitations.length) {
      const lim = el("ul", "limitations");
      c.limitations.forEach((x) => lim.append(el("li", null, x)));
      li.append(el("p", "label", t(L, "limitations")), lim);
    }
    list.append(li);
  }
  renderRecheck(result);
  const m = result.meta || {};
  $("meta").textContent = `${m.provider_label || ""} · ${m.model_used || ""} · ${Math.round((m.duration_ms || 0) / 1000)} ${t(L, "seconds")} · ${m.prompt_version || ""} · run ${m.run_id || ""}`;
  $("results").hidden = false;
}

// Érthető magyarázat, miért nem tudta a FONAT ellenőrizni a forrást (a segédprogram műszaki jegyzete helyett).
function accessNote(e) {
  const L = state.lang, code = e.fonat_http_status;
  if (e.fonat_checked_in_browser) {
    if (e.fonat_browser_note === "read") return t(L, "noteBrowserRead");
    return t(L, { empty: "noteBrowserEmpty", elsewhere: "noteBrowserElsewhere" }[e.fonat_browser_note] || "noteBrowserFailed");
  }
  if (e.fonat_source_kind === "video") return t(L, "noteVideo");
  if (e.fonat_source_kind === "pdf" && (e.fonat_access === "found" || e.fonat_access === "partial")) return t(L, "notePdfRead");
  if (e.fonat_access === "fetch_failed") {
    if ([401, 403, 429, 451].includes(code)) return t(L, "noteBlocked");
    if ([404, 410].includes(code)) return t(L, "noteMissing");
    return t(L, "noteUnreachable");
  }
  if (e.fonat_access === "unsupported") return t(L, "noteUnsupported");
  if (e.fonat_access === "not_found" && /JavaScript/.test(e.fonat_note || "")) return t(L, "noteScript");
  return "";
}

// ── Forrás újraellenőrzése a saját böngészőben (browsercheck.js) ──────────────────────────────────────
function renderRecheck(result) {
  const n = bcCandidates(result).length;
  $("recheckBox").hidden = !n;
  if (!n) return;
  $("recheckText").textContent = t(state.lang, "recheckText").replace("{n}", n);
  $("recheckBtn").textContent = t(state.lang, "recheckBtn").replace("{n}", n);
  $("recheckBtn").disabled = false;
  $("recheckStatus").textContent = "";
}

async function runRecheck() {
  if (!state.result) return;
  $("recheckBtn").disabled = true;
  try {
    // az engedélykérés a bcRecheck első lépése, még a kattintás felhasználói műveletén belül
    const res = await bcRecheck(state.result, (i, n) => { $("recheckStatus").textContent = `${i}/${n}…`; });
    if (!res.granted) {
      $("recheckStatus").textContent = t(state.lang, "recheckDenied");
      $("recheckBtn").disabled = false;
      return;
    }
    renderResult(state.result);
  } catch (e) {
    showError(e);
    $("recheckBtn").disabled = false;
  }
}

// ── Megosztás (saját reklámmal) és export ───────────────────────────────────────────────────────────
const MARK = { supported: "✔", partially_supported: "◐", contradicted: "✘", unverifiable: "?", opinion_not_checkable: "◇" };

// Rövid, posztolható összefoglaló modellhívás nélkül, csak a kapott eredményből. Forrásként csak olyan oldal szerepel,
// amelyben a FONAT megtalálta az idézetet; ahol egy sem volt, ott ezt kiírjuk.
function shareText(result) {
  if (!result) return "";
  const L = state.lang;
  const out = [`${t(L, "shareHead")} (${new Date().toISOString().slice(0, 10)})`, ""];
  const a = result.analysis;
  if (a) out.push(`${t(L, "analysisTitle")}: ${t(L, `ct_${a.content_type}`)} · ${t(L, `risk_${a.risk}`)}`, "");
  for (const c of result.claims || []) {
    out.push(`${MARK[c.verdict] || "•"} ${t(L, `v_${c.verdict}`)}: ${c.claim}`);
    const ok = (c.evidence || []).filter((e) => (e.fonat_access === "found" || e.fonat_access === "partial") && safeUrl(e.url)).slice(0, 2);
    if (ok.length) ok.forEach((e) => out.push(`   ${t(L, "shareSource")}: ${e.title ? e.title + " – " : ""}${e.url}`));
    else if (c.verdict !== "opinion_not_checkable") out.push(`   ${t(L, "shareNoSource")}`);
  }
  const m = result.meta || {};
  const by = [m.provider_label, m.model_used].filter(Boolean).join(" · ");
  out.push("", t(L, "shareRole") + (by ? ` (${t(L, "verdictsBy")}: ${by})` : ""), t(L, "shareMethod"), "", `${t(L, "shareFooter")}${STORE_URL ? " " + STORE_URL : ""}`);
  return out.join("\n");
}

function toMarkdown(result) {
  if (!result) return "";
  const L = state.lang;
  const out = [`# ${t(L, "mdTitle")}`, "", `**${t(L, "mdSelected")}:**`, "", ...$("text").value.trim().split("\n").map((l) => `> ${l}`), ""];
  const a = result.analysis;
  if (a) {
    out.push(`## ${t(L, "analysisTitle")}`, "", `**${t(L, `ct_${a.content_type}`)} · ${t(L, `risk_${a.risk}`)}**`, "", a.summary, "");
    (a.techniques || []).forEach((tq) => out.push(`- **${t(L, `tq_${tq.technique}`)}** (${t(L, `s_${tq.strength}`)}): „${tq.quote}” – ${tq.explanation}`));
    out.push("");
  }
  (result.claims || []).forEach((c, i) => {
    out.push(`## ${i + 1}. ${c.claim}`, "", `**${t(L, `v_${c.verdict}`)}** – ${c.explanation}`, "");
    if (c.fonat_confirmation && c.fonat_confirmation !== "not_applicable") out.push(`_${t(L, `c_${c.fonat_confirmation}`)}_`, "");
    for (const e of c.evidence || []) {
      out.push(`- [${e.title || e.url}](${e.url}) – ${t(L, `r_${e.relationship}`)}, ${t(L, `a_${e.fonat_access}`)}${e.quote ? `: „${e.quote}”` : ""}`);
    }
    out.push("");
  });
  const m = result.meta || {};
  out.push("---", `${t(L, "mdModel")}: ${m.provider_label} · ${m.model_used} · ${m.prompt_version} · ${t(L, "mdDate")}: ${new Date().toISOString().slice(0, 10)}`,
    "", t(L, "shareRole"), "", `${t(L, "shareFooter")}${STORE_URL ? " " + STORE_URL : ""}`);
  return out.join("\n");
}

async function copy(text, button) {
  if (!text) return;
  await navigator.clipboard.writeText(text);
  const old = button.textContent;
  button.textContent = t(state.lang, "copied");
  setTimeout(() => { button.textContent = old; }, 1500);
}

// ── Indulás ─────────────────────────────────────────────────────────────────────────────────────────
(async () => {
  await loadSettings();
  await loadConsent();
  bindControls();
  renderControls();
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area === "session" && changes.pending && changes.pending.newValue) takePending();
  });
  await refreshChatGPT();
  await takePending();
})();
