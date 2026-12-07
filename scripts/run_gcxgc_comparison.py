#!/usr/bin/env python3
"""One-command comparison of two Agilent GCxGC-MS .D runs or .D.zip archives."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile


def default_label(path: Path) -> str:
    name = path.name
    if name.lower().endswith(".zip"):
        name = name[:-4]
    if name.lower().endswith(".d"):
        name = name[:-2]
    return name.strip()


def safe_slug(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9А-Яа-яЁё_-]+", "_", value.strip())
    return slug.strip("_") or "sample"


def find_run(root: Path) -> Path:
    candidates = sorted(
        path for path in root.rglob("*")
        if path.is_dir()
        and path.suffix.lower() == ".d"
        and (path / "acqmeth.txt").exists()
    )
    if len(candidates) != 1:
        raise ValueError(
            f"Ожидался один каталог .D в {root}, найдено: {len(candidates)}"
        )
    return candidates[0]


def extract_archive(archive: Path, destination: Path) -> Path:
    destination_resolved = destination.resolve()
    with zipfile.ZipFile(archive) as handle:
        for member in handle.infolist():
            target = (destination / member.filename).resolve()
            if target != destination_resolved and destination_resolved not in target.parents:
                raise ValueError(f"Небезопасный путь в ZIP: {member.filename}")
        handle.extractall(destination)
    return find_run(destination)


def resolve_input(path: Path, temporary_root: Path, slot: str) -> Path:
    path = path.expanduser().resolve()
    if path.is_dir():
        if not (path / "acqmeth.txt").exists():
            raise ValueError(f"В каталоге нет acqmeth.txt: {path}")
        return path
    if path.is_file() and path.suffix.lower() == ".zip":
        destination = temporary_root / slot
        destination.mkdir()
        return extract_archive(path, destination)
    raise ValueError(f"Нужен каталог .D или ZIP-архив: {path}")


def run(command: list[str], env: dict[str, str]) -> None:
    print(
        "\n$ " + " ".join(f'"{part}"' if " " in part else part for part in command),
        flush=True,
    )
    subprocess.run(command, check=True, env=env)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Сравнить два GCxGC-MS запуска: TIC-карты, карта ΔTIC, "
            "топ-10 областей и масс-спектры."
        )
    )
    parser.add_argument("sample1", type=Path, help="первый .D каталог или .D.zip")
    parser.add_argument("sample2", type=Path, help="второй .D каталог или .D.zip")
    parser.add_argument("--label1", help="подпись первого образца")
    parser.add_argument("--label2", help="подпись второго образца")
    parser.add_argument("--output", type=Path, help="папка результатов")
    args = parser.parse_args()

    label1 = args.label1 or default_label(args.sample1)
    label2 = args.label2 or default_label(args.sample2)
    output = args.output or Path("output") / f"{safe_slug(label1)}_vs_{safe_slug(label2)}"
    output = output.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)

    scripts = Path(__file__).resolve().parent
    env = os.environ.copy()
    env.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "gcxgc-matplotlib"))

    with tempfile.TemporaryDirectory(prefix="gcxgc-input-") as temporary:
        temporary_root = Path(temporary)
        sample1 = resolve_input(args.sample1, temporary_root, "sample1")
        sample2 = resolve_input(args.sample2, temporary_root, "sample2")

        run(
            [
                sys.executable,
                str(scripts / "compare_tic_max_peak.py"),
                str(sample1),
                str(sample2),
                "--smooth-sigma", "0",
                "--sample1-label", label1,
                "--sample2-label", label2,
                "--output", str(output),
            ],
            env,
        )
        run(
            [
                sys.executable,
                str(scripts / "export_top10_delta_spectra.py"),
                str(sample1),
                str(sample2),
                "--sample1-label", label1,
                "--sample2-label", label2,
                "--output", str(output / "top10_delta_spectra"),
            ],
            env,
        )

    print(f"\nГотово. Результаты: {output}")


if __name__ == "__main__":
    main()
