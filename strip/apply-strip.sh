#!/bin/sh
# Apply the AAP321NK overlay strip to a MaxNet checkout.
#
# Deletes the files listed in overlay-remove.txt. Idempotent. Usage: apply-strip.sh <maxnet checkout> [--dry-run]
set -eu

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
LIST="$HERE/overlay-remove.txt"

MAXNET="${1:-}"
DRY=0
[ "${2:-}" = "--dry-run" ] && DRY=1
[ "${1:-}" = "--dry-run" ] && { DRY=1; MAXNET=""; }

if [ -z "$MAXNET" ] || [ ! -d "$MAXNET" ]; then
	echo "error: give the MaxNet checkout dir as arg 1" >&2
	echo "usage: $0 <maxnet-checkout-dir> [--dry-run]" >&2
	exit 2
fi
[ -f "$LIST" ] || { echo "error: $LIST not found" >&2; exit 2; }
[ -f "$MAXNET/build_firmware.sh" ] || {
	echo "error: $MAXNET does not look like a MaxNet checkout (no build_firmware.sh)" >&2
	exit 2
}

removed=0 missing=0
while IFS= read -r line; do
	case "$line" in ''|'#'*) continue ;; esac
	path="$MAXNET/$line"
	if [ -e "$path" ]; then
		if [ "$DRY" = 1 ]; then
			echo "would remove: $line"
		else
			rm -rf -- "$path"
			echo "removed:      $line"
		fi
		removed=$((removed + 1))
	else
		echo "absent (ok):  $line"
		missing=$((missing + 1))
	fi
done < "$LIST"

echo "----"
echo "overlay strip: $removed targeted, $missing already absent$([ "$DRY" = 1 ] && echo ' (dry-run, nothing changed)')"
