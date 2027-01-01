# MaxNet OS for the Nokia AAP321NK, with hardware offload

A port of [MaxNet OS](https://github.com/ohhmax/maxnet) (an OpenWrt-based router system) to the **AAP321NK**, the
indoor unit Airtel ships with its 5G fixed-wireless service. It adds Qualcomm **NSS hardware offload**, which MaxNet
does not have on this chip.

This repository holds the port (board files, patches, our own additions and the build script) and a
[ready-made image](image/README.md). MaxNet, OpenWrt and the offload stack are downloaded from their own projects during the build.

> **Read this first**
> - Independent hobby work. Not made, approved or supported by MaxNet, Nokia, Airtel or Qualcomm.
> - Tested on **one unit**. Firmware revisions and flash layouts differ between units.
> - A mistake while flashing can leave you without a working router. Make a full backup first.
> - You need root on the stock firmware. This repository does not cover how to get it.
> - MaxNet starts **without a root password**. Set one before you connect it to anything.

![Topology page](docs/screenshots/01-topology.png)

More pictures of the interface: [docs/screenshots](docs/screenshots/README.md).

## Hardware
| | |
|---|---|
| SoC | Qualcomm IPQ5018, 2x Cortex-A53, 64-bit, NSS offload core |
| Wi-Fi | 2.4 GHz (IPQ5018) + 5 GHz up to 160 MHz (QCN6122) |
| Ports | 1x WAN (can feed the outdoor unit over PoE), 2x LAN. No USB |
| Flash / RAM | 256 MB NAND / 448 MB usable |
| Boot | Locked boot chain. Stock starts first, then hands over to MaxNet |

## What is added or changed
- NSS offload for wired routing and bridging, and for Wi-Fi where the driver supports it
- CPU at 1200 MHz instead of 1008 MHz. 1296 MHz also ran, but 1200 MHz is the setting we settled on
- Mesh/AP mode gets a fallback address, also when the main router is off at startup ([details](docs/USING.md))
- WAN PoE switch in the web UI, **off by default**
- Status light that shows the operation mode and whether the internet works, working WPS button, LAN/WAN layout that matches the box
- 160 MHz stays selectable in mesh mode (US region only)
- Lower CPU use in the status pages and the background daemon
- Removed, also from the web UI: USB tethering, USB storage and file sharing, ADB phones and the web terminal
- No updates from the web UI (no check, no download, no upload): its images would go to the slot with your stock firmware
- The topology page shows the real device: live ports, and what the WPS and reset buttons are set to

## Built on AKoo7's work
This port would not start without [**aap321nk-handoff**](https://github.com/AKoo7/aap321nk-handoff) by **AKoo7** (GPL-2.0). The box
only boots firmware signed by the vendor. AKoo7's kit lets the stock system start first and then hand over to a
self-built one, without changing anything signed. Our installer contains the files it needs from that kit; for an
installation by hand, get the kit from their repository.

## Use it
1. Take the [ready-made image](image/README.md), or [build it yourself](docs/BUILD.md)
2. Install it with the [installer](installer/README.md) (experimental, Windows and Linux) or [by hand](docs/INSTALL.md)
3. [Fallback address, mesh mode and recovery](docs/USING.md)

## Licence and credits
See [NOTICE.md](NOTICE.md). Our own work is GPL-2.0. Parts that change or build on MaxNet stay subject to MaxNet's licence.
