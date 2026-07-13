"""Merge several Synthea run directories into one flat batch directory.

Each run directory contains csv/, fhir/ and metadata/ folders. CSVs with the
same name are concatenated (header written once, rows in run order); FHIR
bundles and metadata files are collected into single flat folders. Used by
scripts/generate-batch.sh.
"""

import csv
import shutil
import sys
from pathlib import Path


def merge_csv(run_dirs: list[Path], out_dir: Path) -> None:
    out_dir.mkdir(parents=True)
    names = sorted({p.name for rd in run_dirs for p in (rd / "csv").glob("*.csv")})
    for name in names:
        header: list[str] | None = None
        with (out_dir / name).open("w", newline="") as out:
            writer = csv.writer(out)
            for rd in run_dirs:
                src = rd / "csv" / name
                if not src.exists():
                    continue
                with src.open(newline="") as fh:
                    reader = csv.reader(fh)
                    file_header = next(reader, None)
                    if file_header is None:
                        continue
                    if header is None:
                        header = file_header
                        writer.writerow(header)
                    elif file_header != header:
                        msg = f"{name}: header mismatch in {rd.name}"
                        raise SystemExit(msg)
                    writer.writerows(reader)


def collect(run_dirs: list[Path], out_dir: Path, subfolder: str) -> None:
    out_dir.mkdir(parents=True)
    for rd in run_dirs:
        for src in sorted((rd / subfolder).glob("*")):
            dst = out_dir / src.name
            if dst.exists():
                msg = f"{subfolder}: duplicate file name {src.name}"
                raise SystemExit(msg)
            shutil.copy2(src, dst)


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit("usage: merge_synthea_runs.py <batch-dir> <run-dir>...")
    batch = Path(sys.argv[1])
    run_dirs = [Path(p) for p in sys.argv[2:]]
    merge_csv(run_dirs, batch / "csv")
    collect(run_dirs, batch / "fhir", "fhir")
    collect(run_dirs, batch / "metadata", "metadata")


if __name__ == "__main__":
    main()
