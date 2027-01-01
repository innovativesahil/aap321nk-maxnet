"""See sim.py. Runs the real installer file against the simulated router."""
import builtins
import contextlib
import hashlib
import io
import os
import subprocess
import sys
import tarfile
import time
import traceback

PYZ, STOCK, MAXNET, WORK = [os.path.abspath(p) for p in sys.argv[1:5]]
PART = tuple(int(x) for x in (sys.argv[5] if len(sys.argv) > 5 else "1/1").split("/"))
sys.path[:0] = [PYZ, os.path.dirname(os.path.abspath(__file__))]
import installer  # noqa: E402
import router     # noqa: E402
import rules      # noqa: E402
import sim        # noqa: E402

META, FILES = installer.load()
REAL_RUN, REAL_POPEN = subprocess.run, subprocess.Popen


class FastTime:
    """A clock for the installer that runs as fast as the simulated router's."""


FastTime.time = staticmethod(lambda: time.time() * sim.SPEED)
FastTime.sleep = staticmethod(lambda s: time.sleep(s / sim.SPEED))
FastTime.strftime = staticmethod(time.strftime)


class Cut(KeyboardInterrupt):
    pass


class Net:
    """ssh for the installer; can cut it off at the n-th call, before or after the command ran."""
    def __init__(self, box, cut=0, after=False):
        self.box, self.cut, self.after, self.n, self.log = box, cut, after, 0, []
    PIPE, DEVNULL, TimeoutExpired = subprocess.PIPE, subprocess.DEVNULL, subprocess.TimeoutExpired

    def step(self, argv):
        self.n += 1
        self.log.append(argv[-1][:90])
        return self.n == self.cut

    def run(self, argv, input=None, stdout=None, stderr=None, timeout=None):
        hit = self.step(argv)
        if hit and not self.after:
            raise Cut()
        p = self.box.popen(argv, stdin=subprocess.PIPE, stdout=stdout, stderr=stderr)
        out, err = p.communicate(input, timeout=timeout)
        if hit:
            raise Cut()
        return subprocess.CompletedProcess(argv, p.returncode, out, err)

    def Popen(self, argv, **kw):
        if self.step(argv):
            if self.after and kw.get("stdin") == subprocess.PIPE:   # half an upload arrives
                p = self.box.popen(argv, **kw)
                p.stdin.write(b"x" * 100000)
                p.stdin.close()
                p.wait()
            raise Cut()
        return self.box.popen(argv, **kw)


def go(box, args=(), cut=0, after=False, answers=("yes",) * 9):
    net, left = Net(box, cut, after), list(answers)
    router.subprocess, router.shutil = net, type("S", (), {"which": staticmethod(lambda n: "ssh")})
    installer.time = FastTime()
    old, builtins.input = builtins.input, lambda q="": (print(q), left.pop(0) if left else "no")[1]
    text = io.StringIO()
    try:
        with contextlib.redirect_stdout(text):
            code = installer.run(list(args) + ["--stock", "127.0.0.1:%d" % box.ports[0], "--maxnet", "127.0.0.1:%d" % box.ports[1], "--folder", box.work + "/pc"])
    finally:
        builtins.input = old
    return code, text.getvalue(), net


def slot_ok(box):
    n = 37 - box.active
    with open("%s/dev/mtd%d" % (box.s, n), "rb") as f:
        b = f.read(len(FILES["factory.ubi"]))
    want = FILES["blocks.md5"].decode().split()
    return sum(hashlib.md5(b[i * 131072 + 2048:(i + 1) * 131072]).hexdigest() == w for i, w in enumerate(want)) >= len(want) - 1


def final(box):
    """What a finished installation has to look like, however it got there."""
    s, bad = box.s, []

    def need(ok, what):
        if not ok:
            bad.append(what)
    label = rules.SLOT_LABEL[37 - box.active]
    need(slot_ok(box), "slot content")
    for k in ("owrt_Image", "idu_tool", "desc_blob.bin", "pty_owrt2.ko", "handoff.sh"):
        need(open("%s/opt/iduhandoff/%s" % (s, k), "rb").read() == FILES["kit/" + k], k)
    need(open(s + "/opt/iduhandoff/owrt_mem.dtb", "rb").read() == FILES["dtb/" + label], "dtb")
    need(not os.path.exists(s + "/configs/handoff.off"), "automatic start is on")
    need(not os.path.exists(s + "/configs/maxnet-installer.writing"), "no write mark")
    e = box.chroot(s, "fw_printenv", stdout=subprocess.PIPE, stderr=subprocess.STDOUT).communicate()[0].decode()
    need("bootargs=console=ttyMSM0,115200n8 maxcpus=1\n" in e and "secboot=2" in e and "arning" not in e, "boot settings: " + e)
    need(open(s + "/configs/bootargs.orig").read() == "console=ttyMSM0,115200n8\n", "original boot settings")
    need(untouched(box), "stock slot untouched")
    need(originals(box), "backup holds the original")
    need(not os.path.exists(s + "/wrong-write"), "no write to another partition")
    return bad


def untouched(box):
    with open("%s/dev/mtd%d" % (box.s, box.active), "rb") as f:
        return hashlib.md5(f.read()).hexdigest() == box.stock_md5


def originals(box):
    n = 37 - box.active
    for d in os.listdir(box.work + "/pc"):
        p = "%s/pc/%s/mtd%d.bin" % (box.work, d, n)
        if os.path.exists(p):
            return hashlib.md5(open(p, "rb").read()).hexdigest() == box.slot_md5
    return False


def new(name, **kw):
    w = "%s/p%d-%s" % (WORK, PART[0], name)
    REAL_RUN(["rm", "-rf", w], check=True)
    os.makedirs(w)
    ports = (2200 + PART[0] * 10, 2201 + PART[0] * 10)
    b = sim.Sim(STOCK, MAXNET, w, rules.SIZES, ports=ports, **kw)
    md = lambda n: hashlib.md5(open("%s/dev/mtd%d" % (b.s, n), "rb").read()).hexdigest()
    b.stock_md5, b.slot_md5 = md(b.active), md(37 - b.active)
    time.sleep(0.2)
    return b


def done(b):
    b.close()
    REAL_RUN(["rm", "-rf", b.work], check=True)


class Fail(Exception):
    pass


def check(ok, what, text=""):
    if not ok:
        raise Fail("%s\n%s" % (what, text[-2500:]))


# ---- the cases ----
def t_full(active=19):
    b = new("full%d" % active, active=active)
    code, text, net = go(b)
    check(code == 0, "first run", text)
    check(not final(b), "final state: %s" % final(b), text)
    check(b.fires == 1 and b.mode == "maxnet", "one start of MaxNet")
    code, text, _ = go(b)
    check(code == 0 and "Nothing to do" in text and b.boots == 2, "second run changes nothing", text)
    for i in range(2):      # power cuts: it comes back by itself every time
        b.power_on()
        check(b.mode == "maxnet" and b.fires == 2 + i, "start %d by itself: %s" % (i, open(b.s + "/configs/handoff.log").read()))
    code, text, _ = go(b, ["stay-in-stock"])
    b.wait()
    check(code == 0 and b.mode == "stock", "stay-in-stock", text)
    code, text, _ = go(b)
    b.wait()
    check(code == 0 and "has its own settings" in text and b.mode == "maxnet", "rerun from stock keeps MaxNet", text)
    check(not final(b), "state: %s" % final(b))
    go(b, ["stay-in-stock"])
    b.wait()
    code, text, _ = go(b, ["back-to-stock"])
    check(code == 0, "back-to-stock", text)
    left = [f for f in os.listdir(b.s + "/configs") if f.startswith("maxnet") or f == "bootargs.orig" or f == "sysupgrade.tgz"]
    check(not left and not os.path.exists(b.s + "/opt/iduhandoff"), "leftovers: %s" % left)
    e = b.chroot(b.s, "fw_printenv bootargs", stdout=subprocess.PIPE).communicate()[0]
    check(e == b"bootargs=console=ttyMSM0,115200n8\n", "boot settings restored: %r" % e)
    for f in ("rc.local", "init.d/opid_op", "init.d/qca-hostapd", "init.d/cnss_diag"):
        check(open(b.s + "/etc/" + f, "rb").read() == open(b.s + "/rom/etc/" + f, "rb").read(), f + " is the original")
    b.power_on()
    check(b.mode == "stock", "stays in stock")
    code, text, _ = go(b, ["back-to-stock"])
    check(code == 0, "back-to-stock twice", text)
    done(b)


def t_other_slot():
    t_full(18)


def t_failed_trial():
    b = new("hang")
    b.hang = True
    code, text, _ = go(b)
    check(code == 1 and "did not start" in text, "failed trial is reported", text)
    b.wait()
    check(b.mode == "stock" and b.fires == 1, "stock, one try")
    b.power_on()
    check(b.mode == "stock" and b.fires == 1, "no second try by itself")
    wifi = b.chroot(b.s, "[ -e /tmp/maxnet.handoff ] && echo off || echo on", stdout=subprocess.PIPE).communicate()[0]
    check(wifi == b"on\n", "stock keeps its Wi-Fi")
    b.hang = False
    code, text, _ = go(b)
    check(code == 0 and "log:" in text and not final(b), "second trial works: %s" % final(b), text)
    b.hang = True           # much later a start fails: one failure, then stock for good
    b.power_on()
    check(b.mode == "stock", "automatic fallback")
    f = b.fires
    b.power_on()
    check(b.mode == "stock" and b.fires == f, "no loop")
    done(b)


def t_spoiled():
    b = new("spoil")
    open(b.s + "/tmp/.spoil", "w").close()
    code, text, _ = go(b)
    check(code == 0 and "264 of 265 blocks match" in text and not final(b), "bad write is noticed and repeated", text)
    done(b)


def t_refuse():
    def expect(name, change, word, **kw):
        b = new(name, **kw)
        change(b)
        before = tree(b)
        code, text, _ = go(b, answers=())
        check(code == 1 and word in text and "1/7" in text and "2/7" not in text, name, text)
        check(tree(b) == before, name + " changed something")
        done(b)
    one = lambda p, t: lambda b: sim.put(b.s + p, t)
    expect("both-attached", one("/sys/class/ubi/ubi1/mtd_num", "18\n"), "not certain")
    expect("wrong-kernel", lambda b: sim.sh(b.s + "/bin/uname", "case $1 in -m) echo armv7l;; *) echo 5.4.1;; esac\n"), "not the stock system")
    expect("layout", lambda b: REAL_RUN(["sed", "-i", "s/mtd16: 02000000/mtd16: 01000000/", b.s + "/proc/mtd"]), "flash layout")
    expect("bad-env", lambda b: open(b.s + "/dev/mtd10", "r+b").write(b"\0" * 0x100000), "boot settings cannot be read")
    expect("memory", one("/proc/meminfo", "MemAvailable: 30000 kB\n"), "free memory")
    expect("firmware", lambda b: None, "has not been tried", firmware="ABC.X12")


def tree(b):
    r = {}
    for top in ("/configs", "/opt", "/etc/init.d", "/etc/rc.local", "/dev/mtd10", "/dev/mtd18", "/dev/mtd19"):
        p = b.s + top
        for q in [p] if os.path.isfile(p) else [os.path.join(d, f) for d, _, fs in os.walk(p) for f in fs]:
            if os.path.isfile(q):
                r[q] = hashlib.md5(open(q, "rb").read()).hexdigest()
    return r


def t_other_keeper():
    """Another keeper and its own startup lines survive."""
    b = new("keeper")
    line = "* * * * * /configs/rootkeep.sh\n"
    sim.put(b.s + "/configs/rootkeep.sh", "#!/bin/sh\nexit 0\n")
    sim.put(b.s + "/etc/crontabs/root", line)
    sim.put(b.s + "/etc/rc.local", "#!/bin/sh\n# mine rootkeep\nexit 0\n")
    sim.put(b.s + "/etc/mine.conf", "mine\n")
    REAL_RUN(["tar", "czf", b.s + "/configs/sysupgrade.tgz", "-C", b.s, "etc/rc.local", "etc/crontabs/root", "etc/mine.conf"], check=True)
    code, text, _ = go(b)
    check(code == 0 and not final(b), "install: %s" % final(b), text)
    for _ in range(2):
        b.power_on()
    t = tarfile.open(b.s + "/configs/sysupgrade.tgz")
    check("etc/mine.conf" in t.getnames(), "foreign file kept: %s" % t.getnames())
    check(line in t.extractfile("etc/crontabs/root").read().decode() and "# mine" in t.extractfile("etc/rc.local").read().decode(), "foreign lines kept")
    go(b, ["stay-in-stock"]); b.wait()
    code, text, _ = go(b, ["back-to-stock"])
    t = tarfile.open(b.s + "/configs/sysupgrade.tgz")
    check(code == 0 and "etc/mine.conf" in t.getnames() and t.extractfile("etc/rc.local").read() == b"#!/bin/sh\n# mine rootkeep\nexit 0\n"
          and t.extractfile("etc/crontabs/root").read().decode() == line, "foreign keeper restored", text)
    done(b)


def busy(b):
    return b.chroot(b.s, "p=$(cat /tmp/maxnet-installer/job.pid 2>/dev/null) && kill -0 $p 2>/dev/null").wait() == 0


def t_cuts():
    """The PC dies at every single call to the router, before or after it took effect; then run again."""
    b = new("count")
    code, text, net = go(b)
    check(code == 0, "count", text)
    total, log = net.n, net.log
    done(b)
    todo = [(n, a) for n in range(1, total + 1) for a in (False, True)]
    mine = todo[PART[0] - 1::PART[1]]
    for n, a in mine:
        b = new("cut")
        code, text, net = go(b, cut=n, after=a)
        where = "call %d of %d, %s: %s" % (n, total, "after" if a else "before", net.log[-1])
        for _ in range(4):
            b.wait()
            if n % 2 and b.mode == "stock" and not busy(b):
                b.power_on()            # every other time the router loses power as well
            code, text2, _ = go(b)
            b.wait()
            if code == 0:
                break
        check(code == 0 and not final(b), "%s -> %s" % (where, final(b)), text + "\n=====\n" + text2)
        b.power_on()
        check(b.mode == "maxnet", where + ": starts by itself")
        print("  ok " + where, flush=True)
        done(b)
    print("  %d of %d interruptions" % (len(mine), len(todo)))


if __name__ == "__main__":
    cases = [v for k, v in sorted(globals().items()) if k.startswith("t_")]
    if PART[1] > 1:
        cases = [t_cuts] if PART[0] > 1 else cases
    if os.environ.get("ONLY"):
        cases = [globals()[x] for x in os.environ["ONLY"].split(",")]
    bad = 0
    for c in cases:
        t = time.time()
        try:
            c()
            print("ok    %-16s %.0f s" % (c.__name__, time.time() - t), flush=True)
        except Exception as e:
            bad += 1
            print("FAIL  %-16s %s" % (c.__name__, e if isinstance(e, Fail) else traceback.format_exc()), flush=True)
    sys.exit(1 if bad else 0)
