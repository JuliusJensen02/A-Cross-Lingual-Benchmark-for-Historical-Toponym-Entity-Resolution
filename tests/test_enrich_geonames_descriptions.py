import csv
import zipfile

from dataset_preparation import enrich_geonames_descriptions as enrichment
from dataset_preparation.minimize_datasets import generate_file


def _alternate_name(geoname_id, language, name):
    return ["1", geoname_id, language, name, "0", "0", "0", "0", "", ""]


def test_only_direct_wikipedia_article_urls_are_accepted():
    assert enrichment.parse_wikipedia_url(
        "https://zh.wikipedia.org/wiki/%E5%8C%97%E4%BA%AC"
    ) == ("zh.wikipedia.org", "zh", "北京")
    assert enrichment.parse_wikipedia_url("https://example.com/wiki/Place") is None
    assert enrichment.parse_wikipedia_url("https://en.wikipedia.org/w/index.php?title=Place") is None


def test_language_priority_prefers_standard_chinese_then_english_and_russian():
    candidates = [
        enrichment.PageCandidate("1", "zh-yue", "zh-yue.wikipedia.org", "Yue", "url"),
        enrichment.PageCandidate("1", "ru", "ru.wikipedia.org", "Russian", "url"),
        enrichment.PageCandidate("1", "zh", "zh.wikipedia.org", "Chinese", "url"),
        enrichment.PageCandidate("1", "en", "en.wikipedia.org", "English", "url"),
    ]

    ordered = sorted(
        candidates,
        key=lambda candidate: (
            *enrichment._language_priority(candidate.language),
            candidate.host,
            candidate.title.casefold(),
        ),
    )

    assert [candidate.language for candidate in ordered] == ["zh", "zh-yue", "en", "ru"]


def test_direct_geonames_links_are_loaded_only_for_requested_records(tmp_path):
    archive_path = tmp_path / "alternateNamesV2.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(
            "alternateNamesV2.txt",
            "\n".join(
                "\t".join(row)
                for row in [
                    _alternate_name("1", "link", "https://en.wikipedia.org/wiki/Place"),
                    _alternate_name("1", "link", "https://example.com/wiki/Place"),
                    _alternate_name("2", "link", "https://en.wikipedia.org/wiki/Other"),
                    _alternate_name("1", "en", "Ordinary alternate name"),
                ]
            ),
        )

    assert enrichment.load_direct_wikipedia_urls(archive_path, {"1"}) == {
        "1": ["https://en.wikipedia.org/wiki/Place"]
    }


def test_source_direct_links_are_reused_without_an_archive(tmp_path):
    source = tmp_path / "source.tsv"
    source.write_text(
        "id\twikipedia_urls\n"
        "1\thttps://en.wikipedia.org/wiki/Place | https://example.com/wiki/Place\n",
        encoding="utf-8",
    )

    assert enrichment.direct_wikipedia_urls_from_source(source) == {
        "1": ["https://en.wikipedia.org/wiki/Place"]
    }


def test_summaries_require_the_exact_qid_for_qid_sitelinks(monkeypatch):
    candidates = {
        "1": [
            enrichment.PageCandidate(
                "1", "zh", "zh.wikipedia.org", "Page", "https://zh.wikipedia.org/wiki/Page",
                {"Q1"}, from_qid_sitelink=True,
            ),
            enrichment.PageCandidate(
                "1", "en", "en.wikipedia.org", "Place", "https://en.wikipedia.org/wiki/Place",
                {"Q1"}, from_qid_sitelink=True,
            ),
        ]
    }
    calls = []

    def fake_fetch(host, titles):
        calls.append((host, titles))
        if host == "zh.wikipedia.org":
            return {"Page": {"extract": "wrong entity", "pageprops": {"wikibase_item": "Q2"}}}
        return {"Place": {"extract": "Correct description", "pageprops": {"wikibase_item": "Q1"}}}

    monkeypatch.setattr(enrichment, "fetch_page_extracts", fake_fetch)

    assert enrichment.fetch_descriptions(candidates) == {
        "1": {
            "description": "Correct description",
            "description_language": "en",
            "wikipedia_url": "https://en.wikipedia.org/wiki/Place",
            "wikipedia_link_source": "Wikidata sitelink",
        }
    }
    assert [host for host, _ in calls] == ["zh.wikipedia.org", "en.wikipedia.org"]


def test_enrichment_writes_provenance_and_minimizes_description(tmp_path, monkeypatch):
    source = tmp_path / "source.tsv"
    source.write_text(
        "id\ttitle\ttitle_zh\tname_variants\tgeoname_name\tascii_name\tlat\tlon\t"
        "feature_class\tfeature_code\tcountry_code\tpopulation\twikidata_ids\n"
        "1\t北京\t北京\t\tBeijing\tBeijing\t39.9\t116.4\tP\tPPLC\tCN\t100\tQ1\n",
        encoding="utf-8",
    )
    archive_path = tmp_path / "alternateNamesV2.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(
            "alternateNamesV2.txt",
            "\t".join(
                _alternate_name("1", "link", "https://en.wikipedia.org/wiki/Beijing")
            ),
        )

    monkeypatch.setattr(
        enrichment,
        "fetch_wikipedia_sitelinks",
        lambda qids: {
            "Q1": [("zh", "北京", "https://zh.wikipedia.org/wiki/%E5%8C%97%E4%BA%AC")]
        },
    )
    monkeypatch.setattr(
        enrichment,
        "fetch_page_extracts",
        lambda host, titles: {
            titles[0]: {
                "extract": "Beijing is the capital\n\t of China.\r\n",
                "pageprops": {"wikibase_item": "Q1"},
            }
        },
    )
    cleaned = tmp_path / "cleaned" / "geonames_zh.tsv"

    assert enrichment.enrich_geonames_descriptions(source, cleaned, archive_path) == (1, 1)
    with cleaned.open(encoding="utf-8", newline="") as file:
        cleaned_row = next(csv.DictReader(file, delimiter="\t"))
    assert cleaned_row["description"] == "Beijing is the capital of China."
    assert cleaned_row["description_language"] == "zh"
    assert cleaned_row["wikipedia_url"] == "https://zh.wikipedia.org/wiki/%E5%8C%97%E4%BA%AC"
    assert cleaned_row["wikipedia_urls"] == "https://en.wikipedia.org/wiki/Beijing"
    assert cleaned_row["wikipedia_link_source"] == "Wikidata sitelink"

    output_dir = tmp_path / "minimized"
    generate_file("geonames_zh.tsv", cleaned, output_dir)
    with (output_dir / "geonames_zh.tsv").open(encoding="utf-8", newline="") as file:
        minimized_row = next(csv.DictReader(file, delimiter="\t"))
    assert minimized_row["description"] == "Beijing is the capital of China."
    assert "wikidata_ids" not in minimized_row
