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


## RC13 — mass-based candidate quantities

In the one-item-at-a-time import editor, choose group matching, then **משקל כולל (אריזות בגדלים שונים)**. Enter the desired total kg, approve candidates, and review the actual quantity displayed for each candidate. For common generic ground beef with an explicit mass and no count, this mode is suggested by default. If known pack weights differ when candidates are selected, the editor suggests mass mode (using the parsed mass, or the first known pack size times the requested count); confirm or change the target. You can explicitly return to the same-count mode. Existing carts retain their old interpretation; re-import/replace an existing requirement to convert it to mass mode.

Pack weights are inferred only from explicit catalog mass metadata. Unknown pack weights must be supplied by the shopper; the editor does not guess from product names, liters or unit counts. A weighed product is purchased in the target kg. A packaged product uses `ceil(target_grams / pack_grams)`, or an explicitly entered whole pack count that covers the target. Excess mass is shown before approval; deselect unacceptable alternatives. The engine uses actual units for pack prices, supported quantity promotions and the applicable benefit logic, and reports selected product, purchased quantity and excess weight. The calculation remains line-level, not a global optimization or a stock guarantee. Chain-specific/weighed group estimates remain separate from confirmed totals.

The local user DB adds a nullable `candidate_plan` column; old groups and products are preserved. In mass mode, cart `qty` represents target kg; `candidate_plan` is keyed by candidate key, with `grams` per pack (0 = weighed) and optional `packs` override. The API validates exact candidate coverage, pack counts, target precision, and catalog selling units before saving or comparing. Changing the target kg directly in the cart requires confirmation and recalculates counts, discarding manual overrides. Browser memory retains approved alternatives, confirmed pack weights and target mass per parsed shopping count, not fixed override counts; a new import recomputes counts and flags excess for review. Memory remains browser-profile-specific. The full per-candidate editor remains in import. Volume/pack-count equivalence, combination of multiple different SKUs to fulfill one requirement, and global promotion optimization are not implemented.

Run the parser, candidate group, local HTTP API and browser tests above. RC13 tests include differing pack sizes, mixed weight/pack candidates, overage, unknown size, quantity-dependent promotions, invalid quantity rejection, cart persistence and remembered plans. Synthetic data only; validate the real Windows installation and catalog separately.

## RC13.1 — resumable import draft

The importer automatically stores a single unfinished draft in the current browser profile's localStorage, independently of the optional remembered matches. The draft includes the pasted text, row inclusion, searches and candidate selections, approval state, quantity/weight edits, manual package overrides, current editor, and import options. Closing the dialog (including Escape/backdrop), or reopening the app using the same browser profile and origin, resumes the draft rather than creating a new import. The entry button indicates that a draft exists. Interrupted automatic searches resume; interrupted manual searches can be retried without losing approved group selections. If the active cart differs, explicit confirmation is required to transfer the draft and merge/replacement options are reset.

Only successful cart API completion or explicit confirmed deletion clears the draft. A failed save retains it. Closing is disabled while a save is in flight; if the connection fails after the server has already committed, verify the cart before retrying. Deleting a draft does not delete the independently remembered approved matches. Returning to the pasted text and reparsing requires confirmation if edits already exist.

Unlike the long-term matching memory, this temporary draft contains the full pasted shopping list. It remains local, is not sent to any new endpoint, and is not written to the repository or server database. Clearing browser site data, switching browser profiles/origins, or browser storage limits can prevent recovery. Storage failures are explicitly displayed; the current page retains an in-memory copy when possible. Only one draft is supported; concurrent tabs are not synchronized. Tests exercise close/reopen, fresh-page restoration of serialized browser storage, deletion and save failure/success with a synthetic catalog and storage adapter. Real Windows browser persistence remains an acceptance check.

### RC13.3 — branch comparison consistency

In local in-store mode with a selected shopping area, `/api/compare` also returns
`all_branches`: the complete eligible physical branch inventory, with branch-specific
lines, coverage, and a reason when no comparable price exists. The original ranked
`chains` and `branches` response fields remain available for history and split plans.
The all-branches list is grouped into complete confirmed, complete estimated,
partial, and unavailable baskets. Partial totals are not ranked against full baskets;
missing price data does not establish stock availability. Selecting a branch updates
its price tag, product rows, and map selection; the cheapest badge remains independent.
Only branches with valid area membership are included (a polygon still requires an
exact or manually corrected location). The default local map radius is 15 km when
no radius is set. The new full branch inventory is local-only and requires a selected
starting point; delivery ranking is separate.

Regression: `python tests/test_shopping_area.py` and
`SAL_TEST_CHROMIUM=/usr/bin/chromium python tests/test_branch_comparison_browser.py`.
The browser test uses actual renderers and simulated branch/map data; live map
routing and the installed Windows application require acceptance testing.
