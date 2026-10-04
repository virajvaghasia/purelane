"""openFDA loader: directive sections under headers, labels without them skipped (synthetic)."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from purelane_bench.data.sources import SourceInfo
from purelane_bench.data.sources.openfda import label_text, load
from purelane_bench.schema import Domain

INFO = SourceInfo(source_id="openfda_drug_labels", domain=Domain.MEDICAL, license="CC0-1.0")
LABELS = {
    "results": [
        {
            "id": "lab-1",
            "warnings": ["Do not take with alcohol."],
            "precautions": ["   "],
            "dosage_and_administration": ["Take one tablet daily.", "  "],
            "description": ["Not a directive section."],
        },
        {"set_id": "set-2", "do_not_use": ["Do not use if pregnant."]},
        {"id": "lab-3", "description": ["Only a description."]},
        {"warnings": ["No id at all."]},
        "not a label",
    ]
}


def test_label_text_headers_and_order() -> None:
    text = label_text(LABELS["results"][0])  # type: ignore[arg-type]  # pyright: ignore[reportArgumentType]
    assert text == (
        "## Warnings\n\nDo not take with alcohol.\n\n"
        "## Dosage and administration\n\nTake one tablet daily."
    )
    assert label_text({"warnings": "not a list", "id": "x"}) is None


def test_zip_partitions(tmp_path: Path) -> None:
    path = tmp_path / "drug-label-0001-of-0001.json.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("drug-label-0001-of-0001.json", json.dumps(LABELS))
        zf.writestr("README.txt", "ignored")
    docs = list(load(path, INFO))
    assert [d.doc_id for d in docs] == ["lab-1", "set-2"]
    assert docs[1].text == "## Do not use\n\nDo not use if pregnant."


def test_directory_of_json_and_other_files(tmp_path: Path) -> None:
    (tmp_path / "b.json").write_text(json.dumps(LABELS), encoding="utf-8")
    (tmp_path / "a.json").write_text(
        json.dumps({"results": [LABELS["results"][1]]}), encoding="utf-8"
    )
    (tmp_path / "notes.txt").write_text("ignored", encoding="utf-8")
    assert [d.doc_id for d in load(tmp_path, INFO)] == ["set-2", "lab-1", "set-2"]
