"""Puts MaxNet next to the stock system of a Nokia AAP321NK. Every step looks at the router first."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
import zlib

import rules
from progress import Progress, span
from router import Lost, Router, Stop, answers, md5

TOTAL = 7
WARN = "(do not cut the power)"


def say(text=""):
    print(text, flush=True)


def title(n, text):
    say("\n[%d/%d] %s" % (n, TOTAL, text))


def ask(question, word="yes"):
    say("")
    try:
        return input("%s\n  Type %s to continue, anything else to stop: " % (question, word)).strip().lower() == word
    except EOFError:
        return False


def load():
    """Everything that is built into this file, checked against its own list."""
    try:
        return unpack()
    except (zipfile.BadZipFile, zlib.error, KeyError, ValueError, EOFError):
        raise Stop("This installer file is damaged. Download it again.")


def unpack():
    here = os.path.dirname(os.path.abspath(__file__))
    if zipfile.is_zipfile(here):
        z = zipfile.ZipFile(here)
        read = z.read
    else:
        def read(name):
            with open(os.path.join(here, name), "rb") as f:
                return f.read()
    meta = json.loads(read("payload/list.json"))
    files = {}
    for name, want in meta["files"].items():
        files[name] = read("payload/" + name)
        if hashlib.sha256(files[name]).hexdigest() != want:
            raise Stop("This installer file is damaged (%s). Download it again." % name)
    return meta, files


class OnlyOne:
    """The lock goes away by itself if the program is killed."""
    def __init__(self, folder):
        self.f = open(os.path.join(folder, ".lock"), "a+")
        try:
            if os.name == "nt":
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Stop("The installer is already running in another window.")


class Work:
    def __init__(self, a):
        self.a = a
        self.meta, self.files = load()
        self.dir = os.path.abspath(a.folder)
        os.makedirs(self.dir, exist_ok=True)
        self.lock = OnlyOne(self.dir)
        self.key = os.path.join(self.dir, "login-key")
        if not (os.path.exists(self.key) and os.path.exists(self.key + ".pub")):
            gen = shutil.which("ssh-keygen")
            if not gen:
                raise Stop("ssh-keygen was not found. It belongs to the OpenSSH client.")
            if os.path.exists(self.key):
                os.replace(self.key, self.key + ".old")
            subprocess.run([gen, "-q", "-t", "ed25519", "-N", "", "-C", "maxnet-installer", "-f", self.key], check=True)
        self.stock = Router(*self.place(a.stock), key=self.key, agent=self.files["agent.sh"])
        self.maxnet = Router(*self.place(a.maxnet), key=self.key, agent=self.files["agent.sh"])
        self.borrowed = False

    @staticmethod
    def place(text):
        host, _, port = text.partition(":")
        return host, int(port or 22)

    # ---- finding the router ----
    def login(self, r, name):
        for _ in range(3):
            if r.login_works():
                return
            if r.add_key(lasting=r is self.maxnet):
                self.borrowed = r is self.maxnet
                continue
        raise Stop("The login as root on %s (%s) did not work." % (name, r.host))

    def find(self):
        """Returns "stock" or "maxnet"."""
        for r in (self.stock, self.maxnet):
            if not answers(r.host, r.port):
                continue
            say("A router answers at %s." % r.host)
            if not r.login_works():
                say("Log in as root. The password goes to the ssh program of this PC, not to this tool.")
                self.login(r, "the router")
            m = r.raw("uname -m").decode().strip()
            if m == "armv7l":
                self.stock = r
                return "stock"
            if m == "aarch64" and r.raw("cat /etc/maxnet_version 2>/dev/null"):
                self.maxnet = r
                return "maxnet"
            raise Stop("The device at %s is neither the stock system nor MaxNet (%s)." % (r.host, m))
        raise Stop("No router found. Connect this PC to a LAN port of the router and give the PC a fixed address:\n"
                   "  for stock:  192.168.1.2, mask 255.255.255.0  (router: %s)\n"
                   "  for MaxNet: 10.0.0.2, mask 255.255.255.0     (router: %s)\n"
                   "SSH has to be open on the router. Other addresses: use --stock or --maxnet."
                   % (self.stock.host, self.maxnet.host))

    def inspect(self, quiet=False):
        """Facts about stock, once it has settled. Stops if anything does not fit."""
        f = self.stock.do("facts")
        if rules.num(f, "uptime") < rules.WAIT_UP and f.get("job") != "running":
            begin = rules.num(f, "uptime")
            with Progress("Waiting", rules.WAIT_UP - begin, unit="s", live=True,
                          note="stock drops connections in its first minutes") as p:
                t = time.time()
                while time.time() - t < rules.WAIT_UP - begin:
                    time.sleep(1)
                    p.set(time.time() - t)
            f = self.retry(lambda: self.stock.do("facts"))
        bad = rules.problems(f)
        if bad:
            raise Stop("This router does not meet the requirements. Nothing was changed.\n  - " + "\n  - ".join(bad))
        if not quiet:
            say("  Model       Nokia AAP321NK, stock firmware %s" % (f.get("firmware") or "unknown"))
            say("  Stock is on mtd%s, MaxNet goes to mtd%d" % (f["active"], rules.target(f)))
        return f

    @staticmethod
    def retry(action, times=5):
        for i in range(times):
            try:
                return action()
            except Lost:
                if i == times - 1:
                    raise
                time.sleep(5)

    # ---- long jobs on the router ----
    def follow(self, label, note=""):
        """Shows a job that runs on the router by itself. A lost connection does not stop it."""
        lost = 0
        with Progress(label, note=note) as p:
            while True:
                try:
                    s = self.stock.do("job", timeout=20)
                    lost = 0
                except Lost:
                    lost += 1
                    if lost > 60:
                        raise
                    time.sleep(3)
                    continue
                if s.get("done"):
                    return s
                if s.get("job") != "running":
                    raise Stop("The work on the router ended unexpectedly. Run the installer again.")
                if s.get("percent"):
                    p.unit = "%"
                    p.set(int(s["percent"]), 100)
                    p.note = "%s %s" % ({"scann": "checking blocks", "flash": "writing", "formatt": "preparing the rest"}
                                        .get(s.get("phase"), ""), note)
                elif s.get("step"):
                    p.unit = "blocks"
                    p.set(int(s["step"].split()[0]), len(self.files["factory.ubi"]) // 131072)
                else:
                    p.alive()
                time.sleep(1)

    def slot_state(self, f):
        n = rules.target(f)
        if f.get("writing"):
            return "partial"
        total = len(self.files["factory.ubi"]) // 131072
        self.stock.send_small("blocks.md5", self.files["blocks.md5"])
        self.stock.do("compare", str(n))
        s = self.follow("  Comparing mtd%d" % n)
        return rules.content(rules.num(s, "same"), rules.num(s, "blocks"), total, "")

    # ---- backup ----
    def box(self, f):
        d = os.path.join(self.dir, "backup-" + f["mac"].replace(":", "")[-6:])
        os.makedirs(d, mode=0o700, exist_ok=True)
        note = os.path.join(d, "READ-ME.txt")
        if not os.path.exists(note):
            with open(note, "w") as h:
                h.write("Copy of the flash of this router, made before MaxNet was installed.\n"
                        "It contains passwords, keys and the identity of the router. Never share it.\n"
                        "Keep it: no other router's copy can replace it.\n")
        return d

    def listing(self, d, new=None):
        path = os.path.join(d, "checksums.json")
        if new is not None:
            with open(path + ".new", "w") as h:
                json.dump(new, h, indent=1, sort_keys=True)
                h.flush()
                os.fsync(h.fileno())
            os.replace(path + ".new", path)
        if not os.path.exists(path):
            return {}
        with open(path) as h:
            return json.load(h)

    @staticmethod
    def file_md5(path, show):
        h = hashlib.md5()
        with open(path, "rb") as f:
            while True:
                b = f.read(1 << 20)
                if not b:
                    return h.hexdigest()
                h.update(b)
                show(len(b))

    def copy(self, n, size, path, label, count, total):
        """count: bytes of all partitions so far, a list with one number."""
        begin = count[0]

        def show(k):
            count[0] += k
            p.set(count[0])
        with Progress(label, total) as p:
            p.set(begin)
            for extra in ("", "", "noerror"):
                count[0] = begin
                try:
                    got = self.stock.read_part(n, size, path + ".part", show, extra)
                except Lost:
                    if extra:
                        raise
                    time.sleep(5)
                    continue
                if got:
                    os.replace(path + ".part", path)
                    return got, bool(extra)
        raise Stop("mtd%d could not be read." % n)

    def backup(self, f):
        d = self.box(f)
        done = self.listing(d)
        parts = [(i, s) for i, s in enumerate(rules.SIZES)]
        total = sum(s for _, s in parts)
        if shutil.disk_usage(d).free < total + (300 << 20):
            raise Stop("This PC needs %d MB of free space in %s." % ((total >> 20) + 300, d))
        say("  Folder: " + d)
        missing = []
        old = [(n, s) for n, s in parts if os.path.exists(os.path.join(d, "mtd%d.bin" % n)) and "mtd%d" % n in done]
        good = set()
        if old:
            with Progress("  Checking existing copies", sum(s for _, s in old), live=True) as p:
                for n, s in old:
                    if self.file_md5(os.path.join(d, "mtd%d.bin" % n), lambda k: p.set(p.done + k)) == done["mtd%d" % n]["md5"]:
                        good.add(n)
        missing = [(n, s) for n, s in parts if n not in good]
        slot = rules.target(f)
        if slot in [n for n, _ in missing] and f.get("writing"):
            say("  Note: mtd%d was already being written before its original was saved on this PC." % slot)
        count, total = [0], sum(s for _, s in missing)
        # the slot that gets overwritten first
        for n, s in sorted(missing, key=lambda x: x[0] != slot):
            got, flawed = self.copy(n, s, os.path.join(d, "mtd%d.bin" % n), "  Copying mtd%-2d" % n, count, total)
            done["mtd%d" % n] = {"md5": got, "size": s, "time": time.strftime("%Y-%m-%d %H:%M"), "read_errors": flawed}
            self.listing(d, done)
            if flawed:
                say("  Warning: mtd%d has places the router could not read. The copy is as good as it gets." % n)
        say("  All %d partitions are on this PC, checksums match." % len(parts))
        return d, done

    def save_current(self, f, d, done):
        """A copy of the slot as it is now, if it is not the original any more."""
        n = rules.target(f)
        with Progress("  Checking mtd%d" % n, note="") as p:
            now = self.stock.do("hash", str(n), timeout=180)["md5"]
            p.alive()
        if any(v["md5"] == now for v in done.values()):
            path = os.path.join(d, next(v.get("file", k + ".bin") for k, v in done.items() if v["md5"] == now))
        else:
            name = "mtd%d-%s" % (n, time.strftime("%Y%m%d-%H%M%S"))
            path = os.path.join(d, name + ".bin")
            size = rules.SIZES[n]
            got, flawed = self.copy(n, size, path, "  Copying mtd%d as it is now" % n, [0], size)
            done[name] = {"md5": got, "size": size, "file": name + ".bin", "read_errors": flawed}
            self.listing(d, done)
        return rules.ubi_names(path)

    # ---- the steps ----
    def install(self):
        where = self.find()
        if where == "maxnet":
            return self.on_maxnet()
        title(1, "Inspect")
        f = self.inspect()
        if f.get("job") == "running":
            self.follow("  Earlier work on the router", WARN)
            f = self.stock.do("facts")
        if f.get("once") == "0" and f.get("fired") == "1" and rules.num(f, "ack") <= rules.num(f, "seen"):
            say("  The last start of MaxNet did not succeed. The router's own log:")
            for line in self.stock.do("log")["_log"]:
                say("    " + line)
        image, kit = len(self.files["factory.ubi"]), sum(len(v) for k, v in self.files.items() if k.startswith("kit/"))
        bad = rules.room(f, image, kit)
        if bad:
            raise Stop("\n".join(bad))
        if not rules.known(f):
            if not ask("Firmware %s has not been tried with this boot kit. A start that fails ends in stock again, but\n"
                       "nobody has checked it here." % f.get("firmware"), "untested"):
                raise Stop("Stopped. Nothing was changed.")
        elif f["active"] == "18":
            say("  Note: with stock on mtd18 this image has not been started yet. The trial in step 6 decides.")
        say("  OK, all requirements are met.")
        if not self.a.yes and f.get("off") != "1" and not ask(
                "The installer now saves a copy of the whole flash to this PC, writes MaxNet to mtd%d and installs the\n"
                "boot kit. Stock on mtd%s is not written. Changed on the stock side: the boot setting maxcpus=1,\n"
                "three files in startup, and a login key for this PC." % (rules.target(f), f["active"])):
            raise Stop("Stopped. Nothing was changed.")

        title(2, "Back up to this PC")
        d, done = self.backup(f)

        title(3, "Turn automatic start off")
        self.stock.do("off")
        if self.stock.do("facts").get("off") != "1":
            raise Stop("Automatic start is still on.")
        say("  OK. Until step 7, every start of the router ends in stock.")

        title(4, "Write MaxNet to mtd%d" % rules.target(f))
        fresh = self.write(f, d, done)

        title(5, "Install the boot kit")
        self.kit(f)

        f = self.stock.do("facts")
        if not fresh and rules.num(f, "ack") > rules.num(f, "seen"):
            say("\n[6/7] Trial start\n  Not needed: the last start of this installation succeeded.")
            title(7, "Turn automatic start on")
            self.stock.do("arm")
            say("  OK. MaxNet starts when the router is switched on again.")
            if self.a.yes or ask("Restart the router into MaxNet now?"):
                self.stock.do("reboot")
            return 0
        title(6, "Trial start")
        self.trial(f)
        title(7, "Turn automatic start on")
        return self.finish()

    def write(self, f, d, done):
        """Returns True if the slot was written now."""
        n, image = rules.target(f), self.files["factory.ubi"]
        state = self.slot_state(f)
        if state == "exact":
            say("  Already there: all blocks match the image.")
            self.stock.do("written")
            return rules.num(f, "ack") <= rules.num(f, "seen")
        if state == "used" and not self.a.reinstall:
            say("  This version is installed and has its own settings. It is left as it is (--reinstall erases it).")
            return False
        if state != "partial":
            names = self.save_current(f, d, done)
            if "rootfs_data" in names and "ubi_rootfs" not in names:
                if not ask("mtd%d holds another MaxNet or OpenWrt. Writing erases that system and ITS SETTINGS.\n"
                           "A copy of it is on this PC." % n, "erase"):
                    raise Stop("Stopped. mtd%d was not written; the router starts stock." % n)
        else:
            say("  An earlier write was interrupted. The slot is written again from the start.")
        with Progress("  Sending the image", len(image)) as p:
            self.retry(lambda: self.stock.send_file("factory.ubi", image, p))
        fact = self.stock.do("facts")          # the last look before writing
        bad = rules.problems(fact)
        if bad or rules.target(fact) != n:
            raise Stop("The router changed in the meantime. Nothing was written.\n  - " + "\n  - ".join(bad or ["other slot"]))
        for attempt in (1, 2):
            self.stock.do("write", str(n), md5(image))
            # Its exit code says nothing on this router; what counts is reading the slot back.
            self.follow("  Writing mtd%d" % n, WARN)
            self.stock.send_small("blocks.md5", self.files["blocks.md5"])
            self.stock.do("compare", str(n))
            s = self.follow("  Reading back")
            if rules.content(rules.num(s, "same"), rules.num(s, "blocks"), len(image) // 131072, "") == "exact":
                self.stock.do("written")
                say("  OK, all %d blocks read back identical." % (len(image) // 131072))
                return True
            say("  %s of %s blocks match." % (s.get("same"), s.get("blocks")))
        raise Stop("The slot does not read back correctly. It may have worn blocks. The router still starts stock.")

    def kit(self, f):
        names = [k[4:] for k in self.files if k.startswith("kit/")]
        send = {k: self.files["kit/" + k] for k in names}
        send["owrt_mem.dtb"] = self.files["dtb/" + rules.SLOT_LABEL[rules.target(f)]]
        send.pop("maxnet-keep.sh")
        with Progress("  Sending the boot kit", sum(len(v) for v in send.values())) as p:
            base = [0]

            class Part:
                @staticmethod
                def set(k):
                    p.set(base[0] + k)
            for k, v in send.items():
                self.retry(lambda: self.stock.send_file("kit/" + k, v, Part))
                base[0] += len(v)
        self.stock.send_small("kit/maxnet-keep.sh", self.files["kit/maxnet-keep.sh"])
        with open(self.key + ".pub", "rb") as h:
            self.stock.send_small("kit/key.pub", h.read().strip() + b"\n")
        with Progress("  Storing the boot kit") as p:
            self.stock.do("kit", timeout=180)
            p.alive()
            self.stock.do("hooks", timeout=120)
            p.alive()
        say("  Saving the boot setting maxcpus=1 %s" % WARN)
        say("  OK, %s." % ("it was already set" if self.stock.do("env").get("env") == "same" else "written and read back"))
        now = self.stock.do("facts")
        for k, v in send.items():
            if now.get("kit_" + k) != md5(v):
                raise Stop("%s on the router is not the right one." % k)
        if now.get("hooks") not in ("ours", "kit") or " maxcpus=1" not in " " + now.get("bootargs", ""):
            raise Stop("The startup files or boot settings are not complete.")
        say("  OK, all files checked.")

    def trial(self, f):
        say("  The router restarts and tries MaxNet once. Whatever happens, the start after that is stock again.")
        say("  Your PC needs another address for MaxNet: set it to automatic (DHCP), or 10.0.0.2 / 255.255.255.0.")
        if not self.a.yes and not ask("Start the trial now?"):
            raise Stop("Stopped before the trial. The router stays in stock. Run the installer again to go on.")
        before = self.stock.do("facts")
        self.stock.do("once", str(rules.target(before)))
        self.stock.do("reboot")
        self.expected = before.get("id")
        self.wait_maxnet()

    def wait_maxnet(self):
        limit, begin, back = 720, time.time(), 0
        with Progress("  Waiting for MaxNet", note="usually 2 to 4 minutes", live=True) as p:
            while time.time() - begin < limit:
                time.sleep(3)
                gone = time.time() - begin
                if answers(self.maxnet.host, self.maxnet.port):
                    try:
                        if self.maxnet.raw("uname -m", timeout=20).strip() == b"aarch64":
                            return
                    except Lost:
                        pass
                elif gone > 60 and answers(self.stock.host, self.stock.port):
                    try:
                        g = self.stock.do("facts")
                        # Stock is reachable for a moment before it hands over; "once" is gone after a try.
                        if g.get("once") == "0" and rules.num(g, "uptime") < gone and rules.num(g, "uptime") > 120:
                            back = 1
                            break
                    except (Lost, Stop):
                        self.stock.ready = False
                if gone > 240:
                    p.note = "check the address of this PC: automatic, or 10.0.0.2"
        if back:
            lines = self.stock.do("log")["_log"]
            raise Stop("MaxNet did not start; the router is back in stock and stays there.\n  The router's own log:\n    "
                       + "\n    ".join(lines or ["(empty)"]) + "\n  Run the installer again for another trial.")
        raise Stop("MaxNet did not answer at %s. Check the address of this PC first (10.0.0.2 / 255.255.255.0) and run the\n"
                   "installer again. If nothing answers, switch the router off and on: it then starts stock." % self.maxnet.host)

    def finish(self):
        """On MaxNet, after a start: is it healthy, and is it the router we prepared?"""
        with Progress("  Checking MaxNet", note="5 GHz needs about a minute", live=True) as p:
            begin = time.time()
            while True:
                try:
                    g = self.maxnet.do("m_facts")
                except Lost:
                    if time.time() - begin > 240:
                        raise
                    time.sleep(4)
                    continue
                p.alive()
                ready = g.get("ackdone") and rules.num(g, "onair") >= rules.num(g, "radios") >= 2
                if ready or time.time() - begin > 240 or (g.get("ackdone") and rules.num(g, "wifi_off") and time.time() - begin > 30):
                    break
                time.sleep(4)
        if g.get("version") != self.meta["version"] or g.get("stamp") != self.meta["stamp"]:
            raise Stop("Another version is running: %s (%s)." % (g.get("version"), g.get("stamp")))
        g = self.maxnet.do("m_facts", "cfg")
        if not g.get("id") or getattr(self, "expected", None) not in (None, g["id"]):
            raise Stop("This MaxNet is not on the router that was prepared. Is another one connected?")
        if rules.num(g, "ack") <= rules.num(g, "seen"):
            raise Stop("MaxNet has not confirmed its start yet. Wait a minute and run the installer again.")
        say("  MaxNet %s runs from mtd%s and confirmed its start." % (g["version"], g.get("slot")))
        if rules.num(g, "radios") < 2:
            raise Stop("Only %s of 2 Wi-Fi radios were found. Automatic start stays off." % g.get("radios"))
        if rules.num(g, "onair") < 2:
            say("  Both radios were found, but only %s of 2 Wi-Fi networks are on the air." % g.get("onair"))
            if not self.a.yes and not ask("Switched off in the settings, this is normal. Turn automatic start on anyway?"):
                raise Stop("Automatic start stays off; the next start is stock.")
        else:
            say("  Both Wi-Fi networks are on the air.")
        self.maxnet.do("m_arm", g["id"])
        if self.maxnet.do("m_facts", "cfg").get("off") != "0":
            raise Stop("Automatic start could not be turned on.")
        say("  OK. From now on the router starts MaxNet. If a start ever fails, the next one stays in stock.")
        say("\nFinished. Open https://%s and SET A ROOT PASSWORD first: MaxNet starts without one." % self.maxnet.host)
        say("Keep the backup folder in %s. To go back to stock: back-to-stock." % self.dir)
        return 0

    def on_maxnet(self):
        g = self.maxnet.do("m_facts", "cfg")
        say("  MaxNet %s is running (built %s)." % (g.get("version"), g.get("stamp")))
        if g.get("version") == self.meta["version"] and g.get("stamp") == self.meta["stamp"] and not self.a.reinstall:
            if g.get("off") == "0":
                say("  It is this version and starts automatically. Nothing to do.")
                return 0
            if g.get("id"):
                title(7, "Turn automatic start on")
                return self.finish()
            say("  It is this version, but automatic start is off. Run stay-in-stock, then the installer again.")
            return 1
        say("  To install version %s, the router has to run stock. This erases the settings of MaxNet: save them first."
            % self.meta["version"])
        return self.to_stock()

    def to_stock(self):
        if not ask("Turn automatic start off and restart into stock?"):
            raise Stop("Stopped. Nothing was changed.")
        self.maxnet.do("m_off")
        self.maxnet.do("reboot")
        say("  The router restarts into stock. Give this PC the address 192.168.1.2 and run the installer again in\n"
            "  about three minutes.")
        return 0

    # ---- other commands ----
    def check(self):
        where = self.find()
        if where == "maxnet":
            g = self.maxnet.do("m_facts", "cfg")
            for k in ("version", "stamp", "slot", "radios", "onair", "ack", "seen", "off"):
                say("  %-9s %s" % (k, g.get(k)))
            return 0
        f = self.stock.do("facts")
        bad = rules.problems(f)
        say("  Firmware  %s  (%s)" % (f.get("firmware"), rules.known(f) or "not tried yet"))
        if f.get("active"):
            say("  Stock runs from mtd%s; MaxNet would go to mtd%d" % (f["active"], rules.target(f)))
        say("  Automatic start of MaxNet: %s" % ("off" if f.get("off") == "1" or f.get("hooks") == "none" else "on"))
        say("  Boot kit: %s" % {"ours": "installed by this tool", "kit": "original kit installed", "none": "not installed"}[f["hooks"]])
        if f.get("writing"):
            say("  mtd%s is only partly written. Run the installer again." % f["writing"])
        for line in bad:
            say("  - " + line)
        say("  Not suitable. Nothing was changed." if bad else "  Suitable for the installation. Nothing was changed.")
        return 1 if bad else 0

    def back(self):
        if self.find() == "maxnet":
            say("  MaxNet is running. It first has to hand back to stock.")
            return self.to_stock()
        f = self.inspect()
        if f.get("job") == "running":
            raise Stop("The router is still working. Try again in a few minutes.")
        if not self.a.yes and not ask("Remove the boot kit, the startup entries and the login key, and restore the original boot setting?\n"
                                      "MaxNet stays in its slot, unused."):
            raise Stop("Stopped. Nothing was changed.")
        self.stock.do("uninstall", timeout=120)
        g = self.stock.do("facts")
        if g.get("hooks") != "none" or "maxcpus=1" in g.get("bootargs", "") and "maxcpus=1" in f.get("bootargs", "") and f.get("hooks") == "ours" and g["bootargs"] == f["bootargs"]:
            raise Stop("Not everything could be removed. Run it again.")
        say("  OK. The router is stock only again. Your backup folder was not touched.")
        return 0

    def close(self, r):
        try:
            if self.borrowed:
                self.maxnet.drop_key()
            if r == 0 and self.stock.ready and answers(self.stock.host, self.stock.port, 1):
                self.stock.do("cleanup", timeout=15)
        except Stop:
            pass


def run(argv=None):
    p = argparse.ArgumentParser(prog="aap321nk-installer", description="Installs MaxNet beside the stock system of a Nokia "
                                "AAP321NK. It can be run again at any time and goes on where it stopped.")
    p.add_argument("command", nargs="?", default="install", choices=["install", "resume", "check", "stay-in-stock", "back-to-stock"],
                   help="install (default, same as resume); check: changes nothing; stay-in-stock: turn automatic start off; "
                        "back-to-stock: remove the boot kit")
    p.add_argument("--stock", default="192.168.1.1", metavar="HOST[:PORT]", help="address of the stock system (192.168.1.1)")
    p.add_argument("--maxnet", default="10.0.0.1", metavar="HOST[:PORT]", help="address of MaxNet (10.0.0.1)")
    p.add_argument("--folder", default="maxnet-installer-files", help="folder for the backup and the login key")
    p.add_argument("--reinstall", action="store_true", help="write MaxNet again and erase its settings")
    p.add_argument("--yes", action="store_true", help="skip the simple questions; erasing and untested firmware still ask")
    a = p.parse_args(argv)
    code, w = 1, None
    try:
        w = Work(a)
        say("MaxNet %s for the Nokia AAP321NK (experimental installer)" % w.meta["version"])
        if a.command in ("install", "resume"):
            code = w.install()
        elif a.command == "check":
            code = w.check()
        elif a.command == "back-to-stock":
            code = w.back()
        elif w.find() == "maxnet":
            code = w.to_stock()
        else:
            w.inspect()
            w.stock.do("off")
            say("  OK. Automatic start is off; the router stays in stock.")
            code = 0
    except Stop as e:
        say("\nStopped: %s" % e)
        if isinstance(e, Lost):
            say("Check the cable and run the same command again; it goes on where it stopped.")
    except OSError as e:
        say("\nStopped: this PC reported a problem: %s\nRun the same command again to go on." % e)
    except KeyboardInterrupt:
        say("\nInterrupted. If the router was writing, it goes on by itself: do not cut its power for 5 minutes.\n"
            "Run the same command again to go on.")
    if w:
        w.close(code)
    if os.name == "nt" and len(sys.argv) == 1 and sys.stdin.isatty():
        try:
            input("\nPress Enter to close.")
        except (EOFError, KeyboardInterrupt):
            pass
    return code
