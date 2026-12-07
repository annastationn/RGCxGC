#!/usr/bin/env python3
"""Compare two GCxGC-MS TIC maps normalized to each map's largest peak."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.colors as colors
import matplotlib.pyplot as plt
import numpy as np
from scipy.ndimage import gaussian_filter

from compare_ms_tic import check_grid, load_run


def plot_tic(
    matrix_percent: np.ndarray,
    rt1: np.ndarray,
    rt2: np.ndarray,
    path: Path,
    title: str,
    interpolation: str,
) -> None:
    fig, ax = plt.subplots(figsize=(14, 7))
    image = ax.imshow(
        matrix_percent,
        origin="lower",
        aspect="auto",
        extent=[rt1[0], rt1[-1], rt2[0], rt2[-1]],
        cmap="viridis",
        norm=colors.PowerNorm(gamma=0.35, vmin=0, vmax=100),
        interpolation=interpolation,
    )
    ax.set(
        title=title,
        xlabel="Время удерживания RT1, мин",
        ylabel="Время удерживания RT2, с",
    )
    fig.colorbar(image, ax=ax, label="TIC, % от самого высокого пика")
    fig.tight_layout()
    fig.savefig(path, dpi=220, bbox_inches="tight")
    plt.close(fig)


def plot_difference(
    difference_percent: np.ndarray,
    rt1: np.ndarray,
    rt2: np.ndarray,
    path: Path,
    interpolation: str,
    sample1_label: str,
    sample2_label: str,
) -> None:
    limit = max(float(np.max(np.abs(difference_percent))), 1e-12)
    fig, ax = plt.subplots(figsize=(14, 7))
    image = ax.imshow(
        difference_percent,
        origin="lower",
        aspect="auto",
        extent=[rt1[0], rt1[-1], rt2[0], rt2[-1]],
        cmap="RdBu_r",
        vmin=-limit,
        vmax=limit,
        interpolation=interpolation,
    )
    ax.set(
        title=(
            f"Относительная разность: {sample1_label} − {sample2_label}\n"
            f"красный — выше в {sample1_label}; синий — выше в {sample2_label}"
        ),
        xlabel="Время удерживания RT1, мин",
        ylabel="Время удерживания RT2, с",
    )
    fig.colorbar(
        image,
        ax=ax,
        label="ΔTIC, процентные пункты от максима каждого образца",
    )
    fig.tight_layout()
    fig.savefig(path, dpi=220, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dirty", type=Path)
    parser.add_argument("clean", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--smooth-sigma", type=float, default=1.2)
    parser.add_argument("--sample1-label", default="грязном образце")
    parser.add_argument("--sample2-label", default="чистом образце")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)

    dirty_run = load_run(args.dirty, 1.0, None, None)
    clean_run = load_run(args.clean, 1.0, None, None)
    issues = check_grid(dirty_run, clean_run)
    if issues:
        raise SystemExit("Несопоставимые сетки: " + "; ".join(issues))

    dirty_smoothed = gaussian_filter(
        dirty_run.matrix.astype(float), sigma=args.smooth_sigma, mode="nearest"
    )
    clean_smoothed = gaussian_filter(
        clean_run.matrix.astype(float), sigma=args.smooth_sigma, mode="nearest"
    )
    dirty_max = float(np.max(dirty_smoothed))
    clean_max = float(np.max(clean_smoothed))
    if dirty_max <= 0 or clean_max <= 0:
        raise SystemExit("Максимальный TIC должен быть положительным")

    dirty_percent = 100.0 * dirty_smoothed / dirty_max
    clean_percent = 100.0 * clean_smoothed / clean_max
    difference_percent = dirty_percent - clean_percent
    interpolation = "nearest" if args.smooth_sigma == 0 else "bilinear"

    np.savetxt(args.output / "sample1_tic_percent_of_max.csv", dirty_percent, delimiter=",")
    np.savetxt(args.output / "sample2_tic_percent_of_max.csv", clean_percent, delimiter=",")
    np.savetxt(
        args.output / "relative_difference_sample1_minus_sample2.csv",
        difference_percent,
        delimiter=",",
    )

    plot_tic(
        dirty_percent,
        dirty_run.rt1_min,
        dirty_run.rt2_s,
        args.output / "01_sample1_tic_normalized_to_max.png",
        f"{args.sample1_label}: TIC, нормированный по самому высокому пику",
        interpolation,
    )
    plot_tic(
        clean_percent,
        clean_run.rt1_min,
        clean_run.rt2_s,
        args.output / "02_sample2_tic_normalized_to_max.png",
        f"{args.sample2_label}: TIC, нормированный по самому высокому пику",
        interpolation,
    )
    plot_difference(
        difference_percent,
        dirty_run.rt1_min,
        dirty_run.rt2_s,
        args.output / "03_relative_difference_sample1_minus_sample2.png",
        interpolation,
        args.sample1_label,
        args.sample2_label,
    )

    summary = {
        "sample1_path": str(args.dirty),
        "sample2_path": str(args.clean),
        "sample1_label": args.sample1_label,
        "sample2_label": args.sample2_label,
        "smoothing": (
            "none"
            if args.smooth_sigma == 0
            else f"2D Gaussian sigma={args.smooth_sigma} map cells"
        ),
        "background_subtraction": False,
        "normalization": "each TIC map divided by its own maximum",
        "sample1_max_tic_used_for_normalization": dirty_max,
        "sample2_max_tic_used_for_normalization": clean_max,
        "difference_formula": "100 * (sample1_TIC/sample1_max - sample2_TIC/sample2_max)",
        "difference_units": "percentage points relative to each sample's maximum",
        "positive_difference": f"higher relative TIC in {args.sample1_label}",
        "negative_difference": f"higher relative TIC in {args.sample2_label}",
        "map_shape": list(dirty_percent.shape),
    }
    (args.output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
