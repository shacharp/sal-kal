# Changelog — Personal v0.1

Base: upstream `535ad8066bab121d32e7389c90fcdc33c8641fc4` (archive uploaded by user).

Added `app/personal.py` and `app/static/personal.js`; small integrations in engine, server, HTML, CSS, frontend JS; no database schema changes. No new dependencies. Existing indexer filters and trust checks retained. New profile uses explicit chain IDs and never assumes nonstandard IDs are credit-card IDs. Personal benefits stored in existing per-user preferences. No user data included.

Tested locally with synthetic DB or unit tests: `test_personal.py`, `test_compare.py` (extended with personal integration), `test_deal_terms.py`, `test_promo_parse.py`, `test_commute.py`, `test_accounts.py`, `test_server.py`. JavaScript syntax check via Node. No live price access or Windows install test. See ROADMAP and README for limitations.

## v0.2

- Public sources module, daily refresh and manual refresh endpoint, local-only refresh; fixed HTTPS origins, bounded response and timeout, fail closed, no credentials.
- Source-aware informational offers in settings and basket details, no automatic website deduction; conflict flag for historical Cal terms.
- Explicit card-name eligibility in the price feed for supported chains; no inferred chain-wide ClubId mapping.
- Passed nine Python scripts: test_credit_sources, test_personal, test_compare, test_deal_terms, test_promo_parse, test_commute, test_accounts, test_server, test_local. JavaScript syntax checked. Tests use synthetic fixtures; live network, browser and Windows acceptance not verified.
