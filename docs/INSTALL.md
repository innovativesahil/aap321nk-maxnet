# Install

The stock firmware stays on the box and starts first. It then hands over to MaxNet in the **other** flash slot.
Going back to stock therefore stays possible, as long as you never write to the slot stock runs from.

**The easy way: the [installer](../installer/README.md).** One file for Windows and Linux. It checks the router before each
step, makes the backup, picks the right slot, and can be run again if something interrupts it. It is new, and has only been
tested against a simulated router so far.

The rest of this page is the same by hand.

> **By hand, the files in `image/` only fit if stock runs from `mtd19`, so that MaxNet goes to `mtd18`.**
> `owrt_mem.dtb` tells the system to look in `mtd18`. If stock runs from `mtd18` on your unit, flashing `mtd18` destroys
> stock. MaxNet then belongs in `mtd19` and needs a changed `owrt_mem.dtb` (`ubi.mtd=rootfs_1` instead of
> `ubi.mtd=rootfs`). The installer does that for you, but this layout has not been started on a real box yet.

These steps follow what we did on our own unit. They have not been tried by anyone else yet.

## 0. What you need
- The [ready-made files](../image/README.md), or [your own build](BUILD.md)
- Root on the stock firmware, over SSH
- The [aap321nk-handoff](https://github.com/AKoo7/aap321nk-handoff) kit, installed and understood. Read its
  `INSTALL.md` and `docs/RECOVERY.md` completely. Its `docs/INSTALL-K95-slotA.md` covers the slot layout used here
- A serial adapter is strongly recommended for the first start (1.8 V levels on our unit)
- A PC with a fixed address, such as `192.168.1.2` for stock and `10.0.0.2` for MaxNet

## 1. Back up, and check your slots
On the stock firmware:
```sh
cat /proc/mtd
for u in /sys/class/ubi/ubi[0-9]*; do [ -r $u/mtd_num ] && echo "$u uses mtd$(cat $u/mtd_num)"; done
```
The stock system must be on `mtd19`, and nothing may be using `mtd18`. Go by the numbers: the names `rootfs` and
`rootfs_1` swap depending on which slot is active.

Then copy **every** partition to your PC and check the copies:
```sh
ssh root@192.168.1.1 'cat /dev/mtd19' > mtd19.bin      # the same for every other partition
ssh root@192.168.1.1 'md5sum /dev/mtd19'; md5sum mtd19.bin
```
These backups contain passwords, keys and the identity of your box. Never share them.

The backup of `mtd19` is also where the [Wi-Fi board file](../wifi/README.md) comes from.

## 2. Turn the hand-off off
```sh
touch /configs/handoff.off; sync
```
The box now stays in stock until you remove that file.

## 3. Flash `mtd18`
Stock drops network connections in its first five minutes. Wait for that before copying.
```sh
# on the PC
ssh root@192.168.1.1 'cat > /tmp/factory.ubi' < openwrt-qualcommax-ipq50xx-nokia_aap321nk-squashfs-factory.ubi
# on the box
md5sum /tmp/factory.ubi        # must match the MD5 file
ubiformat /dev/mtd18 -y -f /tmp/factory.ubi
```
On our unit `ubiformat` ended with error 255 although everything had been written. Do not rely on the exit code alone:
attach the slot and check that it has the volumes `kernel`, `rootfs` and `rootfs_data`, then detach it again.

## 4. Update the boot kit
Replace these three files in the kit's folder on the box, `/configs/iduhandoff` or `/opt/iduhandoff`. If both exist, the
script uses the one in `/configs`. Keep copies of the old files, and compare checksums afterwards.
- `owrt_Image`
- `owrt_mem.dtb`
- `handoff.sh` (must be executable)

The kernel and the flashed system belong together. Always update both from the same build.

## 5. Start it
```sh
rm /configs/handoff.off; sync
```
Cut the power, wait a few seconds and switch it on again. Stock starts first, so MaxNet needs a few minutes. Then open
`https://10.0.0.1`, set a root password, and check both Wi-Fi networks.

If MaxNet does not start, the next start stays in stock, and `/configs/handoff.log` says why. See [recovery](USING.md).
