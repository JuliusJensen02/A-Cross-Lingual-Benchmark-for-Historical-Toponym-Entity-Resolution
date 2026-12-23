"""Recover Wikidata QIDs for the Russian source and build exact GeoNames links.

Run from the repository root:
    python -m dataset_preparation.enrich_wikidata_ru_qids
"""

import argparse
import csv
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "datasets" / "00_original_datasets" / "Wikidata-zh-ru" / "wikidata_ru.tsv"
GEONAMES = ROOT / "datasets" / "00_original_datasets" / "GeoNames-zh-ru" / "geonames_zh.tsv"
OUTPUT = ROOT / "datasets" / "00_original_datasets" / "Wikidata-zh-ru" / "wikidata_ru_with_qids.tsv"
GROUND_TRUTH = ROOT / "datasets" / "em" / "GeoNames-Wikidata-ru" / "geonames_wikidata_ru.tsv"
WIKIPEDIA_API = "https://ru.wikipedia.org/w/api.php"
CHINESE_WIKIPEDIA_API = "https://zh.wikipedia.org/w/api.php"
WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
USER_AGENT = (
    "HistoricToponymEntityResolution/1.0 "
    "(https://github.com/JuliusJensen02/Contextual-Enrichment-for-Cross-Lingual-Toponym-Entity-Resolution)"
)
API_BATCH_SIZE = 50
SPARQL_BATCH_SIZE = 10
SPARQL_RESULT_LIMIT = 10_000
COORDINATE_TOLERANCE_KM = 5.0
QID_PATTERN = re.compile(r"Q[1-9]\d*\Z")
POINT_PATTERN = re.compile(r"Point\((-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?)\)\Z")
VALUE_SEPARATOR = " | "


def _post_json(url: str, values: dict[str, str], accept: str) -> dict:
    body = urllib.parse.urlencode(values).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"User-Agent": USER_AGENT, "Accept": accept},
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise
            time.sleep(2**attempt)
        except (TimeoutError, urllib.error.URLError):
            if attempt == 3:
                raise
            time.sleep(2**attempt)
    raise RuntimeError(f"Unable to retrieve JSON from {url}")


def fetch_wikipedia_sitelinks(qids: set[str]) -> dict[str, list[tuple[str, str, str]]]:
    """Return exact Wikipedia sitelinks as (language, title, URL) for Wikidata QIDs."""
    matrix = _post_json(
        WIKIDATA_API,
        {"action": "sitematrix", "format": "json"},
        "application/json",
    )
    site_urls = {}
    for group in matrix["sitematrix"].values():
        if not isinstance(group, dict):
            continue
        for site in group.get("site", []):
            site_id = site.get("dbname", "")
            site_url = site.get("url", "").rstrip("/")
            host = urllib.parse.urlsplit(site_url).hostname or ""
            if site_id and site_url and (
                host == "wikipedia.org" or host.endswith(".wikipedia.org")
            ):
                site_urls[site_id] = site_url

    result = defaultdict(list)
    ordered_qids = sorted(qids)
    for start in range(0, len(ordered_qids), API_BATCH_SIZE):
        batch = ordered_qids[start : start + API_BATCH_SIZE]
        data = _post_json(
            WIKIDATA_API,
            {
                "action": "wbgetentities",
                "ids": "|".join(batch),
                "props": "sitelinks",
                "format": "json",
            },
            "application/json",
        )
        if "error" in data:
            raise RuntimeError(f"Wikidata API error: {data['error']}")
        for qid, entity in data.get("entities", {}).items():
            for site_id, sitelink in entity.get("sitelinks", {}).items():
                site_url = site_urls.get(site_id)
                if not site_url:
                    continue
                title = sitelink.get("title", "")
                language = site_id[:-4] if site_id.endswith("wiki") else ""
                if title and language:
                    page = urllib.parse.quote(
                        title.replace(" ", "_"),
                        safe="()'_,.-~!$&*+=:@",
                    )
                    result[qid].append(
                        (language, title, f"{site_url}/wiki/{page}")
                    )
        time.sleep(0.1)
    return result


def fetch_sitelink_qids(titles: set[str], api_url: str = WIKIPEDIA_API) -> dict[str, str]:
    """Resolve Wikipedia page titles to their directly linked Wikidata items."""
    result = {}
    ordered_titles = sorted(titles)
    for start in range(0, len(ordered_titles), API_BATCH_SIZE):
        batch = ordered_titles[start : start + API_BATCH_SIZE]
        data = _post_json(
            api_url,
            {
                "action": "query",
                "format": "json",
                "redirects": "1",
                "prop": "pageprops",
                "ppprop": "wikibase_item",
                "titles": "|".join(batch),
            },
            "application/json",
        )
        if "error" in data:
            raise RuntimeError(f"Russian Wikipedia API error: {data['error']}")
        query = data["query"]
        aliases = {
            entry["from"]: entry["to"]
            for entry in query.get("normalized", []) + query.get("redirects", [])
        }
        pages = {page["title"]: page for page in query["pages"].values()}
        for title in batch:
            resolved = title
            visited = set()
            while resolved in aliases and resolved not in visited:
                visited.add(resolved)
                resolved = aliases[resolved]
            page = pages.get(resolved)
            qid = page.get("pageprops", {}).get("wikibase_item", "") if page else ""
            if qid and QID_PATTERN.fullmatch(qid):
                result[title] = qid
        time.sleep(0.1)
    return result


def _query_label_batch(labels: list[str]) -> list[dict]:
    terms = " ".join(f"{json.dumps(label, ensure_ascii=False)}@ru" for label in labels)
    query = (
        "SELECT ?label ?item ?coord WHERE { "
        f"VALUES ?label {{ {terms} }} "
        "?item rdfs:label ?label . "
        "OPTIONAL { ?item wdt:P625 ?coord } "
        f"}} LIMIT {SPARQL_RESULT_LIMIT}"
    )
    data = _post_json(
        WIKIDATA_SPARQL,
        {"query": query, "format": "json"},
        "application/sparql-results+json",
    )
    bindings = data["results"]["bindings"]
    if len(bindings) >= SPARQL_RESULT_LIMIT:
        if len(labels) == 1:
            raise RuntimeError(f"Too many Wikidata label matches to resolve safely for {labels[0]!r}")
        middle = len(labels) // 2
        return _query_label_batch(labels[:middle]) + _query_label_batch(labels[middle:])
    return bindings


def fetch_label_candidates(labels: set[str]) -> dict[str, dict[str, set[tuple[float, float]]]]:
    """Return exact Russian-label matches and their available (latitude, longitude) points."""
    candidates = defaultdict(lambda: defaultdict(set))
    ordered_labels = sorted(labels)
    for start in range(0, len(ordered_labels), SPARQL_BATCH_SIZE):
        batch = ordered_labels[start : start + SPARQL_BATCH_SIZE]
        for binding in _query_label_batch(batch):
            label = binding["label"]["value"]
            qid = binding["item"]["value"].rsplit("/", 1)[-1]
            if not QID_PATTERN.fullmatch(qid):
                continue
            point = binding.get("coord", {}).get("value", "")
            match = POINT_PATTERN.fullmatch(point)
            if match:
                longitude, latitude = map(float, match.groups())
                candidates[label][qid].add((latitude, longitude))
            else:
                candidates[label][qid]
        time.sleep(0.2)
    return candidates


def _row_coordinates(row: dict[str, str]) -> tuple[float, float] | None:
    try:
        return float(row["lat"]), float(row["lon"])
    except (ValueError, KeyError):
        return None


def _distance_km(left: tuple[float, float], right: tuple[float, float]) -> float:
    lat1, lon1 = map(math.radians, left)
    lat2, lon2 = map(math.radians, right)
    delta_lat = lat2 - lat1
    delta_lon = lon2 - lon1
    value = math.sin(delta_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    return 6371.0088 * 2 * math.asin(math.sqrt(value))


def resolve_label_qid(
    row: dict[str, str],
    candidates: dict[str, dict[str, set[tuple[float, float]]]],
) -> str:
    """Use a unique exact Russian label, or a uniquely nearby candidate, never fuzzy text."""
    matches = candidates.get(row["title"], {})
    if len(matches) == 1:
        return next(iter(matches))
    coordinates = _row_coordinates(row)
    if coordinates is None:
        return ""
    nearby = {
        qid
        for qid, points in matches.items()
        if any(_distance_km(coordinates, point) <= COORDINATE_TOLERANCE_KM for point in points)
    }
    return next(iter(nearby)) if len(nearby) == 1 else ""


def recover_qids(rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], int]:
    titles = {row["wiki_title"] for row in rows if row["wiki_title"]}
    print(f"Resolving {len(titles):,} Russian Wikipedia page titles.", flush=True)
    sitelink_qids = fetch_sitelink_qids(titles)
    unresolved = [row for row in rows if not sitelink_qids.get(row["wiki_title"], "")]
    labels = {row["title"] for row in unresolved if row["title"]}
    print(f"Checking {len(labels):,} remaining exact Russian labels.", flush=True)
    label_candidates = fetch_label_candidates(labels)

    enriched = []
    mapped = 0
    for row in rows:
        result = row.copy()
        qid = sitelink_qids.get(row["wiki_title"], "")
        source = "ruwiki_sitelink" if qid else ""
        if not qid:
            qid = resolve_label_qid(row, label_candidates)
            if qid:
                source = "unique_ru_label"
                if len(label_candidates[row["title"]]) > 1:
                    source = "ru_label_and_coordinates"
        result["wikidata_id"] = qid
        result["wikidata_id_source"] = source
        mapped += bool(qid)
        enriched.append(result)
    return enriched, mapped


def reuse_qids(rows: list[dict[str, str]], existing_path: Path) -> tuple[list[dict[str, str]], int]:
    """Reuse a prior recovery only when it is demonstrably for the same source records."""
    _, existing_rows = read_tsv(existing_path)
    existing_by_id = {row["id"]: row for row in existing_rows}
    if len(existing_by_id) != len(rows) or set(existing_by_id) != {row["id"] for row in rows}:
        raise ValueError(f"{existing_path} does not contain the same record IDs as the source")
    enriched = []
    mapped = 0
    for row in rows:
        previous = existing_by_id[row["id"]]
        if any(previous.get(field) != row[field] for field in row):
            raise ValueError(f"{existing_path} is stale for source record {row['id']}")
        result = row.copy()
        result["wikidata_id"] = previous["wikidata_id"]
        result["wikidata_id_source"] = previous["wikidata_id_source"]
        mapped += bool(result["wikidata_id"])
        enriched.append(result)
    return enriched, mapped


def transfer_qids_from_ground_truth(
    ru_rows: list[dict[str, str]],
    zh_rows: list[dict[str, str]],
    gold_rows: list[dict[str, str]],
    zh_page_qids: dict[str, str],
) -> tuple[list[dict[str, str]], int]:
    """Transfer an ID only through a benchmark gold link and a Chinese Wikipedia sitelink."""
    ru_by_id = {row["id"]: row for row in ru_rows}
    zh_by_id = {row["id"]: row for row in zh_rows}
    qids_by_ru_id = defaultdict(set)
    for link in gold_rows:
        ru_row = ru_by_id[link["id_2"]]
        zh_row = zh_by_id[link["id_1"]]
        if not ru_row["wikidata_id"]:
            qid = zh_page_qids.get(zh_row["wiki_title"], "")
            if qid:
                qids_by_ru_id[ru_row["id"]].add(qid)

    transferred = 0
    enriched = []
    for row in ru_rows:
        result = row.copy()
        candidates = qids_by_ru_id[row["id"]]
        if not result["wikidata_id"] and len(candidates) == 1:
            result["wikidata_id"] = next(iter(candidates))
            result["wikidata_id_source"] = "zh_ru_ground_truth"
            transferred += 1
        enriched.append(result)
    return enriched, transferred


def build_ground_truth(
    geonames_rows: list[dict[str, str]],
    wikidata_rows: list[dict[str, str]],
) -> list[dict[str, str]]:
    geonames_by_qid = defaultdict(set)
    wikidata_by_qid = defaultdict(set)
    for row in geonames_rows:
        for qid in row["wikidata_ids"].split(VALUE_SEPARATOR):
            if qid:
                geonames_by_qid[qid].add(row["id"])
    for row in wikidata_rows:
        if row["wikidata_id"]:
            wikidata_by_qid[row["wikidata_id"]].add(row["id"])

    shared_qids = defaultdict(set)
    for qid in geonames_by_qid.keys() & wikidata_by_qid.keys():
        for geoname_id in geonames_by_qid[qid]:
            for wikidata_ru_id in wikidata_by_qid[qid]:
                shared_qids[(geoname_id, wikidata_ru_id)].add(qid)
    return [
        {
            "geonames_id": geoname_id,
            "wikidata_ru_id": wikidata_ru_id,
            "wikidata_ids": VALUE_SEPARATOR.join(sorted(qids)),
        }
        for (geoname_id, wikidata_ru_id), qids in sorted(shared_qids.items())
    ]


def read_tsv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, delimiter="\t")
        if reader.fieldnames is None:
            raise ValueError(f"No header found in {path}")
        return reader.fieldnames, list(reader)


def write_tsv(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=fields, delimiter="\t", lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--geonames", type=Path, default=GEONAMES)
    parser.add_argument(
        "--zh-source",
        type=Path,
        default=ROOT / "datasets" / "00_original_datasets" / "Wikidata-zh-ru" / "wikidata_zh.tsv",
    )
    parser.add_argument(
        "--zh-ru-ground-truth",
        type=Path,
        default=ROOT / "datasets" / "em" / "Wikidata-zh-ru" / "em.tsv",
    )
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--ground-truth", type=Path, default=GROUND_TRUTH)
    parser.add_argument("--reuse-qids-from", type=Path, help="Reuse IDs from a prior enriched file for the same source")
    args = parser.parse_args()

    source_fields, source_rows = read_tsv(args.source)
    if args.reuse_qids_from:
        enriched_rows, mapped = reuse_qids(source_rows, args.reuse_qids_from)
    else:
        enriched_rows, mapped = recover_qids(source_rows)
    _, zh_rows = read_tsv(args.zh_source)
    _, existing_gold_rows = read_tsv(args.zh_ru_ground_truth)
    zh_by_id = {row["id"]: row for row in zh_rows}
    ru_by_id = {row["id"]: row for row in enriched_rows}
    linked_zh_titles = {
        zh_by_id[link["id_1"]]["wiki_title"]
        for link in existing_gold_rows
        if not ru_by_id[link["id_2"]]["wikidata_id"] and zh_by_id[link["id_1"]]["wiki_title"]
    }
    zh_page_qids = fetch_sitelink_qids(linked_zh_titles, CHINESE_WIKIPEDIA_API)
    enriched_rows, transferred = transfer_qids_from_ground_truth(
        enriched_rows,
        zh_rows,
        existing_gold_rows,
        zh_page_qids,
    )
    mapped += transferred
    write_tsv(args.output, source_fields + ["wikidata_id", "wikidata_id_source"], enriched_rows)
    _, geonames_rows = read_tsv(args.geonames)
    ground_truth = build_ground_truth(geonames_rows, enriched_rows)
    write_tsv(
        args.ground_truth,
        ["geonames_id", "wikidata_ru_id", "wikidata_ids"],
        ground_truth,
    )
    print(
        f"Recovered {mapped:,}/{len(enriched_rows):,} Wikidata QIDs "
        f"({transferred:,} via existing zh-ru gold links); "
        f"wrote {len(ground_truth):,} exact GeoNames links.",
        flush=True,
    )


if __name__ == "__main__":
    main()
