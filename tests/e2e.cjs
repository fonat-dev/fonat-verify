// FONAT Verify (áruházi változat) – böngészős próba fej nélküli Chrome for Testinggel, hamis szolgáltatóval (hálózat és AI nélkül).
// node tests/e2e.cjs <playwright-modul> <Chrome for Testing> [képernyőkép]
const path = require("path");
const fs = require("fs");
const os = require("os");
const http = require("http");
const { chromium } = require(process.argv[2]);

const EXECUTABLE = process.argv[3];
const SHOT = process.argv[4] || path.join(os.tmpdir(), "fonat-verify-web-e2e.png");
const ROOT = path.resolve(__dirname, "..");
// FONAT_VERIFY_E2E_EXT: kicsomagolt kiadási bővítmény; FONAT_VERIFY_E2E_HOST_MANIFEST: a telepítő által írt host-manifest
const EXT = process.env.FONAT_VERIFY_E2E_EXT || path.join(ROOT, "extension");
const manifest = JSON.parse(fs.readFileSync(path.join(EXT, "manifest.json"), "utf8"));
const EXT_ID = (() => {
  const der = Buffer.from(manifest.key, "base64");
  const hex = require("crypto").createHash("sha256").update(der).digest("hex").slice(0, 32);
  return [...hex].map((c) => String.fromCharCode(97 + parseInt(c, 16))).join("");
})();
function assert(c, m) { if (!c) throw new Error("HIBA: " + m); }

(async () => {
  const server = http.createServer((req, res) => {
    if (req.url === "/blocked") { res.writeHead(403); res.end("tiltva"); return; }
    res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
    res.end(req.url === "/source" ? "<p>A hidat 1849. november 20-án adták át a forgalomnak.</p>" : "<p>Semmi.</p>");
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const userData = fs.mkdtempSync(path.join(os.tmpdir(), "fonat-verify-web-e2e-"));
  fs.mkdirSync(path.join(userData, "NativeMessagingHosts"));
  const hostManifest = process.env.FONAT_VERIFY_E2E_HOST_MANIFEST
    ? fs.readFileSync(process.env.FONAT_VERIFY_E2E_HOST_MANIFEST, "utf8")
    : JSON.stringify({ name: "com.fonat.verify.web", description: "e2e", type: "stdio", path: path.join(ROOT, "helper", "fonat-verify-web-host"),
      allowed_origins: [`chrome-extension://${EXT_ID}/`] });
  fs.writeFileSync(path.join(userData, "NativeMessagingHosts", "com.fonat.verify.web.json"), hostManifest);
  console.log("bővítmény:", EXT, "| host:", JSON.parse(hostManifest).path);
  const claim = (text, verdict, url, quote) => ({ claim: text, claim_original: text, timestamp_seconds: null, verdict, explanation: "x",
    limitations: [], evidence: url ? [{ title: "Tesztforrás", url, quote, source_type: "secondary", published_at: null, relationship: "supports" }] : [] });
  const env = { ...process.env, FONAT_VERIFY_FAKE_PROVIDER: "1", FONAT_VERIFY_ALLOW_PRIVATE: "1", FONAT_VERIFY_RUNS: path.join(userData, "runs"),
    FONAT_VERIFY_FAKE_RESPONSE: JSON.stringify({ claims: [
      claim("A Lánchidat 1849-ben adták át.", "supported", `${base}/source`, "A hidat 1849. november 20-án adták át a forgalomnak."),
      claim("A Balaton a világ legmélyebb tava.", "contradicted", `${base}/nincs`, "Ez a mondat nincs az oldalon."),
      claim("A Bajkál a világ legmélyebb tava.", "supported", "https://forras.example/bajkal", "A Bajkál a legmélyebb tó."),
      claim("A videóban elhangzott állítás.", "unverifiable", "https://www.youtube.com/watch?v=jNQXAC9IVRw", "Ez egy videóból származó mondat.") ] }),
    FONAT_VERIFY_FAKE_ANALYSIS: JSON.stringify({ summary: "Ismeretterjesztő szöveg.", content_type: "educational", purpose: "tájékoztatás", risk: "low",
      assessment: "Rendben.", techniques: [], missing_context: [], interests: [], strengths: ["Konkrét dátum."], to_check: [], limitations: [] }) };
  const ctx = await chromium.launchPersistentContext(userData, { executablePath: EXECUTABLE, headless: true, env,
    args: [`--disable-extensions-except=${EXT}`, `--load-extension=${EXT}`], viewport: { width: 1200, height: 900 } });
  try {
    if (!ctx.serviceWorkers().length) await ctx.waitForEvent("serviceworker", { timeout: 15000 });
    const panel = await ctx.newPage();
    await panel.setViewportSize({ width: 420, height: 1400 });
    await panel.goto(`chrome-extension://${EXT_ID}/sidepanel.html`);
    await panel.evaluate(() => chrome.storage.sync.set({ lang: "hu", task: "both", mode: "quick" }));
    await panel.reload();
    await panel.waitForFunction(() => /Using ChatGPT plan/.test(document.getElementById("chatgptState").textContent), null, { timeout: 15000 });
    const before = await panel.evaluate(() => ({ login: document.getElementById("chatgptLogin").hidden, verifyLabel: document.getElementById("verify").textContent,
      noContentScript: !chrome.runtime.getManifest().content_scripts, perms: chrome.runtime.getManifest().permissions }));
    assert(before.login && before.verifyLabel === "Ellenőrzés + elemzés", "bejelentkezett állapot és feladatfelirat");
    assert(before.noContentScript && !before.perms.includes("tabCapture") && !before.perms.includes("tabs"), "minimális engedélyek");
    // első használati tájékoztató: elfogadás előtt semmi nem megy ki, utána a megkezdett ellenőrzés elindul
    const consent0 = await panel.evaluate(() => ({ shown: !document.getElementById("consent").hidden,
      title: document.getElementById("consentTitle").textContent, data: document.querySelector("#consent ul").textContent }));
    assert(consent0.shown && /ChatGPT-előfizetésedet/.test(consent0.title) && /store: false/.test(consent0.data) && /30 nap/.test(consent0.data), "tájékoztató: " + JSON.stringify(consent0));
    const okBtn = await panel.evaluate(() => { const b = document.getElementById("consentOk"), c = getComputedStyle(b); return [c.color, c.backgroundColor, b.textContent]; });
    assert(okBtn[0] !== okBtn[1] && okBtn[2] === "Rendben", "a tájékoztató gombja látható legyen: " + okBtn.join(" / "));
    await panel.setViewportSize({ width: 420, height: 760 });
    await panel.screenshot({ path: SHOT.replace(/\.png$/, "-consent.png") });
    await panel.setViewportSize({ width: 420, height: 1400 });
    await panel.fill("#text", "A Lánchidat 1849-ben adták át. A Balaton a világ legmélyebb tava.");
    await panel.evaluate(() => runVerify());   // a jobb gombos menü útja is ezt hívja; az ablak a gombot is lefedi
    await panel.waitForTimeout(800);
    const blocked = await panel.evaluate(() => ({ results: !document.getElementById("results").hidden, running: state.running, shown: !document.getElementById("consent").hidden }));
    assert(!blocked.results && !blocked.running && blocked.shown, "elfogadás előtt nem indulhat ellenőrzés: " + JSON.stringify(blocked));
    await panel.click("#consentOk");
    await panel.waitForSelector("#results:not([hidden])", { timeout: 30000 });
    const accepted = await panel.evaluate(async () => ({ hidden: document.getElementById("consent").hidden, v: (await chrome.storage.local.get("consentVersion")).consentVersion }));
    assert(accepted.hidden && accepted.v === 1, "a tájékoztató elfogadása tartós: " + JSON.stringify(accepted));
    const r = await panel.evaluate(() => ({ claims: document.querySelectorAll(".claim").length, analysis: !document.getElementById("analysis").hidden,
      error: document.getElementById("errorText").textContent, share: shareText(state.result), md: toMarkdown(state.result) }));
    console.log(r.share);
    assert(r.claims === 4 && r.analysis && !r.error, "négy állítás és elemzés kell: " + JSON.stringify({ c: r.claims, a: r.analysis, e: r.error }));
    const video = await panel.evaluate(() => [...document.querySelectorAll(".source")].map((x) => x.textContent).find((x) => /youtube\.com/.test(x)) || "");
    assert(/Videóplatform-oldal/.test(video), "videós forrás magyarázata: " + video.slice(0, 200));
    const rc = await panel.evaluate(() => ({ hidden: document.getElementById("recheckBox").hidden, btn: document.getElementById("recheckBtn").textContent,
      note: [...document.querySelectorAll(".source .muted.small")].map((x) => x.textContent).find((x) => /nem volt elérhető/.test(x)) || "",
      optional: chrome.runtime.getManifest().optional_permissions }));
    assert(!rc.hidden && rc.btn === "Ellenőrzés a böngészőmben (1)" && rc.note && rc.optional.includes("scripting"), "újraellenőrző doboz az elérhetetlen forráshoz: " + JSON.stringify(rc));
    assert(r.share.includes("✔ Alátámasztott: A Lánchidat 1849-ben adták át.") && r.share.includes("/source"), "igazolt forrás a megosztásban");
    assert(!r.share.includes("/nincs") && r.share.includes("a FONAT nem talált igazolt forrást"), "nem igazolt forrás nem kerülhet a megosztásba");
    assert(r.share.includes("Ellenőrizd te is, mielőtt megosztod: FONAT Verify.") && r.md.includes("Ellenőrizd te is, mielőtt megosztod"), "saját zárósor");
    assert(r.share.includes("nem a FONAT") && r.md.includes("nem a FONAT"), "a szerepek szétválasztása a megosztásban: a minősítés a modellé");
    const btn = await panel.evaluate(() => { const s = getComputedStyle(document.getElementById("shareBtn")); return [s.color, s.backgroundColor]; });
    assert(btn[0] !== btn[1], "a Megosztás gomb felirata látszódjon (szín ≠ háttér): " + btn.join(" / "));
    // futásnapló: számláló, törlés, kikapcsolás
    await panel.click("#settingsToggle");
    await panel.waitForFunction(() => /1 ellenőrzés/.test(document.getElementById("runlogInfo").textContent), null, { timeout: 10000 });
    await panel.click("#runlogClear");
    await panel.waitForFunction(() => /törölve/.test(document.getElementById("runlogInfo").textContent), null, { timeout: 10000 });
    await panel.uncheck("#keepLog");
    await panel.click("#verify");
    await panel.waitForFunction(() => !state.running && !document.getElementById("results").hidden, null, { timeout: 30000 });
    await panel.click("#settingsToggle"); await panel.click("#settingsToggle");
    await panel.waitForFunction(() => /^0 ellenőrzés/.test(document.getElementById("runlogInfo").textContent), null, { timeout: 10000 });
    await panel.click("#settingsToggle");
    await panel.screenshot({ path: SHOT, fullPage: true });
    console.log("képernyőkép:", SHOT, "\nOK");
  } finally {
    await ctx.close(); server.close(); fs.rmSync(userData, { recursive: true, force: true });
  }
})().catch((e) => { console.error(e.message); process.exit(1); });
