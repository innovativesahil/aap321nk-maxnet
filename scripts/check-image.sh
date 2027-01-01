#!/bin/bash
# Check the built image and collect what is needed to flash it in $WORK/release. Uses sudo to unpack the rootfs.
set -u
P=$(cd "$(dirname "$0")/.." && pwd); W=${WORK:-$P/work}; T=$W/openwrt; B=$T/bin/targets/qualcommax/ipq50xx; R=$W/release; N=openwrt-qualcommax-ipq50xx-airtel_aap321nk; bad=0
ok() { echo "ok   $1"; }; no() { echo "BAD  $1"; bad=1; }; ck() { m=$1; shift; if "$@" >/dev/null 2>&1; then ok "$m"; else no "$m"; fi; }
sudo rm -rf $R $W/chk; mkdir -p $R $W/chk; cd $W/chk
cp $B/$N-squashfs-factory.ubi $B/$N-squashfs-sysupgrade.bin $B/$N.manifest $P/boot/handoff.sh $R/
tar xf $R/$N-squashfs-sysupgrade.bin; S=$(ls -d sysupgrade-*)
python3 $P/scripts/extract-kernel.py $S/kernel $R/owrt_Image | grep -E "extracted|magic|wrote"
D=$(ls $T/build_dir/target-*/linux-qualcommax_ipq50xx/image-ipq5018-aap321nk.dtb); cp $D $R/owrt_mem.dtb
python3 - $R/owrt_Image $R/$N-squashfs-factory.ubi $S/root <<'PY' || bad=1
import struct,sys
b=open(sys.argv[1],'rb').read(); size=struct.unpack_from('<Q',b,16)[0]; end=0x44000000+size
print(f"kernel {len(b)} B, runtime end {end:#x}", "ok" if end<0x46000000 else "BAD: over 0x46000000")
u=open(sys.argv[2],'rb').read(); P=0x20000; vols={}; data={}
for o in range(0,len(u),P):
    if u[o:o+4]!=b'UBI#': continue
    v,d=struct.unpack_from('>II',u,o+16)
    if u[o+v:o+v+4]!=b'UBI!': continue
    vid,ln=struct.unpack_from('>II',u,o+v+8)
    if vid==0x7fffefff:
        for i in range(128):
            r=u[o+d+i*172:o+d+(i+1)*172]; n=struct.unpack_from('>H',r,14)[0]
            if n and n!=0xffff: vols[i]=r[16:16+n].decode()
    else: data.setdefault(vid,{})[ln]=u[o+d:o+P]
print("ubi volumes", vols, "size", len(u)); root=open(sys.argv[3],'rb').read()
n=struct.unpack_from('<Q',root,40)[0]; got=b''.join(data[1][k] for k in sorted(data[1])); good=vols.get(0)=='kernel' and vols.get(1)=='rootfs' and vols.get(2)=='rootfs_data' and n>1<<20 and got[:n]==root[:n] and len(u)<0x6400000
print("volume order + rootfs content + fits slot:", "ok" if good else "BAD"); sys.exit(0 if good and end<0x46000000 else 1)
PY
d=$R/owrt_mem.dtb; ck "dtb <= 32768 B ($(wc -c <$d))" test $(wc -c <$d) -le 32768
fdtget $d /chosen bootargs; ck "root on flash" sh -c "fdtget $d /chosen bootargs | grep -q 'ubi.mtd=rootfs root=/dev/ubiblock0_1 rootfstype=squashfs'"
ck "memory 0x44000000+448M" sh -c "fdtget -t x $d /memory@40000000 reg | grep -q '0 44000000 0 1c000000'"; ck "nss node" grep -q qcom,nss-common $d
ck "no boot-args property" sh -c "! strings -a $d | grep -qx boot-args"; ck "no PoE hog" sh -c "! grep -q wan-poe-off $d"
sudo unsquashfs -q -n -d root $S/root >/dev/null; F=$W/chk/root; f() { sudo test "$@"; }
for x in etc/init.d/qca-nss-ecm etc/init.d/qca-nss-drv usr/bin/maxnet_wsd usr/sbin/tailscaled etc/init.d/tailscale etc/init.d/handoff-ack etc/init.d/maxnet-lan-fallback etc/init.d/poe-wan etc/rc.button/wps www/cgi-bin/poe www/index.html usr/sbin/iw etc/hotplug.d/firmware/11-ath11k-caldata etc/maxnet_kernel_tuning.json; do ck "has $x" f -e $F/$x; done
ck "no baked SSH key" sh -c "! sudo test -e $F/etc/dropbear/authorized_keys"; ck "no trial script" sh -c "! sudo test -e $F/etc/uci-defaults/zz-nss-trial"
ck "nothing world-writable; /, /etc/dropbear not group-writable" sh -c "[ -z \"\$(sudo find $F/etc $F/usr $F/www $F/lib -perm /002 ! -type l | head -3; sudo find $F $F/etc/dropbear -maxdepth 0 -perm /022)\" ]"
for r in IPQ5018 QCN6122; do ck "board.bin $r" sh -c "sudo md5sum $F/lib/firmware/ath11k/$r/hw1.0/board.bin | grep -q \"$(md5sum < $P/wifi/board.bin | cut -c1-32)\""; done
ck "PoE default off" sh -c "sudo grep -q \"enabled '0'\" $F/etc/config/poe"; ck "software offload off" sh -c "sudo grep -q \"flow_offloading '0'\" $F/etc/config/firewall"
ck "160 MHz fix" sudo grep -q AAP321NK-US160 $F/usr/lib/maxnet/wifi_reg_caps.sh; ck "DHCP stop x3" sh -c "[ \$(sudo grep -c AAP321NK-DHCPSTOP $F/usr/lib/maxnet/operation_mode.sh) = 3 ]"
ck "464xlat off" sudo grep -q "iface_464xlat='0'" $F/usr/lib/maxnet/operation_mode.sh; ck "[NSS] edits" sudo grep -q '\[NSS\]' $F/usr/lib/maxnet/net_helpers.sh
ck "PoE toggle in web UI" sh -c "sudo grep -rqs poeMasterToggle $F/www/assets"; ck "NSS DDR fix in driver" sh -c "sudo grep -rqs 'DDR start moved down' $F/lib/modules"
KV=$(strings $R/owrt_Image | sed -n 's/^Linux version \([^ ]*\).*/\1/p' | head -1); ck "modules match kernel $KV" f -d $F/lib/modules/$KV
ls $F/etc/rc.d 2>/dev/null | grep -E "handoff|poe|nss|tailscale|dropbear|bootcount|ota" | tr '\n' ' '; echo; sudo cat $F/etc/maxnet_version
(cd $R && md5sum * > MD5 && ls -la && cat MD5); [ $bad = 0 ] && echo "COLLECT ok" || echo "COLLECT BAD"
