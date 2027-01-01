#!/usr/bin/env python3
"""Packs the installer, the image and the boot kit into one file: image/aap321nk-installer.pyz"""
import hashlib
import json
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, "src"))
import rules  # noqa: E402

KIT = {"idu_tool": "88e3954177b6451ee5d3a6a6a8af78f3", "desc_blob.bin": "70efe97ba0dfd18960c73ca21f8ec72a",
       "pty_owrt2.ko": "9e30e1e8efef6d12a54ad823a6ac00be"}


def md5(b):
    return hashlib.md5(b).hexdigest()


def read(*p):
    with open(os.path.join(*p), "rb") as f:
        return f.read()


def main(out):
    img = os.path.join(ROOT, "image")
    sums = dict(reversed(x.split(" *")) for x in read(img, "MD5").decode().split("\n") if " *" in x)
    get = {}
    for name, want in sums.items():
        get[name] = read(img, name)
        if md5(get[name]) != want:
            sys.exit("image/%s does not match image/MD5" % name)
    factory = next(v for k, v in get.items() if k.endswith("-factory.ubi"))
    if len(factory) % 131072:
        sys.exit("the image is not made of whole blocks")
    dtb = get["owrt_mem.dtb"]
    if rules.set_slot(dtb, "rootfs") != dtb:
        sys.exit("rewriting the device tree is not exact")
    files = {"factory.ubi": factory, "blocks.md5": rules.block_list(factory, md5),
             "agent.sh": read(HERE, "src", "device", "agent.sh"), "kit/maxnet-keep.sh": read(HERE, "src", "device", "maxnet-keep.sh"),
             "kit/owrt_Image": get["owrt_Image"], "kit/owrt_mem.dtb": dtb, "kit/handoff.sh": get["handoff.sh"]}
    for label in rules.SLOT_LABEL.values():
        files["dtb/" + label] = rules.set_slot(dtb, label)
    for name, want in KIT.items():
        files["kit/" + name] = read(HERE, "kit", name)
        if md5(files["kit/" + name]) != want:
            sys.exit("kit/%s is not the file from the boot kit" % name)
    for n, b in files.items():
        if n.endswith(".sh") and b"\r" in b:
            sys.exit(n + " has Windows line ends")
    v = dict(x.split("=", 1) for x in read(img, "VERSION").decode().splitlines() if "=" in x)
    meta = {"version": v["TAG"], "stamp": v["BUILD_TIMESTAMP"], "files": {k: hashlib.sha256(b).hexdigest() for k, b in files.items()}}
    content = {n: read(HERE, "src", n) for n in ("__main__.py", "installer.py", "progress.py", "router.py", "rules.py")}
    content.update({"payload/" + k: b for k, b in files.items()})
    content["payload/list.json"] = json.dumps(meta, indent=1, sort_keys=True).encode()
    with open(out + ".new", "wb") as f:
        f.write(b"#!/usr/bin/env python3\n")
        with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for n in sorted(content):       # fixed times, so the same input gives the same file
                i = zipfile.ZipInfo(n, (2027, 1, 1, 0, 0, 0))
                i.compress_type, i.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
                z.writestr(i, content[n])
    os.replace(out + ".new", out)
    print("%s  %.1f MB  md5 %s" % (out, os.path.getsize(out) / 1048576, md5(read(out))))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "image", "aap321nk-installer.pyz"))
