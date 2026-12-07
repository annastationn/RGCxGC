#!/usr/bin/env python3
"""Export spectra at the 10 largest distinct differences of max-normalized TIC maps."""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from compare_ms_tic import check_grid, load_run


def distinct_points(
    score: np.ndarray,
    rt1: np.ndarray,
    rt2: np.ndarray,
    count: int = 10,
    min_rt1: float = 1.0,
    min_rt2: float = 0.8,
) -> list[tuple[int, int]]:
    order = np.argsort(np.nan_to_num(score, nan=-np.inf).ravel())[::-1]
    selected: list[tuple[int, int]] = []
    for flat in order:
        row, col = np.unravel_index(int(flat), score.shape)
        if not np.isfinite(score[row, col]) or score[row, col] <= 0:
            continue
        if any(
            abs(rt1[col] - rt1[old_col]) < min_rt1
            and abs(rt2[row] - rt2[old_row]) < min_rt2
            for old_row, old_col in selected
        ):
            continue
        selected.append((row, col))
        if len(selected) == count:
            break
    return selected


def spectrum_table(run, scan_index: int) -> pd.DataFrame:
    if scan_index < 0:
        return pd.DataFrame(columns=["mz", "intensity_raw", "relative_intensity_percent"])
    mz = np.asarray(run.mz_arrays[scan_index], dtype=float)
    intensity = np.asarray(run.intensity_arrays[scan_index], dtype=float)
    maximum = float(intensity.max()) if intensity.size else 0.0
    relative = 100.0 * intensity / maximum if maximum > 0 else np.zeros_like(intensity)
    return pd.DataFrame(
        {
            "mz": mz,
            "intensity_raw": intensity,
            "relative_intensity_percent": relative,
        }
    )


def ion_string(frame: pd.DataFrame, count: int = 10) -> str:
    if frame.empty:
        return ""
    top = frame.nlargest(count, "intensity_raw")
    return "; ".join(
        f"{row.mz:.1f} ({row.relative_intensity_percent:.1f}%)"
        for row in top.itertuples()
    )


def base_peak(frame: pd.DataFrame) -> tuple[float, float]:
    if frame.empty:
        return np.nan, 0.0
    row = frame.loc[frame["intensity_raw"].idxmax()]
    return float(row["mz"]), float(row["intensity_raw"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample1", type=Path)
    parser.add_argument("sample2", type=Path)
    parser.add_argument("--sample1-label", default="sample 1")
    parser.add_argument("--sample2-label", default="sample 2")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    spectra_dir = args.output / "spectra_csv"
    spectra_dir.mkdir(exist_ok=True)

    run1 = load_run(args.sample1, 1.0, None, None)
    run2 = load_run(args.sample2, 1.0, None, None)
    issues = check_grid(run1, run2)
    if issues:
        raise SystemExit("Несопоставимые сетки: " + "; ".join(issues))

    maximum1 = float(np.max(run1.matrix))
    maximum2 = float(np.max(run2.matrix))
    normalized1 = 100.0 * run1.matrix / maximum1
    normalized2 = 100.0 * run2.matrix / maximum2
    difference = normalized1 - normalized2
    points = distinct_points(np.abs(difference), run1.rt1_min, run1.rt2_s)

    records: list[dict] = []
    fig, axes = plt.subplots(5, 2, figsize=(17, 18), squeeze=False)
    for rank, ((row, col), ax) in enumerate(zip(points, axes.flat), start=1):
        scan1 = int(run1.scan_index[row, col])
        scan2 = int(run2.scan_index[row, col])
        frame1 = spectrum_table(run1, scan1)
        frame2 = spectrum_table(run2, scan2)
        frame1.to_csv(spectra_dir / f"point_{rank:02d}_sample1.csv", index=False)
        frame2.to_csv(spectra_dir / f"point_{rank:02d}_sample2.csv", index=False)

        if not frame1.empty:
            ax.vlines(
                frame1["mz"], 0, frame1["relative_intensity_percent"],
                color="#c62828", lw=0.8, alpha=0.80, label=args.sample1_label,
            )
        if not frame2.empty:
            ax.vlines(
                frame2["mz"], 0, frame2["relative_intensity_percent"],
                color="#1565c0", lw=0.8, alpha=0.65, label=args.sample2_label,
            )
        ax.set(
            title=(
                f"#{rank}: x={col + 1}, y={row + 1}; "
                f"RT1={run1.rt1_min[col]:.3f} мин; RT2={run1.rt2_s[row]:.3f} с; "
                f"Δ={difference[row, col]:+.2f} п.п."
            ),
            xlabel="m/z",
            ylabel="Отн. интенсивность, %",
            ylim=(0, 105),
        )
        ax.legend(fontsize=8, loc="upper right")

        base_mz1, base_int1 = base_peak(frame1)
        base_mz2, base_int2 = base_peak(frame2)
        delta = float(difference[row, col])
        records.append(
            {
                "rank": rank,
                "x_column_1based": col + 1,
                "y_row_1based": row + 1,
                "x_column_0based": col,
                "y_row_0based": row,
                "RT1_min": float(run1.rt1_min[col]),
                "RT2_s": float(run1.rt2_s[row]),
                "sample1_label": args.sample1_label,
                "sample2_label": args.sample2_label,
                "sample1_scan_index": scan1,
                "sample2_scan_index": scan2,
                "sample1_scan_time_min": float(run1.times_min[scan1]) if scan1 >= 0 else np.nan,
                "sample2_scan_time_min": float(run2.times_min[scan2]) if scan2 >= 0 else np.nan,
                "sample1_TIC_raw": float(run1.matrix[row, col]),
                "sample2_TIC_raw": float(run2.matrix[row, col]),
                "sample1_TIC_percent_of_max": float(normalized1[row, col]),
                "sample2_TIC_percent_of_max": float(normalized2[row, col]),
                "delta_percentage_points_sample1_minus_sample2": delta,
                "abs_delta_percentage_points": abs(delta),
                "higher_in": args.sample1_label if delta > 0 else args.sample2_label,
                "sample1_base_peak_mz": base_mz1,
                "sample1_base_peak_intensity": base_int1,
                "sample1_top10_ions_mz_relative_percent": ion_string(frame1),
                "sample2_base_peak_mz": base_mz2,
                "sample2_base_peak_intensity": base_int2,
                "sample2_top10_ions_mz_relative_percent": ion_string(frame2),
            }
        )

    fig.suptitle(
        "Масс-спектры в 10 различающихся областях карты ΔTIC\n"
        f"красный — {args.sample1_label}; синий — {args.sample2_label}",
        fontsize=17,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    fig.savefig(args.output / "top10_delta_mass_spectra.png", dpi=190, bbox_inches="tight")
    plt.close(fig)

    table = pd.DataFrame(records)
    table.to_csv(args.output / "top10_delta_points_and_spectra.csv", index=False)

    limit = max(float(np.max(np.abs(difference))), 1e-12)
    fig, ax = plt.subplots(figsize=(16, 8))
    image = ax.imshow(
        difference,
        origin="lower",
        aspect="auto",
        extent=[run1.rt1_min[0], run1.rt1_min[-1], run1.rt2_s[0], run1.rt2_s[-1]],
        cmap="RdBu_r",
        vmin=-limit,
        vmax=limit,
        interpolation="nearest",
    )
    for rank, (row, col) in enumerate(points, start=1):
        ax.plot(run1.rt1_min[col], run1.rt2_s[row], "ko", ms=7, mfc="none", mew=1.2)
        ax.annotate(
            str(rank),
            (run1.rt1_min[col], run1.rt2_s[row]),
            xytext=(5, 5),
            textcoords="offset points",
            fontsize=10,
            fontweight="bold",
        )
    ax.set(
        title=f"Топ-10 областей по |ΔTIC|: {args.sample1_label} − {args.sample2_label}",
        xlabel="RT1, мин",
        ylabel="RT2, с",
    )
    fig.colorbar(image, ax=ax, label="ΔTIC, процентные пункты")
    fig.tight_layout()
    fig.savefig(args.output / "top10_delta_points_on_heatmap.png", dpi=220, bbox_inches="tight")
    plt.close(fig)

    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
