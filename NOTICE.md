# Credits and licences

| Project | Used for | Licence | How it gets here |
|---|---|---|---|
| [MaxNet OS](https://github.com/ohhmax/maxnet), Mahendra Mali (Max) | The router system and web UI | See the project: its `LICENSE` file is proprietary since v3.7.71, its README says MIT | Downloaded at build time |
| [OpenWrt](https://openwrt.org) | Base system, parts of the board files | GPL-2.0 and others | Downloaded at build time |
| [openwrt-nss-edma](https://github.com/kuncy7/openwrt-nss-edma) and [nss-packages](https://github.com/kuncy7/nss-packages), Stanislaw Pal | NSS offload on IPQ50xx, CPU clock patches | GPL-2.0 and others | Downloaded at build time |
| [aap321nk-handoff](https://github.com/AKoo7/aap321nk-handoff), AKoo7 | Starting a self-built system on this box | GPL-2.0 | Files from commit `f319232`: everything in `installer/kit/` is a copy, `boot/handoff.sh` and `overlay/etc/init.d/handoff-ack` are changed versions, `scripts/extract-kernel.py` is a copy |

**What contains MaxNet code:** `patches/maxnet/` and the anchors in `edits/` quote lines of MaxNet so they can be
changed. They are only meant to be used with a MaxNet checkout, and our licence does not cover those lines.

**Our own work** is GPL-2.0 ([LICENSE](LICENSE)).

**A built image** is different from this repository: it contains MaxNet itself, OpenWrt, Qualcomm firmware for
the Wi-Fi and offload cores, and the Wi-Fi board file from the Nokia stock firmware. Each part keeps its own licence. The
source of the GPL parts is what `scripts/build.sh` downloads, at the exact versions named there, plus the patches here.

**In `installer/kit/`:** AKoo7's boot kit with its source (`idu_tool.c`, `pj_owrt2.s`, `exitnop.s`, `splice-pty.py`).
`pty_owrt2.ko` is different: it is a kernel module of the stock firmware (`ptyconsole.ko`) with AKoo7's code put into it, so
part of it belongs to the vendor.

**Included in `image/`:** a built image, so the paragraph above applies to it. The installer contains that image and the kit. **In `ui/photos/`:** two pictures of the
router that show the Nokia logo. Nokia is a trademark of its owner.

**Not included:** the stock firmware, and the Wi-Fi board file as a separate file.

If you pass on such an image, you also have to follow the licences of everything in it. For the GPL parts that means
offering the matching source. For MaxNet, ask its author.
