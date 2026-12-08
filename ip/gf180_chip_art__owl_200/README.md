# gf180_chip_art__owl_200

A 200 × 200 µm die mark: the Two AM Logic owl, rendered in floating Metal1
and Metal2 only (no vias, no front-end layers, no pins). In bright field it
reads as a grey tone image. Under oblique light, first-order Metal1 gratings
tuned per colour make the strokes glow cyan and orange, with a second-order
Metal2 glow around them.

Pinned macro. Do not edit it here: changes go to the source repository and
arrive as a new pin.

| Field | Value |
|---|---|
| Source | https://github.com/2AMLogic/gf180-chip-art, `art/owl/owl.yaml`, variant `200` |
| Commit | `389bf6f410802809b60933a1e05d2f26ebb862f7` (tag `owl-200-r1`) |
| GDS sha256 | `1668263ecc17d1cc7d74d0a020b5cec0a5e52c55158dbc7d01b6b9b799d5009c` |
| LEF sha256 | `eccf28366a98a2f135dc26ce5a390fe479945d6b1e8742bf695d6e2ed8088adf` |
| Checks at source | `klt drc --deck gf180mcu` clean; the PDK KLayout runset (variant D) finds nothing beyond an empty cell's whole-die fill and coverage rules; 0 legaliser removals |

The owl is a mark under its own terms, not this repository's licence: see
[NOTICE](NOTICE).
