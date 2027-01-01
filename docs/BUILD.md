# Build

You need Linux (x86_64 or arm64), about 40 GB of free disk and a normal user account. The first build takes hours.

```sh
sudo scripts/prereqs-ubuntu.sh              # Ubuntu: compilers, Node 20, Go
python3 wifi/extract-board.py stock-slot.bin   # once, see wifi/README.md
scripts/build.sh
```

`scripts/build.sh stage` stops before compiling, which is a quick way to see whether all patches still apply.

The result is in `work/release/`:

| File | Use |
|---|---|
| `...-squashfs-factory.ubi` | The system, flashed to the unused slot |
| `owrt_Image`, `owrt_mem.dtb`, `handoff.sh` | Go into the boot kit |
| `MD5` | Checksums |
| `...-squashfs-sysupgrade.bin` | Used by the checks. Do not flash it |

The build ends with a list of checks. Do not flash an image with a `BAD` line. On an arm64 host,
`scripts/simulate-first-boot.sh` also runs the first-start scripts and every mode change in a sandbox.

## Updating to a newer MaxNet
Change `MAXNET_PIN`, `MAXNET_VERSION` and `MAXNET_BUILD` in `scripts/build.sh`, delete `work/maxnet`, and run
`scripts/build.sh stage`. The build stops at any change that no longer fits.

## Layout
| Folder | Content |
|---|---|
| `board/` | Device tree, image recipe, ports, Wi-Fi calibration |
| `edits/` | Scripts that change MaxNet and OpenWrt files at fixed anchors |
| `patches/` | Patches for MaxNet, the NSS driver and OpenWrt packages |
| `overlay/` | Files added to the system |
| `strip/` | MaxNet files that are removed |
| `boot/` | The start script for the stock side |
