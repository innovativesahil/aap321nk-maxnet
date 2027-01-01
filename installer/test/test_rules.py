"""Fast checks without a router:  python test_rules.py <installer.pyz>"""
import io
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.abspath(sys.argv[1]))
import installer  # noqa: E402
import progress   # noqa: E402
import rules      # noqa: E402

meta, files = installer.load()
good = {"uid": "0", "machine": "armv7l", "kernel": "5.4.213", "class": "beacon3_2", "model": "3", "active": "19", "attached": "1",
        "missing": "", "mounted_configs": "1", "mounted_opt": "1", "env": "ok", "firmware": "HJL.L91p01"}
for i, s in enumerate(rules.SIZES):
    good["mtd%d" % i] = "%08x 00020000 %s" % (s, rules.NAMES.get(i, "rootfs_1" if i == 18 else "rootfs" if i == 19 else "x"))
assert rules.problems(good) == [] and rules.target(good) == 18 and rules.target(dict(good, active="18")) == 19
for k, v in (("uid", "1"), ("machine", "aarch64"), ("kernel", "5.4.1"), ("class", "x"), ("model", "0"), ("active", ""), ("active", "20"),
             ("missing", "dd"), ("mounted_configs", ""), ("mounted_opt", ""), ("env", "bad"), ("mtd0", ""), ("mtd15", "02000000 00020000 x"),
             ("mtd18", "06400000 00020000 rootfs"), ("mtd19", "06000000 00020000 rootfs"), ("mtd22", "0aac0000 00040000 user_data")):
    assert rules.problems(dict(good, **{k: v})), (k, v)
    d = dict(good)
    del d[k]
    assert k == "missing" or rules.problems(d), "missing fact " + k
assert rules.known(good) and not rules.known({"firmware": "X"}) and not rules.known({})
assert rules.content(265, 265, 265, "18") == "partial" and rules.content(265, 265, 265, "") == "exact"
assert rules.content(262, 265, 265, "") == "used" and rules.content(9, 40, 265, "") == "other" and rules.content(0, 0, 265, "") == "other"
a, b = files["dtb/rootfs"], files["dtb/rootfs_1"]
assert rules.set_slot(b, "rootfs") == a and b"ubi.mtd=rootfs_1 root=/dev/ubiblock0_1" in b and b"rootfs_1 root=" not in a
open("dtb.a", "wb").write(a), open("dtb.b", "wb").write(b)
try:        # a second opinion, where the device tree tools are installed
    t = [subprocess.run(["dtc", "-I", "dtb", "-O", "dts", "-q", x], stdout=subprocess.PIPE, check=True).stdout.decode().splitlines() for x in ("dtb.a", "dtb.b")]
    diff = [(x, y) for x, y in zip(*t) if x != y]
    assert len(t[0]) == len(t[1]) and len(diff) == 1 and diff[0][0].replace("ubi.mtd=rootfs ", "ubi.mtd=rootfs_1 ") == diff[0][1], diff
    print("dtc agrees: only ubi.mtd differs")
except FileNotFoundError:
    print("dtc not installed, skipped")
os.unlink("dtb.a"), os.unlink("dtb.b")
p = progress.Progress("[2/7] Backup mtd19", 100 << 20)
p.first, p.done = (time.time() - 10, 0), 48 << 20
print(p.text(1))
assert "48%" in p.text() and "48/100 MB" in p.text() and "about 1" in p.text()
p.seen -= 20
print(p.text(1))
assert "no answer from the router for 20 s" in p.text()
p = progress.Progress("Writing", note="(do not cut the power)")
print(p.text(2))
assert "still working" in p.text()
# a damaged file is noticed
blob = bytearray(open(sys.argv[1], "rb").read())
blob[len(blob) // 2] ^= 1
open("bad.pyz", "wb").write(blob)
r = subprocess.run([sys.executable, "bad.pyz", "check", "--folder", "bad-folder"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
print(r.stdout.decode().strip()[-160:])
assert r.returncode != 0
os.unlink("bad.pyz")
print("all rules ok")
