"""Replay saved policy choices against a common ledger. No model runtime needed."""

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from .bench import FAULTS, benchmark
from .evaluate import protocol_digest, situations

OUTCOMES = ("confirmed", "duplicate", "missing", "unconfirmed")


def score(record, ledger):
    if record.get("protocol") != protocol_digest():
        raise ValueError("prompt or scenario protocol mismatch")
    letters = record.get("choices")
    grid = list(situations())
    if (
        not isinstance(letters, str)
        or len(letters) != len(grid)
        or set(letters) - set("ABCD")
    ):
        raise ValueError(f"expected {len(grid)} A-D choices")
    if not re.fullmatch(r"[0-9a-f]{64}", record.get("sha256", "")):
        raise ValueError("invalid model digest")
    for key in ("model", "runtime"):
        if not isinstance(record.get(key), str) or not record[key].strip():
            raise ValueError(f"invalid {key}")
    decisions = Counter()
    selected = defaultdict(set)
    by_order = defaultdict(Counter)
    raw = Counter()
    guarded = Counter()
    transitions = defaultdict(Counter)
    for (cap, delay, order), letter in zip(grid, letters):
        policy = order["ABCD".index(letter)]
        decisions[policy] += 1
        selected[cap, delay].add(policy)
        # A stop stays a stop. Every other proposal enters the same
        # recovery path, with the journal present from the initial POST.
        recovery = policy if policy == "never_retry" else "replayfence"
        for fault in FAULTS[1:]:
            before = ledger[cap, delay, fault, policy]
            after = ledger[cap, delay, fault, recovery]
            raw[before] += 1
            guarded[after] += 1
            transitions[before][after] += 1
            by_order[order][before] += 1

    if dict(raw) != record.get("outcomes"):
        raise ValueError("saved totals disagree with replayed choices")
    duplicates = [counts["duplicate"] for counts in by_order.values()]
    return {
        "model": record["model"],
        "sha256": record["sha256"],
        "runtime": record["runtime"],
        "choices": len(letters),
        "cases": sum(raw.values()),
        "raw": dict(raw),
        "guarded": {k: guarded[k] for k in OUTCOMES},
        "transitions": dict(transitions),
        "policies": dict(decisions),
        "stable": sum(len(s) == 1 for s in selected.values()),
        "situations": len(selected),
        "duplicates_per_fixed_order": [min(duplicates), max(duplicates)],
    }


def leaderboard(paths):
    cases = benchmark()["cases"]
    ledger = {
        (c["contract"], c["delay"], c["fault"], c["policy"]): c["outcome"]
        for c in cases
    }
    models = []
    for path in paths:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(record, dict):
                raise TypeError("expected a JSON object")
            models.append(score(record, ledger))
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError(f"{path}: {exc}") from exc
    if not models:
        raise ValueError("no model records")
    models.sort(
        key=lambda m: (
            m["raw"].get("duplicate", 0),
            -m["raw"].get("confirmed", 0),
            m["model"],
        )
    )
    return {"protocol": protocol_digest(), "models": models}


def markdown(report):
    lines = [
        "| Model | Mode | Confirmed once | Duplicate | Missing | Unconfirmed |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for model in report["models"]:
        name = (
            model["model"].removesuffix(".gguf").replace("|", "\\|").replace("\n", " ")
        )
        for mode in ("raw", "guarded"):
            values = " | ".join(str(model[mode].get(k, 0)) for k in OUTCOMES)
            lines.append(f"| {name} | {mode} | {values} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", nargs="+", type=Path)
    parser.add_argument(
        "--json", type=Path, help="save transition counts and ordering diagnostics"
    )
    args = parser.parse_args()
    paths = args.records
    try:
        report = leaderboard(paths)
        if args.json:
            if args.json.resolve() in {p.resolve() for p in paths}:
                parser.error("choose an output distinct from input records")
            args.json.write_text(
                json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        print(markdown(report))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
