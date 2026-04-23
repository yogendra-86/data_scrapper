"""Smoke test: parse the local sample HTML and verify CSV output.

Run from the project root:
    python tests/run_test.py
"""
import os
import sys

# Make the project root importable and the working directory predictable
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)
os.chdir(PROJECT_ROOT)

from contact_scraper import load_config, parse_contacts, save_to_csv

with open("tests/test_page.html", "r", encoding="utf-8") as f:
    html = f.read()

config = load_config("tests/test.json")
config["_current_url"] = "file://tests/test_page.html"

records = parse_contacts(html, config)
print(f"\nExtracted {len(records)} records:")
for r in records:
    print(" ", r)

save_to_csv(records, "output/test_contacts.csv")

print("\n--- CSV contents ---")
with open("output/test_contacts.csv", "r") as f:
    print(f.read())