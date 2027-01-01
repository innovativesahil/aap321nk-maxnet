# Ready-made image

**MaxNet v3.7.75 (build 79) with NSS offload**, built 2027-01-01 11:24 UTC from this repository's sources.

| File | Use |
|---|---|
| `aap321nk-installer.pyz` | **Start here**: the [installer](../installer/README.md), with everything below inside. Experimental |
| `openwrt-...-squashfs-factory.ubi` | The system, for the unused flash slot |
| `owrt_Image`, `owrt_mem.dtb`, `handoff.sh` | For the boot kit. They belong to this image |
| `openwrt-....manifest` | List of packages in the image |
| `VERSION` | Version and build time, used to build the installer |
| `MD5` | Checksums. Run `md5sum -c MD5` before you use anything |

Read [INSTALL](../docs/INSTALL.md) first, above all the warning about flash slots. **By hand, these files only fit if stock
runs from `mtd19`;** on other units you could destroy the stock system. The installer handles both layouts.

- It starts as a router at `https://10.0.0.1`, **without a root password**. SSH is open on the LAN side. Set a password
  before connecting anything else.
- PoE on the WAN port is off.
- It passed the checks of the build and a simulated first start and mode change. Its web UI also runs on our unit.
  This exact file runs on our unit.
- `handoff.sh` is slightly newer than the one on our unit: it can start MaxNet a single time, for the installer's trial.
  That part has only been tested in the simulation.
- **It contains two pictures of the router with the Nokia logo for the topology page.** Build without `ui/photos/` before
  sharing an image; you then get our own drawings.
- What is in it and under which licence: [NOTICE](../NOTICE.md)
