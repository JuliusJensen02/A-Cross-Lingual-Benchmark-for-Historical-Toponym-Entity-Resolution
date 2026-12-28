"""Write the minimized datasets (datasets/02_minimized_datasets/): one TSV per dataset with only the
attributes used for matching, under the same column names in every dataset.

    python -m dataset_preparation.minimize_datasets

Reads cleaned gazetteers and original Wikidata files from datasets/.
"""

import csv
import sys
from pathlib import Path

try:
    from pypinyin import Style, lazy_pinyin
except ImportError:
    lazy_pinyin = None
    Style = None


csv.field_size_limit(min(sys.maxsize, 2**31 - 1))

ROOT = Path(__file__).resolve().parent.parent
DATASETS = ROOT / "datasets"
OUTPUT_DIR = DATASETS / "02_minimized_datasets"
VALUE_SEPARATOR = " | "

CLEANED = DATASETS / "01_cleaned_datasets"
ORIGINAL = DATASETS / "00_original_datasets"

# Output filename -> (group folder under the output directory, source file)
SOURCES = {
    "pleiades.tsv": ("Pleades_Trismegistos", CLEANED / "Pleades_Trismegistos" / "pleiades.tsv"),
    "trismegistos.tsv": ("Pleades_Trismegistos", CLEANED / "Pleades_Trismegistos" / "trismegistos.tsv"),
    "yaqut.tsv": ("MEHDIE", CLEANED / "MEHDIE" / "yaqut.tsv"),
    "kima.tsv": ("MEHDIE", CLEANED / "MEHDIE" / "kima.tsv"),
    "thurayya.tsv": ("MEHDIE", CLEANED / "MEHDIE" / "thurayya.tsv"),
    "wikidata_ru.tsv": ("Wikidata-zh-ru", ORIGINAL / "Wikidata-zh-ru" / "wikidata_ru.tsv"),
    "wikidata_zh.tsv": ("Wikidata-zh-ru", ORIGINAL / "Wikidata-zh-ru" / "wikidata_zh.tsv"),
    "geonames_zh.tsv": ("GeoNames-zh-ru", CLEANED / "GeoNames-zh-ru" / "geonames_zh.tsv"),
}

MEHDIE_FILES = ("yaqut.tsv", "kima.tsv", "thurayya.tsv")

# The source column holding the record id (the ground truth files in datasets/em refer to it).
ID_COLUMNS = {"pleiades.tsv": "pleiades_id", "trismegistos.tsv": "trismegistos_id"}

_SHARED_FIELDS = ["id", "title", "title_ipa", "name_variants", "lat", "lon", "country"]
_MEHDIE_FIELDS = _SHARED_FIELDS + ["begin_date", "end_date", "types", "description"]
_WIKIDATA_FIELDS = _SHARED_FIELDS + ["wiki_title", "capital", "neighbours", "population", "inception", "dissolved",
                                     "instance_of_label", "described_by", "description"]
OUTPUT_FIELDS = {
    "pleiades.tsv": _SHARED_FIELDS + ["begin_date", "end_date", "types", "details", "description"],
    "trismegistos.tsv": _SHARED_FIELDS + ["begin_date", "end_date", "types", "text_snippets"],
    "yaqut.tsv": _MEHDIE_FIELDS,
    "kima.tsv": _MEHDIE_FIELDS,
    "thurayya.tsv": _MEHDIE_FIELDS,
    "wikidata_ru.tsv": _WIKIDATA_FIELDS,
    "wikidata_zh.tsv": _WIKIDATA_FIELDS,
    "geonames_zh.tsv": _SHARED_FIELDS + ["population", "types", "description"],
}

MEHDIE_MULTI_VALUE_FIELDS = (
    "name_variants",
    "lat",
    "lon",
    "country",
    "types",
    "description",
)

CLEANED_GEONAMES_FIELDS = [
    "id",
    "title",
    "title_ipa",
    "title_zh",
    "name_variants",
    "geoname_name",
    "lat",
    "lon",
    "feature_class",
    "feature_code",
    "country_code",
    "population",
    "wikidata_ids",
    "wikipedia_urls",
    "wikipedia_url",
    "wikipedia_link_source",
    "description_language",
    "description",
]

GEONAMES_FEATURE_CLASS_NAMES = {
    "P": "Populated place",
}
GEONAMES_FEATURE_CODE_NAMES = {
    "PPL": "Populated place",
    "PPLA": "Seat of a first-order administrative division",
    "PPLA2": "Seat of a second-order administrative division",
    "PPLA3": "Seat of a third-order administrative division",
    "PPLA4": "Seat of a fourth-order administrative division",
    "PPLC": "Capital of a political entity",
    "PPLF": "Farm village",
    "PPLL": "Populated locality",
    "PPLX": "Section of populated place",
}


def combine(row, fields):
    """Join non-empty source values, omitting exact duplicates."""
    values = []
    for field in fields:
        value = (row.get(field) or "").strip()
        if value and value not in values:
            values.append(value)
    return VALUE_SEPARATOR.join(values)


def geonames_types(row):
    """Translate the populated-place class and feature code into readable descriptions."""
    descriptions = []
    for field, names in (
        ("feature_class", GEONAMES_FEATURE_CLASS_NAMES),
        ("feature_code", GEONAMES_FEATURE_CODE_NAMES),
    ):
        code = (row.get(field) or "").strip()
        if not code:
            continue
        try:
            description = names[code]
        except KeyError:
            raise ValueError(f"Unknown GeoNames {field}: {code!r}") from None
        if description not in descriptions:
            descriptions.append(description)
    return VALUE_SEPARATOR.join(descriptions)


def normalize_description(value):
    """Keep descriptions on one line while preserving all text and word boundaries."""
    return " ".join((value or "").split())


def title_ipa_for_chinese(title):
    """Return a tone-free Pinyin-style phonetic spelling for a Chinese title."""
    title = (title or "").strip()
    if not title:
        return ""
    if lazy_pinyin is None:
        raise ImportError(
            "pypinyin is required to clean Chinese GeoNames; install it with "
            "`python -m pip install pypinyin`"
        )
    return "".join(lazy_pinyin(title, style=Style.NORMAL)).strip()


def split_values(value):
    """Split a minimized value cell and preserve distinct non-empty values."""
    values = []
    for separator in ("|", ";", ","):
        value = value.replace(separator, "\n")
    for item in value.splitlines():
        item = item.strip()
        if item and item not in values:
            values.append(item)
    return values


def clean_geonames(source_path, output_path):
    """Write the cleaned GeoNames TSV and remove the redundant ASCII name column."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with source_path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, delimiter="\t")
        if reader.fieldnames is None:
            raise ValueError(f"Source TSV has no header: {source_path}")
        with output_path.open("w", encoding="utf-8", newline="") as output:
            writer = csv.DictWriter(
                output,
                fieldnames=CLEANED_GEONAMES_FIELDS,
                delimiter="\t",
                lineterminator="\n",
                extrasaction="raise",
            )
            writer.writeheader()
            row_count = 0
            for row in reader:
                if None in row:
                    raise ValueError(
                        f"Malformed TSV row {reader.line_num} in {source_path}"
                    )
                title = (row.get("title") or "").strip()
                name_values = []
                for value in (
                    row.get("title_zh", ""),
                    row.get("name_variants", ""),
                    row.get("geoname_name", ""),
                ):
                    for name in split_values(value):
                        if name != title and name not in name_values:
                            name_values.append(name)
                writer.writerow(
                    {
                        "id": row.get("id", ""),
                        "title": title,
                        "title_ipa": title_ipa_for_chinese(title),
                        "title_zh": row.get("title_zh", ""),
                        "name_variants": VALUE_SEPARATOR.join(name_values),
                        "geoname_name": row.get("geoname_name", ""),
                        "lat": row.get("lat", ""),
                        "lon": row.get("lon", ""),
                        "feature_class": row.get("feature_class", ""),
                        "feature_code": row.get("feature_code", ""),
                        "country_code": row.get("country_code", ""),
                        "population": row.get("population", ""),
                        "wikidata_ids": row.get("wikidata_ids", ""),
                        "wikipedia_urls": row.get("wikipedia_urls", ""),
                        "wikipedia_url": row.get("wikipedia_url", ""),
                        "wikipedia_link_source": row.get("wikipedia_link_source", ""),
                        "description_language": row.get("description_language", ""),
                        "description": row.get("description", ""),
                    }
                )
                row_count += 1
    return row_count


def transform(filename, row):
    """Map one source record to the minimized output schema."""
    result = {
        "id": row.get(ID_COLUMNS.get(filename, "id"), ""),
        "title": row.get("title", ""),
        "title_ipa": row.get("title_ipa", ""),
        "lat": row.get("lat", ""),
        "lon": row.get("lon", ""),
    }

    if filename == "pleiades.tsv":
        result.update(
            id=row.get("pleiades_id", ""),
            name_variants=combine(
                row,
                ["names_by_language", "names_romanized", "names_greek", "names_latin"],
            ),
            country="",
            begin_date=row.get("year_from", ""),
            end_date=row.get("year_to", ""),
            types=row.get("place_types", ""),
            details=row.get("details", ""),
            description=row.get("description", ""),
        )
    elif filename == "trismegistos.tsv":
        result.update(
            title_ipa=row.get("names_greek_ipa") or row.get("names_latin_ipa", ""),
            name_variants=combine(
                row,
                [
                    "name_standard",
                    "names_greek",
                    "names_latin",
                    "names_egyptian",
                    "names_coptic",
                    "modern_name",
                ],
            ),
            country=combine(row, ["country", "region", "nomos_code", "provincia"]),
            begin_date=row.get("begin_date", ""),
            end_date=row.get("end_date", ""),
            types=row.get("status", ""),
            text_snippets=row.get("text_snippets", ""),
        )
    elif filename in MEHDIE_FILES:
        result.update(
            id=row.get("id"),
            name_variants=row.get("name_variants", ""),
            country=combine(row, ["ccodes", "relation"]),
            begin_date=row.get("begin_date", ""),
            end_date=row.get("end_date", ""),
            types=row.get("types", ""),
            description=row.get("description", ""),
        )
        for field in MEHDIE_MULTI_VALUE_FIELDS:
            result[field] = result[field].replace("; ", VALUE_SEPARATOR)
    elif filename == "geonames_zh.tsv":
        result.update(
            name_variants=row.get("name_variants", ""),
            country=row.get("country_code", ""),
            population=row.get("population", ""),
            types=geonames_types(row),
            description=normalize_description(row.get("description", "")),
        )
    else:
        result.update(
            id=row.get("id", ""),
            name_variants=combine(row, ["variants", "replaces", "replaced_by"]),
            country=combine(row, ["country", "admin_unit", "part_of"]),
            wiki_title=row.get("wiki_title", ""),
            capital=row.get("capital", ""),
            neighbours=row.get("neighbours", ""),
            population=row.get("population", ""),
            inception=row.get("inception", ""),
            dissolved=row.get("dissolved", ""),
            instance_of_label=row.get("instance_of_label", ""),
            described_by=row.get("described_by", ""),
            description=row.get("description", ""),
        )
    return result


def generate_file(filename, source_path, output_dir):
    """Generate one minimized TSV and return its number of data rows."""
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / filename
    fields = OUTPUT_FIELDS[filename]

    with source_path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, delimiter="\t")
        if reader.fieldnames is None:
            raise ValueError(f"Source TSV has no header: {source_path}")

        with output_path.open("w", encoding="utf-8", newline="") as output:
            writer = csv.DictWriter(
                output,
                fieldnames=fields,
                delimiter="\t",
                lineterminator="\n",
                extrasaction="raise",
            )
            writer.writeheader()
            row_count = 0
            for row in reader:
                if None in row:
                    raise ValueError(
                        f"Malformed TSV row {reader.line_num} in {source_path}"
                    )
                if filename == "geonames_zh.tsv" and not row.get("description", "").strip():
                    continue
                writer.writerow(transform(filename, row))
                row_count += 1

    return row_count


def generate_kima_by_src_id(source_path, original_path, output_path):
    """Write minimized Kima records grouped by their original MEHDIE src_id."""
    src_id_by_record = {}
    with original_path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames is None or not {"id", "src_id"} <= set(reader.fieldnames):
            raise ValueError(f"Original Kima CSV must contain id and src_id: {original_path}")
        for row in reader:
            if None in row:
                raise ValueError(f"Malformed CSV row {reader.line_num} in {original_path}")
            record_id = row["id"]
            src_id = row["src_id"]
            if not record_id or not src_id:
                raise ValueError(f"Missing id or src_id in CSV row {reader.line_num} of {original_path}")
            if record_id in src_id_by_record:
                raise ValueError(f"Duplicate Kima record id {record_id} in {original_path}")
            src_id_by_record[record_id] = src_id

    grouped = {}
    with source_path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, delimiter="\t")
        if reader.fieldnames is None:
            raise ValueError(f"Source TSV has no header: {source_path}")
        for row in reader:
            if None in row:
                raise ValueError(f"Malformed TSV row {reader.line_num} in {source_path}")
            record_id = row["id"]
            if record_id not in src_id_by_record:
                raise ValueError(f"Kima record id {record_id} has no src_id in {original_path}")
            src_id = src_id_by_record[record_id]
            grouped.setdefault(src_id, []).append(row)

    fields = OUTPUT_FIELDS["kima.tsv"]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(
            output,
            fieldnames=fields,
            delimiter="\t",
            lineterminator="\n",
            extrasaction="raise",
        )
        writer.writeheader()
        for src_id, rows in grouped.items():
            result = {"id": src_id}
            for field in fields:
                if field == "id":
                    continue
                values = []
                for row in rows:
                    for value in (row.get(field) or "").split(VALUE_SEPARATOR):
                        value = value.strip()
                        if value and value not in values:
                            values.append(value)
                result[field] = VALUE_SEPARATOR.join(values)
            writer.writerow(result)

    return len(grouped)


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for filename, (folder, source_path) in SOURCES.items():
        if not source_path.is_file():
            raise FileNotFoundError(f"Source TSV not found: {source_path}")
        row_count = generate_file(filename, source_path, OUTPUT_DIR / folder)
        print(f"Wrote {OUTPUT_DIR / folder / filename} ({row_count:,} rows)")

    kima_count = generate_kima_by_src_id(
        OUTPUT_DIR / "MEHDIE" / "kima.tsv",
        ORIGINAL / "MEHDIE" / "kima.csv",
        OUTPUT_DIR / "MEHDIE" / "kima_by_src_id.tsv",
    )
    print(f"Wrote {OUTPUT_DIR / 'MEHDIE' / 'kima_by_src_id.tsv'} ({kima_count:,} rows)")


if __name__ == "__main__":
    main()
