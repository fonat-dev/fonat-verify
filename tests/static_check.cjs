// FONAT Verify (áruházi változat) – statikus kiadási ellenőrzés a bővítménycsomagra (böngésző nélkül).
// 1) minden használt szövegkulcs megvan mindkét nyelvben; 2) a segédprogram minden hibakódjának van fordítása;
// 3) nincs privát funkcióra/belső végpontra/kulcsra utaló szöveg a csomagban; 4) a manifest engedélykörét rögzítjük.
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.resolve(__dirname, "..");
const EXT = path.join(ROOT, "extension");
const read = (f) => fs.readFileSync(path.join(EXT, f), "utf8");
const fails = [];
const check = (ok, msg) => { if (!ok) fails.push(msg); };

const ctx = {};
vm.createContext(ctx);
vm.runInContext(read("i18n.js") + "\nthis.S = STRINGS;", ctx);
const S = ctx.S;
check(JSON.stringify(Object.keys(S.hu).sort()) === JSON.stringify(Object.keys(S.en).sort()), "a hu és en kulcsok eltérnek");

const code = ["sidepanel.js", "background.js", "browsercheck.js"].map(read).join("\n");
const html = read("sidepanel.html");
const literal = [...code.matchAll(/\bt\(\s*(?:state\.lang|L|lang)\s*,\s*"([A-Za-z0-9_]+)"/g)].map((m) => m[1]);
const attrs = [...html.matchAll(/data-i18n(?:-placeholder|-title|-aria)?="([A-Za-z0-9_]+)"/g)].map((m) => m[1]);
for (const k of new Set([...literal, ...attrs])) check(k in S.hu && k in S.en, `hiányzó szövegkulcs: ${k}`);

// a segédprogram hibakódjai (code="…" / "code": "…" / InputError(…, "…")) → err_<kód>
const helper = path.join(ROOT, "helper", "fonat_verify");
const py = fs.readdirSync(helper).filter((f) => f.endsWith(".py")).map((f) => fs.readFileSync(path.join(helper, f), "utf8")).join("\n");
const codes = new Set([
  ...[...py.matchAll(/code\s*=\s*"([a-z_]+)"/g)].map((m) => m[1]),
  ...[...py.matchAll(/"code":\s*"([a-z_]+)"/g)].map((m) => m[1]),
  ...[...py.matchAll(/InputError\([^)]*,\s*"([a-z_]+)"\)/g)].map((m) => m[1]),
  ...[...py.matchAll(/: "(usage_limit|not_eligible|unsupported_capability)"/g)].map((m) => m[1]),
  "invalid_request", "openai_error", "provider_error",
]);
for (const c of codes) check(`err_${c}` in S.hu && `err_${c}` in S.en, `hibakódnak nincs fordítása: ${c}`);

// a csomag minden fájljában: privát funkció, belső végpont, kulcsminta, személyes adat
// általános minták itt; a belső gép- és tartományneveket egy nem publikus fájl adja (FONAT_PRIVATE_PATTERNS), ha létezik
const GENERIC = "groq|youtube|youtu\\.be|yt-dlp|ytdlp|transcri|facebook|gsk_|sk-[A-Za-z0-9]{10}|claude|codex";
const PRIV_FILE = process.env.FONAT_PRIVATE_PATTERNS || "";
const PRIV = PRIV_FILE && fs.existsSync(PRIV_FILE) ? fs.readFileSync(PRIV_FILE, "utf8").trim() : "";
const FORBIDDEN = new RegExp(PRIV ? `${GENERIC}|${PRIV}` : GENERIC, "i");
const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).flatMap((e) => e.isDirectory() ? walk(path.join(d, e.name)) : [path.join(d, e.name)]);
for (const f of walk(EXT).filter((f) => /\.(js|html|css|json)$/.test(f))) {
  const text = fs.readFileSync(f, "utf8");
  const m = text.match(FORBIDDEN);
  check(!m, `tiltott kifejezés (${m && m[0]}) itt: ${path.relative(ROOT, f)}`);
}

// manifest: pontos engedélykör, nincs tartalomszkript és távoli kód
const man = JSON.parse(read("manifest.json"));
check(typeof man.description === "string" && man.description.length > 0 && man.description.length <= 132, "manifest description: 1–132 karakter kell");
check(man.manifest_version === 3, "MV3 kell");
check(JSON.stringify(man.permissions.slice().sort()) === JSON.stringify(["activeTab", "contextMenus", "nativeMessaging", "sidePanel", "storage"]), "engedélykör: " + man.permissions);
check(JSON.stringify(man.optional_permissions) === JSON.stringify(["scripting"]), "opcionális engedély csak scripting");
check(!man.host_permissions && !man.content_scripts && !man.web_accessible_resources, "nincs telepítéskori host-engedély/tartalomszkript");
check(!/\beval\(|new Function|importScripts|innerHTML|insertAdjacentHTML|document\.write/.test(code), "tiltott DOM/kódfuttatás");
check(!/<script[^>]+src="https?:/i.test(html), "távoli szkript");

if (fails.length) { console.error("HIBA:\n- " + fails.join("\n- ")); process.exit(1); }
console.log(`statikus ellenőrzés OK (${Object.keys(S.hu).length} kulcs/nyelv, ${codes.size} hibakód, ${walk(EXT).length} fájl)`);
