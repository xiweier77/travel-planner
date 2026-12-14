"""Formal ChinaTravel analysis with task-clustered, split-stratified paired resampling."""
import argparse
import csv
import json
import random
import statistics
from pathlib import Path

DESIGN = Path(__file__).resolve().parents[1] / "design" / "repeat.json"
SPLITS = ("easy", "medium", "human")
MODES = ("single", "multi", "no_handoff")
REPEATS = (1, 2, 3)
PAIRS = (("multi", "no_handoff"), ("multi", "single"), ("no_handoff", "single"))
DRAWS = 10000
SEED = 5051


def _read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _validated(root):
    design = _read(DESIGN)
    if _read(root / "manifest.json") != design:
        raise ValueError("Only the frozen formal repeat design is accepted. Do not pool pilot rows.")
    tasks = design["tasks"]
    if (design["study"] != "repeat" or design["repeats"] != 3 or
            design["modes"] != list(MODES) or set(tasks) != set(SPLITS) or
            any(len(tasks[s]) != 30 for s in SPLITS) or
            len({uid for s in SPLITS for uid in tasks[s]}) != 90):
        raise ValueError("The formal design requires 90 distinct UIDs and three repeats per mode.")
    expected = {(s, u, r, m) for s in SPLITS for u in tasks[s] for r in REPEATS for m in MODES}
    table = {}
    with (root / "attempts.csv").open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"split", "uid", "repeat", "mode", "status", "passed", "failure"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("Required analysis columns missing.")
        for row in reader:
            if row["repeat"] not in ("1", "2", "3"):
                raise ValueError("Invalid repetition.")
            key = (row["split"], row["uid"], int(row["repeat"]), row["mode"])
            if key not in expected or key in table:
                raise ValueError(f"Unexpected or duplicated attempt {key}")
            if (row["status"] != "valid" or row["passed"] not in ("0", "1")
                    or row["failure"] in (None, "", "infrastructure", "scorer")
                    or ((row["passed"] == "1") != (row["failure"] == "none"))):
                raise ValueError(f"Invalid attempt or inconsistent outcome {key}")
            table[key] = int(row["passed"])
    if set(table) != expected:
        raise ValueError(f"Incomplete formal dataset: {len(table)}/810 valid rows.")
    return tasks, table


def _rates(tasks, table):
    for group in (*SPLITS, "overall"):
        members = [(s, u) for s in SPLITS if s == group or group == "overall" for u in tasks[s]]
        for m in MODES:
            n = len(members)
            counts = [sum(table[s, u, r, m] for s, u in members) for r in REPEATS]
            values = [100 * x / n for x in counts]
            yield dict(split=group, mode=m, n_uids=n, n_attempts=n * 3,
                       **{f"r{i}_passes": k for i, k in enumerate(counts, 1)},
                       **{f"r{i}_pct": round(x, 6) for i, x in enumerate(values, 1)},
                       mean_pct=round(statistics.mean(values), 6),
                       sample_sd_pp=round(statistics.stdev(values), 6))


def _percentile(samples, p):
    """Linear interpolation at fractional rank (B - 1) * p, given sorted values."""
    index = (len(samples) - 1) * p
    lo = int(index)
    frac = index - lo
    return samples[lo] + frac * (samples[min(lo + 1, len(samples) - 1)] - samples[lo])


def _bootstrap(tasks, table):
    # One row per UID includes all repeats and methods. Shared indices preserve pairing.
    clusters = {s: [tuple(sum(table[s, uid, r, m] for r in REPEATS) for m in MODES)
                    for uid in tasks[s]] for s in SPLITS}
    pools = {group: [[] for _ in PAIRS] for group in (*SPLITS, "overall")}
    rng = random.Random(SEED)
    for _ in range(DRAWS):
        for s in SPLITS:
            rows = rng.choices(clusters[s], k=len(clusters[s]))
            single, multi, ablated = map(sum, zip(*rows))
            for draws, delta in zip(pools[s], (multi-ablated, multi-single, ablated-single)):
                draws.append(delta)
        for i in range(len(PAIRS)):
            pools["overall"][i].append(sum(pools[s][i][-1] for s in SPLITS))
    for group in (*SPLITS, "overall"):
        members = [(s, u) for s in SPLITS if s == group or group == "overall" for u in tasks[s]]
        scale = 100 / (len(members) * len(REPEATS))
        for (a, b), samples in zip(PAIRS, pools[group]):
            observed = sum(table[s, u, r, a] - table[s, u, r, b] for s, u in members for r in REPEATS)
            samples.sort()
            yield dict(split=group, mode_a=a, mode_b=b, n_uids=len(members),
                       delta_a_minus_b_pp=round(observed * scale, 6),
                       ci_low_pp=round(_percentile(samples, .025) * scale, 6),
                       ci_high_pp=round(_percentile(samples, .975) * scale, 6),
                       bootstrap_draws=DRAWS, seed=SEED)


def _csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def build(root, out):
    tasks, table = _validated(Path(root))
    rates = list(_rates(tasks, table))
    intervals = list(_bootstrap(tasks, table))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    _csv(out / "accuracy_by_repeat.csv", rates)
    _csv(out / "paired_bootstrap.csv", intervals)
    lines = [
        "# Formal full-pass results", "",
        "The 810 attempts cover 90 distinct requests. Each workflow has 30 requests per split in each of three repetitions. Overall rates weight the three splits equally.", "",
        "| Split | Workflow | R1 (%) | R2 (%) | R3 (%) | Mean (%) ± sample SD (pp) |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for r in rates:
        lines.append("| {split} | {mode} | {r1_pct:.2f} | {r2_pct:.2f} | {r3_pct:.2f} | {mean_pct:.2f} ± {sample_sd_pp:.2f} |".format(**r))
    lines += ["", "The sample SD summarizes the three repetition-level pass rates. It is descriptive.", "",
              "## Paired contrasts", "",
              "| Split | A | B | A minus B (pp) | 95% interval (pp) |", "|---|---|---|---:|---:|"]
    for x in intervals:
        lines.append("| {split} | {mode_a} | {mode_b} | {delta_a_minus_b_pp:+.2f} | [{ci_low_pp:+.2f}, {ci_high_pp:+.2f}] |".format(**x))
    lines += ["", f"We resampled 30 UIDs with replacement within each split for each of {DRAWS:,} bootstrap draws (seed {SEED}). Each UID carried all three workflows and repetitions. We report pointwise 2.5th and 97.5th percentiles using linear interpolation.",
              "", "The primary contrast is multi minus no_handoff. Intervals are unadjusted for multiple comparisons. They describe variation across sampled requests, conditional on the observed repetitions. A zero-width interval can arise from identical observed task differences.", ""]
    (out / "statistics.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    build(args.root, args.out)
