package main

import "testing"

func TestBridgeUplinkUp(t *testing.T) {
	head := "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\tMTU\tWindow\tIRTT\n"
	def := head + "br-lan\t00000000\t0165A8C0\t0003\t0\t0\t0\t00000000\t0\t0\t0\n"
	lan := head + "br-lan\t0065A8C0\t00000000\t0001\t0\t0\t0\t00FFFFFF\t0\t0\t0\n"
	for _, c := range []struct {
		mode, routes string
		want         bool
	}{{"mesh_node", def, true}, {"ap", def, true}, {"bridge", def, true}, {"router", def, false}, {"mesh_node", lan, false}, {"mesh_node", "", false}} {
		if got := bridgeUplinkUp(c.mode, c.routes); got != c.want {
			t.Errorf("%s: got %v want %v", c.mode, got, c.want)
		}
	}
}
