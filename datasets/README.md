# Datasets

Test sets of historical toponyms, each two or three gazetteers plus the golden links between them:

| Test set | Datasets | Folder |
|---|---|---|
| MEHDIE | Kima, Yaqut, al-Thurayya | `MEHDIE/` |
| Pleiades-Trismegistos | Pleiades, Trismegistos | `Pleades_Trismegistos/` |
| Wikidata zh-ru | Wikidata Chinese, Wikidata Russian | `Wikidata-zh-ru/` |
| GeoNames zh-Wikidata ru | GeoNames Chinese, Wikidata Russian | `GeoNames-Wikidata-ru/` |

The datasets are loaded with `data_loader` (`TestSetLoader().load(TestSetName.MEHDIE)`); `data_loader/names.py`
lists every dataset and test set with its files.

## Folders, in processing order

| Folder | Contents | Written by |
|---|---|---|
| `00_original_datasets/` | the datasets as obtained, kept for transparency (see the READMEs there) | - |
| `01_cleaned_datasets/` | MEHDIE flattened to one row per place; Pleiades and Trismegistos with the matching features; GeoNames with redundant ASCII names removed and directly linked Wikipedia descriptions | earlier scripts, no longer in the repository (see git history), plus `dataset_preparation/enrich_geonames_descriptions.py` |
| `02_minimized_datasets/` | one TSV per dataset with only the attributes used for matching, under the same column names | `dataset_preparation/minimize_datasets.py` |
| `em/` | the golden links (ground truth) of each test set | given |
| `03_candidate_generation/` | the candidates of every pair of datasets: `{"candidates": {source id: [target ids, best first]}}` | `candidate_generation/main.py --export` |
| `04_train_validation_test/` | the labelled candidates split 60/20/20 per test set: `source_dataset, source_id, target_dataset, target_id, label` | `dataset_preparation/create_train_validation_test_sets.py` |

Generate all splits with `python -m dataset_preparation.create_train_validation_test_sets`, or only GeoNames
Chinese–Wikidata Russian with `python -m dataset_preparation.create_train_validation_test_sets --testset geonames-ru`.

The golden links: `em/MEHDIE/em_propagated.csv`, `em/Pleades_Trismegistos/em.tsv` (`pleiades_id`,
`trismegistos_id`), `em/Wikidata-zh-ru/em.tsv` (`id_1`, `id_2`) and
`em/GeoNames-Wikidata-ru/geonames_wikidata_ru.tsv` (`geonames_id`, `wikidata_ru_id`, `wikidata_ids`).

`00_original_datasets/GeoNames-zh-ru/geonames_zh.tsv` contains 15,000 GeoNames populated-place features (feature
class `P`, such as cities, towns, and villages) with Chinese-script alternate names inside the inclusive coordinate
extent of `wikidata_ru.tsv`; 1,611 have Wikidata QIDs in the current extract. Features with Wikidata QIDs are
retained first; remaining rows are a reproducible sample. Each row retains every GeoNames `wkdt` alternate name
as `wikidata_ids` (`Q...` values joined with ` | `), along with every Chinese title in `title_zh`. Generate or
refresh it with
`python -m dataset_preparation.load_geonames`; the script downloads the official GeoNames dumps and removes the
temporary downloads when finished. Use `--download-dir <path>` to keep/reuse the source ZIP files, or
`--existing-extract <path>` to apply the cap to an existing extract without downloading them again. The Russian
Wikidata source uses synthetic row IDs rather than Wikidata QIDs. `wikidata_ru_with_qids.tsv` is a separate copy
with recovered `wikidata_id` values and a `wikidata_id_source` provenance column. The current file has QIDs for
5,918 of 6,425 rows; the other 507 are left blank rather than assigned speculatively. IDs are recovered from
Wikipedia sitelinks, unique exact Russian labels (coordinate-disambiguated when needed), or existing
Chinese-Russian gold links. Generate it and the exact-QID match file
`em/GeoNames-Wikidata-ru/geonames_wikidata_ru.tsv` with
`python -m dataset_preparation.enrich_wikidata_ru_qids`. For a repeat run, pass
`--reuse-qids-from datasets/00_original_datasets/Wikidata-zh-ru/wikidata_ru_with_qids.tsv` to reuse IDs after
checking that the source records are unchanged. The current match file has 200 distinct GeoNames/Russian Wikidata
pairs. It contains GeoNames IDs, Russian dataset IDs, and their shared QIDs; it does not infer links from similar
names or nearby coordinates.

Generate the cleaned GeoNames file with
`python -m dataset_preparation.enrich_geonames_descriptions`. The script reads only explicit GeoNames Wikipedia
URLs and Wikipedia sitelinks belonging to the record's own `wikidata_ids`; it does not search by name or location.
It prefers a standard Chinese, then other Chinese, English, or Russian article, followed by any other directly
linked Wikipedia article. The cleaned file retains `wikipedia_urls`, `wikipedia_url`, `wikipedia_link_source`, and
`description_language` as provenance. Newlines and repeated whitespace in the article lead are collapsed to spaces
so each TSV description remains a single-line value. The minimized file includes the selected Wikipedia lead
extract in `description` and omits records with no description; the cleaned file retains all 15,000 GeoNames
records. Pass `--alternate-names-zip <path>` to reuse a downloaded GeoNames alternate-name archive.

Kima was uploaded to MEHDIE in 21 overlapping regional datasets, so one Kima place (`src_id`) can appear as up to 12
records, while a reviewed link in the raw export `em/MEHDIE/em_internal.csv` points to only one of them.
`dataset_preparation/propagate_kima_matches.py` decides each Kima place - Yaqut record pair by the `same_as` and
`different` reviews of all copies of the place (a match when `same_as` reviews are at least as many; the 5 ties were
checked by hand and kept), links every Kima record of a matched place to the Yaqut record, writes
`em/MEHDIE/em_propagated.csv` (83 places, 191 links) and relabels the stored Kima-Yaqut splits without changing them.

`em/MEHDIE/candidate_matches_for_review.csv` lists likely missing Kima-Yaqut matches: the 249 test candidates that
Claude chose with all attributes but that are not golden links, ranked by how many of the 117 saved LLM answers for
the query (3 models x 3 runs x 13 attribute combinations) chose the same candidate. The `verdict` column holds the
manual review so far (`Match`, `Not a match`, `Unsure`, or empty when not yet reviewed). Pairs confirmed as matches
will be added to the golden links in a later release; they are not golden links yet.

al-Thurayya is left out of the train/validation/test splits (MEHDIE is Kima-Yaqut there): only 19 of the 114
MEHDIE golden links involve it.

## Minimized datasets

`id` is the record id the golden links refer to; it is used for linking and scoring only. Every other column is
an attribute. Where several source columns are combined into one cell, the values are joined with ` | `.

For GeoNames Chinese records, `ascii_name` is discarded. Chinese title Pinyin is written to `title_ipa`,
`geoname_name` is deduplicated into `name_variants` alongside the Chinese names, and `description` contains a
Wikipedia lead extract only when a direct Wikipedia link is available.

`02_minimized_datasets/MEHDIE/kima_by_src_id.tsv` is an additional Kima view with one row per original MEHDIE
`src_id`. Its `id` is the `src_id`, and distinct non-empty values from records sharing that `src_id` are joined
with ` | `. The regular `kima.tsv` remains unchanged and continues to use record IDs.

| Column | Pleiades | Trismegistos | Kima, Yaqut, al-Thurayya | Wikidata | GeoNames |
|---|---|---|---|---|---|
| `title` | `title` | `title` (the Greek name) | `title` | `title` | `title` |
| `title_ipa` | `title_ipa` | `names_greek_ipa`, else `names_latin_ipa` | `title_ipa` | `title_ipa` | tone-free Pinyin for the Chinese title |
| `name_variants` | `names_by_language`, `names_romanized`, `names_greek`, `names_latin` | `name_standard`, `names_greek`, `names_latin`, `names_egyptian`, `names_coptic`, `modern_name` | `name_variants` | `variants`, `replaces`, `replaced_by` | `title_zh`, `name_variants`, and `geoname_name` |
| `lat`, `lon` | `lat`, `lon` | `lat`, `lon` | `lat`, `lon` | `lat`, `lon` | `lat`, `lon` |
| `country` | (empty) | `country`, `region`, `nomos_code`, `provincia` | `ccodes`, `relation` | `country`, `admin_unit`, `part_of` | `country_code` |
| `begin_date`, `end_date` | `year_from`, `year_to` | `begin_date`, `end_date` | `begin_date`, `end_date` | - | - |
| `types` | `place_types` | `status` | `types` | - | `feature_class`, `feature_code` |
| other | `details`, `description` | `text_snippets` | `description` | `wiki_title`, `capital`, `neighbours`, `population`, `inception`, `dissolved`, `instance_of_label`, `described_by`, `description` | `population`, `description` |

For GeoNames, the minimized `types` values use the human-readable descriptions of the feature class and feature code
(for example, `Populated place | Seat of a first-order administrative division`), based on the
[GeoNames feature-code list](https://www.geonames.org/export/codes.html). Repeated descriptions are included once.

## Attribute categories

Entity matching varies which attribute categories the methods see (`DATASET_CATEGORIES` in
`entity_matching/data_preparation.py`); the title (names) is always included. Share of records with a value in
each category:

| Dataset | Records | name_variants | absolute_geography | relational_geography | temporal | classification | description |
|---|---:|---:|---:|---:|---:|---:|---:|
| Kima | 14,341 | 100 % | 60 % | 97 % | 100 % | 4 % | 12 % |
| Yaqut | 15,904 | 100 % | 17 % | 28 % | 100 % | 90 % | 17 % |
| al-Thurayya | 4,482 | 100 % | 100 % | 100 % | 100 % | 0 % | 100 % |
| Pleiades | 3,915 | 100 % | 79 % | 0 % | 98 % | 100 % | 100 % |
| Trismegistos | 535 | 100 % | 49 % | 100 % | 99 % | 99 % | 70 % |
| Wikidata zh | 14,562 | 100 % | 93 % | 93 % | 28 % | 100 % | 42 % |
| Wikidata ru | 6,425 | 100 % | 100 % | 99 % | 48 % | 100 % | 52 % |

The MEHDIE dates are not place-specific: every Yaqut record has 632-1250, every al-Thurayya record 800-1000, and
Kima records have 2000-2000 or 1800-1800.

## Sources and licenses

Every file in `datasets/` is derived from the sources below: records were selected, columns selected, renamed and
combined, and IPA transcriptions added. Our own contributions (the cleaned and minimized datasets, the candidate
sets and the train/validation/test splits) are licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/),
in addition to the license of each source, which still applies to the data taken from it. The dates are when the
extracts were added to this repository.

| Data | Source | License | Added |
|---|---|---|---|
| Pleiades (`pleiades.tsv`) | [Pleiades](https://pleiades.stoa.org/), data dumps ([pleiades.datasets](https://doi.org/10.5281/zenodo.1193921)) | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) ([credits](https://pleiades.stoa.org/credits)) | 2026-11-02 |
| Trismegistos (`trismegistos.tsv`) | [Trismegistos Places](https://www.trismegistos.org/geo/), KU Leuven | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) ([data services](https://www.trismegistos.org/dataservices/), [terms of use](https://www.trismegistos.org/terms-of-use.html)) | 2026-11-03 |
| Papyri linked to Trismegistos places (`trismegistos_texts.tsv`, `text_snippets`) | [papyri.info](https://papyri.info/) ([idp.data](https://github.com/papyri/idp.data): HGV, DDbDP, DCLP) | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/), attribution to the respective projects | 2026-11-02 |
| Pleiades-Trismegistos golden links (`em/Pleades_Trismegistos/`) | Pleiades references and Trismegistos' Pleiades links (the `sources` column also notes where [PAThs](https://atlas.paths-erc.eu/) confirms a link; no link is based on PAThs alone) | as Pleiades and Trismegistos (CC BY 3.0, CC BY-SA 4.0) | 2026-11-03 |
| Wikidata zh and ru, golden links (`Wikidata-zh-ru/`) | [Wikidata](https://www.wikidata.org/) | [CC0 1.0](https://www.wikidata.org/wiki/Wikidata:Licensing) | 2026-11-05 |
| GeoNames Chinese names and Wikidata links (`GeoNames-zh-ru/`) | [GeoNames](https://www.geonames.org/) data and directly linked Wikipedia article extracts; official [GeoNames dumps](https://download.geonames.org/export/dump/readme.txt) | GeoNames: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); Wikipedia text: [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) | generated 2026-12-22 |
| Kima, Yaqut, al-Thurayya, golden links (`MEHDIE/`) | Exported from the [MEHDIE](https://doi.org/10.5281/zenodo.8107495) database (World Historical Gazetteer format) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | 2026-11-02 |

al-Thurayya: the original data of the [al-Ṯurayyā Gazetteer Project](https://github.com/althurayya/althurayya.github.io)
(M. Seydi, M. Romanov) is also licensed under CC BY 4.0.

Because Trismegistos is CC BY-SA 4.0, the derived Pleiades-Trismegistos files are shared under CC BY-SA 4.0 as
well. When you use the data, cite the sources above as well as this repository.
