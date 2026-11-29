# RC11 — local shopping-list import

From the basket (including an empty basket), open **ייבוא רשימת קניות**. Paste only the active shopping list copied from Google Docs, Keep, or another text source. Category headers of the form `@@@...@@@`, including Markdown bullet/bold formatting, are ignored as products. Explicit checked-list markers are initially excluded. Plain text does not reliably preserve Keep's checked status; the importer deliberately does not infer a backlog from repeated categories.

The parser extracts explicit counts (`x2`, `× 2`, `3` before a product), common weights/volumes, and some package counts. It keeps the source line, category, and warnings visible, including ambiguous dimensions, alternatives, conditional purchases and negative requirements. Search uses the existing local `/api/search` endpoint; select a catalog product, edit quantities, or change the query and search again. The search results are candidates, not proof that all product requirements match. For packaged items, the extracted mass, volume and pack count are attributes to check against the selected product, not purchase quantities. For weighed goods, a mass can become kg; a unit count requires an editable grams-per-unit estimate. All selected rows must be matched and valid before saving. The save button remains clickable to explain blockers; the readiness panel lists the source line and exact reason, with links to the affected rows. You may explicitly exclude all invalid rows if at least one valid row remains. Unselect unwanted or unmatched rows; partial import requires explicit confirmation.

By default, add to the current basket. Replacement and merging duplicate keys require explicit opt-in. A single existing cart API write saves the result; the existing compare pipeline runs afterward. No new dependency, Google account access, background refresh, external LLM, or new external endpoint. Existing on-demand photos/routing may operate normally after a basket is saved. Optional remembered matches are stored in browser localStorage, capped at 200 approved individual text lines and catalog keys, not the full pasted list. Clear them from the import dialog. Unselected text is not added to the cart. Alternatives and conditional purchases require manual selection; automatic per-store alternative optimization is not implemented. Use the same browser profile to reuse remembered matches.

## Tests

Run from the source repository:

```sh
node tests/test_shopping_import.js
node tests/test_produce_quantity.js
python tests/test_shopping_import_api.py
python tests/test_shopping_import_browser.py
```

The browser test uses the real dialog with a mocked API and synthetic data; the API test uses real ASGI routes and synthetic SQLite data. Playwright is only needed for the browser test (use `SAL_TEST_CHROMIUM` to select a system Chromium executable if necessary). No personal shopping list is committed. Full Windows end-to-end acceptance with the installed app and actual catalog is still required.

## RC12 — shopper-approved candidate groups (initial implementation)

An imported row can be a specific product or a requirement with up to 20 explicitly approved candidate product keys. Clear common unbranded requests and explicit alternatives suggest group mode; the user can always switch modes. The search can show distinct chain codes that ordinary search groups by name. Search results are not proof of equivalence: check brand, package size, type, and constraints against the original text, then approve the group. Quantities are shared across its candidates (no automatic package-size conversion). Optional remembered groups are restored for the same source line when found; reconfirm the group, and check the notice if candidates are missing from the current search.

A comparison selects the lowest confirmed line cost among approved global-barcode candidates per branch using the existing promotion logic. Chain-specific/weighted groups are estimates, separately from confirmed prices. No unapproved product is substituted. The selected name is shown in the cart and comparison details. This is a line-level choice, not globally optimal joint basket/promotion optimization. Cart-level benefits are evaluated after candidate selection and remain subject to existing validation. Overlapping candidate groups/individual products are rejected; no double-counting. The candidate list is saved in the local user database (`candidate_keys` nullable column). Old cart rows remain compatible. No additional external dependencies or endpoints.

Limitations: no automatic semantic discovery of all equivalent SKUs or automatic expansion after catalog updates; no guaranteed stock; no quantity conversion between differently sized packages. No independent manual group editor outside the importer yet. Group history and split recommendations are disabled where the existing logic would misrepresent representative barcodes. Use import to create or replace a requirement. Browser matching memory remains local to the current browser profile. Tests use synthetic catalogues, not the user's real catalogue. Run `python tests/test_candidate_groups.py`, `node tests/test_shopping_import.js`, `python tests/test_shopping_import_api.py`, and `SAL_TEST_CHROMIUM=/usr/bin/chromium python tests/test_shopping_import_browser.py`.
