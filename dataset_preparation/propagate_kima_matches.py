"""Build the Kima-Yaqut golden links (datasets/em/MEHDIE/em_propagated.csv) and relabel the stored splits.

    python -m dataset_preparation.propagate_kima_matches

Kima was uploaded to MEHDIE in 21 overlapping regional datasets, so the same Kima place (one src_id) appears as up
to 12 records, while a reviewed link in em_internal.csv points to only one of them. This script
  1. decides each (Kima place, Yaqut record) pair by the reviews of all copies of the Kima place: a match when
     there are at least as many same_as as different reviews (ties are matches, after manual inspection);
  2. links every Kima record of a matched place to the Yaqut record;
  3. relabels datasets/04_train_validation_test/MEHDIE/{train,validation,test}.tsv with these links. The splits
     themselves are not changed, so the stored candidates and LLM answers stay valid.
em_internal.csv is kept unchanged as the raw review export.
"""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "datasets"
ORIGINAL = ROOT / "00_original_datasets" / "MEHDIE"
EM_IN = ROOT / "em" / "MEHDIE" / "em_internal.csv"
EM_OUT = ROOT / "em" / "MEHDIE" / "em_propagated.csv"
SPLITS = ROOT / "04_train_validation_test" / "MEHDIE"


def kima_places() -> dict[str, str]:
    """Kima record id -> Kima place id (src_id)."""
    with open(ORIGINAL / "kima.csv", encoding="utf-8", newline="") as file:
        return {row["id"]: row["src_id"] for row in csv.DictReader(file)}


def reviews(place_of: dict[str, str]) -> dict[tuple[str, str], Counter]:
    """(Kima place, Yaqut record id) -> number of same_as and different reviews over all copies of the place."""
    votes = defaultdict(Counter)
    with open(EM_IN, encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            ends = {row["source_dataset"]: row["source_place_id"], row["target_dataset"]: row["target_place_id"]}
            if {"Kima", "Yaqut"} <= ends.keys() and row["link_type"] in ("same_as", "different"):
                votes[(place_of[ends["Kima"]], ends["Yaqut"])][row["link_type"]] += 1
    return votes


def main():
    place_of = kima_places()
    records_of = defaultdict(list)
    for record, place in place_of.items():
        records_of[place].append(record)
    votes = reviews(place_of)
    matched = sorted(pair for pair, count in votes.items() if count["same_as"] and count["same_as"] >= count["different"])
    rejected = sorted(pair for pair, count in votes.items() if count["same_as"] and count["same_as"] < count["different"])
    links = {(record, yaqut) for place, yaqut in matched for record in records_of[place]}

    with open(EM_OUT, "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["link_type", "source_place_id", "source_dataset", "target_place_id", "target_dataset"])
        for record, yaqut in sorted(links, key=lambda link: (int(link[0]), int(link[1]))):
            writer.writerow(["same_as", record, "Kima", yaqut, "Yaqut"])
    print(f"{len(matched)} matched Kima places, {len(rejected)} rejected by the reviews, "
          f"{len(links)} links -> {EM_OUT.relative_to(ROOT.parent)}")

    for name in ("train", "validation", "test"):
        path = SPLITS / f"{name}.tsv"
        with open(path, encoding="utf-8", newline="") as file:
            rows = list(csv.reader(file, delimiter="\t"))
        header, body = rows[0], rows[1:]
        before = sum(row[4] == "1" for row in body)
        for row in body:
            kima, yaqut = (row[1], row[3]) if row[0] == "Kima" else (row[3], row[1])
            row[4] = str(int((kima, yaqut) in links))
        after = sum(row[4] == "1" for row in body)
        with open(path, "w", encoding="utf-8", newline="") as file:
            csv.writer(file, delimiter="\t", lineterminator="\r\n").writerows([header, *body])
        print(f"{name}: {len(body)} candidates, matches {before} -> {after}")


if __name__ == "__main__":
    main()
