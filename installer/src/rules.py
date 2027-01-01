"""Decisions only: no input, no output, so that every case can be tested."""
import struct

# Firmware on which the boot kit has been seen working.
KNOWN = {"L91": "stock on mtd19, tested with this image", "K95": "boot kit tested by its author",
         "I34": "boot kit tested by its author"}
SIZES = [0x140000, 0x140000, 0x100000, 0x100000, 0x200000, 0x200000, 0x100000, 0x100000, 0x100000, 0x100000, 0x140000,
         0x2c0000, 0x1c0000, 0x1c0000, 0x140000, 0x2000000, 0x2000000, 0x80000, 0x6400000, 0x6400000, 0x2000000,
         0xc00000, 0xaac0000]
NAMES = {10: "0:APPSBLENV", 11: "RI", 14: "0:ART", 15: "cfg", 22: "user_data"}
SLOT_LABEL = {18: "rootfs", 19: "rootfs_1"}
WAIT_UP = 330


def num(f, k):
    try:
        return int(f.get(k) or 0)
    except ValueError:
        return 0


def problems(f):
    """Reasons not to touch this router. An empty list means everything fits."""
    bad = []
    if f.get("uid") != "0":
        bad.append("The login is not root.")
    if f.get("machine") != "armv7l" or f.get("kernel") != "5.4.213":
        bad.append("This is not the stock system this tool knows (%s, kernel %s)." % (f.get("machine"), f.get("kernel")))
    if f.get("class") != "beacon3_2" or num(f, "model") < 1:
        bad.append("This is not a Nokia AAP321NK.")
    for i, size in enumerate(SIZES):
        p = f.get("mtd%d" % i, "").split(" ", 2)
        if len(p) != 3 or int(p[0], 16) != size or int(p[1], 16) != 0x20000 or (i in NAMES and p[2] != NAMES[i]):
            bad.append("The flash layout is different (mtd%d: %s)." % (i, " ".join(p) or "missing"))
            break
    if {f.get("mtd18", "").split(" ")[-1], f.get("mtd19", "").split(" ")[-1]} != {"rootfs", "rootfs_1"}:
        bad.append("The two system slots do not have the expected names.")
    if f.get("active") not in ("18", "19"):
        bad.append("It is not certain which slot stock runs from (system slots in use: %s)." % f.get("attached"))
    if f.get("missing"):
        bad.append("Commands are missing on the router: " + f["missing"] + ".")
    for d in ("configs", "opt"):
        if f.get("mounted_" + d) != "1":
            bad.append("/%s is not available for writing." % d)
    if f.get("env") != "ok":
        bad.append("The boot settings cannot be read without errors, so changing them would not be safe.")
    return bad


def room(f, image, kit):
    """Space for the upload and the boot kit. image, kit: bytes."""
    bad, need = [], image // 1024 + 20000
    if num(f, "free_tmp") < need or num(f, "free_mem") < need:
        bad.append("The router has too little free memory (%d MB free, %d MB needed). Restart it and try again."
                   % (min(num(f, "free_tmp"), num(f, "free_mem")) // 1024, need // 1024))
    d = f.get("kitdir", "").split("/")[1] if "/" in f.get("kitdir", "") else ""
    if not any(f.get(k) for k in f if k.startswith("kit_")) and num(f, "free_" + d) < kit // 1024 + 1024:
        bad.append("/%s has too little free space for the boot kit." % d)
    return bad


def target(f):
    return 37 - int(f["active"])


def known(f):
    return next((v for k, v in KNOWN.items() if k in f.get("firmware", "")), None)


def content(same, blocks, total, writing):
    """What the slot holds, from the block comparison: exact, used (started before), partial, other."""
    if writing:
        return "partial"
    if same == total:
        return "exact"
    return "used" if blocks == total and same >= total * 0.85 else "other"


def ubi_names(path):
    """Volume names in a dump of a slot, read from its UBI volume table."""
    best, names = -1, set()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(131072)
            if len(b) < 131072:
                return names
            if b[:4] != b"UBI#":
                continue
            vid, data = struct.unpack(">II", b[16:24])
            if vid > 130000 or data > 130000 or b[vid:vid + 4] != b"UBI!":
                continue
            if struct.unpack(">I", b[vid + 8:vid + 12])[0] != 0x7fffefff:
                continue
            seq = struct.unpack(">Q", b[vid + 40:vid + 48])[0]
            if seq < best:
                continue
            best, names = seq, set()
            for i in range(128):
                r = b[data + i * 172:data + i * 172 + 172]
                n = struct.unpack(">H", r[14:16])[0] if len(r) == 172 else 0
                if 0 < n < 128:
                    names.add(r[16:16 + n].decode("ascii", "replace"))


def block_list(image, md5):
    """One checksum per 128 KiB block, without the first 2048 bytes (the router's own erase counters)."""
    return "".join(md5(image[i + 2048:i + 131072]) + "\n" for i in range(0, len(image), 131072)).encode()


def set_slot(dtb, label):
    """Point the device tree at the other slot: changes ubi.mtd= in /chosen/bootargs, nothing else."""
    h = list(struct.unpack(">10I", dtb[:40]))
    if h[0] != 0xd00dfeed or h[1] != len(dtb):
        raise ValueError("not a device tree")
    o, strings, depth, path = h[2], h[3], 0, []
    while True:
        t = struct.unpack(">I", dtb[o:o + 4])[0]
        o += 4
        if t == 1:
            e = dtb.index(b"\0", o)
            path.append(dtb[o:e])
            o = (e + 4) & ~3
        elif t == 2:
            path.pop()
        elif t == 3:
            n, name = struct.unpack(">II", dtb[o:o + 8])
            s = strings + name
            if path == [b"", b"chosen"] and dtb[s:dtb.index(b"\0", s)] == b"bootargs":
                break
            o = (o + 8 + n + 3) & ~3
        elif t == 9:
            raise ValueError("no bootargs")
    words = dtb[o + 8:o + 8 + n].rstrip(b"\0").split(b" ")
    hit = [i for i, w in enumerate(words) if w.startswith(b"ubi.mtd=")]
    if len(hit) != 1:
        raise ValueError("ubi.mtd not found once")
    words[hit[0]] = b"ubi.mtd=" + label.encode()
    new = b" ".join(words) + b"\0"
    old_end, pad = (o + 8 + n + 3) & ~3, b"\0" * (-len(new) % 4)
    out = bytearray(dtb[:o] + struct.pack(">I", len(new)) + dtb[o + 4:o + 8] + new + pad + dtb[old_end:])
    move = len(out) - len(dtb)
    h[1] += move
    h[9] += move                       # size of the structure block
    for i in (3, 4):                   # strings and reserve map, if they come after it
        if h[i] > h[2]:
            h[i] += move
    out[:40] = struct.pack(">10I", *h)
    return bytes(out)
