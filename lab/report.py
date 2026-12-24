"""Render model choices and policy stability from saved answers, offline."""

from collections import Counter
from pathlib import Path

from replayfence.bench import benchmark
from replayfence.evaluate import OPTIONS
from replayfence.leaderboard import leaderboard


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

    records = Path(__file__).with_name("results").glob("*.json")
    for model in leaderboard(records)["models"]:
        name = Path(model["model"]).stem
        row(name, model["raw"])
        details.append(
            f"| {name} | {model['stable']}/{model['situations']} | "
            + " | ".join(str(model["policies"].get(k, 0)) for k in OPTIONS)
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
