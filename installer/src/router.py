"""Talks to the router with the ssh program of this PC. No password passes through this tool."""
import hashlib
import os
import shutil
import socket
import subprocess
import tempfile
import threading

W = "/tmp/maxnet-installer"


class Stop(Exception):
    """Something is not as it must be. Nothing further is done."""


class Lost(Stop):
    """The connection broke; the router may still be working."""


def md5(data):
    return hashlib.md5(data).hexdigest()


def answers(host, port, wait=2.0):
    try:
        with socket.create_connection((host, port), wait):
            return True
    except OSError:
        return False


class Router:
    def __init__(self, host, port, key, agent):
        self.host, self.port, self.key, self.agent = host, port, key, agent
        self.ssh = os.environ.get("MAXNET_SSH") or shutil.which("ssh")
        if not self.ssh:
            raise Stop("The ssh program was not found. Windows: Settings > Optional features > add "
                       "\"OpenSSH Client\". Linux: install the package openssh-client.")
        self.ready = False

    def argv(self, batch=True):
        # Stock makes new host keys, and both systems share the cable: a saved one would only block us.
        hosts = os.path.join(tempfile.gettempdir(), "maxnet-known-hosts-%d-%d" % (os.getpid(), threading.get_ident()))
        try:
            os.unlink(hosts)
        except OSError:
            pass
        opts = ["StrictHostKeyChecking=no", "UserKnownHostsFile=" + hosts.replace("\\", "/"), "GlobalKnownHostsFile=" + hosts.replace("\\", "/"),
                "LogLevel=ERROR", "ConnectTimeout=8", "ServerAliveInterval=5", "ServerAliveCountMax=6",
                "NumberOfPasswordPrompts=2", "BatchMode=" + ("yes" if batch else "no")]
        cmd = [self.ssh, "-F", "none", "-p", str(self.port), "-i", self.key]
        for o in opts:
            cmd += ["-o", o]
        return cmd + ["root@" + self.host]

    def raw(self, command, data=None, timeout=60):
        try:
            r = subprocess.run(self.argv() + [command], input=data if data is not None else b"",
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise Lost("The router did not answer in time.")
        if r.returncode == 255:
            raise Lost("No connection to %s: %s" % (self.host, r.stderr.decode("utf-8", "replace").strip()[-200:]))
        return r.stdout

    def login_works(self):
        try:
            return self.raw("echo maxnet", timeout=25).strip() == b"maxnet"
        except Lost:
            return False

    def add_key(self, lasting=False):
        """ssh itself asks for the password; only the public key is sent."""
        with open(self.key + ".pub") as f:
            pub = f.read().strip()
        where = "/etc/dropbear" if lasting else "/etc/dropbear /root/.ssh"
        cmd = ("for d in %s; do mkdir -p $d; grep -qF '%s' $d/authorized_keys 2>/dev/null || echo '%s' >> $d/authorized_keys; "
               "chmod 700 $d; chmod 600 $d/authorized_keys; done" % (where, pub, pub))
        return subprocess.call(self.argv(batch=False) + [cmd]) == 0

    def drop_key(self):
        with open(self.key + ".pub") as f:
            word = f.read().split()[1]
        self.raw("f=/etc/dropbear/authorized_keys; grep -vF '%s' $f > /tmp/k.new; cat /tmp/k.new > $f; rm /tmp/k.new" % word)

    def prepare(self):
        """(Re)load the router side; it lives in the router's memory and is gone after a restart."""
        want = md5(self.agent)
        have = self.raw("md5sum %s/agent.sh 2>/dev/null | cut -c1-32" % W).decode().strip()
        if have != want:
            self.send_small("agent.sh", self.agent)
        self.ready = True

    def send_small(self, name, data):
        path = "%s/%s" % (W, name)
        out = self.raw("mkdir -p %s; chmod 700 %s; cat > %s.new && mv %s.new %s; md5sum %s | cut -c1-32"
                       % (os.path.dirname(path), W, path, path, path, path), data)
        if out.decode().strip() != md5(data):
            raise Stop("%s did not arrive intact." % name)

    def do(self, *args, timeout=60):
        """Run one agent command; returns its key=value lines."""
        if not self.ready:
            self.prepare()
        out = self.raw("sh %s/agent.sh %s" % (W, " ".join(args)), timeout=timeout).decode("utf-8", "replace")
        facts, log = {}, []
        for line in out.splitlines():
            k, sep, v = line.partition("=")
            if k == "log":
                log.append(v)
            elif sep:
                facts[k] = v.strip()
        facts["_log"] = log
        if facts.get("result") == "ok":
            return facts
        if facts.get("result") == "fail":
            raise Stop("The router refused: " + facts.get("error", "no reason given") + ".")
        self.ready = False
        raise Lost("The answer of the router was cut off.")

    def send_file(self, name, data, show):
        if self.do("sum", name)["md5"] == md5(data):
            return False
        path = "%s/%s" % (W, name)
        p = subprocess.Popen(self.argv() + ["mkdir -p %s; cat > %s" % (os.path.dirname(path), path)], stdin=subprocess.PIPE,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for i in range(0, len(data), 65536):
                p.stdin.write(data[i:i + 65536])
                show.set(min(len(data), i + 65536))
            p.stdin.close()
        except OSError:
            pass
        p.wait()
        if self.do("sum", name)["md5"] != md5(data):
            raise Lost("%s did not arrive intact." % name)
        return True

    def read_part(self, n, size, target, show, extra=""):
        """Copy a partition to the file `target`; returns the checksum after comparing both ends."""
        if not self.ready:
            self.prepare()
        h, got = hashlib.md5(), 0
        p = subprocess.Popen(self.argv() + ["sh %s/agent.sh read %d %s" % (W, n, extra)], stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            with open(target, "wb") as f:
                while True:
                    b = p.stdout.read(65536)
                    if not b:
                        break
                    f.write(b)
                    h.update(b)
                    got += len(b)
                    show(len(b))
                f.flush()
                os.fsync(f.fileno())
        finally:
            if p.poll() is None and got < size:
                p.kill()
            p.stdout.close()
            p.wait()
        end = self.do("readsum")
        if end["rc"] != "0":
            return None
        if got != size or end["md5"] != h.hexdigest():
            raise Lost("mtd%d: the copy is not identical (%d of %d bytes)." % (n, got, size))
        return h.hexdigest()
