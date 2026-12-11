#!/usr/bin/env python3
"""Compare extracted data with the ground truth and print field-level accuracy.

  python3 test/score.py                 # out/invoices.json vs test/samples/expected.json
  python3 score.py RESULTS.json TRUTH.json
"""
import json
import re
import sys
from pathlib import Path

# Same as extract.py in github.com/JayPokale/ai-invoice-extractor (copied so this repo stands alone)
FIELDS = ["vendor_name", "vendor_tax_id", "invoice_number", "invoice_date", "due_date", "currency",
          "subtotal", "discount", "tax_rate", "tax_amount", "total"]
ITEM_FIELDS = ["description", "quantity", "unit_price", "amount"]


def same(got, want):
    """Numbers equal to 3 decimals; text equal ignoring case, spaces and punctuation; null equals null."""
    if isinstance(got, bool) or isinstance(want, bool):
        return got == want
    if isinstance(got, (int, float)) and isinstance(want, (int, float)):
        return abs(got - want) < 0.0005
    if isinstance(got, str) and isinstance(want, str):
        return re.sub(r"[\W_]", "", got.lower()) == re.sub(r"[\W_]", "", want.lower())
    return got == want


def main():
    here = Path(__file__).parent
    results_path, truth_path = (sys.argv[1:3] if len(sys.argv) > 2
                                else (here.parent / "out" / "invoices.json", here / "samples" / "expected.json"))
    results = {r["file"]: r for r in json.loads(Path(results_path).read_text())}
    truth = json.loads(Path(truth_path).read_text())

    field_hits = {f: 0 for f in FIELDS}
    item_hits = item_total = status_hits = 0
    misses = []
    for file, want in truth.items():
        got = results.get(file, {})
        for f in FIELDS:
            g, w = got.get(f), want[f]
            if f == "discount":  # "no discount" may come back as 0 or null
                g, w = g or 0, w or 0
            if same(g, w):
                field_hits[f] += 1
            else:
                misses.append(f"{file}: {f} = {g!r}, expected {w!r}")
        got_items, want_items = got.get("line_items") or [], want["line_items"]
        item_total += max(len(got_items), len(want_items)) * len(ITEM_FIELDS)
        for n, (g, w) in enumerate(zip(got_items, want_items), 1):
            for f in ITEM_FIELDS:
                if same(g.get(f), w[f]):
                    item_hits += 1
                else:
                    misses.append(f"{file}: line {n} {f} = {g.get(f)!r}, expected {w[f]!r}")
        if len(got_items) != len(want_items):
            misses.append(f"{file}: {len(got_items)} line items, expected {len(want_items)}")
        if got.get("status") == want["status"]:
            status_hits += 1
        else:
            misses.append(f"{file}: status = {got.get('status')!r}, expected {want['status']!r}")

    n = len(truth)
    pct = lambda hit, total: f"{hit:>4}/{total:<4} {100 * hit / total:6.1f}%"
    print(f"{'Field':<26}{'Correct':>10}")
    for f in FIELDS:
        print(f"{f:<26}{pct(field_hits[f], n)}")
    header = sum(field_hits.values())
    print("-" * 44)
    print(f"{'Invoice-level fields':<26}{pct(header, n * len(FIELDS))}")
    print(f"{'Line-item fields':<26}{pct(item_hits, item_total)}")
    print(f"{'All fields':<26}{pct(header + item_hits, n * len(FIELDS) + item_total)}")
    print(f"{'Status (ok/needs_review)':<26}{pct(status_hits, n)}")
    print("\nDifferences:" if misses else "\nNo differences.")
    for line in misses:
        print("  " + line)


if __name__ == "__main__":
    main()
