#!/usr/bin/env python3
"""WPS must hand out the real Wi-Fi password.

OpenWrt always gives hostapd a wpa_psk_file. With one, hostapd's WPS invents a password per
device and stores it only in /var/run, so the device is locked out after the next restart.
Leave the (empty) file out when WPS is on. Usage: patch-wifi-wps.py <path to ap.uc>
"""
import sys
p = sys.argv[1]
s = open(p, encoding="utf-8", newline="").read()
new = """	/* WPS: with a wpa_psk_file hostapd invents a password per device, kept only in /var/run */
	if (config.wps_pushbutton && config.wpa_passphrase &&
	    config.wpa_psk_file == `/var/run/hostapd-${config.ifname}.psk` &&
	    !length(trim(fs.readfile(config.wpa_psk_file) ?? '')))
		config.wpa_psk_file = null;

"""
anchor = "\tappend_vars(config, [\n\t\t'sae_require_mfp', 'sae_password_file',"
if new in s:
    print("ap.uc: already patched"); sys.exit(0)
if s.count(anchor) != 1:
    sys.exit(f"ERROR ap.uc: expected 1 anchor, found {s.count(anchor)}")
open(p, "w", encoding="utf-8", newline="").write(s.replace(anchor, new + anchor))
print("ap.uc: WPS uses the real Wi-Fi password")
