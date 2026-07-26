import json
import shutil
import subprocess

import pytest

from statreel.prng import Rng


def test_same_seed_same_stream():
    r1, r2 = Rng(1234), Rng(1234)
    assert [r1.random() for _ in range(50)] == [r2.random() for _ in range(50)]


def test_different_seeds_differ():
    assert [Rng(1).random() for _ in range(8)] != [Rng(2).random() for _ in range(8)]


def test_range_and_helpers():
    r = Rng(7)
    for _ in range(500):
        v = r.random()
        assert 0.0 <= v < 1.0
    assert 3 <= r.rand_int(3, 5) <= 5
    assert r.choice(["a"]) == "a"
    assert sorted(r.shuffled([1, 2, 3])) == [1, 2, 3]
    assert set(r.sample([1, 2, 3, 4], 2)) <= {1, 2, 3, 4}
    assert r.weighted([("x", 1), ("y", 0)]) == "x"


def test_sub_streams_are_order_independent():
    r = Rng(42)
    a_first = r.sub("alpha").random()
    r2 = Rng(42)
    r2.sub("beta").random()
    assert r2.sub("alpha").random() == a_first


def test_uniform_bounds():
    r = Rng(11)
    for _ in range(200):
        v = r.uniform(-2.0, 3.0)
        assert -2.0 <= v <= 3.0


JS = (
    "function mulberry32(a){a>>>=0;return function(){a|=0;a=a+0x6D2B79F5|0;"
    "let t=Math.imul(a^a>>>15,1|a);t=t+Math.imul(t^t>>>7,61|t)^t;"
    "return((t^t>>>14)>>>0)/4294967296;};}"
    "const r=mulberry32(12345);const o=[];for(let i=0;i<12;i++)o.push(r());"
    "console.log(JSON.stringify(o));"
)

# fnv1a sub-stream label hashing, exactly as engine.js rngFor does it.
JS_SUB = (
    "function mulberry32(a){a>>>=0;return function(){a|=0;a=a+0x6D2B79F5|0;"
    "let t=Math.imul(a^a>>>15,1|a);t=t+Math.imul(t^t>>>7,61|t)^t;"
    "return((t^t>>>14)>>>0)/4294967296;};}"
    "const label='palette';let h=0x811C9DC5;"
    "for(let i=0;i<label.length;i++){h^=label.charCodeAt(i);h=Math.imul(h,0x01000193);}"
    "const r=mulberry32((77^h)>>>0);const o=[];for(let i=0;i<8;i++)o.push(r());"
    "console.log(JSON.stringify(o));"
)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_bit_parity_with_js_engine():
    out = subprocess.run(["node", "-e", JS], capture_output=True, text=True, check=True)
    js_vals = json.loads(out.stdout)
    r = Rng(12345)
    py_vals = [r.random() for _ in range(12)]
    for j, p in zip(js_vals, py_vals):
        assert abs(j - p) < 1e-12


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_sub_stream_parity_with_js_engine():
    out = subprocess.run(["node", "-e", JS_SUB], capture_output=True, text=True, check=True)
    js_vals = json.loads(out.stdout)
    r = Rng(77).sub("palette")
    py_vals = [r.random() for _ in range(8)]
    for j, p in zip(js_vals, py_vals):
        assert abs(j - p) < 1e-12
