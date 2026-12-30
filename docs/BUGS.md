# Open Bugs & Reusable Pitfalls — Technocop-Reslopped

> **Rule (from `AGENTS.md`):** Keep this file **open-bugs-only** (no historical resolved-bug log — resolved fixes live in [docs/DESIGN.md](DESIGN.md) and permanent regression tests live in `tools/qa_harness.lua`). Record only currently open bugs and concise reusable pitfalls discovered during QA.

## Open Bugs
*None! All verified QA & playtest bugs are fixed and covered by the 45-test automated QA suite (`python3 tools/qa_suite.py` — 45/45 PASS).*

## Reusable Pitfalls & Invariants
- **`$FF405A` building floor-row vs elevator alignment:** Playable floor rows (`r >= 4`, uniquely identified by `>= 3` contiguous tiles in `{1,2,3,$62}`) do **not** share a single `r % 4` phase across stages (`r%4 == 1` on Stages 1–2/4–6/10, `0` on Stages 3/8, `2` on Stages 7/9, and a 5-row `r37 -> r42` jump on Stage 11; Stages 5 & 11 also contain an unreachable dummy roof row at `r01`). Always map floor rows via `(r - 4) >> 2` and elevator stop markers (`elev_stop_r = floor_r - 2`) via `(elev_stop_r - 2) >> 2` so all 11 buildings and 29 elevators align with zero collisions.
- **Cross-mode RAM overlaps:** Driving `FLYING_SIGN_RAM` (`$FF2700..$FF273F`) overlaps the on-foot pickup pool (`$FF26F4..$FF2793`, written with non-zero `+$0C = 5` by tile 12 in Stages 6F–11F); driving init (`$0255C4`) must clear `$FF2700..$FF273F` before Tick 1. On-foot `pause_minimap` uses driving-only `$FF1900..$FF1F51` (0 on-foot refs). Never reuse `$FF68F2..$FF8B51` (live on-foot visual tilemap) or `$FF2E5A..$FF4059` (live Plane A/B shadows) as on-foot scratch RAM.
- **VDP double-buffer & Window Reg 18 hazards:** On-foot `$030310` DMAs rebuilt sprite tiles into `$4AA0` or `$8540..$BFE0` *during active display* before `$03032E` VBlank wait (overlapping pause minimap VRAM `$7000..$ADBF`), and VRAM `$F000..$F003` is both Window row 0 cols 0..1 AND the live HScroll table. Pause entry/unpause must stage behind a solid-black `$B000` Window cover and flip `VDP Reg 18` + HScroll + Palette 1 atomically inside VBlank after `$0009BC` SAT DMA completes (with cleanup guards on `$02AA16`, `$02AAE8`, and `$02AC94`).
