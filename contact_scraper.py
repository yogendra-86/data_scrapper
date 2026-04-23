#!/usr/bin/env python3
"""
Contact Info Scraper
--------------------
A configurable web scraper that extracts names, emails, and phone numbers
from business directory websites and saves them to a clean CSV file.

Supports two modes:
  1. BeautifulSoup (fast, for static HTML pages)
  2. Selenium (for JavaScript-heavy sites like JustDial, Indiamart)

Usage:
    python contact_scraper.py --url "https://example.com/listings" \
                              --config configs/justdial.json \
                              --output output/contacts.csv

Author: Reusable tool - customize selectors per client in config JSON files.
"""

import argparse
import csv
import json
import logging
import os
import re
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

# Selenium is optional - only imported if needed
try:
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    SELENIUM_AVAILABLE = True
except ImportError:
    SELENIUM_AVAILABLE = False


# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("contact_scraper")


# ---------------------------------------------------------------------------
# Regex patterns - used as fallback when selectors miss data
# ---------------------------------------------------------------------------
EMAIL_REGEX = re.compile(
    r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"
)

# Matches Indian mobile numbers (10 digits, with/without +91) and generic
# international formats. Extend per client if needed.
PHONE_REGEX = re.compile(
    r"(?:(?:\+?91[\-\s]?)?[6-9]\d{9})"          # Indian mobile
    r"|(?:\+?\d{1,3}[\-\s]?)?\(?\d{2,4}\)?"     # International w/ area code
    r"[\-\s]?\d{3,4}[\-\s]?\d{3,4}"
)


# ---------------------------------------------------------------------------
# Configuration loader
# ---------------------------------------------------------------------------
def load_config(config_path: str) -> Dict:
    """Load a JSON config file describing selectors for a target website."""
    with open(config_path, "r", encoding="utf-8") as f:
        config = json.load(f)

    # Sensible defaults so missing keys don't crash the script
    config.setdefault("engine", "bs4")  # 'bs4' or 'selenium'
    config.setdefault("wait_seconds", 3)
    config.setdefault("user_agent",
                      "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0.0.0 Safari/537.36")
    config.setdefault("pagination", None)  # dict with 'next_selector' and 'max_pages'
    config.setdefault("extra_fields", {})  # extra columns to pull per card
    return config


# ---------------------------------------------------------------------------
# HTML fetchers
# ---------------------------------------------------------------------------
def fetch_with_requests(url: str, config: Dict) -> str:
    """Fetch HTML using requests (fast, works for static pages)."""
    headers = {"User-Agent": config["user_agent"]}
    logger.info(f"Fetching via requests: {url}")
    resp = requests.get(url, headers=headers, timeout=30)
    resp.raise_for_status()
    return resp.text


def fetch_with_selenium(url: str, config: Dict) -> str:
    """Fetch HTML using Selenium (for JS-heavy sites)."""
    if not SELENIUM_AVAILABLE:
        raise RuntimeError(
            "Selenium not installed. Run: pip install selenium webdriver-manager"
        )

    logger.info(f"Fetching via Selenium: {url}")
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument(f"user-agent={config['user_agent']}")

    driver = webdriver.Chrome(options=options)
    try:
        driver.get(url)
        # Wait for the main container to appear if specified
        wait_selector = config.get("wait_for_selector")
        if wait_selector:
            WebDriverWait(driver, 15).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, wait_selector))
            )
        else:
            time.sleep(config["wait_seconds"])

        # Optional: scroll to trigger lazy loading
        if config.get("scroll_to_bottom", False):
            _scroll_page(driver)

        return driver.page_source
    finally:
        driver.quit()


def _scroll_page(driver, pause: float = 1.5, max_scrolls: int = 10) -> None:
    """Scroll down the page to trigger lazy-loaded content."""
    last_height = driver.execute_script("return document.body.scrollHeight")
    for _ in range(max_scrolls):
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(pause)
        new_height = driver.execute_script("return document.body.scrollHeight")
        if new_height == last_height:
            break
        last_height = new_height


# ---------------------------------------------------------------------------
# Parsing logic
# ---------------------------------------------------------------------------
def extract_text(element, selector: Optional[str]) -> str:
    """Safely extract text from an element using a CSS selector."""
    if not selector or not element:
        return ""
    found = element.select_one(selector)
    return found.get_text(strip=True) if found else ""


def extract_attr(element, selector: Optional[str], attr: str) -> str:
    """Safely extract an attribute (e.g., href) from an element."""
    if not selector or not element:
        return ""
    found = element.select_one(selector)
    if not found:
        return ""
    return found.get(attr, "").strip()


def find_contacts_in_text(text: str) -> Dict[str, List[str]]:
    """Fallback: scan raw text for emails and phone numbers via regex."""
    emails = list(set(EMAIL_REGEX.findall(text)))
    # Clean phone matches - remove ones that are too short/long to be real
    raw_phones = PHONE_REGEX.findall(text)
    phones = []
    seen = set()
    for p in raw_phones:
        cleaned = re.sub(r"[^\d+]", "", p)
        if 10 <= len(cleaned.lstrip("+")) <= 13 and cleaned not in seen:
            phones.append(cleaned)
            seen.add(cleaned)
    return {"emails": emails, "phones": phones}


def parse_contacts(html: str, config: Dict) -> List[Dict]:
    """
    Parse the page HTML and extract contact records.
    Uses CSS selectors from config, falls back to regex where needed.
    """
    soup = BeautifulSoup(html, "html.parser")
    selectors = config.get("selectors", {})

    card_selector = selectors.get("card")
    if not card_selector:
        # No card grouping - try to extract all contacts from the whole page
        logger.warning("No 'card' selector defined. Using whole-page regex fallback.")
        found = find_contacts_in_text(soup.get_text(" ", strip=True))
        records = []
        for i, email in enumerate(found["emails"]):
            records.append({
                "name": "",
                "email": email,
                "phone": found["phones"][i] if i < len(found["phones"]) else "",
                "source_url": config.get("_current_url", ""),
            })
        # Any extra phones that had no matching email
        for p in found["phones"][len(found["emails"]):]:
            records.append({
                "name": "", "email": "", "phone": p,
                "source_url": config.get("_current_url", ""),
            })
        return records

    cards = soup.select(card_selector)
    logger.info(f"Found {len(cards)} listing cards on page.")

    records = []
    for card in cards:
        name = extract_text(card, selectors.get("name"))
        email = extract_text(card, selectors.get("email"))
        phone = extract_text(card, selectors.get("phone"))

        # Emails are often in mailto: href attributes
        if not email and selectors.get("email"):
            email = extract_attr(card, selectors.get("email"), "href").replace("mailto:", "")

        # Phones are often in tel: href attributes
        if not phone and selectors.get("phone"):
            phone = extract_attr(card, selectors.get("phone"), "href").replace("tel:", "")

        # Fallback to regex scan on the card's text if selectors missed
        if not email or not phone:
            card_text = card.get_text(" ", strip=True)
            found = find_contacts_in_text(card_text)
            if not email and found["emails"]:
                email = found["emails"][0]
            if not phone and found["phones"]:
                phone = found["phones"][0]

        record = {
            "name": name,
            "email": email,
            "phone": phone,
            "source_url": config.get("_current_url", ""),
        }

        # Pull any extra fields defined in config (e.g., address, category)
        for field_name, field_selector in config.get("extra_fields", {}).items():
            record[field_name] = extract_text(card, field_selector)

        # Only keep rows that have at least one useful piece of info
        if name or email or phone:
            records.append(record)

    return records


def find_next_page(html: str, config: Dict, current_url: str) -> Optional[str]:
    """Find the URL of the next pagination page, if configured."""
    pagination = config.get("pagination")
    if not pagination:
        return None
    next_selector = pagination.get("next_selector")
    if not next_selector:
        return None

    soup = BeautifulSoup(html, "html.parser")
    next_link = soup.select_one(next_selector)
    if not next_link:
        return None
    href = next_link.get("href")
    if not href:
        return None
    return urljoin(current_url, href)


# ---------------------------------------------------------------------------
# CSV writer
# ---------------------------------------------------------------------------
def save_to_csv(records: List[Dict], output_path: str) -> None:
    """Write records to a CSV file, deduplicating by email+phone+name."""
    if not records:
        logger.warning("No records to save.")
        return

    # Deduplicate
    seen = set()
    unique = []
    for r in records:
        key = (r.get("name", "").lower(),
               r.get("email", "").lower(),
               r.get("phone", ""))
        if key not in seen:
            seen.add(key)
            unique.append(r)

    # Ensure parent folder exists
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    # Determine the full column set (core + any extras)
    core_cols = ["name", "email", "phone", "source_url"]
    extra_cols = []
    for r in unique:
        for k in r.keys():
            if k not in core_cols and k not in extra_cols:
                extra_cols.append(k)
    fieldnames = core_cols + extra_cols

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in unique:
            writer.writerow({k: r.get(k, "") for k in fieldnames})

    logger.info(f"Saved {len(unique)} unique records to {output_path} "
                f"(deduplicated from {len(records)}).")


# ---------------------------------------------------------------------------
# Main scraping orchestrator
# ---------------------------------------------------------------------------
def scrape(url: str, config: Dict) -> List[Dict]:
    """Scrape one or more pages using the provided config."""
    all_records: List[Dict] = []
    current_url = url
    max_pages = (config.get("pagination") or {}).get("max_pages", 1)
    page_num = 0

    while current_url and page_num < max_pages:
        page_num += 1
        logger.info(f"--- Page {page_num} of max {max_pages} ---")
        config["_current_url"] = current_url

        try:
            if config["engine"] == "selenium":
                html = fetch_with_selenium(current_url, config)
            else:
                html = fetch_with_requests(current_url, config)
        except Exception as e:
            logger.error(f"Failed to fetch {current_url}: {e}")
            break

        records = parse_contacts(html, config)
        logger.info(f"Extracted {len(records)} records from this page.")
        all_records.extend(records)

        # Find next page
        next_url = find_next_page(html, config, current_url)
        if next_url and next_url != current_url:
            current_url = next_url
            time.sleep(config["wait_seconds"])  # be polite
        else:
            current_url = None

    return all_records


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape contact info (names, emails, phones) from a directory website."
    )
    parser.add_argument("--url", required=True,
                        help="Target URL to scrape (listings page).")
    parser.add_argument("--config", required=True,
                        help="Path to JSON config file with CSS selectors.")
    parser.add_argument("--output", default="output/contacts.csv",
                        help="Path to output CSV file (default: output/contacts.csv).")
    parser.add_argument("--engine", choices=["bs4", "selenium"], default=None,
                        help="Override the engine specified in the config.")
    parser.add_argument("--max-pages", type=int, default=None,
                        help="Override the max pagination pages from the config.")
    parser.add_argument("--verbose", action="store_true",
                        help="Enable debug logging.")
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    if args.verbose:
        logger.setLevel(logging.DEBUG)

    if not os.path.isfile(args.config):
        logger.error(f"Config file not found: {args.config}")
        sys.exit(1)

    config = load_config(args.config)

    # CLI overrides
    if args.engine:
        config["engine"] = args.engine
    if args.max_pages is not None:
        config.setdefault("pagination", {})["max_pages"] = args.max_pages

    # Validate URL
    parsed = urlparse(args.url)
    if not parsed.scheme or not parsed.netloc:
        logger.error(f"Invalid URL: {args.url}")
        sys.exit(1)

    logger.info(f"Starting scrape. Engine={config['engine']}")
    records = scrape(args.url, config)
    save_to_csv(records, args.output)
    logger.info("Done.")


if __name__ == "__main__":
    main()