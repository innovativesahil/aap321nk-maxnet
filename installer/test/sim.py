"""A simulated AAP321NK for Linux: the real stock and MaxNet user space in two chroots, with plain
files instead of flash, and stand-ins for everything that would reach hardware. Needs root (sudo)
and both root file systems, which are not part of this repository.

  sudo python3 test_install.py <installer.pyz> <stock root> <maxnet root> <empty work folder> [k/n]
"""
import binascii
import os
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time

SPEED = 30
NAMES = ["0:SBL1", "0:MIBIB", "0:BOOTCONFIG", "0:BOOTCONFIG1", "0:QSEE_1", "0:QSEE", "0:DEVCFG_1", "0:DEVCFG", "0:CDT_1", "0:CDT",
         "0:APPSBLENV", "RI", "0:APPSBL_1", "0:APPSBL", "0:ART", "cfg", "cfg_1", "0:TRAINING", "rootfs_1", "rootfs", "log", "extfs", "user_data"]
CAPS = "-sys_module,-sys_boot,-sys_rawio,-sys_time,-net_admin,-sys_admin,-sys_ptrace,-mknod"


def sh(path, text):
    if os.path.lexists(path):
        os.unlink(path)
    with open(path, "w") as f:
        f.write("#!/bin/sh\n" + text)
    os.chmod(path, 0o755)


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if isinstance(text, bytes) else "w") as f:
        f.write(text)


def ubi_block(names, seq=1):
    b = bytearray(b"\xff" * 131072)
    b[0:64] = b"UBI#" + b"\1\0\0\0" + struct.pack(">Q", 3) + struct.pack(">II", 2048, 4096) + b"\0" * 40
    v = bytearray(64)
    v[0:4], v[8:16], v[40:48] = b"UBI!", struct.pack(">II", 0x7fffefff, 0), struct.pack(">Q", seq)
    b[2048:2112] = v
    for i, n in enumerate(names):
        r = bytearray(172)
        r[14:16], r[16:16 + len(n)] = struct.pack(">H", len(n)), n.encode()
        b[4096 + i * 172:4096 + i * 172 + 172] = r
    return bytes(b)


class Sim:
    def __init__(self, stock, maxnet, work, sizes, active=19, ports=(2201, 2202), firmware=None):
        self.s, self.m, self.work, self.sizes, self.active = work + "/stock", work + "/maxnet", work, sizes, active
        self.ports, self.mode, self.hang, self.fires, self.boots = ports, "stock", False, 0, 0
        self.trouble, self.run_on, self.listeners, self.born = [], True, {}, time.time() - 1000
        for d in (self.s, self.m):
            subprocess.run(["rm", "-rf", d], check=True)
        subprocess.run(["cp", "-a", stock, self.s], check=True)
        subprocess.run(["cp", "-a", maxnet, self.m], check=True)
        self.fakes(firmware)
        self.power_on()
        threading.Thread(target=self.tick, daemon=True).start()

    # ---- the box ----
    def fakes(self, firmware):
        s, m, a = self.s, self.m, self.active
        if firmware:
            t = open(s + "/etc/buildinfo").read().replace("HJL.L91p01", firmware)
            put(s + "/etc/buildinfo", t)
        other = 37 - a
        label = {a: "rootfs", other: "rootfs_1"} if a == 19 else {18: "rootfs", 19: "rootfs_1"}
        names = [label.get(i, n) for i, n in enumerate(NAMES)]
        put(s + "/proc/mtd", "dev:    size   erasesize  name\n" + "".join('mtd%d: %08x 00020000 "%s"\n' % (i, z, names[i]) for i, z in enumerate(self.sizes)))
        put(s + "/proc/mounts", "/dev/mtdblock26 /rom squashfs ro 0 0\n/dev/ubi15_0 /configs ubifs rw,relatime 0 0\n/dev/ubi22_0 /opt ubifs rw,relatime 0 0\n")
        put(s + "/proc/meminfo", "MemTotal: 400000 kB\nMemAvailable:     190000 kB\n")
        put(s + "/proc/sys/vm/drop_caches", "")
        put(s + "/proc/cmdline", "console=ttyMSM0,115200n8\n")
        for u, n, vols in (("ubi0", a, ["kernel", "wifi_fw", "bt_fw", "ubi_rootfs", "rootfs_data"]), ("ubi15", 15, ["cfg"]), ("ubi22", 22, ["user_data"])):
            put("%s/sys/class/ubi/%s/mtd_num" % (s, u), "%d\n" % n)
            for i, v in enumerate(vols):
                put("%s/sys/class/ubi/%s_%d/name" % (s, u, i), v + "\n")
        put(s + "/sys/devices/system/cpu/online", "0\n")
        os.makedirs(s + "/sys/ssdk", exist_ok=True)
        os.chmod(s + "/tmp", 0o1777)
        for i, z in enumerate(self.sizes):
            put("%s/sys/class/mtd/mtd%d/bad_blocks" % (s, i), "0\n")
            with open("%s/dev/mtd%d" % (s, i), "wb") as f:
                f.write(b"partition %d " % i + os.urandom(2000))
                f.truncate(z)
        with open(s + "/dev/mtd11", "r+b") as f:
            f.write(b"..AAP321NK..")
        for n, v in ((a, ["kernel", "wifi_fw", "bt_fw", "ubi_rootfs", "rootfs_data"]), (other, ["kernel", "wifi_fw", "bt_fw", "ubi_rootfs"])):
            with open("%s/dev/mtd%d" % (s, n), "r+b") as f:
                f.write(ubi_block(v))
        env = b"\0".join([b"baudrate=115200", b"bootargs=console=ttyMSM0,115200n8", b"bootcmd=bootipq", b"ethaddr=02:00:00:AA:BB:CC", b"secboot=2"]) + b"\0\0"
        # On flash, stock keeps four copies and uses any good one. With a plain file its tool reads one large copy.
        body = env.ljust(0x80000 - 4, b"\0")
        with open(s + "/dev/mtd10", "r+b") as f:
            f.write(struct.pack("<I", binascii.crc32(body)) + body)
        for r in (s, m):
            for d in ("null", "urandom"):
                if os.path.lexists(r + "/dev/" + d):
                    os.unlink(r + "/dev/" + d)
            os.mknod(r + "/dev/null", 0o666 | 0o020000, os.makedev(1, 3))
            os.mknod(r + "/dev/urandom", 0o444 | 0o020000, os.makedev(1, 9))
            os.chmod(r + "/dev/null", 0o666)
        sh(s + "/bin/uname", 'case $1 in -m) echo armv7l ;; -r) echo 5.4.213 ;; *) echo Linux ;; esac\n')
        sh(s + "/sbin/reboot", ": > /tmp/.reboot\n")
        sh(s + "/usr/sbin/iptables", "exit 0\n")
        sh(s + "/usr/sbin/dropbear", "exit 0\n")
        sh(s + "/bin/pidof", "echo 1\n")
        sh(s + "/sbin/devmem", "echo 0x1\n")
        sh(s + "/bin/dmesg", "echo nss core 0 booted successfully\n")
        sh(s + "/etc/init.d/cron", "exit 0\n")
        # like the real one: progress with \r, its own erase counters, and exit code 255 although all is well
        sh(s + "/usr/sbin/ubiformat", '''[ -e /tmp/.slow ] && sleep 1
case $1 in /dev/mtd%d) ;; *) echo "$1" >> /wrong-write; exit 1 ;; esac
dd if=$4 of=$1 bs=131072 conv=notrunc 2>/dev/null
for i in 0 1 2 100 264; do printf 'EC%%06d' $i | dd of=$1 bs=1 seek=$((i*131072+8)) conv=notrunc 2>/dev/null; done
[ -e /tmp/.spoil ] && { rm /tmp/.spoil; printf XXXX | dd of=$1 bs=1 seek=$((77*131072+5000)) conv=notrunc 2>/dev/null; }
i=0; while [ $i -lt 800 ]; do printf 'ubiformat: flashing eraseblock %%d -- %%2d %%%% complete  \\r' $i $((i/8)); i=$((i+100)); done
echo; echo "ubiformat: formatting eraseblock 799 -- 100 %% complete"; exit 255
''' % other)
        # MaxNet side
        put(m + "/proc/mtd", 'mtd15: 02000000 00020000 "cfg"\n')
        put(m + "/sys/class/ubi/ubi0/mtd_num", "%d\n" % other)
        for i in (0, 1):
            os.makedirs(m + "/sys/class/ieee80211/phy%d" % i, exist_ok=True)
        os.makedirs(m + "/tmp", exist_ok=True)
        os.makedirs(m + "/realcfg", exist_ok=True)
        for p, t in (("/usr/sbin/iw", "echo ' channel 1'; echo ' channel 36'\n"), ("/bin/dmesg", "[ -e /tmp/.acked ] && echo handoff-ack: bumped\n"),
                     ("/usr/sbin/ubiattach", "echo 'UBI device number 1, total 256'\n"), ("/usr/sbin/ubidetach", "exit 0\n"),
                     ("/bin/mount", 'for d; do :; done; rmdir $d; ln -s /realcfg $d\n'), ("/bin/umount", 'rm $1; mkdir $1\n'),
                     ("/sbin/reboot", ": > /tmp/.reboot\n"), ("/sbin/uci", "exit 0\n")):
            sh(m + p, t)
        subprocess.run(["mount", "--bind", s + "/configs", m + "/realcfg"], check=True)
        shutil.rmtree(s + "/rom", ignore_errors=True)
        subprocess.run(["cp", "-a", s + "/etc", s + "/rom-etc"], check=True)
        os.makedirs(s + "/rom")
        os.rename(s + "/rom-etc", s + "/rom/etc")

    def chroot(self, root, command, **kw):
        return subprocess.Popen(["unshare", "-n", "setpriv", "--bounding-set", CAPS, "chroot", root, "/bin/sh", "-c", command], **kw)

    def power_on(self):
        """Stock starts: memory is empty, /etc is fresh, the archive is unpacked and deleted."""
        s = self.s
        self.mode, self.born, self.boots = "off", time.time(), self.boots + 1
        subprocess.run("rm -rf %s/tmp/* %s/tmp/.[a-z]* %s/etc %s/root/.ssh; cp -a %s/rom/etc %s/etc" % (s, s, s, s, s, s), shell=True, check=True)
        subprocess.run("rm -rf %s/tmp/* %s/tmp/.[a-z]*" % (self.m, self.m), shell=True)
        os.makedirs(s + "/tmp/lock", exist_ok=True)
        put(s + "/tmp/passwd", "root:x:0:0:root:/root:/bin/ash\n")
        put(s + "/proc/uptime", "1.0 1.0\n")
        put(s + "/etc/fw_env.config", "/dev/mtd10 0x0 0x40000 0x20000 2\n")
        tool = [d + "/idu_tool" for d in (s + "/configs/iduhandoff", s + "/opt/iduhandoff") if os.path.exists(d + "/idu_tool")]
        for t in tool:      # never run the real one here
            os.rename(t, t + ".real")
            sh(t, '[ "$1" = btn ] && exit 2\n[ "$1" = fire ] && { : > /tmp/.fired; kill -9 $PPID; }\nexit 0\n')
        boot = ("[ -e /configs/sysupgrade.tgz ] && tar xzf /configs/sysupgrade.tgz -C / && rm -f /configs/sysupgrade.tgz\n"
                "/bin/sh /etc/rc.common /etc/init.d/opid_op boot; sleep 3; for i in 1 2 3 4 5 6 7 8; do [ -d /tmp/handoff.lock ] && [ ! -e /tmp/.fired ] && sleep 1; done\n"
                "[ -e /tmp/.fired ] || { sh /etc/rc.local; sleep 2; }\n")
        self.out = self.chroot(s, boot, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT).communicate()[0].decode("utf-8", "replace")
        for t in tool:
            os.replace(t + ".real", t)
        if os.path.exists(s + "/tmp/.fired"):
            self.fires += 1
            if self.hang:                       # the jump hangs, the watchdog starts stock again
                return self.power_on()
            subprocess.run("rm -rf %s/tmp/* %s/tmp/.[a-z]*" % (self.m, self.m), shell=True)
            n = int((open(s + "/configs/handoff.ack").read() if os.path.exists(s + "/configs/handoff.ack") else "0") or 0)
            put(s + "/configs/handoff.ack", "%d\n" % (n + 1))
            put(self.m + "/tmp/.acked", "")
            # MaxNet uses its slot: a few blocks change
            with open("%s/dev/mtd%d" % (s, 37 - self.active), "r+b") as f:
                f.seek(260 * 131072 + 9000)
                f.write(os.urandom(100))
            self.mode = "maxnet"
        else:
            self.mode = "stock"

    def tick(self):
        """Uptime, restarts, and the two network ports."""
        while self.run_on:
            for root, mode in ((self.s, "stock"), (self.m, "maxnet")):
                if self.mode == mode:
                    try:
                        put(root + "/proc/uptime", "%d.00 1.00\n" % ((time.time() - self.born) * SPEED))
                        if os.path.exists(root + "/tmp/.reboot"):
                            self.mode = "off"
                            self.ports_now()
                            time.sleep(0.2)
                            self.power_on()
                    except OSError as e:
                        self.trouble.append(str(e))
            self.ports_now()
            time.sleep(0.05)

    def ports_now(self):
        for port, mode in zip(self.ports, ("stock", "maxnet")):
            if self.mode == mode and port not in self.listeners:
                k = socket.socket()
                k.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    k.bind(("127.0.0.1", port))
                except OSError:         # still held for a moment; next round
                    k.close()
                    continue
                k.listen(50)
                self.listeners[port] = k
            elif self.mode != mode and port in self.listeners:
                self.listeners.pop(port).close()

    def popen(self, argv, **kw):
        """Takes the place of ssh: runs the command in the system that is up."""
        port = int(argv[argv.index("-p") + 1])
        mode = "stock" if port == self.ports[0] else "maxnet"
        if self.mode != mode:
            return subprocess.Popen(["sh", "-c", "exit 255"], **kw)
        return self.chroot(self.s if mode == "stock" else self.m, argv[-1], **kw)

    def wait(self):
        time.sleep(2.6)     # the router restarts two seconds after the command
        for _ in range(600):
            if self.mode != "off" and not os.path.exists(self.s + "/tmp/.reboot") and not os.path.exists(self.m + "/tmp/.reboot"):
                return
            time.sleep(0.1)

    def close(self):
        self.run_on = False
        time.sleep(0.2)
        for k in self.listeners.values():
            k.close()
        subprocess.run(["umount", self.m + "/realcfg"])
