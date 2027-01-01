#!/bin/bash
# Needs an arm64 host and a finished build. Runs the release image's first-boot scripts and every mode switch in a chroot with its own
# mount/pid/network namespace (no host /sys, /dev or network), then print the resulting settings.
W=${WORK:-$(cd "$(dirname "$0")/.." && pwd)/work}; R=$W/chk/root; S=$W/chk/sim; sudo rm -rf $S; sudo cp -a $R $S
cat > /tmp/insim.sh <<'I'
export PATH=/usr/sbin:/usr/bin:/sbin:/bin; rm -f /var 2>/dev/null; ln -sfn /tmp /var; mkdir -p /tmp/sysinfo /tmp/lock /tmp/run /tmp/log /tmp/state
echo airtel,aap321nk > /tmp/sysinfo/board_name; echo "Airtel AAP321NK" > /tmp/sysinfo/model
# nothing here may start services: record the calls instead
mkdir -p /stub; for c in ubus wifi reboot ifup ifdown sysctl brctl logger ubiattach fw_setenv mtd sleep; do printf '#!/bin/sh\nexit 0\n' > /stub/$c; chmod +x /stub/$c; done; export PATH=/stub:$PATH
cat > /etc/board.json <<'J'
{"model":{"id":"airtel,aap321nk","name":"Airtel AAP321NK"},"network":{"lan":{"ports":["lan1","lan2"],"protocol":"static"},"wan":{"device":"wan","protocol":"dhcp"}}}
J
[ -e /etc/config/network ] && [ -e /etc/config/system ] || /bin/config_generate >/dev/null 2>&1
for f in /etc/uci-defaults/*; do ( cd /etc/uci-defaults && . ./${f##*/} ) >/tmp/o 2>&1; r=$?; [ $r = 0 ] || { echo "rc=$r ${f##*/}: $(tail -1 /tmp/o)"; }; done
st() { echo "$1: mode=$(uci -q get maxnet_mesh.local.mode) flow=$(uci -q get firewall.@defaults[0].flow_offloading)/$(uci -q get firewall.@defaults[0].flow_offloading_hw) lan=$(uci -q get network.lan.proto)/$(uci -q get network.lan.ipaddr) dhcp_ignore=$(uci -q get dhcp.lan.ignore) wan_disabled=$(uci -q get network.wan.disabled) ports=$(uci -q get network.@device[0].ports)"; }
st firstboot; echo "poe=$(uci -q get poe.wan.enabled) ssh=$(uci -q get dropbear.main.enable)/$(uci -q get dropbear.main.DirectInterface) rootpw=$(grep ^root: /etc/shadow | cut -d: -f2 | wc -c) gov=$(cat /etc/maxnet_kernel_tuning.json)"
ls -ld /etc/dropbear | cut -c1-10; ls /etc/rc.d | grep -E "handoff|poe|nss|tailscale|dropbear|ota" | tr '\n' ' '; echo
for m in mesh_node router ap router wisp router repeater router; do timeout 60 sh /usr/lib/maxnet/operation_mode.sh $m dhcp >/tmp/o 2>&1; echo -n "rc=$? "; st $m; done
I
sudo cp /tmp/insim.sh $S/insim.sh
sudo timeout 280 unshare -m -p -n -f sh -c "mount -t proc proc $S/proc; mount -t tmpfs t $S/tmp; mount -t tmpfs t $S/dev; mknod -m666 $S/dev/null c 1 3; mknod -m666 $S/dev/urandom c 1 9; ip link set lo up; exec chroot $S /bin/sh /insim.sh"
