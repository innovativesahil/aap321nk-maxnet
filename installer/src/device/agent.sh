#!/bin/sh
# Router side of the installer. Runs on stock (busybox, no setsid/timeout/nohup) and, for the
# m_* commands, on MaxNet. Prints key=value lines; the last line is always result=ok or result=fail.
PATH=/usr/sbin:/usr/bin:/sbin:/bin; export PATH
W=/tmp/maxnet-installer; C=/configs; BS=131072
B='# maxnet-installer begin'; E='# maxnet-installer end'
TGZ=$C/sysupgrade.tgz
die() { echo "error=$*"; echo "result=fail"; exit 1; }
md5() { md5sum "$1" 2>/dev/null | cut -c1-32; }
num() { tr -dc 0-9 < "$1" 2>/dev/null; }
up() { cut -d. -f1 /proc/uptime; }
flag() { [ -e "$C/$1" ] && echo 1 || echo 0; }
bootargs() { fw_printenv bootargs 2>/dev/null | sed -n 's/^bootargs=//p'; }
env_rest() { fw_printenv 2>/dev/null | grep -v '^bootargs=' | sort | md5sum | cut -c1-32; }
# A damaged environment makes fw_printenv show built-in defaults. Writing then would save those.
env_ok() {
	fw_printenv > $W/env 2> $W/env.err || return 1
	grep -qiE 'warning|crc|cannot|error' $W/env.err && return 1
	grep -q '^bootargs=.' $W/env && grep -q '^bootcmd=.' $W/env && grep -q '^ethaddr=.' $W/env
}
job() { # idle | running; a job survives a lost connection
	p=$(cat $W/job.pid 2>/dev/null); [ -n "$p" ] && kill -0 "$p" 2>/dev/null && { echo running; return; }; echo idle
}
kitdir() { [ -d $C/iduhandoff ] && echo $C/iduhandoff || echo /opt/iduhandoff; }
hooks() {
	if grep -qF "$B" /etc/init.d/opid_op 2>/dev/null && grep -qF "$B" /etc/rc.local 2>/dev/null; then echo ours
	elif grep -q iduhandoff /etc/rc.local 2>/dev/null && [ -f $C/rootkeep.sh ]; then echo kit
	else echo none; fi
}
# Which flash slot does stock run from? Only one of the two may be attached, and it must hold stock.
slots() {
	ACTIVE=; n=0
	for u in /sys/class/ubi/ubi[0-9]*; do
		[ -r $u/mtd_num ] || continue
		m=$(cat $u/mtd_num); case $m in 18|19) ;; *) continue ;; esac
		n=$((n+1)); cat /sys/class/ubi/${u##*/}_*/name 2>/dev/null | grep -qx ubi_rootfs && ACTIVE=$m
	done
	[ $n = 1 ] || ACTIVE=
}
guard() { # guard <slot>: everything that must hold before the slot is written
	[ "$(id -u)" = 0 ] || die "not root"
	case $1 in 18|19) ;; *) die "slot $1 is not allowed" ;; esac
	slots; [ -n "$ACTIVE" ] || die "cannot tell which slot stock runs from"
	[ "$ACTIVE" != "$1" ] || die "stock runs from mtd$1"
	grep -q "^mtd$1: 06400000 00020000 \"rootfs" /proc/mtd || die "mtd$1 is not a system slot"
	[ -e $C/handoff.off ] || die "automatic start is not off"
	[ "$(job)" = idle ] || die "another job is running"
}

facts() {
	echo "uid=$(id -u)"; echo "machine=$(uname -m)"; echo "kernel=$(uname -r)"; echo "uptime=$(up)"
	echo "firmware=$(sed -n 's/^SOFTWAREVERSION=//p' /etc/buildinfo 2>/dev/null)"
	echo "class=$(sed -n 's/^PRODUCTCLASS=//p' /etc/buildinfo 2>/dev/null | head -1)"
	echo "model=$(grep -c AAP321NK /dev/mtd11 2>/dev/null)"
	sed -n 's/^mtd\([0-9]*\): \([0-9a-f]*\) \([0-9a-f]*\) "\(.*\)"$/mtd\1=\2 \3 \4/p' /proc/mtd
	slots; echo "active=$ACTIVE"; echo "attached=$n"
	for d in $C /opt; do
		awk -v d=$d '$2==d && $3=="ubifs" && $4 ~ /^rw/ {print "mounted_" substr(d,2) "=1"; exit}' /proc/mounts
		df -k $d 2>/dev/null | awk -v d=$d 'END{print "free_" substr(d,2) "=" $(NF-2)}'
	done
	df -k /tmp | awk 'END{print "free_tmp=" $(NF-2)}'
	echo "free_mem=$(awk '/^MemAvailable/{print $2}' /proc/meminfo)"
	miss=; for t in dd tail head cut md5sum mkfifo tee tar awk sed cmp ubiformat fw_printenv fw_setenv devmem crontab; do
		command -v $t >/dev/null 2>&1 || miss="$miss $t"; done; echo "missing=$miss"
	if env_ok; then echo "env=ok"; else echo "env=bad"; fi
	echo "bootargs=$(bootargs)"; echo "mac=$(sed -n 's/^ethaddr=//p' $W/env | tr 'A-F' 'a-f')"
	echo "off=$(flag handoff.off)"; echo "once=$(flag handoff.once)"; echo "fired=$(flag handoff.fired)"
	a=$(num $C/handoff.ack); s=$(num $C/handoff.ack_seen); echo "ack=${a:-0}"; echo "seen=${s:-0}"
	echo "writing=$(cat $C/maxnet-installer.writing 2>/dev/null)"; echo "job=$(job)"
	echo "hooks=$(hooks)"; k=$(kitdir); echo "kitdir=$k"; echo "id=$(cat $C/maxnet-installer.id 2>/dev/null)"
	for f in owrt_Image owrt_mem.dtb desc_blob.bin pty_owrt2.ko idu_tool handoff.sh; do echo "kit_$f=$(md5 $k/$f)"; done
	echo "bad18=$(cat /sys/class/mtd/mtd18/bad_blocks 2>/dev/null)"; echo "bad19=$(cat /sys/class/mtd/mtd19/bad_blocks 2>/dev/null)"
}

# The partition itself goes to stdout, so its checksum and exit code are left in files for readsum.
read_part() { # read_part <n> [noerror]
	rm -f $W/r.fifo $W/r.md5 $W/r.rc; mkfifo $W/r.fifo
	md5sum < $W/r.fifo > $W/r.md5 & p=$!
	{ dd if=/dev/mtd$1 bs=$BS ${2:+conv=noerror,sync} 2>$W/r.err; echo $? > $W/r.rc; } | tee $W/r.fifo
	wait $p; rm -f $W/r.fifo; exit 0
}

block() { dd if=/dev/mtd$1 bs=$BS skip=$2 count=1 2>/dev/null | tail -c +2049 | md5sum | cut -c1-32; }
# Compares the slot with the image, block by block. The first 2048 bytes are skipped: ubiformat
# keeps each block's own erase counter there. Blocks marked bad are stepped over, as ubiformat does.
compare() { # compare <slot>
	i=0; d=0; same=0; bad=$(num /sys/class/mtd/mtd$1/bad_blocks); bad=${bad:-0}
	while read -r want; do
		got=$(block $1 $d)
		while [ "$got" != "$want" ] && [ $bad -gt 0 ]; do
			nxt=$(block $1 $((d+1))); [ "$nxt" = "$want" ] || break
			d=$((d+1)); bad=$((bad-1)); got=$nxt
		done
		[ "$got" = "$want" ] && same=$((same+1))
		i=$((i+1)); d=$((d+1)); echo "$i $same" > $W/job.step.new; mv $W/job.step.new $W/job.step
		# clearly something else: no need to read on
		[ $i = 40 ] && [ $same -lt 10 ] && break
	done < $W/blocks.md5
	echo "blocks=$i" > $W/job.out; echo "same=$same" >> $W/job.out
}
start_job() { # start_job <name> <args>: detached without setsid or nohup
	[ "$(job)" = idle ] || die "another job is running"
	rm -f $W/job.*; echo "$1" > $W/job.name
	( trap '' HUP; exec sh $W/agent.sh _job "$@" ) </dev/null >/dev/null 2>&1 &
	echo $! > $W/job.pid
}
run_job() {
	case $1 in
	write) ubiformat /dev/mtd$2 -y -f $W/factory.ubi > $W/job.log 2>&1; echo "ubiformat=$?" > $W/job.out; sync ;;
	compare) compare $2 ;;
	esac
	echo done > $W/job.done
}
job_status() {
	echo "job=$(job)"; echo "name=$(cat $W/job.name 2>/dev/null)"; [ -e $W/job.done ] && echo "done=1"
	[ -e $W/job.step ] && echo "step=$(cat $W/job.step)"
	[ -e $W/job.log ] && tr '\r' '\n' < $W/job.log | grep -E 'eraseblock.*%' | tail -1 | \
		sed -n 's/.*: *\([a-z]*\)ing eraseblock \([0-9]*\).*-- *\([0-9]*\) *%.*/phase=\1\npercent=\3/p'
	[ -e $W/job.done ] && cat $W/job.out
}

put() { # put <file> <dir>: replace only if different, and check the result
	want=$(md5 $W/kit/$1); [ -n "$want" ] || die "$1 was not uploaded"
	[ "$(md5 $2/$1)" = "$want" ] && { echo "same=$1"; return; }
	need=$(( $(wc -c < $W/kit/$1) / 1024 + 1024 )); free=$(df -k $2 | awk 'END{print $(NF-2)}')
	if [ "$free" -gt "$need" ]; then
		cp $W/kit/$1 $2/$1.new && sync && [ "$(md5 $2/$1.new)" = "$want" ] && mv $2/$1.new $2/$1
	else	# not enough room for two copies; automatic start is off, so a half copy is harmless
		rm -f $2/$1.new; cp $W/kit/$1 $2/$1
	fi
	chmod 755 $2/$1; sync
	[ "$(md5 $2/$1)" = "$want" ] || die "$1 could not be stored in $2"
	echo "stored=$1"
}
install_kit() {
	[ -e $C/handoff.off ] || die "automatic start is not off"
	k=$(kitdir); [ -d $k ] || { mkdir -p $k; : > $k/.maxnet-installer; }
	for f in owrt_Image owrt_mem.dtb desc_blob.bin pty_owrt2.ko idu_tool handoff.sh; do put $f $k; done
	# the kit's own startup files call the copy in /opt
	[ $k != /opt/iduhandoff ] && [ -d /opt/iduhandoff ] && put handoff.sh /opt/iduhandoff
	[ -s $C/maxnet-installer.id ] || { head -c 64 /dev/urandom | md5sum | cut -c1-32 > $C/maxnet-installer.id; }
	sync; echo "id=$(cat $C/maxnet-installer.id)"
}

strip_block() { sed "/^$B\$/,/^$E\$/d" "$1"; }
add_block() { # add_block <file> <text file>: directly under the #! line, or on top without one
	[ -f $1 ] || return 1
	strip_block $1 > $W/h.base; { if head -1 $W/h.base | grep -q '^#!'; then head -1 $W/h.base; cat $2; tail -n +2 $W/h.base
	else cat $2 $W/h.base; fi; } > $W/h.new
	cmp -s $W/h.new $1 || cat $W/h.new > $1
}
install_hooks() {
	[ -e $C/handoff.off ] || die "automatic start is not off"
	cp $W/kit/maxnet-keep.sh $C/maxnet-keep.sh.new && mv $C/maxnet-keep.sh.new $C/maxnet-keep.sh || die "keeper not stored"
	[ "$(md5 $C/maxnet-keep.sh)" = "$(md5 $W/kit/maxnet-keep.sh)" ] || die "keeper differs"
	[ -s $W/kit/key.pub ] && cat $W/kit/key.pub > $C/maxnet-key.pub
	[ "$(hooks)" = kit ] && echo "hooks_kept=kit"
	if [ "$(hooks)" != kit ]; then
		cat > $W/b.opid <<-EOT
			$B
			if [ "\$action" = boot ] && { [ ! -e /configs/handoff.off ] || [ -e /configs/handoff.once ]; }; then
			  : > /tmp/maxnet.handoff
			  ( i=0; while [ ! -d /sys/ssdk ] && [ \$i -lt 160 ]; do sleep 0.5; i=\$((i+1)); done; sleep 1
			    for k in /configs/iduhandoff /opt/iduhandoff; do [ -x \$k/handoff.sh ] && exec sh \$k/handoff.sh; done ) &
			fi
			$E
		EOT
		# Stock's Wi-Fi start is skipped only on a start that hands over; otherwise stock keeps its Wi-Fi.
		cat > $W/b.wifi <<-EOT
			$B
			[ -e /tmp/maxnet.handoff ] && exit 0
			$E
		EOT
		cat > $W/b.rc <<-EOT
			$B
			[ -f /configs/maxnet-keep.sh ] && sh /configs/maxnet-keep.sh &
			for k in /configs/iduhandoff /opt/iduhandoff; do [ -x \$k/handoff.sh ] && { sh \$k/handoff.sh & break; }; done
			$E
		EOT
		add_block /etc/init.d/opid_op $W/b.opid || die "stock has no /etc/init.d/opid_op"
		[ -f /etc/rc.local ] || echo 'exit 0' > /etc/rc.local
		add_block /etc/rc.local $W/b.rc
		for f in $(sh $C/maxnet-keep.sh wifi); do add_block /etc/init.d/$f $W/b.wifi; done
		for f in /etc/init.d/opid_op /etc/rc.local; do sh -n $f || die "$f is damaged"; done
	fi
	sh $C/maxnet-keep.sh || die "keeper failed"
	tar tzf $TGZ > $W/tgz.list 2>/dev/null || die "startup archive is not readable"
	grep -qx etc/rc.local $W/tgz.list || die "startup archive is incomplete"
	rm -rf $W/x; mkdir -p $W/x; tar xzf $TGZ -C $W/x || die "startup archive cannot be unpacked"
	for f in $(cat $W/tgz.list); do [ -f /$f ] && { cmp -s /$f $W/x/$f || die "startup archive differs in $f"; }; done
	rm -rf $W/x; cp $TGZ $TGZ.good; sync
}
set_env() {
	env_ok || die "the boot settings cannot be read safely"
	cur=$(bootargs); [ -s $C/bootargs.orig ] || { echo "$cur" > $C/bootargs.orig; sync; }
	[ -s $C/bootargs.orig ] || die "the original boot settings could not be saved"
	case " $cur " in *" maxcpus=1 "*) echo "env=same"; return ;; esac
	r=$(env_rest); fw_setenv bootargs "$cur maxcpus=1" || die "fw_setenv failed"; sync
	env_ok && [ "$(bootargs)" = "$cur maxcpus=1" ] && [ "$(env_rest)" = "$r" ] || die "boot settings differ after writing"
	echo "env=changed"
}
once() { # one start of MaxNet; handoff.off stays, so the start after it is stock again
	guard "$1"; [ -s "$C/maxnet-installer.writing" ] && die "the slot is not completely written"
	case " $(bootargs) " in *" maxcpus=1 "*) ;; *) die "boot settings are not ready" ;; esac
	rm -f $C/handoff.fired; : > $C/handoff.once; sync; [ -e $C/handoff.off ] && [ -e $C/handoff.once ] || die "could not prepare the trial"
}
arm() {
	a=$(num $C/handoff.ack); s=$(num $C/handoff.ack_seen)
	[ "${a:-0}" -gt "${s:-0}" ] || die "no successful start of MaxNet is on record"
	rm -f $C/handoff.once $C/handoff.off; sync; [ ! -e $C/handoff.off ] || die "could not turn automatic start on"
}
uninstall() {
	: > $C/handoff.off; sync; rm -f $C/handoff.once $C/handoff.fired
	h=$(hooks); [ "$h" = kit ] && die "this router uses the original boot kit; use its stock/uninstall.sh"
	if [ -s $C/bootargs.orig ]; then
		env_ok || die "the boot settings cannot be read safely"
		o=$(cat $C/bootargs.orig); r=$(env_rest)
		if [ "$(bootargs)" != "$o" ]; then
			fw_setenv bootargs "$o"; sync
			env_ok && [ "$(bootargs)" = "$o" ] && [ "$(env_rest)" = "$r" ] || die "boot settings differ after writing"
		fi
		echo "env=restored"
	fi
	for f in rc.local init.d/opid_op $([ -f $C/maxnet-keep.sh ] && for w in $(sh $C/maxnet-keep.sh wifi); do echo init.d/$w; done); do
		grep -qF "$B" /etc/$f 2>/dev/null && { strip_block /etc/$f > $W/h.new; cat $W/h.new > /etc/$f; }
	done
	[ -f $C/maxnet-keep.sh ] && { sh $C/maxnet-keep.sh remove || die "startup archive not cleaned"; }
	[ -e /opt/iduhandoff/.maxnet-installer ] && rm -rf /opt/iduhandoff
	rm -f $C/maxnet-keep.sh $C/maxnet-keep.list $C/maxnet-key.pub $C/maxnet-installer.id $C/maxnet-installer.writing $C/bootargs.orig $TGZ.good
	sync
}

# ---- MaxNet side ----
m_cfg() { # mount stock's settings volume, or find it mounted
	M=$(awk -F'"' '$2=="cfg"{sub("mtd","",$1); sub(":.*","",$1); print $1; exit}' /proc/mtd); [ -n "$M" ] || die "no cfg partition"
	D=; for u in /sys/class/ubi/ubi[0-9]*; do [ "$(cat $u/mtd_num 2>/dev/null)" = "$M" ] && D=${u##*/ubi}; done
	OWN=0; [ -n "$D" ] || { D=$(ubiattach -m $M 2>/dev/null | sed -n 's/.*UBI device number \([0-9]*\).*/\1/p'); OWN=1; }
	[ -n "$D" ] || die "the settings volume cannot be attached"
	C=$W/cfg; mkdir -p $C; mount -t ubifs ubi${D}:cfg $C 2>/dev/null || mount -t ubifs ubi${D}_0 $C 2>/dev/null || { [ $OWN = 1 ] && ubidetach -d $D; die "the settings volume cannot be mounted"; }
	trap 'sync; umount $C; [ $OWN = 1 ] && ubidetach -d $D' EXIT
}
m_facts() {
	echo "uid=$(id -u)"; echo "machine=$(uname -m)"; echo "uptime=$(up)"
	echo "version=$(sed -n 's/^TAG=//p' /etc/maxnet_version 2>/dev/null)"; echo "stamp=$(sed -n 's/^BUILD_TIMESTAMP=//p' /etc/maxnet_version 2>/dev/null)"
	echo "slot=$(cat /sys/class/ubi/ubi0/mtd_num 2>/dev/null)"
	echo "radios=$(ls -d /sys/class/ieee80211/phy* 2>/dev/null | grep -c .)"; echo "onair=$(iw dev 2>/dev/null | grep -c 'channel ')"
	echo "wifi_off=$(uci -q show wireless | grep -c "radio[0-9]*\.disabled='1'")"
	dmesg | grep -q 'handoff-ack: ' && echo "ackdone=1"
	[ "$1" = cfg ] || return 0
	m_cfg; a=$(num $C/handoff.ack); s=$(num $C/handoff.ack_seen); echo "ack=${a:-0}"; echo "seen=${s:-0}"
	echo "off=$(flag handoff.off)"; echo "id=$(cat $C/maxnet-installer.id 2>/dev/null)"
}

mkdir -p $W; chmod 700 $W; c=$1; [ $# -gt 0 ] && shift
case $c in
	_job) run_job "$@"; exit 0 ;;
	read) read_part "$@" ;;
	readsum) echo "md5=$(cut -c1-32 $W/r.md5)"; echo "rc=$(cat $W/r.rc)" ;;
	facts) facts ;;
	hash) echo "md5=$(md5 /dev/mtd$1)" ;;
	off) : > $C/handoff.off; rm -f $C/handoff.once; sync; [ -e $C/handoff.off ] || die "could not turn automatic start off" ;;
	sum) echo "md5=$(md5 $W/$1)" ;;
	compare) [ -s $W/blocks.md5 ] || die "no checksum list"; start_job compare "$1" ;;
	write) guard "$1"; [ -n "$2" ] && [ "$(md5 $W/factory.ubi)" = "$2" ] || die "the uploaded image is damaged"
		# a success recorded for the old content says nothing about the new one
		a=$(num $C/handoff.ack); echo "${a:-0}" > $C/handoff.ack_seen; rm -f $C/handoff.fired
		echo "$1" > $C/maxnet-installer.writing; sync; [ -s $C/maxnet-installer.writing ] || die "cannot write to /configs"
		start_job write "$1" ;;
	written) rm -f $C/maxnet-installer.writing $W/factory.ubi; sync ;;
	job) job_status ;;
	kit) install_kit ;;
	hooks) install_hooks ;;
	env) set_env ;;
	once) once "$1" ;;
	arm) arm ;;
	log) tail -n 15 $C/handoff.log 2>/dev/null | sed 's/^/log=/' ;;
	reboot) sync; ( sleep 2; reboot ) </dev/null >/dev/null 2>&1 & ;;
	uninstall) uninstall ;;
	cleanup) [ "$(job)" = idle ] && rm -rf $W ;;
	m_facts) m_facts "$1" ;;
	m_arm) m_cfg; [ "$(cat $C/maxnet-installer.id 2>/dev/null)" = "$1" ] || die "this is a different router"; arm ;;
	m_off) m_cfg; : > $C/handoff.off; sync; [ -e $C/handoff.off ] || die "could not turn automatic start off" ;;
	*) die "unknown command $c" ;;
esac
echo "result=ok"
