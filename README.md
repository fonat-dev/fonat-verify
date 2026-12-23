# FONAT Verify

Check the claims in text you select, with your own ChatGPT plan. FONAT then re-fetches every cited source itself and checks that the quoted sentence is really there. **Only quote-matched sources count as verified.**

*Own your tools. Bring your own AI. Stay in control.*

## Install
- **Microsoft Edge:** [Microsoft Edge Add-ons](https://microsoftedge.microsoft.com/addons/detail/lbhokdiipinabmpmijcekndoddfdmmpf)
- **Chrome and Brave:** the Chrome Web Store version is in review. Until then, see [Install from source](#install-from-source).
- **The helper app** (needed in every browser): https://verify.fonat.dev/download/

## What it does
- **Fact-check:** lists the checkable claims in the selected text and asks the model to find sources.
- **Analysis:** genre, apparent purpose, risk of being misled, and persuasion techniques with verbatim quotes, which FONAT also checks against the input.
- **Source check:** the local helper downloads every cited page or PDF (no third-party libraries) and looks for the quote: `found`, `partial` or `not_found`. Video platforms are never downloaded automatically. If a site blocks automated download, you can re-check it in your own browser with one click, only after you allow that site.
- **Share:** copies a short summary with verified sources only. Nothing is ever posted for you.

## How it works
- A Chrome extension (Manifest V3, side panel, no content scripts) and a small local helper (Python standard library) connected by Chrome Native Messaging.
- The model runs on **your own ChatGPT plan** via OpenAI's "Sign in with ChatGPT". There is no API key, no FONAT account and no FONAT server. Sign-in tokens stay in a file on your computer that only your user account can read.
- A one-time notice explains the data flow before anything is sent. See [PRIVACY.md](PRIVACY.md).

## Requirements
macOS, Windows 10/11 (64-bit) or Linux; Google Chrome 116+ (Microsoft Edge and Brave also work); a ChatGPT Plus or Pro plan. On macOS and Linux the helper uses Python 3.9+; the Windows package is a standalone executable built with PyInstaller. Ready-made packages: https://verify.fonat.dev/download/

## Install from source
1. Register the helper: macOS `helper/install_host.sh` (or `installer/install.command`), Linux `installer/linux/install.sh`, Windows `python helper/win_main.py --install` from a build made with `tools/build_windows_helper.py`. Snap and Flatpak browsers on Linux cannot start the helper.
2. Chrome → `chrome://extensions` → Developer mode → "Load unpacked" → `extension/`.
3. Open the FONAT Verify side panel → "Continue with ChatGPT".

## Tests
`./test.sh` runs the helper unit tests (Python 3.9+), a static package check and, if Playwright and Chrome for Testing are available (`FONAT_VERIFY_PLAYWRIGHT`, `FONAT_VERIFY_CHROME`), a browser test with a fake model provider. No network or ChatGPT account is needed for the tests.

## Scope of this repository
This repository contains the open-source client: the browser extension, the local helper and the basic source-checking logic. FONAT's hosted services (cloud processing, video processing, bulk and scheduled re-checks, team features, central reports and storage) are not part of it.

## Limitations
AI-based analysis can be wrong, and a found quote shows only that the sentence is on the page, not that the page is right. Open the sources and judge for yourself.

## Licence
Apache License 2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE). The FONAT name and logo are not licensed under it, see [TRADEMARKS.md](TRADEMARKS.md).

## Security
See [SECURITY.md](SECURITY.md).
