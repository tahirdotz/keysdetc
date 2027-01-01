import json
import math
import sys
from pathlib import Path

from keysdetc.agent.study import read_block, submit, summarize


def test_python_summarize_matches_research_vector():
    research = Path(__file__).resolve().parents[2] / "research"
    sys.path.insert(0, str(research))
    from paired import LAB, vector  # noqa: E402

    rows = [
        [0.10, 0.11, 0.12, 0.13, 0.14, 0.15, 0.16, 0.17, 0.18, 0.19,
         0.08, 0.09, 0.10, 0.11, 0.12, 0.13, 0.14, 0.15, 0.16],
        [0.11, 0.12, 0.13, 0.14, 0.15, 0.16, 0.17, 0.18, 0.19, 0.20,
         0.09, 0.10, 0.11, 0.12, 0.13, 0.14, 0.15, 0.16, 0.17],
        [0.09, 0.10, 0.11, 0.12, 0.13, 0.14, 0.15, 0.16, 0.17, 0.18,
         0.07, 0.08, 0.09, 0.10, 0.11, 0.12, 0.13, 0.14, 0.15],
        [0.12, 0.13, 0.14, 0.15, 0.16, 0.17, 0.18, 0.19, 0.20, 0.21,
         0.10, 0.11, 0.12, 0.13, 0.14, 0.15, 0.16, 0.17, 0.18],
        [0.10, 0.11, 0.12, 0.13, 0.14, 0.15, 0.16, 0.17, 0.18, 0.19,
         0.08, 0.09, 0.10, 0.11, 0.12, 0.13, 0.14, 0.15, 0.16],
    ]
    expected_zones, expected_positions = vector(rows, LAB)
    expected_zones = expected_zones[:30]
    for i in range(12):
        expected_zones += [vector(rows, LAB)[0][30 + i], vector(rows, LAB)[0][42 + i]]
    expected_zones += vector(rows, LAB)[0][54:]
    expected_zones[103] = expected_positions[28] * 1000
    expected_zones[104] = expected_positions[29] * 1000
    actual = summarize(rows)
    assert len(actual["zones"]) == 125
    assert len(actual["positions"]) == 39
    for a, b in zip(actual["positions"], expected_positions):
        assert math.isclose(a, b, abs_tol=1e-12)
    for a, b in zip(actual["zones"], expected_zones):
        if math.isnan(b):
            assert a is None
        else:
            assert math.isclose(a, b, abs_tol=1e-9)


def test_read_block_converts_ticks_and_submit_uses_bearer(tmp_path, monkeypatch):
    block = tmp_path / "study-block.json"
    frequency = 1_000_000
    rows = [[i * frequency / 100 for i in range(19)] for _ in range(5)]
    block.write_text(json.dumps({
        "target": "play music", "rows": rows,
        "clock_ticks_per_second": frequency,
    }), encoding="utf-8")
    payload = read_block(block)
    assert len(payload["zones"]) == 125
    assert len(payload["positions"]) == 39

    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        class Response:
            def raise_for_status(self):
                pass

            def json(self):
                return {"phase": "train", "completed": 1, "limit": 10} if url.endswith("/block/0") else {
                    "phase": "train", "completed": 2, "limit": 10}
        return Response()

    monkeypatch.setattr("keysdetc.agent.study.requests.post", post)
    state = submit("https://study.test/", "TOKEN", payload)
    assert state["completed"] == 2
    assert calls[0][1]["headers"]["Authorization"] == "Bearer TOKEN"
    assert calls[1][1]["json"] == payload
