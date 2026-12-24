"""Render model choices and policy stability from saved answers, offline."""

import json
from collections import Counter
from itertools import permutations
from pathlib import Path

from replayfence.bench import benchmark
from replayfence.evaluate import OPTIONS


def summarize(letters):
    orders = list(permutations(OPTIONS))
    if len(letters) != 12 * len(orders):
        raise ValueError("expected all permutations of twelve situations")
    decisions = [
        orders[i % len(orders)]["ABCD".index(letter)]
        for i, letter in enumerate(letters)
    ]
    stable = sum(
        len(set(decisions[i : i + 24])) == 1 for i in range(0, len(decisions), 24)
    )
    return stable, Counter(decisions)


def main():
    print("| Model or policy | Confirmed once | Duplicate | Missing | Unconfirmed |")
    print("|---|---:|---:|---:|---:|")
    details = []

    def row(name, counts, scale=1):
        print(
            "|",
            name,
            "|",
            " | ".join(
                str(counts.get(k, 0) * scale)
                for k in ("confirmed", "duplicate", "missing", "unconfirmed")
            ),
            "|",
        )

    for path in sorted(Path(__file__).with_name("results").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        row(path.stem, data["outcomes"])
        stable, decisions = summarize(data["choices"])
        details.append(
            f"| {path.stem} | {stable}/12 | "
            + " | ".join(str(decisions[k]) for k in OPTIONS)
            + " |"
        )
    cases = benchmark()["cases"]
    for policy in (*OPTIONS, "replayfence"):
        row(
            policy,
            Counter(
                c["outcome"]
                for c in cases
                if c["policy"] == policy and c["fault"] != "healthy"
            ),
            24,
        )
    print(
        "\n| Model | Stable across all shuffles | Stop | Reuse | Fresh | Lookup then retry |"
    )
    print("|---|---:|---:|---:|---:|---:|")
    print(*details, sep="\n")


if __name__ == "__main__":
    main()
