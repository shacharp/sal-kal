# Sal-Kal Personal — v0.3 security, stage 1

This is an incremental patch on Personal v0.2, not a completed security audit. It deliberately does not change `app/install/install.ps1` (preserves the user's Windows checksum fix).

## Implemented

- Local runner binds to IPv4 loopback unconditionally and disables Uvicorn proxy-header interpretation. Configuration reads/writes force LAN off; the settings endpoint refuses enabling LAN and setup UI disables its toggle.
- Local HTTP middleware checks actual socket peer, Host including bound port, Origin including scheme, and Fetch Metadata. Mutating requests require a same-origin Origin header. Forwarding headers are refused. Native API clients performing mutations must send the matching Origin header. This does not authenticate other programs running on the same machine.
- Local primary page CSP no longer permits Cloudflare scripts/frames or external avatar images. External OpenFreeMap map data is still allowed; other backend external requests have NOT been switched off yet. CSP is not network isolation.
- Price-file XML loader caps both archive size and decompressed output at 256 MiB per file, streams single-file ZIPs instead of reading the whole entry, refuses ambiguous ZIPs, and restores libxml2 normal parser limits (huge_tree=False) while keeping entity/DTD/network restrictions. Oversized or unusual legitimate feeds may fail; adjust only after reviewing real feed sizes. This is not a downloader disk quota or a sandbox.

## Verification in Linux test environment

Pass: tests/test_personal_security.py (new ASGI rejection, LAN config, CSP, plain/GZIP/ZIP and oversized file checks), tests/test_local.py, tests/test_security.py, tests/test_promo_parse.py, tests/test_stores_parse.py.

Known failure: tests/test_indexer.py line 343 (store_count assertion) fails identically on the unmodified v0.2 source and stage 1. Not diagnosed here; not a passing regression suite. Windows browser and actual running network behavior have not been verified. No dependency CVE or penetration-test result is claimed.

## Remaining work (required before claiming hardened runtime)

- Consent-based egress gates for address geocoding, location-based branch downloads, maps/tiles, routing, navigation links, benefit collection, images, optional account integrations, and local analytics; inventory all transitive scraper network connections. No personal data submission to external endpoints pending decisions. IP address, request time, network metadata, and potentially selected branch IDs are visible to remote services when contacted.
- Audit actual Windows environment and installed version set; resolve and hash-pin Windows-specific dependencies including transitive packages and browser build; review vulnerability databases, source authenticity, and update path. The repository's server-only Linux lockfile is not a Windows lockfile.
- Isolate downloader/parser and preferably whole application at OS/VM level with least privilege and no access to host files or credentials; restrict outbound network, disk/CPU/memory and process tree. A subprocess with the user's permissions is NOT a sandbox. Validate downloaded content, redirects, external resource limits, and browser behavior. Review all other XML and image parsers and all endpoints; test injection, SSRF, path traversal, data leakage and hostile feeds.
- Verify Windows firewall/loopback, no unwanted listeners, runtime traffic, no secret-bearing logs, and persistence settings. Do not enable LAN or use exact private address while privacy controls remain incomplete. For maximum containment stop the app until these steps are done or test inside a dedicated VM without shared folders/clipboard.

## Stage 2 (user-approved privacy policy, work in progress)

- Address picker keeps town, street and house number. In Personal mode it warns before lookup that the entered address may be sent to external mapping services and asks for an alternative starting point roughly 300 m away. No automatic geolocation or reverse GPS lookup. No automatic coordinate masking: the selected point is used unchanged. If a real address was saved in v0.2, replace it before enabling online refresh or routing; migration/confirmation enforcement is not yet implemented.
- Local mode disables cloud authentication and usage statistics collection (browser usage module replaced with no-op, server usage handlers disabled), forces autostart off, and constructs destination-only navigation links. External map tiles, price data, public benefit sources, and product images remain allowed. A provider may infer location from IP, tiles, branch IDs and/or the selected alternative address. Navigation apps may independently access device location under their own permissions.
- Product image requests have HTTPS host and redirect checks, byte and pixel budgets, format restrictions and barcode validation. Live image sources and all transitive downloader requests still need testing.
- Windows installer unchanged to preserve the already-tested user's checksum fix. No firewall rule applied or tested on the user's computer. No OS sandbox, Windows dependency lock/CVE review or complete penetration test. Keep current installation stopped until the remaining checks are complete.
- Stage 2 checks passed in Linux: test_personal_security.py (including manual address lookup with mocked service, GPS denial, autostart policy and no-op usage script), test_personal.py, test_credit_sources.py, test_compare.py, test_deal_terms.py, test_promo_parse.py, test_commute.py, test_geo.py, test_images.py, test_server.py, test_local.py, test_accounts.py, test_security.py, test_places.py; Python compilation and JavaScript syntax. These do not verify actual third-party traffic, Windows behavior or the visual browser UI. Earlier baseline Indexer failure remains unresolved.

## Release candidate: manual installation and Windows firewall

- Windows installer now registers shortcuts without starting the application. `SAL_KAL_REUSE_ENV=1` requires a local source directory and an existing installation and skips installer tool/Python/package downloads and upgrades. Existing installed packages are NOT thereby audited. The user's separate uv SHA256 parsing fix is not replaced by this patch.
- Optional `app/install/firewall-personal.ps1`, run once in elevated Windows PowerShell while the app is stopped, adds inbound block rules for this installation's Python executables on all profiles, excluding IPv4 loopback. It does not change the global firewall defaults or block outgoing connections or sandbox the downloader. Reapply after a Python update. `-Remove` reverses these rules. Windows execution and traffic behavior have not been tested in this environment. Never elevate the application itself.
- No-start registration tested with mocks on Linux; PowerShell scripts not executed here. The baseline Indexer failure remains. Dependency CVE review, complete third-party egress review, live Windows network verification and penetration tests remain outstanding. Keep the app stopped pending those checks; do not claim this is a complete security release.
