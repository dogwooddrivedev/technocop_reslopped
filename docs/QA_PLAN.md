# QA Plan — Technocop-Reslopped

This QA plan tests the **single complete shipping build** of **Technocop-Reslopped** (`build/Technocop-Reslopped.md` + `build/Technocop-Reslopped.ips`, all 22 patches applied, with all player-selectable choices exposed at runtime via the in-game Options Menu). We intentionally do **not** QA stock ROM or partial patch-subset builds. Everything runs automatically in headless MAME (with continuous 68000/VDP invariant monitors) so the user never has to grind through 11 stages to hunt for crashes, softlocks, or regressions.

---

## Automated Execution Command

```bash
python3 tools/qa_suite.py
```

Run a subset by tier or name (e.g., `python3 tools/qa_suite.py --filter tier3` or `--filter boss`), or inspect saved failure/key screenshots in `build/qa_snaps/`.

---

## Why This Plan Fits *Technocop-Reslopped*

In a multi-patch 68000 Genesis ROM hack, real bugs almost never show up on Frame 1 — they hide in four places:
1. **Cross-patch interactions** (e.g., crouch-shooting + turning around + 60% look-ahead camera + animated reload + damage i-frames + dedicated B/C weapon buttons).
2. **Stage-specific data differences** (all 11 driving roads, upgrade awards at Stages 3/5/7/9, all 11 outdoor maps, and all 11 building interiors spanning 11 to 53 rows with 2-floor vs. 3+ floor elevators, holes, and tall 16px vs. compact 8px mini-map layouts).
3. **State lifecycle & memory-reuse hazards** (e.g., Game Over / Beat Game re-entering `$032E3E` with VBlank live while the intro starfield `$034420` wipes `$FF0010..$FF060F`; Pause Mini-Map borrowing VRAM `$7000..$BFFF`, CRAM Palette 1, VDP Reg 18, and driving RAM `$FF1900..$FF1E4B`).
4. **68000 / VDP hardware constraints** (silently ignored exceptions at `$000366 rte`, stack pointer drift from unbalanced hooks, SAT 80-sprite overflow into `$FF059E`, pickup-log overflow into `$FF2C9C` PCM audio state, and IPS patch expansion to 1 MB).

---

## Tier 0 — Shipping Build, Checksum & IPS Integrity

| ID | Check | Pass Criteria |
|---|---|---|
| `T0.1` | Base ROM integrity | `Technocop (USA).md` untouched (`524,288` B, CRC32 `0x7459AD06`). |
| `T0.2` | Full build & checksum | `build/Technocop-Reslopped.md` (`1,048,576` B, all 22 patches) header `$018E` matches 16-bit sum of `$000200..EOF`. |
| `T0.3` | IPS round-trip verification | Applying `build/Technocop-Reslopped.ips` to vanilla `Technocop (USA).md` yields a **byte-for-byte identical** 1 MB ROM (`CRC32` + full byte match). |

---

## Tier 1 — Global Runtime Invariants (Active on EVERY MAME Test)

Attached to every headless MAME test via `tools/qa_harness.lua`:
1. **No CPU/RAM Freeze:** Fails if 68000 PC stays inside a `<= 12`-byte window with unchanging CPU registers & work RAM for `>= 180` frames.
2. **Zero Unexpected 68000 Exceptions:** Hardware read tap on vectors `$000008..$00002F` (Bus Error, Address Error, Illegal Instruction, Div-by-Zero, CHK, TRAPV, Privilege, Trace, Line-A/F) and `$000080..$0000BF` (TRAP 0..15). Any vector fetch fails immediately with faulting PC & SR.
3. **Stack Pointer (`A7`) Sanity:** Checks `SP` stays within valid Genesis stack region (`$00FFE800..$00FFFFFC` or `$00000000` at boot) with zero monotonic leak across ticks or pause/unpause cycles.
4. **SAT Overflow Guard:** `$FF160C <= 81` at all times during gameplay (confirming `FIX_SAT_OVERFLOW`).
5. **Pickup Array Guard:** `$FF2624 <= 40` at all times (confirming `FIX_PICKUP_CAP` protects `$FF2C9C` PCM state).
6. **PSG SFX Pointer Sanity:** `$FF2640` is always `0` or a valid expanded-ROM byte-stream pointer (`$07FE4C..$0FFFFF`, never clobbered by starfield or gameplay RAM).
7. **On-Foot Pause VDP/VRAM/CRAM Restore:** On every pause/unpause cycle, VDP Reg 18 returns from `$80` to `$8F` and VRAM HScroll `$F000..$F003` restores identically.

---

## Tier 2 — Title Screen, Branding & Options Menu

| ID | Check | Pass Criteria |
|---|---|---|
| `T2.1` | Title screen & `"RE-SLOPPED"` flash | Clean boot past RazorSoft + starfield; wordmark flashes in `0.30s` after fade-in; SAT scanline budget respected; clean fade-out on Start. |
| `T2.2` | Options Menu full navigation & wrap | Pressing Start opens overlay at `> START`; cycling `TIME LIMITS` (`0->1->2->0`), `GUN RELOAD` (`0->1->0`), and `LEVEL` (`0->1..21->0` forward & backward wrap) updates `$FF0068`, `$FF006A`, `$FF0070` accurately with PSG blips and zero visual corruption. |

---

## Tier 3 — Full 22-Stage Matrix (`1D`–`11D`, `1F`–`11F`)

| ID | Check | Pass Criteria |
|---|---|---|
| `T3.1` | All 11 Driving stages (`1D`..`11D`) | Launch each via Options Menu Level Select: verify `$FF1734 == stage`, `$FF2512 == stage-1`, exact `MM:SS` real-time timer (`1:15` M1–7, `1:25` M8, `1:35` M9, `1:45` M10–11), expected VMAX upgrades (`3D+` Turbo `$FF1670&4`, `5D+` Wheel Rams `$FF1684=1`, `7D+` Rapid Cannon `$FF162E=1`, `9D+` Nukes `$FF1760>=5`), 30 MPH auto-accel, Stage 1-only control hint (`$FF0032` set on `1D`, not hijacking `2D`–`11D`), and clean sustained driving. |
| `T3.2` | All 11 On-Foot stages (`1F`..`11F`) + Building Entry + Pause Mini-Map | Launch each via Level Select: verify `$FF1734 == stage`, exact `MM:SS` real-time timer (`2:00`..`4:30`), full ammo/health/lives, Stage 1-only start hint; pause/unpause outdoors (verify mini-map render & clean HScroll restore); walk right via real inputs through the outdoor entry door `$62` into the building (`$FF25AC == 1`); pause/unpause indoors (verify tall `16px` mode for `<= 6` floors on Stages 1–4/6–7, compact `8px` mode for `7..13` floors on Stages 5/8–11, Fog-of-War reveal bits non-zero, and clean VDP/HScroll/CRAM restore). |

---

## Tier 4 — Deep Gameplay & Cross-Patch Interaction Tests

| ID | Feature Area | Pass Criteria |
|---|---|---|
| `T4.1` | Driving auto-accel, brake cancel, & 32-bit smooth decel (`driving_bugfixes`) | Hands-off reaches exact `030 MPH` (`$FF163C == $0EEC`); Down immediately cancels auto-accel; braking from high speed decelerates smoothly without 1-frame snap. |
| `T4.2` | Driving smashable signs & motorcycles vs. trees | Driving into a type `3` sign spawns `$FF2700` flying sign with `0` HP loss and `$FF1666 == 0`; hitting a tree (`0`/`13`/`14`) still triggers stock spinout + `-10` HP; ramming a type `1` motorcycle launches it with `+5` pending/total score, `-4` HP, speed slowdown, and `0` spinout. |
| `T4.3` | Hydraulic Wheel Rams (`5D`) | Side collision with `$FF1684 == 1` applies instant outward shove + `>= 44` outward lateral velocity to enemy car while dampening player `$FF1654` bounceback. |
| `T4.4` | Driving Arrival → Pull-Over → Stage 1 On-Foot | Driving Stage 1 to road end counts distance cleanly down to `00.0`, triggers `"PULLING OVER NOW!"`, auto-brakes & pulls over into `$0332DA` Stage 1 On-Foot without road-reset trap or hang. |
| `T4.5` | Driving Timer Modes (`Adjusted` / `Original` / `Off`) | `Adjusted`: `1:15` ticking at 60 f/sec; `Original`: `6:00` ticking at 12 f/sec (5×); `Off`: timer stays frozen. |
| `T4.6` | On-Foot Core Controls & Combos | Snappy 2-tick hold-to-duck (`0->2->4->2->0`) & mid-anim reversal; 2-tick first shot standing & crouched; run-and-gun L/R with zero holster lock; crouched L/R turn-around while firing; dedicated B=Magnum & C=Net (standing + crouched + B↔C follow-up during ready stance + no post-net lockout); repeated A-button dive-rolls keep `$FF2576 == $26`; 60% look-ahead camera pans smoothly to `112` (R) / `180` (L) while standing & crouched with `$FF1764`/`$FF0054` lockstep. |
| `T4.7` | Animated Reload, Ammo Meter, & `GUN RELOAD: NONE` | 10 Magnum shots decrement `$FF17A0` `10..1` and step ammo meter SAT X left; 10th shot triggers 10-tick reload (not clipped by double-tap 9→10) while walking/ducking/rolling remain unlocked and meter sweeps back right; `GUN RELOAD: NONE` runtime option skips reload and keeps meter full. |
| `T4.8` | Duck Under Throws & Damage Feedback | Flat thrown objects spawn at raised `Y = 71` with `+$12 == 0`; crouched and crouch-ready Technocop takes `0` damage from throws/shots; standing non-lethal hit arms `12`-tick i-frames (`$FF004C`), `10` px wall-safe knockback, sprite blink, and ignores overlapping hits during i-frames. |
| `T4.9` | 3+ Floor Elevator Hint | 2-floor elevator does not trigger hint; first entry into a 3+ floor elevator sets `$FF004B` bit 2 and shows `"HOLD L/R TO EXIT ELEVATOR"` for `60` ticks; second 3+ floor entry suppresses hint. |

---

## Tier 5 — Stock ROM Bugfix Regression Checks

| ID | Bugfix | Pass Criteria |
|---|---|---|
| `T5.1` | Magnum raycast & symmetric bullet speed (`FIX_MAGNUM_RAYCAST`) | Standing bullets travel `+32` px/tick Right and `-32` px/tick Left (exact symmetry); firing Left directly facing a left wall terminates bullet at the wall instead of passing through. |
| `T5.2` | Landmine NULL pointer & OOB explosion (`FIX_LANDMINE_NULL`) | Triggering a landmine leaves `$FF2572 != 0` and does not corrupt Enemy Slot 0 (`$FF2A1C`) when all 8 projectile slots are occupied. |
| `T5.3` | Explosion hitbox, double-death guard, & respawn state (`FIX_EXPLOSION_HITBOX`, `FIX_DEATH_GUARD`, `FIX_RESPAWN_STATE`) | Rolling/elevator/dying player is immune to explosions; second lethal hit while `$FF2552 > 0` does not drain a second life; respawn clears stale roll/crouch/shoot state and sets `$FF004C == 30`. |
| `T5.4` | Wounded-enemy cooldown (`FIX_WOUNDED_COOLDOWN`) | Wounding a non-boss enemy never drops `$0F(a1)` below `0x07`. |
| `T5.5` | Attack-type-2 crouch-shoot check (`FIX_ATTACK2_CROUCH`), 0-lives pip (`FIX_LIVES_HUD_ZERO`), pickup cap (`FIX_PICKUP_CAP`) | Verified via static opcode/cave checks + runtime execution during combat & Game Over. |

---

## Tier 6 — End-to-End Lifecycles & Edge States

| ID | Lifecycle | Pass Criteria |
|---|---|---|
| `T6.1` | Stage 1 Boss, Timer Freeze, Building Exit, & Stage 2 Transition | Reach Dan Butch in `1F` building -> `$FF1798 == 1` freezes on-foot timer -> boss pushes barrel, sprints left, cowers, raises hands -> Net Gun arrest (`boss_defeat_method == 2`) -> exit building (`-4`-tile camera shift, `$FF003A == 1`) -> escape far-left street edge -> clean transition into **Stage 2 Driving** (`$FF1734 == 2`). |
| `T6.2` | On-Foot Timer Modes & Pre-Boss Timeout | `Adjusted` ticks 1× (`60` f/s); `Original` ticks 3× (`20` f/s); `Off` freezes; letting timer hit `0:00` indoors before boss sets `$FF1794 == 1`, unlocks exit door, and allows clean escape with no softlock. |
| `T6.3` | Death → 0 Lives → Game Over → Starfield → Title → New Game | Drain all 5 lives -> verify 0-lives HUD pip state -> Game Over screen -> intro starfield (`$034420`) wipes `$FF0010..$FF060F` while VBlank is live -> `$FF2640` PSG pointer stays safe -> Title Screen + `"RE-SLOPPED"` re-appears cleanly -> Start opens Options Menu -> launch new Stage 1 cleanly! |
| `T6.4` | Stage 11 (`11F`) King Pin & Ending Transition | Reach/resolve Stage 11 boss -> `$FF17A6 == 1` -> exit & verify Beat Game / Ending screen runs cleanly and returns to title without crash or hang. |

---

## Regression & Edge-Case Rules (Mandatory for New Tests)

Every new feature or bug fix on the shipping ROM MUST promote its verification into `tools/qa_harness.lua` and check the four hazard classes that most often cause subtle ROM-hack bugs:
1. **Dirty-RAM mode handoffs:** Verify transitions (`On-Foot -> Driving`, `Driving -> On-Foot`, `Building Enter <-> Exit`, `Game Over -> Starfield -> Restart`) with realistic non-zero pool/scratch bytes (e.g., `$FF26F4..$FF2793` pickup data leaking into `$FF2700` on Stage 2+ Driving Tick 1).
2. **Early / impatient inputs:** Test inputs before animations settle (e.g., pressing Start `+2f` after title fade-in before `RE-SLOPPED` finishes flashing; releasing Down immediately after a crouched shot; rapid B↔C taps).
3. **Frame-exact `+0/+1/+2` VDP/SAT transitions:** Inspect VDP Reg 18, HScroll, and live VRAM SAT `$D000` on the exact transition frames (not 12 frames later) across both `$FF009C` double-buffer parities.
4. **All-stage & runtime-option parity:** Assert progression counters (`$FF17A2`/`$FF17A4`), facing/camera state, and all in-game Options Menu choices (`TIME LIMITS`: Adjusted/Original/Off; `GUN RELOAD`: Automatic/None; `LEVEL`: `1D..11F`).

---

## Tier 7 — Visual Inspection & Minimal Human Sign-Off

- **Agent Visual Audit:** Inspect PNG snapshots captured across Title/Options, Driving (Stage 1/5 signs/motos/rams), On-Foot (crouch/shoot/reload/hints), Pause Mini-Map (tall 16px + compact 8px + post-unpause playfield), Stage 1 Boss (sprint/cower/hands-up), and Game Over/Restart.
- **Optional 5-Minute Human Sign-Off (subjective feel & audio only):**
  - Listen to PSG SFX volume balance (menu blips, `"CHK-CHIK!"` reload, `"THWIP!"` net gun, sign/motorcycle smash) against YM2612 BGM on real speakers.
  - Spot-check game feel on 60% look-ahead camera pan speed, Hydraulic Wheel Rams shove feel (Stage `5D`), and Pause Mini-Map readability on your display.
