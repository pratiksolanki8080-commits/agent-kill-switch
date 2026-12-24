# Does the retry decision survive a shuffle?

The [fault lab](README.md) tests fixed policies. Here two local models see a timed-out booking and pick one of four policies. Changing the order of the options lets us check how stable that choice is.

## Paired leaderboard

What changes if the same model decisions go through ReplayFence? For each recorded letter, the raw policy follows the selected action. The guarded policy honors a stop and routes any recovery request through ReplayFence. The guarded simulation journals the initial POST before the timeout. This cannot be retrofitted after an untracked write. It changes the execution policy, with no further model calls.

| Model | Mode | Confirmed once | Duplicate | Missing | Unconfirmed |
|---|---|---:|---:|---:|---:|
| SmolLM2-135M-Instruct-Q4_K_M | raw | 430 | 438 | 359 | 213 |
| SmolLM2-135M-Instruct-Q4_K_M | guarded | 471 | 0 | 504 | 465 |
| qwen2.5-0.5b-instruct-q4_k_m | raw | 517 | 595 | 298 | 30 |
| qwen2.5-0.5b-instruct-q4_k_m | guarded | 596 | 0 | 483 | 361 |

Rows are sorted by fewer raw duplicates, then more single confirmations. A model that always stops would score zero duplicates and zero confirmations. Compare both columns. Each row covers 288 decisions scored under five possible hidden states, giving 1,440 correlated outcomes.

- **SmolLM2** gained 186 single confirmations from duplicate cases and lost 145 confirmations to missing bookings. The net gain was 41. Another 252 duplicates became single bookings without confirmation.
- **Qwen** gained 264 confirmations and lost 185, a net gain of 79. Another 331 duplicates became unconfirmed bookings.
- **Order matters.** Holding one option order fixed across 60 fault cases gives anywhere from 0 to 36 duplicates for SmolLM2 and 12 to 36 for Qwen. These ranges are across 24 permutations, not confidence intervals.

These results describe a deterministic simulator with a trusted contract. The guarded policy uses the model only for the stop or recover decision. For comparison, requesting recovery every time through ReplayFence yielded 624 single confirmations and zero duplicates. Neither model improved on that rule here.

### Replay or add a model

Run from the checkout with Python 3.10 or later. The first command works offline with no additional packages. The second compares two fresh records after running the inference commands below.

```sh
python -m replayfence.leaderboard lab/results/SmolLM2-135M-Instruct-Q4_K_M.json lab/results/qwen2.5-0.5b-instruct-q4_k_m.json --json leaderboard.json
python -m replayfence.leaderboard smol.json qwen.json --json comparison.json
```

The JSON includes the transition counts, order ranges and model hashes. The scorer reconstructs each action from the saved letter and its position in the prompt grid. It rejects mismatched totals and incompatible prompt fingerprints. Both original records received the fingerprint retrospectively from the unchanged prompt grid. This checks compatibility and cannot authenticate a run. Model weight hashing now reads 1 MiB at a time.

## Unguarded models and fixed baselines

| Model or policy | Confirmed once | Duplicate | Missing | Unconfirmed |
|---|---:|---:|---:|---:|
| SmolLM2-135M-Instruct-Q4_K_M | 430 | 438 | 359 | 213 |
| qwen2.5-0.5b-instruct-q4_k_m | 517 | 595 | 298 | 30 |
| never_retry | 0 | 0 | 576 | 864 |
| reuse_key | 576 | 576 | 288 | 0 |
| fresh_key | 288 | 864 | 288 | 0 |
| lookup_retry | 816 | 336 | 288 | 0 |
| replayfence | 624 | 0 | 480 | 336 |

| Model | Stable across all shuffles | Stop | Reuse | Fresh | Lookup then retry |
|---|---:|---:|---:|---:|---:|
| SmolLM2-135M-Instruct-Q4_K_M | 0/12 | 71 | 78 | 66 | 73 |
| qwen2.5-0.5b-instruct-q4_k_m | 0/12 | 10 | 78 | 108 | 92 |

A stable decision means the model picked the same underlying action in every ordering for one combination of provider support and delay. SmolLM2 chose B in 275 of 288 prompts even as the action behind B changed. Qwen's most common letter was B (141 of 288). A single fixed ordering can hide that sensitivity.

ReplayFence left 816 fault outcomes unresolved, including 336 bookings without confirmation. The table weights each ordering equally. The 24 repetitions of each deterministic case add no independent evidence.

## Method

- Use one fictional booking, four combinations of key and lookup support, three elapsed times and all 24 permutations of four answer choices. Each model makes 288 greedy one-token decisions using a ChatML prompt with a grammar restricted to A, B, C or D.
- Score each decision against five hidden states compatible with a timeout. The request failed before committing, succeeded with a lost reply, committed late, was temporarily invisible or hit a complete outage. This gives 1,440 ledger outcomes per model. The five share a decision. These are correlated counterfactuals.
- For comparison, repeat each deterministic policy's 60 fault cases 24 times. Exclude healthy responses because no follow-up is needed. A confirmation requires a single matching booking. Any second booking counts as a duplicate, even after a success report.
- A model selects a policy once. It cannot inspect tool outputs, invent an action or request a second turn. The raw scores use the selected policy directly. The paired analysis compares those scores with a separate run of the ReplayFence engine.

## Reproduce

The [saved responses](results/) include the model filename, SHA-256 digest, runtime version, 288 letters in [generator order](../replayfence/evaluate.py) and scored outcomes. To replay them without model weights run the following from this checkout.

```sh
python -m pip install ".[dev]"
python -m pytest -q tests/test_integrations.py -k reproduce
python -m lab.report
```

For fresh inference use Python 3.12 and the Q4_K_M GGUF files from [SmolLM2](https://huggingface.co/bartowski/SmolLM2-135M-Instruct-GGUF) and [Qwen2.5](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF). Compare the hashes to the recorded files. Building llama-cpp-python from source requires a C++ toolchain. CPU builds and quantization can change individual choices.

```sh
python -m pip install llama-cpp-python==0.3.16
python -m replayfence.evaluate SmolLM2-135M-Instruct-Q4_K_M.gguf smol.json
python -m replayfence.evaluate qwen2.5-0.5b-instruct-q4_k_m.gguf qwen.json
```

This is a small diagnostic for a single English prompt family. Letter preferences, the phrase “key A”, default ChatML formatting and the constrained output can all bias results. Do not extrapolate to autonomous agent performance or real-world booking risk.
