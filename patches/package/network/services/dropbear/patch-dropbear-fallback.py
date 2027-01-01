#!/usr/bin/env python3
"""Keep SSH available while "lan" has no address (mesh/AP mode on the fallback address).

The init script binds dropbear to the bridge behind "lan", but refuses to start - and stops a running
one, killing its sessions - when "lan" has no address. The bridge itself is enough. Also react to
MaxNet's fallback interface "lan_failsafe". Usage: patch-dropbear-fallback.py <path to dropbear.init>
"""
import sys
p = sys.argv[1]
s = open(p, encoding="utf-8", newline="").read()
MARK = "# MaxNet: no address on"
EDITS = [
    ("""		if network_is_up "${iface}" ; then break ; fi
""", """		if network_is_up "${iface}" ; then break ; fi
		# MaxNet: no address on "${iface}" (fallback address in use) - its bridge is enough
		network_get_physdev ndev "${iface}"
		[ -n "${ndev}" ] && [ -d "/sys/class/net/${ndev}" ] && break
		ndev=
"""),
    ("""		network_get_device ndev "${iface}"
""", """		[ -n "${ndev}" ] || network_get_device ndev "${iface}"
"""),
    ("""	interfaces="${interfaces} ${iface}"
""", """	interfaces="${interfaces} ${iface}"
	[ "${iface}" = lan ] && interfaces="${interfaces} lan_failsafe"
"""),
]
if MARK in s:
    print("dropbear.init: already patched"); sys.exit(0)
for old, new in EDITS:
    if s.count(old) != 1:
        sys.exit(f"ERROR dropbear.init: expected 1 anchor, found {s.count(old)}: {old.strip()[:50]}")
    s = s.replace(old, new)
open(p, "w", encoding="utf-8", newline="").write(s)
print("dropbear.init: SSH stays up without an address on lan")
