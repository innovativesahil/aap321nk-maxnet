# Wi-Fi board file

The radios need a vendor board file that we do not ship. It is in your own stock firmware:

1. Back up the slot the stock firmware runs from (see [INSTALL](../docs/INSTALL.md), step 1).
2. Run `python3 wifi/extract-board.py <that backup>`. It writes `wifi/board.bin`.

The script takes `qcn6122/bdwlan.b60` from the `wifi_fw` volume. The build uses this one file for **both** radios. On our
unit the other candidate, `bdwlan.b24`, left the 2.4 GHz radio without any channels.

Do not commit or share `board.bin`; git ignores it. The calibration of your radios is separate: the system reads it from
the box itself at startup.
