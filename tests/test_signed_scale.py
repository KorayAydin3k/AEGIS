"""Exercise the actual frontend module without a build step."""
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="Node unavailable")
def test_signed_axis():
    module = Path("src/aegis/web/signed-scale.js").read_text()
    subprocess.run(["node", "--input-type=module"], input=module + """
import assert from 'node:assert/strict';
const scale = signedScale([-520000, 280000, 9675000]);
assert.equal(scale.limit, 10000000);
assert.deepEqual(scale.ticks.map(usdTick), ['-$100K', '-$50K', '$0', '$50K', '$100K']);
assert.deepEqual(scale.bar(0), {left:50, width:0});
assert.deepEqual(scale.bar(-10000000), {left:0, width:50});
assert.deepEqual(scale.bar(10000000), {left:50, width:50});
assert.equal(scale.bar(-520000).width, scale.bar(520000).width);
assert.equal(signedScale([0],scale.limit).limit,scale.limit);
assert.ok(signedScale([12000000],scale.limit).limit >= 12000000);
for (const n of [0,1,9,25,50,101,44445,90570000000000]) {
  const s = signedScale([n, -n]);
  assert.ok(s.limit >= n && s.limit > 0);
  assert.equal(new Set(s.ticks.map(usdTick)).size, 5);
  assert.ok(s.bar(-n).left >= 0 && s.bar(n).width <= 50);
}
for (const bad of [null,NaN,Infinity,1.5,Number.MAX_SAFE_INTEGER + 1]) {
  assert.throws(() => signedScale([bad]));
}
assert.throws(() => signedScale([]));
assert.throws(() => scale.bar(10000001));
""", text=True, check=True)
