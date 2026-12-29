"""Download the public real-world datasets used alongside the synthetic AwaazBench data.

Each source goes into its own folder under ml/data/raw/ (gitignored). Archives are
extracted with path checks so a malformed archive cannot write outside its folder.

Sources and licences:
- SafeCity (Karlekar & Bansal, EMNLP 2018): real crowd-sourced harassment stories with
  commenting / ogling / groping labels. Use follows the SafeCity guidelines (research only,
  do not redistribute).
- alievent/harassment-analysis (Liu et al., EMNLP 2019): the same stories with key-element
  spans (harasser, time, location, trigger) and more categories. Same SafeCity terms.
- mirfan899/Urdu (MIT): Urdu-script NER corpora (MK-PUCIT, UNER, IJCNLP-08, Jahangir) and
  Roman Urdu sentiment text.
"""

import argparse
import io
import tarfile
import zipfile
from pathlib import Path

import httpx

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"

GH = "https://raw.githubusercontent.com"
SOURCES: dict[str, list[str]] = {
    "safecity": [
        f"{GH}/swkarlekar/safecity/master/multilabel_classification/{s}.csv.zip"
        for s in ("train", "dev", "test")
    ],
    "harassment_analysis": [
        f"{GH}/alievent/harassment-analysis/master/data/{s}.json" for s in ("train", "dev", "test")
    ],
    "urdu_ner": [
        f"{GH}/mirfan899/Urdu/master/ner/{f}"
        for f in ("mk-pucit.tar.gz", "uner.txt.tar.gz", "ijnlp.tar.xz", "jahangir.tar.xz")
    ],
    "roman_urdu_text": [f"{GH}/mirfan899/Urdu/master/sentiment/roman.csv.tar.gz"],
}


def _safe_target(base: Path, name: str) -> Path:
    target = (base / name).resolve()
    if base.resolve() not in target.parents and target != base.resolve():
        raise ValueError(f"archive entry escapes its folder: {name}")
    return target


def extract(data: bytes, filename: str, dest: Path) -> list[Path]:
    """Extract zip/tar archives into dest (or save plain files). Returns written files."""
    written: list[Path] = []
    if filename.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for info in z.infolist():
                if info.is_dir() or info.filename.startswith("__MACOSX"):
                    continue
                target = _safe_target(dest, info.filename)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(info))
                written.append(target)
    elif ".tar" in filename:
        with tarfile.open(fileobj=io.BytesIO(data)) as t:
            for member in t.getmembers():
                if not member.isfile():  # skips links, devices and dirs
                    continue
                target = _safe_target(dest, member.name)
                target.parent.mkdir(parents=True, exist_ok=True)
                f = t.extractfile(member)
                if f is not None:
                    target.write_bytes(f.read())
                    written.append(target)
    else:
        target = _safe_target(dest, filename)
        target.write_bytes(data)
        written.append(target)
    return written


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", choices=sorted(SOURCES), help="sources to fetch")
    parser.add_argument("--force", action="store_true", help="re-download existing sources")
    args = parser.parse_args()

    with httpx.Client(timeout=300, follow_redirects=True) as client:
        for name in args.only or SOURCES:
            dest = RAW / name
            if dest.exists() and any(dest.iterdir()) and not args.force:
                print(f"{name}: already present, skipping")
                continue
            dest.mkdir(parents=True, exist_ok=True)
            for url in SOURCES[name]:
                resp = client.get(url)
                resp.raise_for_status()
                files = extract(resp.content, url.rsplit("/", 1)[-1], dest)
                print(f"{name}: {url.rsplit('/', 1)[-1]} -> {len(files)} file(s)")


if __name__ == "__main__":
    main()
