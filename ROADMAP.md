# Personal roadmap

Approved: automatic chain list; per-chain club and credit membership; data-feed credit offers plus manual benefits; unverified stacking separate; percent/fixed/minimum; minimal UI changes; manual upstream sync with regression tests.

- [x] Separate personal eligibility and benefit module, persisted via original per-user JSON preferences.
- [x] Per-chain regular clubs, legacy global fallback, settings UI.
- [x] Credit card flag, chain-specific explicit ClubId mapping, candidate listing from stored feeds, original terms validation retained.
- [x] Manual general percent/fixed benefit with minimum, cap, channel, expiration.
- [x] Verified ordered uncapped product/percentage pair and separately labelled possible combinations; explicit no-stack blocks.
- [x] Single-store basket totals and ranking, tested on synthetic DB; route split with product deals retained.
- [x] API validation, cache key update, regression tests, installation and Git docs.
- [ ] Verify real credit-ID mappings from multiple chains; support feed eligibility phrases conservatively as evidence permits.
- [ ] General basket threshold-aware split optimisation (currently disabled with active general credit rules to avoid incorrect ranking).
- [ ] Generalised stacking including bundles, limited quantities, choosing alternatives where a no-stack benefit beats automatic offers, multiple explicitly combinable general benefits, exclusions and consumption tracking.
- [ ] Personalise public search/deal cards using full per-chain promotion metadata; keep historical shelf series separate.
- [ ] Browser acceptance test, Windows install test, live data and receipt validation, merge on top of latest upstream.

No user memberships, credit numbers, location or shopping data are embedded.

## v0.2 public source refresh

- [x] Fetch fixed official public sources, extract supported offer text, cache results atomically with freshness/error state, refresh daily in local runner.
- [x] Settings source status and manual refresh; source-backed informational offers in basket details, never silently deducted.
- [x] Recognise explicit matching card name in supported transparency-feed descriptions without a manual ID; retain terms checks.
- [x] Offline parsing, freshness and integration tests.
- [ ] Live validation from user's Windows installation; expand parsers to further sources and store-specific offer pages.
- [ ] Verified item eligibility from authoritative barcode lists and full terms; automatic application of independently validated website discounts (current website offers are advisory only).
- [ ] Personal product selections, single-use benefit tracking, more card variants and full cross-promotion optimisation.
