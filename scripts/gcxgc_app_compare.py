#!/usr/bin/env python3
"""Русский прикладной сценарий сравнения двух Agilent GCxGC-MS запусков."""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import PowerNorm, TwoSlopeNorm
from scipy.ndimage import gaussian_filter, maximum_filter

from compare_ms_tic import check_grid, load_run, positive_limit, spectrum_frame
from export_top10_delta_spectra import distinct_points, ion_string
from run_gcxgc_comparison import resolve_input


NORMALIZATION_LABELS = {
    "raw": "без нормирования",
    "mass": "по массе навески",
    "maximum": "по максимальному TIC",
    "top-peaks": "по медиане крупнейших локальных пиков",
}


def top_peak_reference(matrix: np.ndarray, count: int) -> tuple[float, np.ndarray]:
    """Устойчивая опора: медиана сильнейших локальных максимумов."""
    peak_map = gaussian_filter(matrix.astype(float), sigma=1.0, mode="nearest")
    maxima = peak_map == maximum_filter(peak_map, size=(3, 3), mode="nearest")
    values = peak_map[maxima & (peak_map > 0)]
    if values.size < count:
        raise ValueError(f"Найдено только {values.size} локальных максимумов, требуется {count}")
    strongest = np.sort(values)[-count:][::-1]
    return float(np.median(strongest)), strongest


def normalize(matrix: np.ndarray, mode: str, mass: float, top_count: int) -> tuple[np.ndarray, float, list[float] | None]:
    if mode == "raw":
        reference, peaks = 1.0, None
    elif mode == "mass":
        if mass <= 0:
            raise ValueError("Для нормирования по массе нужна положительная навеска")
        reference, peaks = mass, None
    elif mode == "maximum":
        reference, peaks = float(np.nanmax(matrix)), None
    elif mode == "top-peaks":
        reference, values = top_peak_reference(matrix, top_count)
        peaks = values.tolist()
    else:
        raise ValueError(f"Неизвестный способ нормирования: {mode}")
    if not np.isfinite(reference) or reference <= 0:
        raise ValueError("Опорная интенсивность нормирования равна нулю")
    scale = 100.0 if mode in {"maximum", "top-peaks"} else 1.0
    return scale * matrix.astype(float) / reference, reference, peaks


def plot_map(matrix: np.ndarray, rt1: np.ndarray, rt2: np.ndarray, output: Path, title: str, label: str) -> None:
    vmax = max(positive_limit(matrix), np.finfo(float).eps)
    fig, ax = plt.subplots(figsize=(15, 8))
    image = ax.imshow(
        matrix,
        origin="lower",
        aspect="auto",
        extent=[rt1[0], rt1[-1], rt2[0], rt2[-1]],
        interpolation="nearest",
        cmap="viridis",
        norm=PowerNorm(gamma=0.35, vmin=0, vmax=vmax),
    )
    ax.set(title=title, xlabel="Время удерживания RT1, мин", ylabel="Время удерживания RT2, с")
    fig.colorbar(image, ax=ax, label=label)
    fig.tight_layout()
    fig.savefig(output, dpi=220, bbox_inches="tight")
    plt.close(fig)


def plot_difference(difference: np.ndarray, rt1: np.ndarray, rt2: np.ndarray, points: list[tuple[int, int]], output: Path, label1: str, label2: str) -> None:
    finite = np.abs(difference[np.isfinite(difference)])
    vmax = max(float(np.percentile(finite, 99.5)) if finite.size else 1.0, np.finfo(float).eps)
    fig, ax = plt.subplots(figsize=(15, 8))
    image = ax.imshow(
        difference,
        origin="lower",
        aspect="auto",
        extent=[rt1[0], rt1[-1], rt2[0], rt2[-1]],
        interpolation="nearest",
        cmap="RdBu_r",
        norm=TwoSlopeNorm(vmin=-vmax, vcenter=0, vmax=vmax),
    )
    for rank, (row, col) in enumerate(points, start=1):
        ax.plot(rt1[col], rt2[row], "ko", ms=7, mfc="none", mew=1.2)
        ax.annotate(str(rank), (rt1[col], rt2[row]), xytext=(5, 5), textcoords="offset points")
    ax.set(
        title=f"Относительная разность: {label1} минус {label2}",
        xlabel="Время удерживания RT1, мин",
        ylabel="Время удерживания RT2, с",
    )
    fig.colorbar(image, ax=ax, label="Разность нормированных TIC")
    fig.tight_layout()
    fig.savefig(output, dpi=220, bbox_inches="tight")
    plt.close(fig)


def export_spectra(run1, run2, norm1, norm2, difference, points, output: Path, label1: str, label2: str) -> pd.DataFrame:
    spectra_dir = output / "spectra_csv"
    spectra_dir.mkdir(exist_ok=True)
    records: list[dict] = []
    rows = max(1, len(points))
    fig, axes = plt.subplots(rows, 1, figsize=(15, max(4, rows * 3.2)), squeeze=False)
    for rank, ((row, col), ax) in enumerate(zip(points, axes[:, 0]), start=1):
        idx1, idx2 = int(run1.scan_index[row, col]), int(run2.scan_index[row, col])
        frame1 = spectrum_frame(run1, idx1, 1.0) if idx1 >= 0 else pd.DataFrame(columns=["mz", "intensity_raw", "intensity_normalized"])
        frame2 = spectrum_frame(run2, idx2, 1.0) if idx2 >= 0 else pd.DataFrame(columns=["mz", "intensity_raw", "intensity_normalized"])
        for frame in (frame1, frame2):
            if not frame.empty:
                maximum = float(frame["intensity_raw"].max())
                frame["relative_intensity_percent"] = 100.0 * frame["intensity_raw"] / maximum if maximum else 0.0
        frame1.to_csv(spectra_dir / f"point_{rank:02d}_sample1.csv", index=False)
        frame2.to_csv(spectra_dir / f"point_{rank:02d}_sample2.csv", index=False)
        if not frame1.empty:
            ax.vlines(frame1["mz"], 0, frame1["relative_intensity_percent"], color="#c62828", lw=0.8, alpha=0.8, label=label1)
        if not frame2.empty:
            ax.vlines(frame2["mz"], 0, frame2["relative_intensity_percent"], color="#1565c0", lw=0.8, alpha=0.7, label=label2)
        ax.set(title=f"#{rank}: RT1={run1.rt1_min[col]:.3f} мин; RT2={run1.rt2_s[row]:.3f} с; Δ={difference[row, col]:+.3g}", xlabel="m/z", ylabel="Отн. интенсивность, %", ylim=(0, 105))
        ax.legend(loc="upper right", fontsize=8)
        records.append(
            {
                "номер": rank,
                "x_столбец": col + 1,
                "y_строка": row + 1,
                "RT1_мин": float(run1.rt1_min[col]),
                "RT2_с": float(run1.rt2_s[row]),
                "TIC_образец_1": float(norm1[row, col]),
                "TIC_образец_2": float(norm2[row, col]),
                "дельта_TIC": float(difference[row, col]),
                "выше_в": label1 if difference[row, col] > 0 else label2,
                "основные_mz_образец_1": ion_string(frame1.rename(columns={"relative_intensity_percent": "relative_intensity_percent"})) if not frame1.empty else "",
                "основные_mz_образец_2": ion_string(frame2.rename(columns={"relative_intensity_percent": "relative_intensity_percent"})) if not frame2.empty else "",
            }
        )
    fig.suptitle("Масс-спектры в областях наибольшего различия")
    fig.tight_layout()
    fig.savefig(output / "04_top_delta_mass_spectra.png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    table = pd.DataFrame(records)
    table.to_csv(output / "top_delta_points_and_spectra.csv", index=False)
    return table


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample1", type=Path)
    parser.add_argument("sample2", type=Path)
    parser.add_argument("--label1", default="Образец 1")
    parser.add_argument("--label2", default="Образец 2")
    parser.add_argument("--mass1", type=float, default=1.0)
    parser.add_argument("--mass2", type=float, default=1.0)
    parser.add_argument("--normalization", choices=tuple(NORMALIZATION_LABELS), default="maximum")
    parser.add_argument("--top-peaks", type=int, default=10)
    parser.add_argument("--smooth-sigma", type=float, default=0.0)
    parser.add_argument("--top-count", type=int, default=10)
    parser.add_argument("--period-seconds", type=float)
    parser.add_argument("--origin-seconds", type=float)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="gcxgc_app_") as temporary:
        root = Path(temporary)
        path1 = resolve_input(args.sample1.expanduser().resolve(), root, "sample1")
        path2 = resolve_input(args.sample2.expanduser().resolve(), root, "sample2")
        run1 = load_run(path1, args.mass1, args.period_seconds, args.origin_seconds)
        run2 = load_run(path2, args.mass2, args.period_seconds, args.origin_seconds)
        issues = check_grid(run1, run2)
        if issues:
            raise SystemExit("Карты нельзя сравнивать без выравнивания: " + "; ".join(issues))

        norm1, reference1, peaks1 = normalize(run1.matrix, args.normalization, args.mass1, args.top_peaks)
        norm2, reference2, peaks2 = normalize(run2.matrix, args.normalization, args.mass2, args.top_peaks)
        if args.smooth_sigma < 0:
            raise ValueError("Параметр сглаживания не может быть отрицательным")
        if args.smooth_sigma > 0:
            norm1 = gaussian_filter(norm1, sigma=args.smooth_sigma, mode="nearest")
            norm2 = gaussian_filter(norm2, sigma=args.smooth_sigma, mode="nearest")
        difference = norm1 - norm2
        points = distinct_points(np.abs(difference), run1.rt1_min, run1.rt2_s, count=args.top_count)

        label = NORMALIZATION_LABELS[args.normalization]
        plot_map(norm1, run1.rt1_min, run1.rt2_s, args.output / "01_sample1_tic.png", f"{args.label1}: TIC ({label})", "Нормированный TIC")
        plot_map(norm2, run2.rt1_min, run2.rt2_s, args.output / "02_sample2_tic.png", f"{args.label2}: TIC ({label})", "Нормированный TIC")
        plot_difference(difference, run1.rt1_min, run1.rt2_s, points, args.output / "03_relative_difference.png", args.label1, args.label2)
        np.savetxt(args.output / "sample1_tic.csv", norm1, delimiter=",")
        np.savetxt(args.output / "sample2_tic.csv", norm2, delimiter=",")
        np.savetxt(args.output / "relative_difference.csv", difference, delimiter=",")
        export_spectra(run1, run2, norm1, norm2, difference, points, args.output, args.label1, args.label2)
        summary = {
            "sample1": str(args.sample1), "sample2": str(args.sample2),
            "label1": args.label1, "label2": args.label2,
            "normalization": args.normalization, "normalization_ru": label,
            "reference1": reference1, "reference2": reference2,
            "top_peak_values1": peaks1, "top_peak_values2": peaks2,
            "mass1_mg": args.mass1, "mass2_mg": args.mass2,
            "smooth_sigma": args.smooth_sigma, "top_count": len(points),
            "difference_formula": "normalized_sample1 - normalized_sample2",
        }
        (args.output / "parameters.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Готово. Результаты сохранены: {args.output.resolve()}")


if __name__ == "__main__":
    main()
