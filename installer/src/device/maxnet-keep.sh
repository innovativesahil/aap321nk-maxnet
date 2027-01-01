#!/bin/sh
# Keeps the hand-off to MaxNet across restarts of stock. Runs every minute from cron and at startup.
# Stock unpacks /configs/sysupgrade.tgz over / at each start and then deletes it, so it has to be
# made again. It sets no password: login uses the key in maxnet-key.pub, from the LAN side only.
PATH=/usr/sbin:/usr/bin:/sbin:/bin; C=/configs; TGZ=$C/sysupgrade.tgz; LIST=$C/maxnet-keep.list
LINE='* * * * * sh /configs/maxnet-keep.sh'
WIFI="qcawifi-config-cmd qca-hostapd qca-wpa-supplicant cnss_diag"
[ "$1" = wifi ] && { echo "$WIFI"; exit 0; }
L=/tmp/maxnet-keep.lock
i=0; while ! mkdir $L 2>/dev/null; do
	p=$(cat $L/pid 2>/dev/null); [ -n "$p" ] && ! kill -0 $p 2>/dev/null && { rm -rf $L; continue; }
	i=$((i+1)); [ $i -gt 10 ] && { rm -rf $L; continue; }; sleep 1
done
echo $$ > $L/pid; trap 'rm -rf $L' EXIT

pack() { # pack <files>: build beside the old archive, check it, then swap
	rm -f $TGZ.mx; [ -n "$*" ] || { rm -f $TGZ; sync; return 0; }
	( cd / && tar czf $TGZ.mx "$@" ) 2>/dev/null && tar tzf $TGZ.mx >/dev/null 2>&1 || { rm -f $TGZ.mx; return 1; }
	sync; mv $TGZ.mx $TGZ; sync
}
OURS="etc/rc.local etc/crontabs/root etc/init.d/opid_op"; for f in $WIFI; do OURS="$OURS etc/init.d/$f"; done
have=$(tar tzf $TGZ 2>/dev/null)

if [ "$1" = remove ]; then
	sed -i '/maxnet-keep\.sh/d' /etc/crontabs/root 2>/dev/null
	keep=; for f in $(printf '%s\n' $have $(cat $LIST 2>/dev/null) | sort -u); do
		[ -f /$f ] || continue
		case " $OURS " in *" $f "*) [ -s /$f ] || continue; cmp -s /$f /rom/$f && continue ;; esac
		case $f in etc/init.d/opid_op|etc/init.d/qca*|etc/init.d/cnss_diag) [ -e /rom/$f ] || continue ;; esac
		keep="$keep $f"
	done
	pack $keep; exit $?
fi

if [ -s $C/maxnet-key.pub ]; then
	k=$(cat $C/maxnet-key.pub)
	for d in /etc/dropbear /root/.ssh; do
		mkdir -p $d; grep -qF "$k" $d/authorized_keys 2>/dev/null || echo "$k" >> $d/authorized_keys
		chmod 700 $d; chmod 600 $d/authorized_keys
	done
	[ -x /bin/ash ] && grep -q '^root:x:0:0:.*:/bin/ash$' /etc/passwd 2>/dev/null || sed -i 's|^root:x:0:0:.*|root:x:0:0:root:/root:/bin/ash|' /etc/passwd 2>/dev/null
	iptables -C INPUT -i br-lan -p tcp --dport 22 -j ACCEPT 2>/dev/null || iptables -I INPUT 1 -i br-lan -p tcp --dport 22 -j ACCEPT 2>/dev/null
	pidof dropbear >/dev/null 2>&1 || dropbear -p 22 2>/dev/null
fi
mkdir -p /etc/crontabs
grep -qF "$LINE" /etc/crontabs/root 2>/dev/null || { echo "$LINE" >> /etc/crontabs/root; /etc/init.d/cron restart >/dev/null 2>&1; }

# Keep whatever else was in the archive, for example from another keeper.
want=; for f in $(printf '%s\n' $OURS $have $(cat $LIST 2>/dev/null) | sort -u); do [ -f /$f ] && want="$want $f"; done
new=0; for f in $want; do echo "$have" | grep -qx "$f" || new=1; done
if [ $new = 0 ]; then	# same names: same content too?
	X=/tmp/maxnet-keep.x; rm -rf $X; mkdir -p $X; tar xzf $TGZ -C $X 2>/dev/null || new=1
	for f in $want; do cmp -s /$f $X/$f || new=1; done; rm -rf $X
fi
[ $new = 0 ] && exit 0
pack $want || exit 1
printf '%s\n' $want > $LIST; sync
