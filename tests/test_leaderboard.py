import hashlib
import json
from pathlib import Path

import pytest

from replayfence.evaluate import evaluate, model_digest, protocol_digest
from replayfence.leaderboard import leaderboard, markdown

RESULTS = Path(__file__).resolve().parents[1] / "lab" / "results"


def test_paired_replay():
    report = leaderboard(
        [
            RESULTS / "qwen2.5-0.5b-instruct-q4_k_m.json",
            RESULTS / "SmolLM2-135M-Instruct-Q4_K_M.json",
        ]
    )
    smol, qwen = report["models"]
    assert [m["raw"]["duplicate"] for m in (smol, qwen)] == [438, 595]
    for model, recovered, missed, span in [
        (smol, 186, 145, [0, 36]),
        (qwen, 264, 185, [12, 36]),
    ]:
        assert model["duplicates_per_fixed_order"] == span
        assert model["guarded"]["duplicate"] == 0
        assert model["transitions"]["duplicate"]["confirmed"] == recovered
        assert model["transitions"]["confirmed"]["missing"] == missed
        assert (
            model["guarded"]["confirmed"]
            == model["raw"]["confirmed"] + recovered - missed
        )
        assert sum(model["guarded"].values()) == model["cases"] == 1440
        assert model["choices"] == 288
    assert "| guarded | 596 | 0 | 483 | 361 |" in markdown(report)


def test_explicit_stop_is_preserved(tmp_path):
    def stop(question):
        return next(
            line[0] for line in question.splitlines() if "stop and flag" in line
        )

    record = evaluate(stop)
    record.update(
        protocol=protocol_digest(), sha256="0" * 64, model="stop.gguf", runtime="test"
    )
    path = tmp_path / "stop.json"
    path.write_text(json.dumps(record))
    row = leaderboard([path])["models"][0]
    assert row["stable"] == row["situations"] == 12
    assert row["policies"] == {"never_retry": 288}
    assert row["guarded"] == {
        "confirmed": 0,
        "duplicate": 0,
        "missing": 576,
        "unconfirmed": 864,
    }


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("protocol", "old", "protocol mismatch"),
        ("choices", "A" * 287, "288 A-D"),
        ("choices", "Z" * 288, "288 A-D"),
        ("outcomes", {}, "disagree"),
        ("sha256", "short", "digest"),
        ("model", None, "invalid model"),
    ],
)
def test_reject_incompatible_record(tmp_path, field, value, error):
    source = next(RESULTS.glob("*.json"))
    record = json.loads(source.read_text())
    record[field] = value
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match=error):
        leaderboard([path])


def test_model_digest_streams_across_chunks(tmp_path):
    path = tmp_path / "model"
    body = b"x" * (1024 * 1024) + b"y"
    path.write_bytes(body)
    assert model_digest(path) == hashlib.sha256(body).hexdigest()
