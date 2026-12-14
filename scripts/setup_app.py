#!/usr/bin/env python3
"""Установка локальных Python- и R-компонентов приложения."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def run(command: list[str], env: dict[str, str] | None = None) -> None:
    print("\n>", " ".join(command), flush=True)
    subprocess.run(command, cwd=ROOT, env=env, check=True)


def main() -> None:
    print("Установка компонентов GC×GC Лаборатории")
    run([sys.executable, "-m", "pip", "install", "--upgrade", "pip"])
    run([sys.executable, "-m", "pip", "install", "-r", str(ROOT / "requirements-gcxgc.txt")])
    rscript = shutil.which("Rscript")
    if not rscript:
        print("\nR не найден. Python-модуль сравнения установлен, но функции RGCxGC пока недоступны.")
        print("Установите R с https://cran.r-project.org/ и снова нажмите «Установить компоненты».")
        return
    env = os.environ.copy()
    if sys.platform == "darwin":
        env.update({"LANG": "en_US.UTF-8", "LC_ALL": "en_US.UTF-8", "LC_CTYPE": "en_US.UTF-8"})
    run([rscript, str(ROOT / "scripts" / "setup_app.R")], env=env)
    print("\nВсе доступные компоненты успешно установлены.")


if __name__ == "__main__":
    main()
