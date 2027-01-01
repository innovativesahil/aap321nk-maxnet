#!/usr/bin/env python3
"""MaxNet files/ edits needed when the NSS offload stack is in the image (permanent part).
usage: nss-edits.py <files dir>   Idempotent; every anchor must match exactly once.
fw4 software flow offload must stay off with NSS: flows it takes never reach ECM."""
import sys, pathlib
F = pathlib.Path(sys.argv[1]); MARK = "[NSS]"
def edit(rel, pairs):
    p = F/rel; s = p.read_bytes().decode("utf-8")
    if MARK in s: print("already", rel); return
    for a, b in pairs:
        assert s.count(a) == 1, (rel, s.count(a), a); s = s.replace(a, b)
    p.write_bytes(s.encode("utf-8")); print("edited", rel)
edit("etc/uci-defaults/99-maxnet-setup", [(
'if [ "$_op_mode_cur" = "repeater" ]; then\n\tuci set firewall.@defaults[0].flow_offloading="0"',
'# [NSS] flows taken by the fw4 flowtable never reach the NSS connection manager\nif [ "$_op_mode_cur" = "repeater" ] || [ -x /etc/init.d/qca-nss-ecm ]; then\n\tuci set firewall.@defaults[0].flow_offloading="0"')])
edit("usr/lib/maxnet/net_helpers.sh", [(
"    uci -q get firewall.@defaults[0] >/dev/null 2>&1 || return 0\n    cur_sw=",
"""    uci -q get firewall.@defaults[0] >/dev/null 2>&1 || return 0
    # [NSS] hardware offload replaces the fw4 flowtable in every mode; both together keep flows on the CPU
    if [ -x /etc/init.d/qca-nss-ecm ]; then
        uci -q delete maxnet_mesh.backup.flow_offloading 2>/dev/null || true
        uci -q delete maxnet_mesh.backup.flow_offloading_hw 2>/dev/null || true
        uci -q commit maxnet_mesh 2>/dev/null || true
        uci -q set firewall.@defaults[0].flow_offloading='0'
        uci -q set firewall.@defaults[0].flow_offloading_hw='0'
        uci -q commit firewall 2>/dev/null || true
        return 0
    fi
    cur_sw=""")])
edit("www/cgi-bin/network", [(
'    if [ "$OP_ROLE_FW" = "repeater" ]; then\n        case "$FLOW_OFF" in',
'    # [NSS] software offload would keep flows away from the hardware path\n    if [ "$OP_ROLE_FW" = "repeater" ] || [ -x /etc/init.d/qca-nss-ecm ]; then\n        case "$FLOW_OFF" in')])
edit("www/cgi-bin/device", [(
'        if [ "$FLOW_VAL" = "true" ] && [ "$OP_MODE_CUR" = "repeater" ]; then\n',
'''        if [ "$FLOW_VAL" = "true" ] && [ -x /etc/init.d/qca-nss-ecm ]; then # [NSS]
            uci -q set firewall.@defaults[0].flow_offloading='0'
            uci -q set firewall.@defaults[0].flow_offloading_hw='0'
            FW_MSG="Hardware (NSS) offload is active; software flow offloading stays disabled."
        elif [ "$FLOW_VAL" = "true" ] && [ "$OP_MODE_CUR" = "repeater" ]; then
''')])
