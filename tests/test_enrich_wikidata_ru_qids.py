"""Tests for QID-based GeoNames/Russian-Wikidata linking."""
import pytest

from dataset_preparation.enrich_wikidata_ru_qids import (
    build_ground_truth,
    fetch_wikipedia_sitelinks,
    reuse_qids,
    resolve_label_qid,
    transfer_qids_from_ground_truth,
    write_tsv,
)


def test_wikipedia_sitelinks_follow_only_wikidata_article_links(monkeypatch):
    def fake_post_json(url, values, accept):
        if values["action"] == "sitematrix":
            return {
                "sitematrix": {
                    "0": {
                        "site": [
                            {"dbname": "zhwiki", "url": "https://zh.wikipedia.org"},
                            {"dbname": "enwiki", "url": "https://en.wikipedia.org"},
                            {"dbname": "commonswiki", "url": "https://commons.wikimedia.org"},
                        ]
                    }
                }
            }
        return {
            "entities": {
                "Q1": {
                    "sitelinks": {
                        "zhwiki": {"title": "北京"},
                        "enwiki": {"title": "Beijing"},
                        "commonswiki": {"title": "Category:Beijing"},
                    }
                }
            }
        }

    monkeypatch.setattr(
        "dataset_preparation.enrich_wikidata_ru_qids._post_json",
        fake_post_json,
    )

    assert fetch_wikipedia_sitelinks({"Q1"}) == {
        "Q1": [
            ("zh", "北京", "https://zh.wikipedia.org/wiki/%E5%8C%97%E4%BA%AC"),
            ("en", "Beijing", "https://en.wikipedia.org/wiki/Beijing"),
        ]
    }


def test_label_resolution_requires_unique_item_or_nearby_coordinate():
    row = {"title": "Hissar", "lat": "38.5333", "lon": "68.55"}
    candidates = {
        "Hissar": {
            "Q1": {(38.5264, 68.5381)},
            "Q2": {(35.0, 70.0)},
        }
    }

    assert resolve_label_qid(row, candidates) == "Q1"
    assert resolve_label_qid({"title": "Hissar", "lat": "", "lon": ""}, candidates) == ""
    assert resolve_label_qid({"title": "Unknown", "lat": "0", "lon": "0"}, candidates) == ""


def test_ground_truth_contains_only_shared_qids_and_combines_evidence():
    geonames = [
        {"id": "101", "wikidata_ids": "Q1 | Q2"},
        {"id": "102", "wikidata_ids": "Q1"},
        {"id": "103", "wikidata_ids": ""},
    ]
    wikidata_ru = [
        {"id": "ru-a", "wikidata_id": "Q1"},
        {"id": "ru-b", "wikidata_id": "Q2"},
        {"id": "ru-c", "wikidata_id": ""},
    ]

    assert build_ground_truth(geonames, wikidata_ru) == [
        {"geonames_id": "101", "wikidata_ru_id": "ru-a", "wikidata_ids": "Q1"},
        {"geonames_id": "101", "wikidata_ru_id": "ru-b", "wikidata_ids": "Q2"},
        {"geonames_id": "102", "wikidata_ru_id": "ru-a", "wikidata_ids": "Q1"},
    ]


def test_qid_transfer_uses_unambiguous_existing_cross_language_gold_links():
    ru_rows = [
        {"id": "ru-a", "wikidata_id": "", "wikidata_id_source": ""},
        {"id": "ru-b", "wikidata_id": "Q2", "wikidata_id_source": "ruwiki_sitelink"},
        {"id": "ru-c", "wikidata_id": "", "wikidata_id_source": ""},
    ]
    zh_rows = [
        {"id": "zh-a", "wiki_title": "Page A"},
        {"id": "zh-b", "wiki_title": "Page B"},
        {"id": "zh-c", "wiki_title": "Page C"},
    ]
    gold_rows = [
        {"id_1": "zh-a", "id_2": "ru-a"},
        {"id_1": "zh-b", "id_2": "ru-b"},
        {"id_1": "zh-b", "id_2": "ru-c"},
        {"id_1": "zh-c", "id_2": "ru-c"},
    ]

    enriched, transferred = transfer_qids_from_ground_truth(
        ru_rows,
        zh_rows,
        gold_rows,
        {"Page A": "Q1", "Page B": "Q3", "Page C": "Q4"},
    )

    assert transferred == 1
    assert enriched == [
        {"id": "ru-a", "wikidata_id": "Q1", "wikidata_id_source": "zh_ru_ground_truth"},
        {"id": "ru-b", "wikidata_id": "Q2", "wikidata_id_source": "ruwiki_sitelink"},
        {"id": "ru-c", "wikidata_id": "", "wikidata_id_source": ""},
    ]


def test_reuse_qids_requires_identical_source_records(tmp_path):
    source = [{"id": "ru-a", "title": "Place"}]
    existing = [
        {
            "id": "ru-a",
            "title": "Place",
            "wikidata_id": "Q1",
            "wikidata_id_source": "ruwiki_sitelink",
        }
    ]
    path = tmp_path / "existing.tsv"
    write_tsv(path, list(existing[0]), existing)

    enriched, count = reuse_qids(source, path)

    assert count == 1
    assert enriched[0]["wikidata_id"] == "Q1"
    with pytest.raises(ValueError, match="stale"):
        reuse_qids([{"id": "ru-a", "title": "Changed"}], path)
