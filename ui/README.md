# Router picture for the topology page

- `router-photo.js`, `router-photo.css`: the picture with live ports and button actions. `edits/apply-frontend-nokia.py` adds them.
- `drawing/`: our own drawings, used when `photos/` is missing.
- `photos/`: used when both files are there, `router-rear.webp` (432 x 845, whole device, transparent background; the spots in `router-photo.js` must match it) and `router-front.webp`.
  They show the Nokia logo: delete this folder before you build an image to share publicly.
