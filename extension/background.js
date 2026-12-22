// FONAT Verify (áruházi változat) – háttér: jobb gombos menü a kijelölésre, oldalpanel megnyitása, a szöveg átadása.
// Nincs minden oldalon futó szkript: a kijelölést a menü adja át, az oldal címét és címét az activeTab-engedély.

const MENU_ID = "fonat-verify-selection";
const MENU_TITLE = { hu: "Ellenőrzés a FONAT Verify-jal", en: "Verify with FONAT Verify" };

function uiLang() {
  return (chrome.i18n.getUILanguage() || "en").split("-")[0];
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: MENU_ID, title: MENU_TITLE[uiLang()] || MENU_TITLE.en, contexts: ["selection"] });
  chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => {});
});

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId !== MENU_ID || !tab || !info.selectionText) return;
  // A sidePanel.open() csak felhasználói műveletre hívható, ezért await nélkül, elsőként.
  chrome.sidePanel.open({ tabId: tab.id }).catch(() => {});
  chrome.storage.session.set({ pending: {
    text: info.selectionText.slice(0, 8000), url: info.pageUrl || tab.url || "", title: tab.title || "", ts: Date.now() } });
});
