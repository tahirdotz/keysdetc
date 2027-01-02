import json
import math
import subprocess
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
    expected_zones += vector(rows, LAB)[0][30:42]
    expected_zones += vector(rows, LAB)[0][42:54]
    expected_zones += vector(rows, LAB)[0][54:]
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


def test_csharp_block_rows_match_exercise_js(tmp_path):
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
    frequency = 1_000_000
    block = tmp_path / "study-block.json"
    block.write_text(json.dumps({
        "target": "play music",
        "rows": [[int(x * frequency) for x in row] for row in rows],
        "clock_ticks_per_second": frequency,
    }), encoding="utf-8")
    python_payload = read_block(block)
    script = r"""
const fs=require('fs'),vm=require('vm');
const rows=JSON.parse(process.argv[1]);
const empty=()=>({});
const context={
 document:{getElementById:empty,addEventListener(){},hidden:false},
 location:{hash:'',pathname:'/'},history:{replaceState(){}},
 window:{addEventListener(){}},console
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[2],'utf8'),context);
process.stdout.write(JSON.stringify(vm.runInContext('summarize('+JSON.stringify(rows)+')',context)));
"""
    root = Path(__file__).resolve().parents[2]
    js = subprocess.run(
        ["node", "-e", script, json.dumps(rows),
         str(root / "src" / "keysdetc" / "study" / "exercise.js")],
        check=True, capture_output=True, text=True,
    )
    js_payload = json.loads(js.stdout)
    assert python_payload["positions"] == js_payload["positions"]
    for a, b in zip(python_payload["zones"], js_payload["zones"], strict=True):
        if b is None:
            assert a is None
        else:
            assert math.isclose(a, b, abs_tol=1e-9)
