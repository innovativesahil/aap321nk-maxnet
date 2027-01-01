# Installer

One file, [`image/aap321nk-installer.pyz`](../image/), that puts MaxNet beside the stock system and keeps stock as the
fallback. The image and the boot kit are inside. It runs on Windows and Linux.

> **Experimental.** It was tested against a simulated router (real stock and MaxNet files, pretended flash and restarts).
> **Nobody has done a complete installation on a real box with it yet.** Have a serial adapter within reach.

## What you need
- An AAP321NK with **root over SSH on the stock firmware**. The installer does not get you root.
- Python 3.8 or newer, and the `ssh` and `ssh-keygen` programs. Windows 10/11 and most Linux systems have the last two.
- About 600 MB of free disk space, a network cable, and a power supply that stays plugged in.

## Use
```sh
python aap321nk-installer.pyz check      # looks only, changes no setting and no flash
python aap321nk-installer.pyz            # installs
```
On Linux the command may be `python3`. Your PC needs the address `192.168.1.2` while stock runs, and `10.0.0.2` or
"automatic" once MaxNet runs. The installer says when.

| Step | What happens | When it stops |
|---|---|---|
| 1 Inspect | Model, flash layout, stock version, which slot stock really runs from | Anything does not match or is unclear |
| 2 Back up | Every partition is copied to your PC and compared by checksum | Copy differs, or too little disk space |
| 3 Automatic start off | From here on, every start ends in stock | Setting does not stick |
| 4 Write | MaxNet goes to the slot stock does **not** use. Every block is read back | A block differs after two tries |
| 5 Boot kit | Boot kit, startup entries and the boot setting `maxcpus=1`. The original setting is saved | Any checksum differs |
| 6 Trial | One single start of MaxNet. The start after that is stock again | MaxNet does not answer |
| 7 Automatic start on | Only after MaxNet confirmed its start and both radios were found | A check fails |

Other commands: `stay-in-stock` turns automatic start off. `back-to-stock` removes the boot kit, the startup entries and
the login key, and restores the boot setting. MaxNet then stays in its slot, unused. `--help` lists the options.

## Both flash layouts
| Stock runs from | MaxNet goes to | |
|---|---|---|
| `mtd19` | `mtd18` | The layout of our unit, where this image runs |
| `mtd18` | `mtd19` | Only simulated. The image itself has not been started this way yet |

The installer finds out where stock is mounted. It does not go by the names `rootfs` and `rootfs_1`, because they swap.
The router side also refuses to write to the slot in use, whatever the PC asks for.

## If something goes wrong
**Run the same command again.** Each run looks at the router first and goes on from there:
- A backup that was cut off continues; finished copies are checked and kept. The first backup is never replaced.
- Writing runs on the router, so a lost connection does not stop it. A half-written slot is recognised and written again.
- Your MaxNet settings are only erased after you typed `erase`, or with `--reinstall`.
- While it waits you see a progress bar or a moving sign. "no answer from the router for N s" means just that.

Do not cut the power while it says so, above all while the boot setting is saved. That takes a moment; stock keeps several
copies of these settings, but we have not tested a power cut at that point on a real box.

If MaxNet does not start, switch the router off and on: it starts stock. More in [recovery](../docs/USING.md).

## What to know about safety
- **The backup folder is secret.** It holds your router's passwords, keys and identity. Never share it. It is
  `maxnet-installer-files` in the folder you started from; keep it.
- The installer creates a login key for this PC and allows it on stock, from the LAN side. Your root password goes to the
  `ssh` program, never to the installer. Unlike the original boot kit, it sets no password.
- It does not check the identity of the router it connects to (the key changes between stock and MaxNet). Connect the PC
  directly to the router.
- MaxNet starts without a root password. Set one first.

## Build and test
```sh
python installer/build.py                                   # packs image/aap321nk-installer.pyz
python installer/test/test_rules.py image/aap321nk-installer.pyz
sudo python3 installer/test/test_install.py <installer.pyz> <stock root> <maxnet root> <work folder>
```
The last one needs 64-bit ARM Linux that also runs 32-bit programs, and the unpacked file systems of stock and MaxNet.
Stock is not included here.
It plays complete installations, both layouts, a failed start, a spoiled block, and an interruption before and after every
single call to the router.

The boot kit in `kit/` comes from [aap321nk-handoff](https://github.com/AKoo7/aap321nk-handoff) by AKoo7 (GPL-2.0).
