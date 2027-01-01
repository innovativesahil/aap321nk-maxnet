#!/usr/bin/env python3
"""Get wifi/board.bin from your own backup of the STOCK firmware slot (raw dump of its rootfs partition).
usage: extract-board.py <stock-slot-dump.bin>      needs unsquashfs (package squashfs-tools)"""
import hashlib, os, struct, subprocess, sys, tempfile
if len(sys.argv) != 2: sys.exit(__doc__)
u = open(sys.argv[1], "rb").read(); P = 0x20000; vols = {}; data = {}
for o in range(0, len(u), P):
    if u[o:o+4] != b"UBI#": continue
    v, d = struct.unpack_from(">II", u, o+16)
    if u[o+v:o+v+4] != b"UBI!": continue
    vid, lnum = struct.unpack_from(">II", u, o+v+8)
    if vid == 0x7fffefff:
        for i in range(128):
            r = u[o+d+i*172:o+d+(i+1)*172]; n = struct.unpack_from(">H", r, 14)[0]
            if 0 < n < 128: vols[i] = r[16:16+n].decode("ascii", "replace")
    else: data.setdefault(vid, {})[lnum] = u[o+d:o+P]
ids = [i for i, n in vols.items() if n == "wifi_fw" and i in data]
if not ids: sys.exit(f"no wifi_fw volume in this dump (found: {sorted(vols.values())}). Is it the stock slot?")
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "board.bin")
with tempfile.TemporaryDirectory() as t:
    img = os.path.join(t, "wifi_fw"); open(img, "wb").write(b"".join(data[ids[0]][k] for k in sorted(data[ids[0]])))
    subprocess.run(["unsquashfs", "-q", "-n", "-d", t+"/o", img, "qcn6122/bdwlan.b60"], check=False, stdout=subprocess.DEVNULL)
    f = t+"/o/qcn6122/bdwlan.b60"
    if not os.path.exists(f): sys.exit("qcn6122/bdwlan.b60 not found in wifi_fw")
    b = open(f, "rb").read()
if len(b) != 131072: sys.exit(f"unexpected size {len(b)}")
open(out, "wb").write(b); print("wrote", out, "md5", hashlib.md5(b).hexdigest())
