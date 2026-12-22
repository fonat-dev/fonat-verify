# FONAT Verify – Privacy Policy

Last updated: 20 December 2026

Operator: Kovács Pál Tamás E.V. (sole proprietor), Koppány tanya 1, 4002 Debrecen, Hungary; registration number 54462427; tax number 68167338-1-29. FONAT Technologies is operated by this sole proprietorship.

Contact: privacy@fonat.dev

## What FONAT Verify does
FONAT Verify is a browser extension with a small local helper app. It checks the claims in text you select and, if you ask for it, analyses how the text tries to persuade. It uses your own ChatGPT plan through OpenAI's "Sign in with ChatGPT".

## What data is processed, and where it goes
| Data | When | Where it goes |
|---|---|---|
| The text you select or paste | Only when you start a check | To OpenAI, through your own ChatGPT account, with storage disabled (`store: false`). OpenAI's own terms and privacy policy apply to that processing. |
| The page title and address | Only if you turn on "Include page title and URL" | To OpenAI, with the text |
| Addresses of the sources the AI cites | During the check | Your computer downloads those pages directly to check the quotes. The websites see an ordinary request from your computer. |
| Pages you choose to "Check in my browser" | Only when you click that button, after you allow it for those websites | The extension opens the page in a background tab of your browser, reads its visible text on your computer to find the quote, and closes the tab. The text is not sent anywhere. |
| Sign-in tokens for your ChatGPT account | After you sign in | Stored only on your computer, in a file only your user account can read. Never in the browser and never sent to FONAT. |
| Run log (the text, the result, technical details) | After each check, unless you turn it off in ⚙ settings | Stored only on your computer (macOS: `~/Library/Application Support/FONAT Verify Web/runs/`; Windows: `%LOCALAPPDATA%\FONAT Verify Web\runs\`; Linux: `~/.local/share/FONAT Verify Web/runs/`), deleted automatically after 30 days. You can turn it off or delete it at any time with “Delete run log” in ⚙ settings. |
| Settings (task, mode, language, model, run log on/off) and whether you have seen the first-use notice | When you change them | Chrome's extension storage |
| Video platform links (YouTube, TikTok, Vimeo and similar) cited as sources | Never downloaded | FONAT does not fetch these pages automatically, because those platforms' terms do not allow automated access; they are shown as “not checked”. |

## Before the first check
After you sign in, FONAT Verify shows a one-time notice (“You're using your ChatGPT plan”) that explains the data flow above. Nothing is sent to OpenAI until you confirm it.

## What FONAT does not do
- FONAT runs no server for this extension and receives none of your data.
- No analytics, no advertising identifiers, no tracking.
- No selling or sharing of data with third parties.
- "Check in my browser" opens a page with your own browser session, only after you click it and allow it for that website; it does not get around logins or paywalls, and it is not offered for pages that require a login, payment or are legally blocked (HTTP 401/402/407/451).
- FONAT Verify never posts anything for you. "Share" only copies text to your clipboard when you click it.

## Your choices
- Sign out in the side panel. This removes the tokens from your computer and asks OpenAI to revoke them. You can also manage or remove the app's access in your ChatGPT settings.
- Uninstall the extension and run the helper's uninstall script. Delete the folder above to remove the run log.

## Chrome Web Store User Data Policy
The use of information received from Google APIs will adhere to the Chrome Web Store User Data Policy, including the Limited Use requirements.

## Children
FONAT Verify is not directed at children under 18.

## Changes
We will update this page if the data flow changes, before the change takes effect.
