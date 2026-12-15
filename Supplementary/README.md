# Contextual Enrichment for Cross-Lingual Toponym Entity Resolution - Supplementary Material

Supplementary material for the paper _Contextual Enrichment for Cross-Lingual Toponym Entity Resolution: A Comparative Study_
(E. Schultz, J. K. Gade, J. A. B. Jensen, M. H. Hundborg, N. Spahic, P. B. Verdoner, T. Sagi).

`supplementary.pdf` contains all tables for the study.

| Section | Content                                                                                                                                  |
| ------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| 1       | Datasets, attribute coverage in the original and minimized datasets, and attribute categories                                           |
| 2       | Geographical filtering: selected and all distance thresholds, incl. pair quality (PQ)                                                    |
| 3       | Blocking with title and phonetic representation combined: summary, then every parameter setting and every _k_ (1, 3, 5, 10) per dataset pair, incl. PQ |
| 4       | As section 3, blocking on the phonetic representation only                                                                               |
| 5       | As section 3, blocking on the title only                                                                                                 |
| 6       | Entity matching: all attributes combined, then precision, recall, F-1 and F-5 for every attribute subset per dataset pair                |

Build the PDF with `pdflatex supplementary.tex` in this folder. Every table is a separate file in `tables/`; the
underlying raw numbers are in `candidate_generation/results/*.csv` (Tables 5-18) and
`entity_matching/results/<method>.csv` (Tables 19-25), and the datasets in `datasets/` (Tables 1-4).

| Table | Content | File |
|---:|---|---|
| 1 | Datasets: spatial and temporal coverage, entities before and after cleaning | `tables/tab_datasets.tex` |
| 2 | Attribute coverage in the original datasets | `tables/tab_attributes_original.tex` |
| 3 | Attribute coverage in the minimized datasets | `tables/tab_attributes_minimized.tex` |
| 4 | Attribute categories and their attributes | `tables/tab_attribute_categories.tex` |
| 5 | Geographical filtering, selected distance thresholds | `tables/candidate_generation_geo.tex` |
| 6 | Geographical filtering, all distance thresholds | `tables/tab_blocking_results.tex` |
| 7 | Blocking on title and phonetic representation, summary | `tables/candidate_generation_title_and_phonetic_table.tex` |
| 8-10 | As 7, every setting: MEHDIE, Pleiades-Trismegistos, Wikidata zh-ru | `tables/tab_blocking_methods_{mehdie,pleiades_tm,zh_ru}_1.tex` |
| 11 | Blocking on phonetic representation only, summary | `tables/candidate_generation_phonetic_only_table.tex` |
| 12-14 | As 11, every setting: MEHDIE, Pleiades-Trismegistos, Wikidata zh-ru | `tables/tab_blocking_phonetic_{mehdie,pleiades_tm,zh_ru}.tex` |
| 15 | Blocking on title only, summary | `tables/candidate_generation_title_only_table.tex` |
| 16-18 | As 15, every setting: MEHDIE, Pleiades-Trismegistos, Wikidata zh-ru | `tables/tab_blocking_title_{mehdie,pleiades_tm,zh_ru}.tex` |
| 19 | Entity matching with all attributes combined | `tables/all_attributes.tex` |
| 20, 21 | Entity matching on MEHDIE: precision and recall; F-1 and F-5 | `tables/tab_em_mehdie_{pr,f}.tex` |
| 22, 23 | Entity matching on Pleiades-Trismegistos: precision and recall; F-1 and F-5 | `tables/tab_em_pleiades_trismegistos_{pr,f}.tex` |
| 24, 25 | Entity matching on Wikidata zh-ru: precision and recall; F-1 and F-5 | `tables/tab_em_wikidata_zh_ru_{pr,f}.tex` |

`tables/pipeline.pdf` (source `tables/pipeline_source.tex`) is the pipeline figure.