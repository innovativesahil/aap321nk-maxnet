# Using it

## Fallback address in mesh, AP and bridge mode
In these modes the box gets its address from the main router. If there is no answer about a minute after startup, or the
address is lost later, it adds a fallback address so you can still reach it. It keeps asking the main router the whole
time and drops the fallback as soon as it gets a normal address.

The address is `10.253.x.y`, worked out from the box itself. Note it while everything works:
```sh
. /usr/lib/maxnet/net_helpers.sh; get_maxnet_failsafe_ip
```
To use it, give your PC or phone a fixed address in the same range. For `10.253.12.34` that could be `10.253.12.2`
with mask `255.255.255.0`. The box hands out no addresses itself in these modes, so devices that join its Wi-Fi while
the main router is off get none.

## What the light means
| Mode | Internet works | No internet |
|---|---|---|
| Router | Green | Blinking red |
| Mesh client, AP | Blue | Blinking yellow |
| Bridge | Purple | Blinking purple |
| WISP, repeater | Cyan | Blinking cyan |

The white light blinks while the box starts. It blinks fast during WPS pairing, while the mode changes, and after Wi-Fi is switched on with the button until all
networks are on the air (about a minute for 5 GHz at 160 MHz; presses are ignored meanwhile). Three slow flashes: Wi-Fi off. It and is steady
in the button menu. You can also keep it on all the time under Device & Hardware. Each colour is only on or off: the red
and blue pins have no hardware dimming.

## PoE on the WAN port
It is off by default. Turn it on only if the WAN port feeds the outdoor unit. Leave it off when the WAN port goes to
another router or a switch.

## Back to stock
Create the file `handoff.off` on the configuration volume, then restart. From stock:
```sh
touch /configs/handoff.off; sync
```
From MaxNet that volume is not mounted:
```sh
M=$(awk -F'"' '$2=="cfg"{sub("mtd","",$1); sub(":.*","",$1); print $1; exit}' /proc/mtd)
ubiattach -m $M                          # prints the UBI device number, for example 1
mkdir -p /mnt/cfg; mount -t ubifs ubi1:cfg /mnt/cfg      # use that number
touch /mnt/cfg/handoff.off; sync; umount /mnt/cfg
```
Remove the file to start MaxNet again.

## Known limits
- Physical WPS and reset gestures, and WPS pairing with a real device, are only partly tested
- PPPoE with offload is not tested
- Do not flash a `sysupgrade` image, also not from the command line. Update by flashing as in [INSTALL](INSTALL.md)
