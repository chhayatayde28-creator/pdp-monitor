# BeastLife product page monitor

Every 12 hours (9 AM and 9 PM IST) this opens every product page on beastlife.in three times — as a desktop browser (1440 px), as Chrome on an Android phone (Pixel 7), and as Safari on an iPhone (iPhone 15, using WebKit, the engine every iOS browser runs on) — and checks:

| # | Section | What counts as a problem |
|---|---|---|
| 1 | Listing images (gallery + thumbnails) | image 404s / doesn't render / not an image / gallery empty |
| 2 | Flavour swatches + weight options | link 404s or redirects off the product, swatch image broken, nothing selected, two options → same page, option opens a page where a *different* option is selected, option's page doesn't link back |
| 3 | Key benefits | section missing on that device, fewer than 4 benefits, icon broken |
| 4 | Lab reports | section missing, any of Lab Report / FSSAI / USFDA / HACCP / View All missing, link doesn't open |
| 5 | A+ content | the image that device actually shows (desktop and mobile use different files) is broken, or no A+ shown |
| + | Everything else on the page | any other image that failed to load, any other link that 404s |

Each run emails you an Excel sheet with four tabs — **Summary** (counts by section × Desktop / Android / iOS), **All issues** (filterable, with clickable links to the broken image/link and the product page), **New issues** and **Fixed** since the last run — plus the same report as a web page. Severity: **Broken** = shopper sees an error, **Missing** = expected element absent, **To check** = swatch links point somewhere inconsistent.

Products with no flavour or weight variations are skipped for those checks.

## Setup (about 10 minutes, free)

1. Create a **private** GitHub repo and upload everything in this folder (keep the `.github` folder).
2. Make a Google App password for the Gmail that will send the mail: myaccount.google.com → Security → 2-Step Verification (must be on) → App passwords → create one called "PDP monitor" → copy the 16-letter code.
3. In the repo: Settings → Secrets and variables → Actions → **New repository secret**, add three:
   - `SMTP_USER` — that Gmail address
   - `SMTP_PASS` — the 16-letter app password
   - `EMAIL_TO` — where the update goes (several addresses: separate with commas)
   (Not Gmail? Also add `SMTP_HOST` and `SMTP_PORT` from your mail provider.)
4. Actions tab → **PDP monitor** → **Run workflow** → type `5` in the box → Run. In a few minutes you should get the email for 5 products.
5. Run it once more with the box empty (full scan, roughly 45–75 min for three devices). From then on it runs by itself at 9 AM and 9 PM IST.

Every run's files are also kept 30 days on the run page (Artifacts → `pdp-report-N`).

## Tuning — `config.yaml`

- Products that genuinely don't have a section (e.g. capsules have no Key Benefits strip): add an override so they stop being flagged:
  ```yaml
  overrides:
    - match: "-capsules-"
      key_benefits: { expected: false }
  ```
- `exclude_url_contains`: skip products entirely.
- `concurrency`: pages open at once. 4 is polite; raise to 6 to go faster, lower if you see lots of "couldn't be scanned".
- Devices: add, remove or change them under `devices:` (any Playwright device name works, e.g. "iPhone SE", "Galaxy S9+").
- Schedule: change the `cron` line in `.github/workflows/pdp-monitor.yml` (times are UTC; IST = UTC + 5:30).

## Run locally

```bash
pip install -r requirements.txt && python -m playwright install chromium
python monitor.py --limit 5 --no-notify     # report in output/report.html
```

## If the theme changes

Checks find sections by the theme's class names: `.product__media-list`, `.thumbnail-list`, `.color-swatch`, `.bf-pack` / `.bf-pack__opt`, `.key-benefits`, `.labreportaccordia`, `.aplus-images`. If a redesign renames these, every page will suddenly show that section as Missing — update the selector in `extract.js`.
