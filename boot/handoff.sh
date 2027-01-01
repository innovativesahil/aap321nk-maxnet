#!/bin/sh
# From aap321nk-handoff by AKoo7 (https://github.com/AKoo7/aap321nk-handoff), commit f319232, GPL-2.0.
# Changed for this port, 2026-12 to 2027-01.
#
# iduhandoff: cold-boot hand-off stock armv7 -> mainline arm64 OpenWrt (TZ monitor boot).
#
# Success is proven by mainline bumping /configs/handoff.ack (its own S00 script) so a failed
# hand-off (TZ hang -> watchdog reset) disarms instead of looping.
#
# Two traps this script exists to avoid:
#   * `dmesg | grep -i watchdog` is NOT a failure signal here - stock's normal boot logs
#     "procd: - watchdog -", so that check disarmed after every successful fire.
#   * `read -t N < /dev/console` never times out on this busybox (v1.35.0): it sleeps in the
#     tty read forever and the box would never fire again.  The key window therefore runs the
#     blocking read in a child and kills it when the window closes.
K=/configs/iduhandoff; [ -d "$K" ] || K=/opt/iduhandoff; [ -d "$K" ] || K=/tmp/o/iduhandoff
C=/configs;        [ -d "$C" ] || C=/tmp/c
LOG=$C/handoff.log
log() { echo "$(date "+%m-%d %H:%M:%S") $*" >> $LOG; }

log "hook v8 ran (K=$K C=$C)"
# One run at a time: stock starts this hook 2-3 times per boot, and waiting for its NSS core (below)
# makes a run long enough to overlap. A second run would stage over the first, or see handoff.fired
# without an ack and disarm. The lock is taken over only if its owner is gone.
L=/tmp/handoff.lock
if ! mkdir $L 2>/dev/null; then
	P=$(cat $L/pid 2>/dev/null)
	if [ -z "$P" ] || grep -q "${0##*/}" /proc/$P/cmdline 2>/dev/null; then log "another run is active - leaving it alone"; exit 0; fi
	log "lock of a dead run ($P) taken over"
fi
echo $$ > $L/pid; trap 'rm -rf $L' EXIT

# An image that uses the NSS core (its device tree has the node) needs stock's NSS firmware held in
# reset: mainline later switches the clocks off, which wedges a running core. Only once it has
# booted: its registers hang the bus while the clocks are off. Without it: no offload, still boots.
nss_hold() {
	grep -q 'qcom,nss-common' /tmp/owrt_mem.dtb || return 0
	i=0; while ! dmesg | grep -q "nss core 0 booted successfully" && [ $i -lt 20 ]; do sleep 1; i=$((i+1)); done
	if dmesg | grep -q "nss core 0 booted successfully"; then
		devmem 0x07a00004 32 1; log "NSS core held in reset ($(devmem 0x07a00004 32), waited ${i}s)"
	else
		log "NSS core not seen booting - firing without the reset"
	fi
}
[ -d "$K" ] || { log "kit not mounted - skipping"; exit 0; }
# handoff.once: hand over this one time although automatic start is off. handoff.off stays, so the
# start after this one is stock again, whatever happens. The marker goes first, so it cannot repeat.
if [ -e $C/handoff.off ]; then
	[ -e $C/handoff.once ] || { log "disarmed (flag)"; exit 0; }
	rm -f $C/handoff.once $C/handoff.fired; sync
	[ -e $C/handoff.once ] && { log "one-time start: marker cannot be deleted - staying in stock"; exit 0; }
	log "one-time start, automatic start stays off"
fi

ACK=$(tr -dc 0-9 < $C/handoff.ack 2>/dev/null); ACK=${ACK:-0}
SEEN=$(tr -dc 0-9 < $C/handoff.ack_seen 2>/dev/null); SEEN=${SEEN:-0}

if [ -e $C/handoff.fired ]; then
	if [ "$ACK" -gt "$SEEN" ]; then
		log "OK: last hand-off reached mainline (ack $ACK > seen $SEEN) - re-arming"
	else
		log "AUTO-DISARM: last hand-off never reached mainline (ack=$ACK seen=$SEEN)"
		echo "$ACK" > $C/handoff.ack_seen
		rm -f $C/handoff.fired
		touch $C/handoff.off; sync; exit 0
	fi
fi
echo "$ACK" > $C/handoff.ack_seen
rm -f $C/handoff.fired; sync

# ---- 4 s window ----
# Best-effort key check, NOT the documented escape: the vendor's console owner consumes all
# serial input, so with stock fully up another reader sees nothing (measured: dd/read/cat all
# get 0 bytes while the tty still echoes).  It does work when the console is free (early boot,
# failsafe).  The real escapes are `touch /configs/handoff.off` and the U-Boot prompt.
# The window is a plain `sleep` with killer children, because `read -t` never returns on this
# busybox and this unit has no /dev/input (so `idu_tool btn` answers instantly).
KEY=$C/.hokey; BKEY=$C/.hokeybtn
rm -f $KEY $BKEY
( if read -n 1 _k < /dev/console 2>/dev/null; then : > $KEY; fi ) &
RP=$!
( $K/idu_tool btn 4 >/dev/null 2>&1; [ $? = 1 ] && : > $BKEY ) &
BP=$!
echo "iduhandoff: handing off to mainline in 2s (disarm: touch /configs/handoff.off)" > /dev/console
sleep 2
kill -9 $RP $BP 2>/dev/null
if [ -f $KEY ] || [ -f $BKEY ]; then
	log "AUTO-DISARM: key pressed (console=$([ -f $KEY ] && echo yes || echo no) button=$([ -f $BKEY ] && echo yes || echo no))"
	rm -f $KEY $BKEY; touch $C/handoff.off; sync; exit 0
fi
rm -f $KEY $BKEY

# ---- one-time trial ----
# The marker is deleted BEFORE anything else, so every later start is the normal kit again.
# Any problem here falls through to the normal kit.
TRIAL=
if [ -e $C/trial.once ]; then
	rm -f $C/trial.once; sync
	M=/tmp/trialvol; mkdir -p $M
	N=$(sed -n 's/^mtd\([0-9]*\):.*"user_data"$/\1/p' /proc/mtd | head -1)
	# stock has normally attached the volume already (its UBI volume then shows up as a 2nd mtd)
	U=; for u in /sys/class/ubi/ubi[0-9]*; do [ "$(cat $u/mtd_num 2>/dev/null)" = "$N" ] && U=${u##*/ubi}; done
	[ -n "$U" ] || U=$(ubiattach -m "$N" 2>/dev/null | sed -n 's/.*UBI device number \([0-9]*\).*/\1/p')
	if [ -e $C/trial.once ]; then
		log "trial: marker cannot be deleted - normal start"
	elif [ -n "$U" ] && { mount -t ubifs -o ro ubi${U}_0 $M 2>/dev/null || mount -t ubifs ubi${U}_0 $M 2>/dev/null || \
		{ M=$(awk -v u="$U" '$3 == "ubifs" && $1 ~ ("ubi" u "[:_]") { print $2; exit }' /proc/mounts); [ -n "$M" ]; }; } && ( cd $M/nsstest && md5sum -c MD5 >/dev/null 2>&1 ); then
		for f in owrt_Image owrt_mem.dtb desc_blob.bin pty_owrt2.ko; do rm -f /tmp/$f; ln -s $M/nsstest/$f /tmp/$f; done
		TRIAL=$(md5sum < /tmp/owrt_Image | cut -d' ' -f1); TN=$(wc -c < /tmp/owrt_Image)
		log "trial: starting the test image once ($TN bytes)"
	else
		log "trial: files not usable (mtd=$N ubi=$U) - normal start"
	fi
fi

# ---- fire ----
for f in owrt_Image owrt_mem.dtb desc_blob.bin pty_owrt2.ko; do [ -e /tmp/$f ] || ln -sf $K/$f /tmp/$f; done
# Park the secondaries - but ONLY if one is actually running.  A core the 32-bit kernel
# CPU_OFFs can never be revived by mainline's AArch64 PSCI (you get SMP=1), while a core left
# *running* across the switch executes garbage, so an online core must be parked.  With
# maxcpus=1 in the bootargs (what stock/install.sh sets) none of them ever runs: they stay in
# reset and mainline brings both up.
if [ "$(cat /sys/devices/system/cpu/online 2>/dev/null)" != "0" ]; then
	log "secondaries online - parking them (mainline will come up with one core)"
	for c in 1 2 3; do echo 0 > /sys/devices/system/cpu/cpu$c/online 2>/dev/null; done
	i=0; while [ "$(cat /sys/devices/system/cpu/online 2>/dev/null)" != "0" ] && [ $i -lt 24 ]; do sleep 0.5; i=$((i+1)); done
else
	log "secondaries already in reset (maxcpus=1) - leaving them"
fi
log "online cpus: $(cat /sys/devices/system/cpu/online)"; sleep 0.5
# PERSISTENCE: an early (pre-cron) fire preempts rootkeep's periodic tgz rebuild, and S00
# restore_configs has already consumed (extracted+deleted) the tgz this boot - so unless we
# regenerate it now, with the live qca-ssdk shadow in it, the NEXT boot restores nothing and
# the whole hand-off evaporates (observed: fires once, then stock boots plain forever after).
if [ ! -e /configs/sysupgrade.tgz ] && { [ -x /configs/rootkeep.sh ] || [ -f /configs/maxnet-keep.sh ]; }; then
	log "rebuilding tgz before fire (early fire preempts the keeper)"
	for r in rootkeep.sh maxnet-keep.sh; do [ -f /configs/$r ] && sh /configs/$r >/dev/null 2>&1; done
	tar tzf /configs/sysupgrade.tgz >/dev/null 2>&1 && log "tgz rebuilt OK: $(tar tzf /configs/sysupgrade.tgz | grep -c .) files" || {
		log "tgz rebuild FAILED - restoring .good fallback (reverts to 81s hand-off)"
		[ -e /configs/sysupgrade.tgz.good ] && cp -f /configs/sysupgrade.tgz.good /configs/sysupgrade.tgz
	}
fi
sync; echo 3 > /proc/sys/vm/drop_caches
# NORMAL RE-ARM: safety is the ack protocol above + mainline's DELAYED ack (handoff-ack bumps
# /configs/handoff.ack only after mainline survives ~20s). So a jump that boots-then-crashes
# (<20s) never bumps -> next boot ack==seen -> auto-disarm, no re-fire loop. A stable mainline
# bumps -> ack>seen -> re-arm -> hands off every cold boot. (Single-shot test disarm removed.)
if [ -n "$TRIAL" ]; then
	# no handoff.fired: the test image does not ack, and that must not disarm the next start
	log "trial: firing (uptime=$(cut -d. -f1 /proc/uptime)s)"; sync; sync
	cp $K/idu_tool /tmp/idu_tool.t; cd /tmp
	nss_hold
	./idu_tool.t stage && ./idu_tool.t verify && \
	[ "$(dd if=/dev/mem bs=4096 skip=278528 count=$(( (TN + 4095) / 4096 )) 2>/dev/null | head -c $TN | md5sum | cut -d' ' -f1)" = "$TRIAL" ] && ./idu_tool.t fire
	log "trial: did not start (rc=$?) - rebooting to the normal kit"; sync
	reboot; sleep 20; echo b > /proc/sysrq-trigger; exit 0
fi
nss_hold
touch $C/handoff.fired; sync
log "firing (uptime=$(cut -d. -f1 /proc/uptime)s)"; sync; sync
cd $K && ./idu_tool stage && ./idu_tool verify && ./idu_tool fire
log "fire returned rc=$? (stock continues)"
rm -f $C/handoff.fired
exit 0
