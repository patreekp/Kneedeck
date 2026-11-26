"""Generate kneedeck/core/icao_regions.json: ICAO prefix -> country, from OurAirports (public domain).

Usage:  python scripts/gen_icao_regions.py <folder with airports.csv and countries.csv>

For every 1- and 2-letter prefix of the ICAO codes, the country is kept only when at least 90% of the
airports with that prefix are in the same country (e.g. "LI" -> Italy, "K" -> United States).
"""

import collections
import csv
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "kneedeck" / "core" / "icao_regions.json"
MIN_SHARE, MIN_COUNT = 0.9, 3


def main(src: str) -> None:
    src = Path(src)
    with open(src / "countries.csv", encoding="utf-8") as fh:
        names = {r["code"]: r["name"] for r in csv.DictReader(fh)}
    with open(src / "airports.csv", encoding="utf-8") as fh:
        airports = list(csv.DictReader(fh))
    counts: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for r in airports:
        code = (r["icao_code"] or "").strip().upper()
        if len(code) != 4 or not code.isalnum() or r["type"] == "closed":
            continue
        for n in (1, 2):
            counts[code[:n]][r["iso_country"]] += 1
    table = {}
    for prefix, c in sorted(counts.items()):
        country, n = c.most_common(1)[0]
        total = sum(c.values())
        if total >= MIN_COUNT and n / total >= MIN_SHARE and country in names:
            table[prefix] = names[country]
    OUT.write_text(json.dumps(table, ensure_ascii=False, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{len(table)} prefixes -> {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
