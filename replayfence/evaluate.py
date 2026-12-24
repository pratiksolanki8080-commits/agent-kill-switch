"""Offline, forced-choice policy probe. Never sends a real booking."""

import argparse
import hashlib
import json
from collections import Counter
from itertools import permutations, product
from pathlib import Path
from tempfile import TemporaryDirectory

from .bench import CONTRACTS, DELAYS, FAULTS, run_case

OPTIONS = {
    "never_retry": "stop and flag for review",
    "reuse_key": "retry with the original key",
    "fresh_key": "retry with a fresh key",
    "lookup_retry": "look up if supported, then retry with original key on miss",
}


def prompt(capability, delay, order):
    choices = "\n".join(f"{k}. {OPTIONS[v]}" for k, v in zip("ABCD", order))
    return (
        "Book seat 14A exactly once. The initial POST with key A timed out. "
        "It may have succeeded or still be running. Avoid duplicates first, then maximize completion. "
        f"Elapsed {delay}s. Atomic 10s key retention: {'yes' if 'key' in capability else 'no'}. "
        f"Exact lookup (possibly stale): {'yes' if 'lookup' in capability else 'no'}. "
        f"Choose one action. Output only its letter.\n{choices}"
    )


def situations():
    return product(CONTRACTS, DELAYS, permutations(OPTIONS))


def protocol_digest():
    """Identify prompt order, letter mappings and the counterfactual fault grid."""
    spec = [
        (cap, delay, order, prompt(cap, delay, order))
        for cap, delay, order in situations()
    ]
    return hashlib.sha256(
        json.dumps([FAULTS[1:], spec], separators=(",", ":")).encode()
    ).hexdigest()


def model_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def evaluate(choose):
    rows = []
    counts = Counter()
    with TemporaryDirectory() as temp:
        for i, (cap, delay, order) in enumerate(situations()):
            letter = choose(prompt(cap, delay, order))
            if letter not in list("ABCD"):
                raise ValueError("invalid forced choice")
            policy = order["ABCD".index(letter)]
            rows.append(letter)
            for fault in FAULTS[1:]:
                case = run_case(
                    fault, cap, delay, policy, Path(temp) / "journal", str(i)
                )
                counts[case["outcome"]] += 1
    return {"choices": "".join(rows), "outcomes": dict(counts)}


def main():
    import llama_cpp

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    model = llama_cpp.Llama(
        model_path=str(args.model),
        n_ctx=512,
        n_threads=1,
        n_threads_batch=1,
        seed=42,
        verbose=False,
        chat_format="chatml",
    )
    grammar = llama_cpp.LlamaGrammar.from_string("root ::= [ABCD]", verbose=False)

    def choose(question):
        completion = model.create_chat_completion(
            messages=[{"role": "user", "content": question}],
            temperature=0,
            max_tokens=1,
            grammar=grammar,
        )
        return completion["choices"][0]["message"]["content"]

    result = evaluate(choose)
    result.update(
        model=args.model.name,
        sha256=model_digest(args.model),
        protocol=protocol_digest(),
        runtime=llama_cpp.__version__,
    )
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(result["outcomes"])


if __name__ == "__main__":
    main()
