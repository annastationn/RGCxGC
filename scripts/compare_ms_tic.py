#!/usr/bin/env python3
"""Build and compare mass-normalized GCxGC-MS TIC maps from Agilent .D runs.

The script deliberately keeps FID processing out of this workflow.  With one
run it exports the TIC map and representative spectra.  With two runs it also
checks grid compatibility, performs pointwise subtraction, and exports spectra
at the largest absolute differences.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rainbow as rb
from matplotlib.colors import PowerNorm, TwoSlopeNorm
from scipy.ndimage import maximum_filter


@dataclass
class RunData:
    path: Path
    name: str
    mass_mg: float
    period_s: float
    origin_s: float
    times_min: np.ndarray
    tic: np.ndarray
    mz_arrays: list[np.ndarray]
    intensity_arrays: list[np.ndarray]
    matrix: np.ndarray
    scan_index: np.ndarray
    rt1_min: np.ndarray
    rt2_s: np.ndarray
    metadata: dict


def read_method_text(run_dir: Path) -> str:
    path = run_dir / "acqmeth.txt"
    if not path.exists():
        return ""
    raw = path.read_bytes()
    for encoding in ("utf-16le", "utf-16", "utf-8"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def method_number(text: str, label: str) -> float | None:
    match = re.search(
        rf"^{re.escape(label)}\s+([0-9]+(?:[.,][0-9]+)?)\s*(sec|min)?",
        text,
        flags=re.IGNORECASE | re.MULTILINE,
    )
    if not match:
        return None
    value = float(match.group(1).replace(",", "."))
    if (match.group(2) or "").lower() == "min":
        value *= 60
    return value


def fold_scans(
    times_min: np.ndarray,
    tic: np.ndarray,
    period_s: float,
    origin_s: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    times_s = times_min * 60
    keep_indices = np.flatnonzero(times_s >= origin_s)
    if keep_indices.size < 2:
        raise ValueError("No MS scans remain after the modulation origin")
    adjusted = times_s[keep_indices] - origin_s
    dt_s = float(np.median(np.diff(times_s)))
    bins = int(round(period_s / dt_s))
    if bins < 2:
        raise ValueError("Modulation period is shorter than the scan interval")

    cycles = np.floor(adjusted / period_s).astype(int)
    phase = adjusted - cycles * period_s
    rows = np.minimum((phase / period_s * bins).astype(int), bins - 1)
    shape = (bins, int(cycles.max()) + 1)
    matrix = np.zeros(shape, dtype=float)
    counts = np.zeros(shape, dtype=np.uint16)
    scan_index = np.full(shape, -1, dtype=np.int32)

    np.add.at(matrix, (rows, cycles), tic[keep_indices].astype(float))
    np.add.at(counts, (rows, cycles), 1)
    np.divide(matrix, counts, out=matrix, where=counts > 0)

    # Keep the most intense scan when rounding places two scans in one cell.
    for index, row, col in zip(keep_indices, rows, cycles):
        old = scan_index[row, col]
        if old < 0 or tic[index] > tic[old]:
            scan_index[row, col] = int(index)

    rt1 = (origin_s + np.arange(shape[1]) * period_s) / 60
    rt2 = (np.arange(bins) + 0.5) * period_s / bins
    return matrix, scan_index, rt1, rt2


def load_run(
    path: Path,
    mass_mg: float,
    period_override: float | None,
    origin_override: float | None,
) -> RunData:
    if mass_mg <= 0:
        raise ValueError("Sample mass must be positive")
    method = read_method_text(path)
    period_s = period_override or method_number(method, "Modulation Period")
    origin_s = origin_override
    if origin_s is None:
        origin_s = method_number(method, "Modulation Delay") or 0.0
    if not period_s:
        raise ValueError(
            f"Could not read Modulation Period from {path / 'acqmeth.txt'}; "
            "pass --period-seconds"
        )

    directory = rb.read(str(path), centroid=True, requested_files=["MSPeak.bin"])
    if not directory.datafiles:
        raise ValueError(f"No centroid MS data found in {path}")
    ms = directory.datafiles[0]
    times = np.asarray(ms.xlabels, dtype=float)
    mz_arrays = ms._mz
    intensity_arrays = ms._intensities
    tic = np.fromiter(
        (values.sum(dtype=np.uint64) for values in intensity_arrays),
        dtype=np.uint64,
        count=len(times),
    )
    matrix, scan_index, rt1, rt2 = fold_scans(times, tic, period_s, origin_s)
    return RunData(
        path=path,
        name=path.name,
        mass_mg=mass_mg,
        period_s=float(period_s),
        origin_s=float(origin_s),
        times_min=times,
        tic=tic,
        mz_arrays=mz_arrays,
        intensity_arrays=intensity_arrays,
        matrix=matrix,
        scan_index=scan_index,
        rt1_min=rt1,
        rt2_s=rt2,
        metadata=directory.metadata,
    )


def positive_limit(matrix: np.ndarray, percentile: float = 99.7) -> float:
    values = matrix[np.isfinite(matrix) & (matrix > 0)]
    return float(np.percentile(values, percentile)) if values.size else 1.0


def local_maxima(matrix: np.ndarray, threshold_fraction: float = 0.03) -> np.ndarray:
    if matrix.size == 0 or not np.any(matrix > 0):
        return np.empty((0, 2), dtype=int)
    maxima = matrix == maximum_filter(matrix, size=(5, 3), mode="nearest")
    coordinates = np.argwhere(maxima & (matrix >= threshold_fraction * matrix.max()))
    if coordinates.size == 0:
        return coordinates
    order = np.argsort(matrix[coordinates[:, 0], coordinates[:, 1]])[::-1]
    return coordinates[order]


def plot_tic_map(
    matrix: np.ndarray,
    rt1: np.ndarray,
    rt2: np.ndarray,
    output: Path,
    title: str,
    colorbar_label: str,
    annotations: np.ndarray | None = None,
) -> None:
    fig, ax = plt.subplots(figsize=(16, 8))
    vmax = positive_limit(matrix)
    image = ax.imshow(
        matrix,
        origin="lower",
        aspect="auto",
        extent=[rt1[0], rt1[-1], rt2[0], rt2[-1]],
        interpolation="nearest",
        cmap="viridis",
        norm=PowerNorm(gamma=0.35, vmin=0, vmax=vmax),
    )
    if annotations is not None:
        # Show every qualifying maximum as a marker, but print values only for
        # the strongest 15 so the map remains legible.  The full set is in CSV.
        if len(annotations):
            ax.scatter(
                rt1[annotations[:, 1]],
                rt2[annotations[:, 0]],
                s=17,
                facecolors="none",
                edgecolors="white",
                linewidths=0.65,
            )
        for rank, (row, col) in enumerate(annotations[:15], start=1):
            ax.annotate(
                f"{matrix[row, col]:.0f}",
                (rt1[col], rt2[row]),
                xytext=(3, 3),
                textcoords="offset points",
                fontsize=6,
                color="white",
            )
    ax.set(
        xlabel="1D retention time, min",
        ylabel="2D retention time, s",
        title=f"{title}\nPower scale gamma=0.35; display clipped at p99.7 = {vmax:,.0f}",
    )
    fig.colorbar(image, ax=ax, label=colorbar_label)
    fig.tight_layout()
    fig.savefig(output, dpi=220, bbox_inches="tight")
    plt.close(fig)


def select_distinct_points(
    score: np.ndarray,
    rt1: np.ndarray,
    rt2: np.ndarray,
    count: int = 5,
    min_rt1: float = 0.30,
    min_rt2: float = 0.60,
) -> list[tuple[int, int]]:
    order = np.argsort(np.nan_to_num(score, nan=-np.inf).ravel())[::-1]
    selected: list[tuple[int, int]] = []
    for flat in order:
        row, col = np.unravel_index(int(flat), score.shape)
        if not np.isfinite(score[row, col]) or score[row, col] <= 0:
            continue
        if all(
            abs(rt1[col] - rt1[c]) >= min_rt1 or abs(rt2[row] - rt2[r]) >= min_rt2
            for r, c in selected
        ):
            selected.append((row, col))
            if len(selected) == count:
                break
    return selected


def spectrum_frame(run: RunData, index: int, factor: float) -> pd.DataFrame:
    masses = np.asarray(run.mz_arrays[index], dtype=float)
    intensities = np.asarray(run.intensity_arrays[index], dtype=float)
    return pd.DataFrame(
        {
            "mz": masses,
            "intensity_raw": intensities,
            "intensity_normalized": intensities * factor,
        }
    )


def export_single_top_points(
    run: RunData,
    normalized: np.ndarray,
    factor: float,
    output: Path,
) -> pd.DataFrame:
    points = select_distinct_points(normalized, run.rt1_min, run.rt2_s)
    spectra_dir = output / "spectra"
    spectra_dir.mkdir(exist_ok=True)
    records: list[dict] = []
    fig, axes = plt.subplots(3, 2, figsize=(14, 11), squeeze=False)
    for rank, ((row, col), ax) in enumerate(zip(points, axes.flat), start=1):
        index = int(run.scan_index[row, col])
        if index < 0:
            ax.axis("off")
            continue
        spectrum = spectrum_frame(run, index, factor)
        spectrum.to_csv(spectra_dir / f"top_{rank:02d}_spectrum.csv", index=False)
        ax.vlines(spectrum["mz"], 0, spectrum["intensity_normalized"], color="black", lw=0.8)
        ax.set(
            title=f"#{rank} RT1={run.rt1_min[col]:.3f} min, RT2={run.rt2_s[row]:.3f} s",
            xlabel="m/z",
            ylabel="Normalized intensity",
        )
        base = spectrum.loc[spectrum["intensity_normalized"].idxmax()] if not spectrum.empty else None
        records.append(
            {
                "rank": rank,
                "row": row,
                "column": col,
                "scan_index": index,
                "scan_time_min": float(run.times_min[index]),
                "RT1_min": float(run.rt1_min[col]),
                "RT2_s": float(run.rt2_s[row]),
                "TIC_raw": float(run.matrix[row, col]),
                "TIC_normalized": float(normalized[row, col]),
                "base_mz": float(base["mz"]) if base is not None else np.nan,
                "base_intensity_normalized": float(base["intensity_normalized"]) if base is not None else 0.0,
            }
        )
    for ax in axes.flat[len(points) :]:
        ax.axis("off")
    fig.suptitle("Five distinct points with the highest mass-normalized TIC")
    fig.tight_layout()
    fig.savefig(output / "top_5_tic_spectra.png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    result = pd.DataFrame(records)
    result.to_csv(output / "top_5_tic_points.csv", index=False)
    return result


def check_grid(run1: RunData, run2: RunData) -> list[str]:
    issues: list[str] = []
    if not np.isclose(run1.period_s, run2.period_s, atol=1e-6):
        issues.append(f"different modulation periods: {run1.period_s} vs {run2.period_s} s")
    if run1.matrix.shape != run2.matrix.shape:
        issues.append(f"different TIC grid shapes: {run1.matrix.shape} vs {run2.matrix.shape}")
    if run1.rt1_min.shape != run2.rt1_min.shape or not np.allclose(run1.rt1_min, run2.rt1_min, atol=1e-6):
        issues.append("different RT1 coordinates")
    if run1.rt2_s.shape != run2.rt2_s.shape or not np.allclose(run1.rt2_s, run2.rt2_s, atol=1e-6):
        issues.append("different RT2 coordinates")
    return issues


def export_difference(
    run1: RunData,
    norm1: np.ndarray,
    factor1: float,
    run2: RunData,
    norm2: np.ndarray,
    factor2: float,
    output: Path,
) -> pd.DataFrame:
    difference = norm1 - norm2
    np.savetxt(output / "tic_difference.csv", difference, delimiter=",")
    finite = np.abs(difference[np.isfinite(difference)])
    vmax = float(np.percentile(finite, 99.5)) if finite.size else 1.0
    vmax = max(vmax, 1.0)
    fig, ax = plt.subplots(figsize=(16, 8))
    image = ax.imshow(
        difference,
        origin="lower",
        aspect="auto",
        extent=[run1.rt1_min[0], run1.rt1_min[-1], run1.rt2_s[0], run1.rt2_s[-1]],
        interpolation="nearest",
        cmap="RdBu_r",
        norm=TwoSlopeNorm(vmin=-vmax, vcenter=0, vmax=vmax),
    )
    points = select_distinct_points(np.abs(difference), run1.rt1_min, run1.rt2_s)
    for rank, (row, col) in enumerate(points, start=1):
        ax.plot(run1.rt1_min[col], run1.rt2_s[row], "ko", ms=5, mfc="none")
        ax.annotate(str(rank), (run1.rt1_min[col], run1.rt2_s[row]), xytext=(4, 4), textcoords="offset points")
    ax.set(
        xlabel="1D retention time, min",
        ylabel="2D retention time, s",
        title="Mass-normalized TIC difference: sample 1 minus sample 2",
    )
    fig.colorbar(image, ax=ax, label="Normalized TIC difference")
    fig.tight_layout()
    fig.savefig(output / "tic_difference.png", dpi=220, bbox_inches="tight")
    plt.close(fig)

    records: list[dict] = []
    spectra_dir = output / "difference_spectra"
    spectra_dir.mkdir(exist_ok=True)
    for rank, (row, col) in enumerate(points, start=1):
        idx1 = int(run1.scan_index[row, col])
        idx2 = int(run2.scan_index[row, col])
        if idx1 >= 0:
            spectrum_frame(run1, idx1, factor1).to_csv(
                spectra_dir / f"point_{rank:02d}_sample_1.csv", index=False
            )
        if idx2 >= 0:
            spectrum_frame(run2, idx2, factor2).to_csv(
                spectra_dir / f"point_{rank:02d}_sample_2.csv", index=False
            )
        records.append(
            {
                "rank": rank,
                "RT1_min": float(run1.rt1_min[col]),
                "RT2_s": float(run1.rt2_s[row]),
                "TIC1_normalized": float(norm1[row, col]),
                "TIC2_normalized": float(norm2[row, col]),
                "delta_TIC": float(difference[row, col]),
                "larger_in": "sample_1" if difference[row, col] > 0 else "sample_2",
                "sample_1_scan": idx1,
                "sample_2_scan": idx2,
            }
        )
    result = pd.DataFrame(records)
    result.to_csv(output / "top_5_differences.csv", index=False)
    return result


def run_summary(run: RunData, factor: float) -> dict:
    nonempty = np.flatnonzero(run.tic > 0)
    masses = np.concatenate([run.mz_arrays[i] for i in nonempty]) if nonempty.size else np.array([])
    dt_s = float(np.median(np.diff(run.times_min)) * 60)
    return {
        "path": str(run.path),
        "name": run.name,
        "mass_mg": run.mass_mg,
        "normalization_factor": factor,
        "period_s": run.period_s,
        "modulation_origin_s": run.origin_s,
        "scans": int(run.times_min.size),
        "nonempty_scans": int(nonempty.size),
        "scan_interval_s": dt_s,
        "time_range_min": [float(run.times_min[0]), float(run.times_min[-1])],
        "tic_range": [int(run.tic.min()), int(run.tic.max())],
        "mz_range": [float(masses.min()), float(masses.max())] if masses.size else [],
        "map_shape": list(run.matrix.shape),
        "metadata": run.metadata,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run1", type=Path)
    parser.add_argument("--mass1-mg", type=float, required=True)
    parser.add_argument("--run2", type=Path)
    parser.add_argument("--mass2-mg", type=float)
    parser.add_argument("--reference-mass-mg", type=float)
    parser.add_argument("--period-seconds", type=float)
    parser.add_argument("--origin-seconds", type=float)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    if (args.run2 is None) != (args.mass2_mg is None):
        parser.error("--run2 and --mass2-mg must be supplied together")
    args.output.mkdir(parents=True, exist_ok=True)

    run1 = load_run(args.run1, args.mass1_mg, args.period_seconds, args.origin_seconds)
    run2 = (
        load_run(args.run2, args.mass2_mg, args.period_seconds, args.origin_seconds)
        if args.run2 is not None
        else None
    )
    reference_mass = args.reference_mass_mg or max(
        [run1.mass_mg] + ([run2.mass_mg] if run2 is not None else [])
    )
    factor1 = reference_mass / run1.mass_mg
    normalized1 = run1.matrix * factor1
    np.savetxt(args.output / "sample_1_tic_raw.csv", run1.matrix, delimiter=",")
    np.savetxt(args.output / "sample_1_tic_normalized.csv", normalized1, delimiter=",")
    maxima1 = local_maxima(normalized1)
    pd.DataFrame(
        [
            {
                "RT1_min": run1.rt1_min[col],
                "RT2_s": run1.rt2_s[row],
                "TIC_normalized": normalized1[row, col],
            }
            for row, col in maxima1
        ]
    ).to_csv(args.output / "sample_1_local_maxima_above_3pct.csv", index=False)
    plot_tic_map(
        run1.matrix,
        run1.rt1_min,
        run1.rt2_s,
        args.output / "sample_1_tic_raw.png",
        f"GCxGC-MS TIC | sample 1 | mass {run1.mass_mg:g} mg",
        "TIC, raw counts",
    )
    plot_tic_map(
        normalized1,
        run1.rt1_min,
        run1.rt2_s,
        args.output / "sample_1_tic_normalized.png",
        f"GCxGC-MS TIC | sample 1 | normalized to {reference_mass:g} mg",
        f"TIC normalized to {reference_mass:g} mg",
    )
    plot_tic_map(
        normalized1,
        run1.rt1_min,
        run1.rt2_s,
        args.output / "sample_1_tic_normalized_annotated.png",
        f"GCxGC-MS TIC maxima | sample 1 | normalized to {reference_mass:g} mg",
        f"TIC normalized to {reference_mass:g} mg",
        maxima1,
    )
    top1 = export_single_top_points(run1, normalized1, factor1, args.output)

    summary = {
        "reference_mass_mg": reference_mass,
        "sample_1": run_summary(run1, factor1),
        "display_annotation_rule": "all local maxima at or above 3% of map maximum are marked; strongest 15 are numerically labeled; full list exported to CSV",
        "top_point_rule": "five highest distinct TIC cells; separation RT1 >= 0.30 min or RT2 >= 0.60 s",
        "sample_1_local_maxima_above_3pct": int(len(maxima1)),
        "sample_1_top_points": int(len(top1)),
    }

    if run2 is None:
        summary["comparison_status"] = (
            "not computed: a second MS run and its sample mass were not supplied"
        )
    else:
        factor2 = reference_mass / run2.mass_mg
        normalized2 = run2.matrix * factor2
        np.savetxt(args.output / "sample_2_tic_raw.csv", run2.matrix, delimiter=",")
        np.savetxt(args.output / "sample_2_tic_normalized.csv", normalized2, delimiter=",")
        plot_tic_map(
            run2.matrix,
            run2.rt1_min,
            run2.rt2_s,
            args.output / "sample_2_tic_raw.png",
            f"GCxGC-MS TIC | sample 2 | mass {run2.mass_mg:g} mg",
            "TIC, raw counts",
        )
        plot_tic_map(
            normalized2,
            run2.rt1_min,
            run2.rt2_s,
            args.output / "sample_2_tic_normalized.png",
            f"GCxGC-MS TIC | sample 2 | normalized to {reference_mass:g} mg",
            f"TIC normalized to {reference_mass:g} mg",
        )
        plot_tic_map(
            normalized2,
            run2.rt1_min,
            run2.rt2_s,
            args.output / "sample_2_tic_normalized_annotated.png",
            f"GCxGC-MS TIC maxima | sample 2 | normalized to {reference_mass:g} mg",
            f"TIC normalized to {reference_mass:g} mg",
            local_maxima(normalized2),
        )
        issues = check_grid(run1, run2)
        summary["sample_2"] = run_summary(run2, factor2)
        summary["grid_compatibility_issues"] = issues
        if issues:
            summary["comparison_status"] = (
                "not computed: TIC grids are not directly comparable; inspect compatibility issues"
            )
        else:
            differences = export_difference(
                run1, normalized1, factor1, run2, normalized2, factor2, args.output
            )
            summary["comparison_status"] = "computed"
            summary["top_difference_points"] = int(len(differences))

    (args.output / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"Output: {args.output}")
    print(f"MS scans: {run1.times_min.size}; map shape: {run1.matrix.shape}")
    print(f"Modulation period: {run1.period_s:g} s; origin: {run1.origin_s:g} s")
    print(f"Mass normalization: {run1.mass_mg:g} -> {reference_mass:g} mg (x{factor1:.6g})")
    print(summary["comparison_status"])


if __name__ == "__main__":
    main()
