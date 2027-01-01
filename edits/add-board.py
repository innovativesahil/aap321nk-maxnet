#!/usr/bin/env python3
"""Add the AAP321NK to kuncy7/openwrt-nss-edma. With RAMTEST=1: a RAM-only hand-off test image that keeps
every partition read-only and PoE off.
usage: add-board.py <nss tree> <our board/ dir> <our 0974 patch>   (idempotent)"""
import re, sys, pathlib, glob, os
T, B, P974 = map(pathlib.Path, sys.argv[1:4]); REL = os.environ.get("RAMTEST") != "1"
Q, O = T/"target/linux/qualcommax", B/"target/linux/qualcommax"
rd = lambda p: p.read_text(encoding="utf-8").replace("\r\n", "\n")
def sub1(s, a, b):
    assert s.count(a) == 1, (s.count(a), a); return s.replace(a, b)

# --- device tree
d = rd(O/"dts/ipq5018-aap321nk.dts")
d = sub1(d, '#include "ipq5018-ess.dtsi"\n', '#include "ipq5018-ess.dtsi"\n#include "ipq5018-nss.dtsi"\n')
d, n = re.subn(r'\tchosen \{.*?\n\t\};\n', '''\t/* hand-off layout: the Image is staged at 0x44000000; NSS owns 0x40000000 */
	memory@40000000 {
		device_type = "memory";
		reg = <0x0 0x44000000 0x0 0x1c000000>;
	};

	chosen {
		bootargs = "console=ttyMSM0,115200n8 earlycon loglevel=7 swiotlb=1 coherent_pool=2M";
		stdout-path = "serial0:115200n8";
	};

	reserved-memory {
		q6_region_qcn6122_1: q6-region-qcn6122-1@4d200000 {
			reg = <0x0 0x4d200000 0x0 0xd00000>;
			no-map;
		};

		m3_dump_qcn6122_1: m3-dump-qcn6122-1@4df00000 {
			reg = <0x0 0x4df00000 0x0 0x100000>;
			no-map;
		};
	};
''', d, count=1, flags=re.S); assert n == 1
if REL:
    d = sub1(d, 'loglevel=7 swiotlb=1', 'loglevel=7 ubi.mtd=rootfs root=/dev/ubiblock0_1 rootfstype=squashfs rootwait swiotlb=1')
# test image must never write flash: every partition read-only
def ro(m):
    b = m.group(0); return b if "read-only;" in b else re.sub(r'(\n\t+)(reg = <[^>]*>;)', r'\1\2\1read-only;', b, count=1)
if not REL: d = re.sub(r'\t\t\tpartition@[0-9a-f]+ \{.*?\n\t\t\t\};', ro, d, flags=re.S)
assert REL or d.count("read-only;") == len(re.findall(r'partition@[0-9a-f]+ \{', d))
# switch reset on the switch node (dead LAN jack fix)
d = sub1(d, "\treset-gpios = <&tlmm 39 GPIO_ACTIVE_LOW>;\n", "")
d = sub1(d, '\t\treg = <17>;\n', '\t\treg = <17>;\n\t\treset-gpios = <&tlmm 39 GPIO_ACTIVE_LOW>;\n')
# WAN PoE off from the first moment (gpio27 active low); the release leaves it to init.d/poe-wan
if not REL: d = sub1(d, "&tlmm {\n", "&tlmm {\n\tpoe-out-hog {\n\t\tgpio-hog;\n\t\tgpios = <27 GPIO_ACTIVE_HIGH>;\n\t\toutput-high;\n\t\tline-name = \"wan-poe-off\";\n\t};\n\n")
# radios: secure wcss remoteproc binding
i = d.index("&q6v5_wcss {"); d = d[:i] + '''&q6v5_wcss {
	status = "okay";

	/* Deliberately NOT named boot-args: the boot loader pre-creates SMEM item 507 with
	 * size 8 and the right contents, and the driver refuses to rewrite an entry that small. */
	boot-argz = <0x01 0x04 0x03 0x0f 0x00 0x00
		     0x02 0x04 0x02 0x12 0x00 0x00>;
};

&wifi {
	status = "okay";

	qcom,rproc = <&q6v5_wcss>;
	qcom,calibration-variant = "Nokia-AAP321NK";
	qcom,ath11k-fw-memory-mode = <1>;
};

&wifi1 {
	status = "okay";

	qcom,rproc = <&q6v5_wcss>;
	qcom,calibration-variant = "Nokia-AAP321NK";
	qcom,ath11k-fw-memory-mode = <1>;

	memory-region = <&q6_region_qcn6122_1>, <&q6_region_ipq5018>, <&m3_dump_qcn6122_1>;
	memory-region-names = "q6-region", "m3-region", "m3-dump";
};
'''
(Q/"dts/ipq5018-aap321nk.dts").write_text(d)

# --- image recipe
mk = Q/"image/ipq50xx.mk"; s = rd(mk)
if "nokia_aap321nk" not in s:
    blk = re.search(r'define Device/nokia_aap321nk\n.*?TARGET_DEVICES \+= nokia_aap321nk\n', rd(O/"image/ipq50xx.mk"), re.S).group(0)
    i = s.index("define Device/"); mk.write_text(s[:i] + blk + "\n" + s[i:])

# --- board.d + caldata: take our case arms
def arms(txt): return re.findall(r'\tnokia,aap321nk\|\\\n\tairtel,aap321nk\)\n.*?\n\t+;;\n', txt, re.S)
f = Q/"ipq50xx/base-files/etc/board.d/02_network"; s = rd(f)
if "nokia,aap321nk" not in s:
    a = arms(rd(O/"ipq50xx/base-files/etc/board.d/02_network.txt")); assert len(a) == 2
    p = s.split("case $board in\n"); assert len(p) == 3, len(p)
    f.write_text(p[0]+"case $board in\n"+a[0]+p[1]+"case $board in\n"+a[1]+p[2])
f = Q/"ipq50xx/base-files/etc/hotplug.d/firmware/11-ath11k-caldata"; s = rd(f)
if "nokia,aap321nk" not in s:
    o = rd(O/"ipq50xx/base-files/etc/hotplug.d/firmware/11-ath11k-caldata.txt"); done = 0
    for fw, body in re.findall(r'^("[^"]+"(?:\|\\\n"[^"]+")*)\)\n(.*?)(?=^"|^esac)', o, re.S | re.M):
        a = arms(body)
        if not a: continue
        for name in re.findall(r'"([^"]+)"', fw):
            j = s.find('"'+name+'"')
            if j < 0: print("no slot for", name); continue
            k = s.index('case "$board" in\n', j) + len('case "$board" in\n'); s = s[:k] + a[0] + s[k:]; done += 1; print("caldata", name)
    assert done == 2, done; f.write_text(s)

# --- 1200 MHz instead of 1296, so the comparison is like for like
for g in glob.glob(str(Q/"patches-6.18/0974-*")): os.remove(g)
(Q/"patches-6.18"/P974.name).write_text(rd(P974))
print("ok")
