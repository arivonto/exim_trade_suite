# EXIM Trade Suite 20.0.0.1.20 verification

**Final release technical checkpoint, 22 December 2026.** GitHub branch 20.0 release does not imply an Odoo Apps scan or approval.

- Final release runtime archive: **111 tests, 0 failures and 0 errors** on clean Odoo 20 Community. The distributed archive differs only in the Pack README, built-in documentation and generated listing HTML (no changed runtime bytes, manifest or assets). Static revalidation confirms all 293 files, asset references and all 26 add-ons. Desktop and mobile listing checks loaded all 19 actual gallery images.
- Baseline .19: isolated Odoo 20 Community fresh install 105 tests, 0 failures and 0 errors.
- Corrected .20 R1: isolated fresh install 106 tests, 0 failures and 0 errors. R3 re-enabled five legacy workspace regressions (7 focused tests, 0 failures and 0 errors), hardened the target-price display and documented fixed assessment bases.
- .13 to .20 R3: Pack-only upgrade failed due to a schema update in an existing dependency; explicit upgrade of all 20 previously installed add-ons passed with all 26 module versions matching. G16 focused regression tests on upgraded DB: 3 tests, 0 failures and 0 errors.
- 720 deterministic independent costing scenarios, plus nine term-specific expected allocations. CIF, EXW, FCA and DDP corrected candidate browser, mandatory assessment-base checks, upward target rounding and mobile viewport passed.
- Public demo earlier build: 36 role-specific menu entries, Operations mobile and Buyer desktop/mobile scoped PDF and logout checked using fictional data.
- Final listing assets are actual Odoo screenshots and the approved brand icon. Root and Pack README and description images mirror each other. No demo-only guard, production data, demo login provisioning or external executable code in the Pack.
- Installation scope: self-hosted Odoo 20 Community; modeled calculations require reviewed source assumptions. No automatic statutory filings, live FX or GPS tracking. Not an exhaustive guarantee of error-free operation. See README for supported customer upgrade path.

## Historical QA records (previous candidates)

# QA preflight candidate

Odoo Apps Store is on hold. This branch is not the released 20.0 branch and must not be registered for scanning without separate approval.

- Odoo 20 Community clean install from the candidate: 52 tests, no reported failures or errors.
- Upgrade smoke: 7 tests, no reported failures or errors.
- Browser exercise: Sales and Purchasing downloaded the correct templates, validated then created drafts, and downloaded permitted summaries. Operations had no transfer action and was denied by the download endpoint.
- Previous release v20.0.0.1.3: 48 tests on a new isolated database; existing fictional demo navigation checked for Sales, Finance and Operations.
- This does not constitute Odoo's approval. Dedicated Buyer Portal identity and effective permissions on the deployment target warrant scrutiny before submitting.

## Listing RC3 (20.0.0.1.5)

The new listing follows the AIRIV Tax Indonesia directory pattern: a canonical add-on description, a 1200 × 630 banner, 128 px icon variants, and a byte-identical repository-root mirror. The front cover and the two existing workspace screenshots are module-local. Chrome loaded the listing and all three images at 1200 px and 390 px.

The expanded ZIP passed static validation for all 20 add-ons. Its delta from Data Transfer RC2 is confined to Pack documentation, listing images and description, and two manifest fields (version and gallery). This does not change the workflow, permissions, or dependency set. The repository-root mirror is not packaged.

RC3 clean-install runtime check: 52 tests passed, 0 failures and 0 errors, on an isolated Odoo 20 database.

## Listing RC4 (20.0.0.1.6)

The Pack README is the source of the generated `static/description/index.html`. Run `python3 scripts/render_store_listing.py exim_trade_suite_full --check` on a maintainer machine with `markdown-it-py` to verify synchronization. This renderer is not installed with the add-on.

The gallery contains the EXIM cover and six real captures from a fictional demo and isolated QA. Browser checks loaded all seven images on desktop and mobile. The RC4 ZIP passed static validation and matches the clean-tested RC3 runtime code and dependencies: only the Pack README, listing assets/HTML and the version/gallery manifest fields changed. No marketplace submission was performed.

## Listing RC5 (20.0.0.1.7)

The root README and Pack README are identical. The listing renderer uses the shared product documentation and omits the explicitly marked GitHub-only appendix. RC5 differs from RC4 only in the Pack README, generated HTML and manifest version. The ZIP passed static validation; runtime code, dependencies and all seven gallery images are unchanged.

## Listing RC6 (20.0.0.1.8)

Presentation reference: published AIRIV Tax Indonesia listing, checked on Odoo Apps. The EXIM description leads with workflow benefits, support scope and installation. The 1200 × 630 cover is typeset around a crop of an actual Export Margin Report screenshot, not generated imagery. The Import Desk capture shows an unsent fictional supplier RFQ in isolated QA. All six product screens use fictional records. No production customer data or credentials appear in the listing.

The root and Pack README match byte-for-byte; the HTML was regenerated and checked. Desktop and mobile Chrome loaded the cover and six screenshots. RC6 passed static validation, with the same functional code and dependencies as RC5. No Apps Store submission or release branch change was made.

## Listing RC7 (20.0.0.1.9)

Vendor metadata was checked against the Odoo Apps Vendor Guidelines. The Pack name, publisher, declared dependency set and LGPL-3 license are retained; summary, version, explicit free price and dedicated demo login are updated. The module-local gallery contains seven images. The generated English HTML uses only local images and no scripts or external links. The GitHub-only contact and source artwork are outside the store description.

The 128 px listing icon is rendered from the original SVG. The same mark is used on the cover; its embedded workspace screenshot remains a real Odoo capture. Visual checks verified the mark at 128 and 32 pixels. It is the store listing icon, not a rollout to the public demo or native App drawer. RC7 passed static bundle validation; there was no runtime code or dependency change. Marketplace scanner approval was not requested or verified.

## Branding RC8 (20.0.0.1.10)

The approved X mark is used as the Pack icon, the EXIM menu image and the workspace mark. The workspace sets its favicon while mounted and restores the previous one when leaving EXIM. A separate template sets the public demo's tab favicon before login; that demo-only template is not shipped to customers.

The workspace targeted upgrade test passed. Odoo stored the expected menu image, and Chrome verified the application icon, favicon and restoration when switching to native Purchase. The public EXIM login and Finance workspace were checked without changes to transactions. The refreshed cover uses a new real Finance screenshot from the fictional demo, showing the same approved icon. Static verification passed; relative to the runtime-tested package only the cover and margin image differ. No Odoo Apps submission or release branch change was made.

## Gallery RC9 (20.0.0.1.11)

All six screenshots were recaptured in Chrome with the approved X logo on the actual EXIM workspace. Public demo screens use fictional data; Import Desk and Data Transfer were captured in isolated QA. No transactions were modified. The public 20.0 GitHub branch received refreshed documentation and four screenshots from the public demo; its original tagged release and download were not rebuilt. Data Transfer appears only in QA. The QA ZIP still contains the RC8 runtime; only art, documentation and the Pack version have changed.

## Dependencies RC10 (20.0.0.1.12)

The Dependencies section is based on the manifest graph, not on the runtime installation log or unrelated automatically installed apps. The QA Pack declares 13 direct EXIM dependencies and installs 19 bundled supporting add-ons in total. The current tagged release declares 12 and includes 18 supporting add-ons. Runtime code, dependency declarations and gallery images are unchanged from RC9. RC10 passed static validation; only the README, generated HTML and version field changed.
