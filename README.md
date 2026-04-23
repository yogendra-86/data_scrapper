# Contact Info Scraper

A configurable Python tool that extracts names, emails, and phone numbers from business-directory websites and saves them into a clean CSV. Built to be reusable across clients — you only change a JSON config file when targeting a new website.

## Features

- **Two engines**: `bs4` (fast, for static pages) or `selenium` (for JS-heavy sites like JustDial/IndiaMart).
- **Config-driven**: selectors live in JSON files, not code. Supporting a new site = writing a small JSON.
- **Regex fallback**: if a selector misses, the script scans raw text for emails and Indian/international phone numbers.
- **Pagination support**: automatically walks through "next page" links up to a configurable limit.
- **Extra fields**: pull custom columns (address, category, rating, etc.) per client.
- **Deduplication**: removes duplicate rows in the final CSV.
- **Polite by default**: configurable delays between requests.

## Installation

```bash
pip install -r requirements.txt
```

For Selenium mode, also install Chrome/Chromium and ensure `chromedriver` is on your PATH, or use `webdriver-manager` (already in requirements).

## Usage

```bash
python contact_scraper.py \
    --url "https://www.example-directory.com/listings/pune" \
    --config configs/generic.json \
    --output output/pune_contacts.csv
```

### Command-line options

| Flag | Required | Description |
|---|---|---|
| `--url` | Yes | The listings page URL to scrape. |
| `--config` | Yes | Path to the JSON config with CSS selectors. |
| `--output` | No | Output CSV path. Default: `output/contacts.csv`. |
| `--engine` | No | Override engine (`bs4` or `selenium`). |
| `--max-pages` | No | Override max pagination pages. |
| `--verbose` | No | Enable debug logging. |

## Customizing for a new client / site

1. Open the target site in Chrome, press **F12**, and inspect a single listing card.
2. Copy `configs/generic.json` to `configs/<clientname>.json`.
3. Update the selectors:
   - `card` — a CSS selector that matches **each listing** (the repeating block).
   - `name`, `email`, `phone` — selectors **inside each card**.
   - `extra_fields` — any extra columns you want (address, category, website, etc.).
   - `pagination.next_selector` — the "Next" link selector, if you want multi-page scraping.
4. Pick the engine:
   - Use `"engine": "bs4"` for sites that render HTML on the server (most small directories).
   - Use `"engine": "selenium"` for sites that load content via JavaScript (JustDial, IndiaMart, many modern SPAs).
5. Run it and check the output CSV. Tweak selectors as needed.

### Config field reference

```json
{
  "engine": "bs4 | selenium",
  "wait_seconds": 3,
  "wait_for_selector": ".some-container",
  "scroll_to_bottom": true,
  "user_agent": "...",
  "selectors": {
    "card": ".listing-card",
    "name": ".business-name",
    "email": "a[href^='mailto:']",
    "phone": "a[href^='tel:']"
  },
  "extra_fields": {
    "address": ".address",
    "category": ".category-tag"
  },
  "pagination": {
    "next_selector": "a.next-page",
    "max_pages": 5
  }
}
```

## Included config files

| File | Use case |
|---|---|
| `configs/generic.json` | Static HTML directories (chambers of commerce, trade bodies). |
| `configs/justdial.json` | JustDial-style listings (Selenium). |
| `configs/indiamart.json` | IndiaMart-style B2B directories (Selenium). |

## Output format

The CSV always contains these core columns: `name`, `email`, `phone`, `source_url`. Any extra fields from the config are appended as additional columns.

## Legal & ethical notes

Before scraping any site, check its **Terms of Service** and **robots.txt**. Many directories prohibit automated scraping of contact info, and some jurisdictions regulate the collection of personal data (GDPR, India's DPDP Act, etc.). This tool is intended for sites where you have permission to scrape, your own data, or publicly-available member lists where such collection is clearly allowed. Using it on a site that forbids it can get you IP-banned or, in some cases, be legally risky. Use responsibly.

## Troubleshooting

- **Empty CSV**: your `card` selector probably doesn't match. Open the page, right-click a listing, "Inspect", and copy the right class.
- **Selenium errors**: make sure Chrome is installed and up to date. Try `pip install --upgrade selenium webdriver-manager`.
- **Site blocks requests**: try `--engine selenium`, add delays, or rotate user agents.
- **Phone numbers look weird**: the regex is tuned for Indian numbers. Edit `PHONE_REGEX` in the script for other regions.