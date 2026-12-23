"""Tests for the GeoNames Chinese-name and Wikidata-link extraction."""
import csv
import io
import zipfile

from dataset_preparation.load_geonames import (
    extract_geonames,
    limit_existing_dataset,
    process_archives,
    select_geoname_ids,
)


def _geoname(geoname_id, name, lat, lon):
    return [
        geoname_id, name, name, "", lat, lon, "P", "PPL", "CN", "", "", "", "", "", "100", "", "", "", ""
    ]


def _alternate_name(geoname_id, language, name, preferred="0"):
    return ["1", geoname_id, language, name, preferred, "0", "0", "0", "", ""]


def test_extracts_chinese_titles_and_all_wikidata_ids_inside_bounds():
    geonames = io.StringIO(
        "\n".join(
            "\t".join(row)
            for row in [
                _geoname("1", "Example", "20", "80"),
                _geoname("2", "Outside", "60", "80"),
            ]
        )
    )
    alternate_names = io.StringIO(
        "\n".join(
            "\t".join(row)
            for row in [
                _alternate_name("1", "zh-Hans", "示例", "1"),
                _alternate_name("1", "zh", "例子"),
                _alternate_name("1", "zh-Latn", "Shili", "1"),
                _alternate_name("1", "wkdt", "Q123"),
                _alternate_name("1", "wkdt", "Q456"),
                _alternate_name("1", "link", "https://en.wikipedia.org/wiki/Example"),
                _alternate_name("1", "link", "https://example.com/wiki/Example"),
                _alternate_name("1", "en", "Example"),
                _alternate_name("2", "zh", "外部"),
                _alternate_name("2", "wkdt", "Q789"),
            ]
        )
    )
    output = io.StringIO()

    rows, linked_rows = extract_geonames(geonames, alternate_names, output, (10, 50, 70, 100))

    result = list(csv.DictReader(io.StringIO(output.getvalue()), delimiter="\t"))
    assert rows == linked_rows == 1
    assert result[0]["id"] == "1"
    assert result[0]["title"] == "示例"
    assert result[0]["title_zh"] == "示例 | 例子"
    assert result[0]["name_variants"] == "例子"
    assert result[0]["wikidata_ids"] == "Q123 | Q456"
    assert result[0]["wikipedia_urls"] == "https://en.wikipedia.org/wiki/Example"


def test_keeps_chinese_named_features_without_wikidata_link():
    geonames = io.StringIO("\t".join(_geoname("1", "Example", "20", "80")))
    alternate_names = io.StringIO("\t".join(_alternate_name("1", "zh", "示例")))
    output = io.StringIO()

    rows, linked_rows = extract_geonames(geonames, alternate_names, output, (10, 50, 70, 100))

    assert rows == 1
    assert linked_rows == 0
    assert list(csv.DictReader(io.StringIO(output.getvalue()), delimiter="\t"))[0]["wikidata_ids"] == ""


def test_process_archives_reads_official_dump_member_names(tmp_path):
    source = tmp_path / "wikidata_ru.tsv"
    source.write_text("id\ttitle\tlat\tlon\nru1\tTest\t20\t80\n", encoding="utf-8")
    geonames_zip = tmp_path / "allCountries.zip"
    alternate_names_zip = tmp_path / "alternateNamesV2.zip"
    with zipfile.ZipFile(geonames_zip, "w") as archive:
        archive.writestr("allCountries.txt", "\t".join(_geoname("1", "Example", "20", "80")))
    with zipfile.ZipFile(alternate_names_zip, "w") as archive:
        archive.writestr("alternateNamesV2.txt", "\t".join(_alternate_name("1", "zh", "示例")))
    output = tmp_path / "geonames_zh.tsv"

    assert process_archives(geonames_zip, alternate_names_zip, source, output) == (1, 0)
    result = list(csv.DictReader(io.StringIO(output.read_text(encoding="utf-8")), delimiter="\t"))
    assert result[0]["title"] == "示例"


def test_entity_limit_prioritizes_linked_features_deterministically():
    entity_ids = ["1", "2", "3", "4", "5"]
    linked_ids = {"1", "2"}

    selected = select_geoname_ids(entity_ids, linked_ids, 3)

    assert {"1", "2"} <= selected
    assert len(selected) == 3
    assert selected == select_geoname_ids(entity_ids, linked_ids, 3)


def test_existing_extract_can_be_limited_without_dropping_linked_rows(tmp_path):
    source = tmp_path / "source.tsv"
    source.write_text(
        "id\ttitle\tfeature_class\twikidata_ids\n"
        "1\t一\tP\tQ1\n"
        "2\t二\tP\tQ2\n"
        "3\t三\tP\t\n"
        "4\t四\tP\t\n"
        "5\t五\tA\tQ5\n",
        encoding="utf-8",
    )
    output = tmp_path / "limited.tsv"

    assert limit_existing_dataset(source, output, 3) == (3, 2)
    rows = list(csv.DictReader(io.StringIO(output.read_text(encoding="utf-8")), delimiter="\t"))
    assert len(rows) == 3
    assert {row["id"] for row in rows if row["wikidata_ids"]} == {"1", "2"}
    assert {row["feature_class"] for row in rows} == {"P"}
