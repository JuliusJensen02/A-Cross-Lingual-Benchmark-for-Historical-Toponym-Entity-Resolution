"""Download GeoNames and extract Chinese-titled features in the Wikidata-RU extent.

Run from the repository root:
    python -m dataset_preparation.load_geonames
"""

import argparse
import csv
import io
import random
import sys
import tempfile
import urllib.request
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import TextIO
from urllib.parse import urlsplit

csv.field_size_limit(min(sys.maxsize, 2**31 - 1))

ROOT = Path(__file__).resolve().parent.parent
SOURCE_DATASET = ROOT / "datasets" / "00_original_datasets" / "Wikidata-zh-ru" / "wikidata_ru.tsv"
OUTPUT = ROOT / "datasets" / "00_original_datasets" / "GeoNames-zh-ru" / "geonames_zh.tsv"
GEONAMES_URL = "https://download.geonames.org/export/dump/allCountries.zip"
ALTERNATE_NAMES_URL = "https://download.geonames.org/export/dump/alternateNamesV2.zip"
VALUE_SEPARATOR = " | "
DEFAULT_LIMIT = 15_000
SAMPLE_SEED = 42
OUTPUT_FIELDS = (
    "id",
    "title",
    "title_zh",
    "name_variants",
    "geoname_name",
    "ascii_name",
    "lat",
    "lon",
    "feature_class",
    "feature_code",
    "country_code",
    "population",
    "wikidata_ids",
    "wikipedia_urls",
)


def geographic_bounds(source: Path) -> tuple[float, float, float, float]:
    """Return min latitude, max latitude, min longitude, max longitude for the source."""
    latitudes = []
    longitudes = []
    with source.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            lat, lon = row["lat"].strip(), row["lon"].strip()
            if not lat and not lon:
                continue
            if not lat or not lon:
                raise ValueError(f"Incomplete coordinates for Wikidata record {row.get('id', '')}")
            latitudes.append(float(lat))
            longitudes.append(float(lon))
    if not latitudes:
        raise ValueError(f"No coordinates found in {source}")
    return min(latitudes), max(latitudes), min(longitudes), max(longitudes)


def has_han_character(value: str) -> bool:
    return any(
        "\u3400" <= character <= "\u9fff"
        or "\uf900" <= character <= "\ufaff"
        or "\U00020000" <= character <= "\U000323af"
        for character in value
    )


def select_geoname_ids(entity_ids, linked_ids, limit: int) -> set[str]:
    """Keep linked features first, then choose a reproducible sample to fill the limit."""
    if limit < 0:
        raise ValueError("The entity limit must not be negative")
    linked = sorted(set(entity_ids) & set(linked_ids))
    unlinked = sorted(set(entity_ids) - set(linked))
    randomizer = random.Random(SAMPLE_SEED)
    if len(linked) >= limit:
        return set(randomizer.sample(linked, limit))
    remaining = min(limit - len(linked), len(unlinked))
    return set(linked) | set(randomizer.sample(unlinked, remaining))


def extract_geonames(
    geonames: TextIO,
    alternate_names: TextIO,
    output: TextIO,
    bounds: tuple[float, float, float, float],
    limit: int = DEFAULT_LIMIT,
) -> tuple[int, int]:
    """Write a capped selection of Chinese-named features; return row and linked-row counts."""
    min_lat, max_lat, min_lon, max_lon = bounds
    features = {}
    for row in csv.reader(geonames, delimiter="\t"):
        if len(row) != 19:
            raise ValueError(f"Expected 19 GeoNames columns, got {len(row)}")
        if row[6] != "P":
            continue
        lat, lon = float(row[4]), float(row[5])
        if min_lat <= lat <= max_lat and min_lon <= lon <= max_lon:
            features[row[0]] = {
                "id": row[0],
                "geoname_name": row[1],
                "ascii_name": row[2],
                "lat": row[4],
                "lon": row[5],
                "feature_class": row[6],
                "feature_code": row[7],
                "country_code": row[8],
                "population": row[14],
            }

    chinese_names = defaultdict(list)
    preferred_names = defaultdict(set)
    wikidata_ids = defaultdict(list)
    wikipedia_urls = defaultdict(list)
    for row in csv.reader(alternate_names, delimiter="\t"):
        if len(row) != 10:
            raise ValueError(f"Expected 10 GeoNames alternate-name columns, got {len(row)}")
        _, geoname_id, language, name, preferred, *_ = row
        if geoname_id not in features:
            continue
        if language.casefold() == "wkdt":
            if name and name not in wikidata_ids[geoname_id]:
                wikidata_ids[geoname_id].append(name)
        elif language.casefold() == "link" and _is_wikipedia_url(name):
            if name not in wikipedia_urls[geoname_id]:
                wikipedia_urls[geoname_id].append(name)
        elif (
            (language.casefold() == "zh" or language.casefold().startswith("zh-"))
            and name
            and has_han_character(name)
        ):
            if name not in chinese_names[geoname_id]:
                chinese_names[geoname_id].append(name)
            if preferred == "1":
                preferred_names[geoname_id].add(name)

    writer = csv.DictWriter(output, fieldnames=OUTPUT_FIELDS, delimiter="\t", lineterminator="\n")
    writer.writeheader()
    rows_written = 0
    linked_rows = 0
    selected_ids = select_geoname_ids(chinese_names, wikidata_ids, limit)
    for geoname_id in sorted(selected_ids):
        names = chinese_names[geoname_id]
        preferred = [name for name in names if name in preferred_names[geoname_id]]
        ordered_names = preferred + [name for name in names if name not in preferred_names[geoname_id]]
        title = ordered_names[0]
        identifiers = wikidata_ids[geoname_id]
        writer.writerow(
            features[geoname_id]
            | {
                "title": title,
                "title_zh": VALUE_SEPARATOR.join(ordered_names),
                "name_variants": VALUE_SEPARATOR.join(name for name in ordered_names if name != title),
                "wikidata_ids": VALUE_SEPARATOR.join(identifiers),
                "wikipedia_urls": VALUE_SEPARATOR.join(wikipedia_urls[geoname_id]),
            }
        )
        rows_written += 1
        linked_rows += bool(identifiers)
    return rows_written, linked_rows


def _is_wikipedia_url(value: str) -> bool:
    parts = urlsplit(value)
    host = (parts.hostname or "").casefold()
    return (
        parts.scheme in {"http", "https"}
        and host.endswith(".wikipedia.org")
        and parts.path.startswith("/wiki/")
    )


def limit_existing_dataset(source: Path, output: Path, limit: int = DEFAULT_LIMIT) -> tuple[int, int]:
    """Reduce an existing extract without downloading the GeoNames dumps again."""
    entity_ids = []
    linked_ids = set()
    with source.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            if row["feature_class"] != "P":
                continue
            entity_ids.append(row["id"])
            if row["wikidata_ids"]:
                linked_ids.add(row["id"])
    selected_ids = select_geoname_ids(entity_ids, linked_ids, limit)

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_output = output.with_name(output.name + ".tmp")
    rows_written = 0
    linked_rows = 0
    try:
        with source.open(encoding="utf-8-sig", newline="") as source_file:
            reader = csv.DictReader(source_file, delimiter="\t")
            if reader.fieldnames is None:
                raise ValueError(f"No header found in {source}")
            with temporary_output.open("w", encoding="utf-8", newline="") as output_file:
                writer = csv.DictWriter(output_file, fieldnames=reader.fieldnames, delimiter="\t", lineterminator="\n")
                writer.writeheader()
                for row in reader:
                    if row["feature_class"] == "P" and row["id"] in selected_ids:
                        writer.writerow(row)
                        rows_written += 1
                        linked_rows += bool(row["wikidata_ids"])
        temporary_output.replace(output)
        return rows_written, linked_rows
    finally:
        if temporary_output.exists():
            temporary_output.unlink()


def process_archives(
    geonames_zip: Path,
    alternate_names_zip: Path,
    source: Path,
    output: Path,
    limit: int = DEFAULT_LIMIT,
) -> tuple[int, int]:
    bounds = geographic_bounds(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_output = output.with_name(output.name + ".tmp")
    try:
        with zipfile.ZipFile(geonames_zip) as geonames_archive, zipfile.ZipFile(alternate_names_zip) as alternate_names_archive:
            with geonames_archive.open("allCountries.txt") as geonames_bytes:
                with alternate_names_archive.open("alternateNamesV2.txt") as names_bytes:
                    with io.TextIOWrapper(geonames_bytes, encoding="utf-8", newline="") as geonames:
                        with io.TextIOWrapper(names_bytes, encoding="utf-8", newline="") as alternate_names:
                            with temporary_output.open("w", encoding="utf-8", newline="") as result:
                                counts = extract_geonames(geonames, alternate_names, result, bounds, limit)
        temporary_output.replace(output)
        return counts
    finally:
        if temporary_output.exists():
            temporary_output.unlink()


def download(url: str, destination: Path) -> None:
    if not destination.exists() or destination.stat().st_size == 0:
        print(f"Downloading {url}", flush=True)
        temporary_download = destination.with_name(destination.name + ".part")
        try:
            urllib.request.urlretrieve(url, temporary_download)
            temporary_download.replace(destination)
        finally:
            if temporary_download.exists():
                temporary_download.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE_DATASET, help="Wikidata-RU TSV used to calculate the extent")
    parser.add_argument("--output", type=Path, default=OUTPUT, help="Destination TSV")
    parser.add_argument("--download-dir", type=Path, help="Keep/reuse the large GeoNames ZIP downloads in this directory")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="Maximum number of output entities")
    parser.add_argument("--existing-extract", type=Path, help="Limit an existing GeoNames TSV without downloading dumps")
    args = parser.parse_args()

    if args.limit < 0:
        parser.error("--limit must not be negative")
    if args.existing_extract:
        counts = limit_existing_dataset(args.existing_extract, args.output, args.limit)
    elif args.download_dir:
        args.download_dir.mkdir(parents=True, exist_ok=True)
        download_dir = args.download_dir
        geonames_zip = download_dir / "allCountries.zip"
        alternate_names_zip = download_dir / "alternateNamesV2.zip"
        download(GEONAMES_URL, geonames_zip)
        download(ALTERNATE_NAMES_URL, alternate_names_zip)
        counts = process_archives(geonames_zip, alternate_names_zip, args.source, args.output, args.limit)
    else:
        with tempfile.TemporaryDirectory(prefix="geonames-") as directory:
            download_dir = Path(directory)
            geonames_zip = download_dir / "allCountries.zip"
            alternate_names_zip = download_dir / "alternateNamesV2.zip"
            download(GEONAMES_URL, geonames_zip)
            download(ALTERNATE_NAMES_URL, alternate_names_zip)
            counts = process_archives(geonames_zip, alternate_names_zip, args.source, args.output, args.limit)
    print(f"Wrote {counts[0]:,} Chinese-titled GeoNames records; {counts[1]:,} have Wikidata links.")


if __name__ == "__main__":
    main()
