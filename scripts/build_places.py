"""Rebuild data/places.csv.gz from GeoNames (CC BY 4.0, https://www.geonames.org).

Only needed to refresh the committed file. Usage:
    python scripts/build_places.py <US.txt from zip/US.zip> <cities500.txt>
"""
import csv
import gzip
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "places.csv.gz"


def main(zip_path, cities_path):
    rows = []
    with open(cities_path, encoding="utf-8") as fh:
        for line in fh:
            f = line.rstrip("\n").split("\t")
            if f[8] == "US":
                for name in {f[1], f[2]}:
                    rows.append((name, f[10], "", f[4], f[5], f[14] or 0))
    with open(zip_path, encoding="utf-8") as fh:
        for line in fh:
            f = line.rstrip("\n").split("\t")
            if f[4]:  # skips military post offices, which have no state
                rows.append((f[2], f[4], f[1], f[9], f[10], 0))
    with gzip.open(OUT, "wt", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["name", "state", "zip", "lat", "lon", "population"])
        writer.writerows(sorted(rows, key=lambda r: tuple(map(str, r))))
    print(f"wrote {len(rows)} rows to {OUT}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
