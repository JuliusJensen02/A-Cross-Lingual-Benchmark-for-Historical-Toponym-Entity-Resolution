"""Add directly linked Wikipedia lead extracts to the cleaned GeoNames dataset.

Run from the repository root:
    python -m dataset_preparation.enrich_geonames_descriptions

Only GeoNames alternate-name links and Wikidata sitelinks for the record's own QIDs are
followed. No title searches, coordinate lookups, or nearby-article matching are performed.
"""

import argparse
import csv
import io
import tempfile
import time
import urllib.request
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlsplit

from dataset_preparation.enrich_wikidata_ru_qids import (
    _post_json,
    fetch_wikipedia_sitelinks,
)
from dataset_preparation.load_geonames import ALTERNATE_NAMES_URL, VALUE_SEPARATOR
from dataset_preparation.minimize_datasets import (
    CLEANED_GEONAMES_FIELDS,
    clean_geonames,
    normalize_description,
)

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "datasets" / "00_original_datasets" / "GeoNames-zh-ru" / "geonames_zh.tsv"
OUTPUT = ROOT / "datasets" / "01_cleaned_datasets" / "GeoNames-zh-ru" / "geonames_zh.tsv"
PAGE_BATCH_SIZE = 50
WIKIPEDIA_SUMMARY_FIELDS = "extracts|pageprops"


@dataclass
class PageCandidate:
    record_id: str
    language: str
    host: str
    title: str
    url: str
    expected_qids: set[str] = field(default_factory=set)
    direct_geonames_link: bool = False
    from_qid_sitelink: bool = False


def parse_wikipedia_url(url: str) -> tuple[str, str, str] | None:
    """Return (host, language, title) only for direct Wikipedia article URLs."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").casefold()
    if (
        parts.scheme not in {"http", "https"}
        or not host.endswith(".wikipedia.org")
        or not parts.path.startswith("/wiki/")
    ):
        return None

    labels = host.split(".")
    language = labels[0]
    if language == "m" and len(labels) > 3:
        language = labels[1]
    if len(labels) > 2 and labels[1] == "m":
        host = f"{language}.wikipedia.org"
    title = unquote(parts.path[len("/wiki/") :]).replace("_", " ").strip()
    if not language or not title:
        return None
    return host, language, title


def _language_priority(language: str) -> tuple[int, str]:
    language = language.casefold().replace("_", "-")
    if language == "zh":
        return 0, language
    if language.startswith("zh-"):
        return 1, language
    if language == "en":
        return 2, language
    if language == "ru":
        return 3, language
    return 4, language


def build_page_candidates(
    rows: list[dict[str, str]],
    direct_urls: dict[str, list[str]],
    sitelinks: dict[str, list[tuple[str, str, str]]],
) -> dict[str, list[PageCandidate]]:
    """Build candidates only from direct GeoNames URLs and exact QID sitelinks."""
    candidates_by_record: dict[str, dict[tuple[str, str], PageCandidate]] = {}
    for row in rows:
        record_id = row["id"]
        record_qids = {
            qid.strip()
            for qid in row.get("wikidata_ids", "").split(VALUE_SEPARATOR)
            if qid.strip()
        }
        by_page: dict[tuple[str, str], PageCandidate] = {}

        for url in direct_urls.get(record_id, []):
            parsed = parse_wikipedia_url(url)
            if not parsed:
                continue
            host, language, title = parsed
            candidate = PageCandidate(
                record_id,
                language,
                host,
                title,
                url,
                set(record_qids),
                direct_geonames_link=True,
            )
            by_page[(host, title.casefold())] = candidate

        for qid in record_qids:
            for language, title, url in sitelinks.get(qid, []):
                parsed = parse_wikipedia_url(url)
                if not parsed:
                    continue
                host, parsed_language, parsed_title = parsed
                key = (host, parsed_title.casefold())
                candidate = by_page.get(key)
                if candidate is None:
                    candidate = PageCandidate(
                        record_id,
                        parsed_language,
                        host,
                        parsed_title,
                        url,
                    )
                    by_page[key] = candidate
                candidate.expected_qids.add(qid)
                candidate.from_qid_sitelink = True

        candidates_by_record[record_id] = by_page

    return {
        record_id: sorted(
            candidates.values(),
            key=lambda candidate: (
                *_language_priority(candidate.language),
                candidate.host,
                candidate.title.casefold(),
            ),
        )
        for record_id, candidates in candidates_by_record.items()
    }


def load_direct_wikipedia_urls(
    alternate_names_zip: Path,
    record_ids: set[str],
) -> dict[str, list[str]]:
    """Read GeoNames' explicit Wikipedia links for the selected GeoNames IDs."""
    urls: dict[str, list[str]] = defaultdict(list)
    with zipfile.ZipFile(alternate_names_zip) as archive:
        member = next(
            (name for name in archive.namelist() if name.endswith("alternateNamesV2.txt")),
            None,
        )
        if member is None:
            raise ValueError(f"No alternateNamesV2.txt member in {alternate_names_zip}")
        with archive.open(member) as raw, io.TextIOWrapper(
            raw, encoding="utf-8", newline=""
        ) as source:
            for row in csv.reader(source, delimiter="\t"):
                if len(row) != 10:
                    raise ValueError(
                        f"Expected 10 GeoNames alternate-name columns, got {len(row)}"
                    )
                _, geoname_id, language, name, *_ = row
                if geoname_id not in record_ids or language.casefold() != "link":
                    continue
                if parse_wikipedia_url(name) and name not in urls[geoname_id]:
                    urls[geoname_id].append(name)
    return urls


def direct_wikipedia_urls_from_source(source_path: Path) -> dict[str, list[str]] | None:
    """Return stored direct URLs, or None when the source predates that column."""
    with source_path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, delimiter="\t")
        if reader.fieldnames is None:
            raise ValueError(f"No header found in {source_path}")
        if "wikipedia_urls" not in reader.fieldnames:
            return None
        urls = {}
        for row in reader:
            direct_urls = [
                url
                for url in row["wikipedia_urls"].split(VALUE_SEPARATOR)
                if parse_wikipedia_url(url)
            ]
            urls[row["id"]] = list(dict.fromkeys(direct_urls))
        return urls


def fetch_page_extracts(host: str, titles: list[str]) -> dict[str, dict]:
    """Fetch lead extracts for exact Wikipedia titles, without searching by title."""
    results = {}
    for start in range(0, len(titles), PAGE_BATCH_SIZE):
        batch = titles[start : start + PAGE_BATCH_SIZE]
        data = _post_json(
            f"https://{host}/w/api.php",
            {
                "action": "query",
                "format": "json",
                "prop": WIKIPEDIA_SUMMARY_FIELDS,
                "exintro": "1",
                "explaintext": "1",
                "redirects": "1",
                "titles": "|".join(batch),
            },
            "application/json",
        )
        if "error" in data:
            raise RuntimeError(f"Wikipedia API error for {host}: {data['error']}")

        query = data.get("query", {})
        aliases = {
            _normalize_title(entry["from"]): _normalize_title(entry["to"])
            for entry in query.get("normalized", []) + query.get("redirects", [])
        }
        pages = {
            _normalize_title(page["title"]): page
            for page in query.get("pages", {}).values()
            if page.get("title")
        }
        for title in batch:
            resolved = _normalize_title(title)
            visited = set()
            while resolved in aliases and resolved not in visited:
                visited.add(resolved)
                resolved = aliases[resolved]
            page = pages.get(resolved)
            if page:
                results[title] = page
        time.sleep(0.1)
    return results


def _normalize_title(title: str) -> str:
    return " ".join(title.replace("_", " ").split()).casefold()


def _page_is_valid(candidate: PageCandidate, page: dict) -> bool:
    if "disambiguation" in page.get("pageprops", {}):
        return False
    page_qid = page.get("pageprops", {}).get("wikibase_item", "")
    if page_qid and candidate.expected_qids and page_qid not in candidate.expected_qids:
        return False
    if candidate.from_qid_sitelink and not candidate.direct_geonames_link:
        return page_qid in candidate.expected_qids
    return True


def fetch_descriptions(
    candidates_by_record: dict[str, list[PageCandidate]],
) -> dict[str, dict[str, str]]:
    """Fetch the first usable directly linked page, preferring Chinese, then English."""
    next_candidate = {record_id: 0 for record_id in candidates_by_record}
    descriptions = {}
    page_cache: dict[tuple[str, str], dict | None] = {}

    while True:
        selected: dict[str, list[PageCandidate]] = defaultdict(list)
        for record_id, candidates in candidates_by_record.items():
            if record_id in descriptions:
                continue
            index = next_candidate[record_id]
            if index < len(candidates):
                candidate = candidates[index]
                next_candidate[record_id] += 1
                selected[candidate.host].append(candidate)
        if not selected:
            break

        for host, candidates in selected.items():
            titles_to_fetch = []
            seen = set()
            for candidate in candidates:
                key = (host, _normalize_title(candidate.title))
                if key not in page_cache and key not in seen:
                    titles_to_fetch.append(candidate.title)
                    seen.add(key)
            for start in range(0, len(titles_to_fetch), PAGE_BATCH_SIZE):
                batch = titles_to_fetch[start : start + PAGE_BATCH_SIZE]
                page_cache.update(
                    {
                        (host, _normalize_title(title)): page
                        for title, page in fetch_page_extracts(host, batch).items()
                    }
                )
                for title in batch:
                    page_cache.setdefault((host, _normalize_title(title)), None)

            for candidate in candidates:
                page = page_cache.get((host, _normalize_title(candidate.title)))
                if not page or not _page_is_valid(candidate, page):
                    continue
                extract = normalize_description(page.get("extract", ""))
                if not extract:
                    continue
                descriptions[candidate.record_id] = {
                    "description": extract,
                    "description_language": candidate.language,
                    "wikipedia_url": candidate.url,
                    "wikipedia_link_source": _link_source(candidate),
                }

    return descriptions


def _link_source(candidate: PageCandidate) -> str:
    if candidate.direct_geonames_link and candidate.from_qid_sitelink:
        return "GeoNames link + Wikidata sitelink"
    if candidate.direct_geonames_link:
        return "GeoNames alternate-name link"
    return "Wikidata sitelink"


def _download_alternate_names(destination: Path) -> None:
    request = urllib.request.Request(
        ALTERNATE_NAMES_URL,
        headers={"User-Agent": "HistoricToponymEntityResolution/1.0"},
    )
    with urllib.request.urlopen(request, timeout=120) as response, destination.open("wb") as output:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            output.write(chunk)


def enrich_geonames_descriptions(
    source_path: Path,
    output_path: Path,
    alternate_names_zip: Path | None = None,
) -> tuple[int, int]:
    """Generate the cleaned GeoNames TSV with descriptions from direct Wikipedia links."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cleaned_temp = output_path.with_name(output_path.name + ".base.tmp")
    output_temp = output_path.with_name(output_path.name + ".tmp")
    try:
        clean_geonames(source_path, cleaned_temp)
        with cleaned_temp.open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file, delimiter="\t"))
        record_ids = {row["id"] for row in rows}

        direct_urls = direct_wikipedia_urls_from_source(source_path)
        if direct_urls is not None:
            descriptions = _enrich_rows(rows, direct_urls)
        elif alternate_names_zip:
            direct_urls = load_direct_wikipedia_urls(alternate_names_zip, record_ids)
            descriptions = _enrich_rows(rows, direct_urls)
        else:
            with tempfile.TemporaryDirectory(prefix="geonames-wikipedia-") as directory:
                archive_path = Path(directory) / "alternateNamesV2.zip"
                _download_alternate_names(archive_path)
                direct_urls = load_direct_wikipedia_urls(archive_path, record_ids)
                descriptions = _enrich_rows(rows, direct_urls)

        with output_temp.open("w", encoding="utf-8", newline="") as output:
            writer = csv.DictWriter(
                output,
                fieldnames=CLEANED_GEONAMES_FIELDS,
                delimiter="\t",
                lineterminator="\n",
                extrasaction="raise",
            )
            writer.writeheader()
            for row in rows:
                row["wikipedia_urls"] = VALUE_SEPARATOR.join(direct_urls.get(row["id"], []))
                row.update(descriptions.get(row["id"], {}))
                writer.writerow(row)
        output_temp.replace(output_path)
        return len(rows), len(descriptions)
    finally:
        for temporary in (cleaned_temp, output_temp):
            if temporary.exists():
                temporary.unlink()


def _enrich_rows(
    rows: list[dict[str, str]],
    direct_urls: dict[str, list[str]],
) -> dict[str, dict[str, str]]:
    qids = {
        qid.strip()
        for row in rows
        for qid in row.get("wikidata_ids", "").split(VALUE_SEPARATOR)
        if qid.strip()
    }
    sitelinks = fetch_wikipedia_sitelinks(qids) if qids else {}
    candidates = build_page_candidates(rows, direct_urls, sitelinks)
    return fetch_descriptions(candidates)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument(
        "--alternate-names-zip",
        type=Path,
        help="Reuse a downloaded GeoNames alternateNamesV2.zip instead of downloading it",
    )
    args = parser.parse_args()
    rows, described = enrich_geonames_descriptions(
        args.source,
        args.output,
        args.alternate_names_zip,
    )
    print(f"Wrote {rows:,} cleaned GeoNames records; {described:,} have Wikipedia descriptions.")


if __name__ == "__main__":
    main()
