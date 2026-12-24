# Does the retry decision survive a shuffle?

The [fault lab](README.md) tests fixed policies. Here two local models see a timed-out booking and pick one of four policies. Changing the order of the options lets us check how stable that choice is.

## Results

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
- A model selects a policy once. It cannot inspect tool outputs, invent an action or request a second turn. The actual ReplayFence engine is evaluated separately. The models do not receive its assistance.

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
