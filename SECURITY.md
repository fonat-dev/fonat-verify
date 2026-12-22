# Security

Please report vulnerabilities privately to hello@fonat.dev, not in public issues. We aim to reply within 7 days.

In scope: the extension, the local helper (Native Messaging host, source fetcher, Sign in with ChatGPT handling) and the installer scripts.

Design notes: the helper only accepts messages from the listed extension IDs (`installer/extension-ids.txt`); it fetches only public http(s) addresses, pins the resolved IP against DNS rebinding, limits redirects, size and time, and never downloads video platform pages. Sign-in tokens are stored with file mode 0600 outside the browser.
