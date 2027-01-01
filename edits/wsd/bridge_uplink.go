package main

import (
	"os"
	"strings"
)

// A mesh node or access point reaches the internet through br-lan, which the WAN
// detection skips on purpose. Count that default route as the uplink in those modes.
func bridgeUplinkUp(mode, routes string) bool {
	switch mode {
	case "mesh_node", "ap", "bridge":
	default:
		return false
	}
	for _, line := range strings.Split(routes, "\n") {
		f := strings.Fields(line)
		if len(f) >= 8 && f[0] == "br-lan" {
			f[0] = "uplink"
			if isDefaultIPv4Route(f) {
				return true
			}
		}
	}
	return false
}

func hasBridgeUplink() bool {
	b, err := os.ReadFile("/proc/net/route")
	return err == nil && bridgeUplinkUp(normalizeOperationMode(uciGet("maxnet_mesh.local.mode")), string(b))
}
