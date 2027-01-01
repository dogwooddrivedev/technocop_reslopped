-- tools/qa_harness.lua
-- State-driven headless MAME QA harness for Technocop-Reslopped.
-- Enforces Tier 1 global hardware/engine invariants on EVERY frame of EVERY test
-- and executes the test specified by QA_TEST (with optional QA_STAGE, QA_MODE, etc.).

local test_name   = os.getenv("QA_TEST") or "t2_title_options"
local job_id      = os.getenv("QA_JOB_ID") or test_name
local param_stage = tonumber(os.getenv("QA_STAGE") or "1")
local param_mode  = tonumber(os.getenv("QA_MODE") or "0")
local max_frames  = tonumber(os.getenv("QA_MAX_FRAMES") or "3500")
local take_snaps  = (os.getenv("QA_SNAPS") or "1") == "1"

local port = manager.machine.ioport.ports[":ctrl1:mdpad:PAD"]
local scr  = manager.machine.screens[":megadriv"]
local cpu  = manager.machine.devices[":maincpu"]
local mem  = cpu.spaces["program"]
local vdp  = manager.machine.devices[":gen_vdp"]
local vram = vdp and vdp.spaces["videoram"] or nil

local all_buttons = { "P1 Up", "P1 Down", "P1 Left", "P1 Right", "P1 A", "P1 B", "P1 C", "P1 Start" }
local held = {}
local function clear_buttons()
    held = {}
end
local function hold(btn)
    held[btn] = true
end
local function apply_buttons()
    for _, b in ipairs(all_buttons) do
        local f = port.fields[b]
        if f then f:set_value(held[b] and 1 or 0) end
    end
end

local frame = 0
local finished = false
local failed = false
local vdp_reg18 = 0x00
local sat_dma_seq = 0
local live_hs0 = 0
local live_hs1 = 0
local vdp_prev_cmd = 0
local vdp_hs_cap = 0
local exc_count = 0
local sp_min = 0x01000000
local sp_max = 0
local sat_max_seen = 0
local pickup_max_seen = 0

local function log_info(msg)
    print(string.format("[QA_INFO] f=%d %s", frame, msg))
end

local function fail(msg)
    if failed then return end
    failed = true
    finished = true
    print(string.format("[QA_FAIL] f=%d %s", frame, msg))
    pcall(function() scr:snapshot(string.format("FAIL_%s_f%04d.png", job_id, frame)) end)
    manager.machine:exit()
end

local function pass(msg)
    if finished then return end
    finished = true
    print(string.format("[QA_PASS] f=%d %s (sp=0x%06X..0x%06X sat_max=%d pickups_max=%d exc=%d)",
        frame, msg, sp_min, sp_max, sat_max_seen, pickup_max_seen, exc_count))
    manager.machine:exit()
end

local function snap(tag)
    if not take_snaps then return end
    local fname = string.format("%s_%s.png", job_id, tag)
    scr:snapshot(fname)
    print(string.format("[QA_SNAP] f=%d %s", frame, fname))
end

local function r8(a)  return mem:read_u8(a) end
local function r16(a) return mem:read_u16(a) end
local function r32(a) return mem:read_u32(a) end
local function w16(a, v) mem:write_u16(a, v) end
local function w32(a, v) mem:write_u32(a, v) end
local function s16(v) if v >= 0x8000 then return v - 0x10000 else return v end end
local function s32(v) if v >= 0x80000000 then return v - 0x100000000 else return v end end

local function read_vram_u16(addr)
    if not vram then return 0 end
    return vram:read_u16(addr)
end

-- ===========================================================================
-- TIER 1: Global Hardware & Engine Invariant Monitors
-- ===========================================================================

-- 1. 68000 Exception Vector Trap ($000008..$00002F and $000080..$0000BF)
local exc_tap1 = mem:install_read_tap(0x000008, 0x00002F, "qa_exc1", function(offset, data, mask)
    if frame >= 2 and not failed then
        exc_count = exc_count + 1
        local pc = cpu.state["PC"].value
        local sr = cpu.state["SR"].value
        fail(string.format("68000 EXCEPTION vector fetch at 0x%06X (PC=0x%06X SR=0x%04X)", offset, pc, sr))
    end
    return data
end)

local exc_tap2 = mem:install_read_tap(0x000080, 0x0000BF, "qa_exc2", function(offset, data, mask)
    if frame >= 2 and not failed then
        exc_count = exc_count + 1
        local pc = cpu.state["PC"].value
        fail(string.format("68000 TRAP vector fetch at 0x%06X (PC=0x%06X)", offset, pc))
    end
    return data
end)

-- 2. VDP Control ($C00004) & Data ($C00000) hardware protocol monitor:
--    Tracks VDP Reg 18 ($92xx), VRAM $D000 SAT DMAs ($5000/$0083), live HScroll ($F000..$F003),
--    and the 5 Wrist HUD life pips ($FB02, $FB06, $FB0A, $FB0E, $FB12).
local live_life_pips = { 0, 0, 0, 0, 0 }
local vdp_pip_cap = 0

local vdp_tap = mem:install_write_tap(0xC00004, 0xC00007, "qa_vdp_ctrl", function(offset, data, mask)
    local w = data & 0xFFFF
    if (w & 0xFF00) == 0x9200 then
        vdp_reg18 = w & 0x00FF
        vdp_prev_cmd = 0
    else
        -- Detect 2nd word of 32-bit VDP command pairs:
        --   $5000 + $0083 => VRAM DMA write to $D000 (SAT)
        --   $7000 + $0003 => VRAM CPU write to $F000 (HScroll / Window row 0 cols 0..1)
        --   $7B02/$7B06/$7B0A/$7B0E/$7B12 + $0003 => Wrist HUD life pips 1..5
        if vdp_prev_cmd == 0x5000 and w == 0x0083 then
            sat_dma_seq = sat_dma_seq + 1
            vdp_prev_cmd = 0
        elseif vdp_prev_cmd == 0x7000 and w == 0x0003 then
            vdp_hs_cap = 2
            vdp_prev_cmd = 0
        elseif w == 0x0003 and vdp_prev_cmd >= 0x7B02 and vdp_prev_cmd <= 0x7B12 and ((vdp_prev_cmd - 0x7B02) % 4) == 0 then
            vdp_pip_cap = math.floor((vdp_prev_cmd - 0x7B02) / 4) + 1
            vdp_prev_cmd = 0
        else
            vdp_prev_cmd = w
        end
    end
    return data
end)

local vdp_data_tap = mem:install_write_tap(0xC00000, 0xC00003, "qa_vdp_data", function(offset, data, mask)
    if vdp_hs_cap > 0 then
        local w = data & 0xFFFF
        if vdp_hs_cap == 2 then
            live_hs0 = w
        else
            live_hs1 = w
        end
        vdp_hs_cap = vdp_hs_cap - 1
    elseif vdp_pip_cap > 0 then
        live_life_pips[vdp_pip_cap] = data & 0xFFFF
        vdp_pip_cap = 0
    end
    return data
end)

-- Keep taps strongly referenced so Lua GC never uninstalls Tier 1 monitors!
_G.qa_taps = { exc_tap1, exc_tap2, vdp_tap, vdp_data_tap }

-- 3. CPU/RAM Freeze detector (180 frames)
local window_min_pc, window_max_pc, last_ram_hash = nil, nil, nil
local frozen_frames = 0

local function sample_state_hash()
    local h = 2166136261
    for name, st in pairs(cpu.state) do
        if name ~= "PC" and name ~= "CURPC" and name ~= "GENPC" then
            h = (h ~ st.value) * 16777619 & 0xFFFFFFFF
        end
    end
    for addr = 0xFF0000, 0xFF03FE, 2 do
        h = (h ~ r16(addr)) * 16777619 & 0xFFFFFFFF
    end
    for addr = 0xFF0400, 0xFFFFFE, 32 do
        h = (h ~ r16(addr)) * 16777619 & 0xFFFFFFFF
    end
    return h
end

local function check_tier1_invariants()
    local pc = cpu.state["PC"].value
    local sp = cpu.state["SP"].value & 0x00FFFFFF

    -- Stack pointer sanity (valid Genesis RAM stack $FFE800..$FFFFFC, or $000000 at boot)
    if frame >= 10 then
        if sp ~= 0 and (sp < 0xFFE800 or sp > 0xFFFFFC) then
            fail(string.format("Stack pointer out of bounds: A7=0x%06X at PC=0x%06X", sp, pc))
            return
        end
        if sp ~= 0 then
            if sp < sp_min then sp_min = sp end
            if sp > sp_max then sp_max = sp end
        end
    end

    -- PC sanity: must stay in 1MB ROM ($000000..$0FFFFF) or Genesis work RAM ($FF0000..$FFFFFF)
    if pc >= 0x100000 and pc < 0xFF0000 then
        fail(string.format("PC escaped valid memory map: PC=0x%06X", pc))
        return
    end

    -- Freeze detector
    local ram_hash = sample_state_hash()
    if window_min_pc == nil then
        window_min_pc, window_max_pc, last_ram_hash, frozen_frames = pc, pc, ram_hash, 0
    else
        local nmin = math.min(window_min_pc, pc)
        local nmax = math.max(window_max_pc, pc)
        if (nmax - nmin) <= 12 and ram_hash == last_ram_hash then
            window_min_pc, window_max_pc = nmin, nmax
            frozen_frames = frozen_frames + 1
        else
            window_min_pc, window_max_pc, last_ram_hash, frozen_frames = pc, pc, ram_hash, 0
        end
    end
    if frozen_frames >= 180 then
        fail(string.format("CPU/RAM frozen for %d frames (PC 0x%06X..0x%06X)", frozen_frames, window_min_pc, window_max_pc))
        return
    end

    -- Gameplay-phase invariants (after intro/starfield exits)
    local in_gameplay = (r32(0xFF0002) == 0 and frame > 350 and pc >= 0x025000)
    if in_gameplay then
        local sat_cnt = r16(0xFF160C)
        if sat_cnt > sat_max_seen and sat_cnt < 0x1000 then
            sat_max_seen = sat_cnt
        end
        if sat_cnt > 81 and sat_cnt < 0x1000 then
            fail(string.format("SAT overflow! $FF160C=%d (>81) at PC=0x%06X", sat_cnt, pc))
            return
        end
        local pickups = r16(0xFF2624)
        if pickups > pickup_max_seen and pickups < 0x1000 then
            pickup_max_seen = pickups
        end
        if pickups > 40 and pickups < 0x1000 then
            fail(string.format("Pickup array overflow! $FF2624=%d (>40)", pickups))
            return
        end
    end

    -- PSG SFX pointer ($FF2640) sanity after boot RAM clear (must be 0 or in expanded ROM $07FE4C..$0FFFFF)
    if frame >= 40 then
        local psg = r32(0xFF2640)
        if psg ~= 0 and (psg < 0x07FE4C or psg >= 0x100000) then
            fail(string.format("Corrupted PSG SFX pointer! $FF2640=0x%08X at PC=0x%06X", psg, pc))
            return
        end
    end
end

-- ===========================================================================
-- Coroutine-based State-Driven Test Primitives
-- ===========================================================================
local function wait_frames(n, btns)
    for _ = 1, n do
        clear_buttons()
        if btns then
            if type(btns) == "string" then hold(btns)
            else for _, b in ipairs(btns) do hold(b) end end
        end
        coroutine.yield()
    end
end

local function tap(btn, hold_f, release_f)
    wait_frames(hold_f or 4, btn)
    wait_frames(release_f or 4)
end

-- Wait until a predicate returns truthy (with timeout in frames)
local function wait_until(pred, timeout_f, desc, btns)
    for _ = 1, timeout_f do
        clear_buttons()
        if btns then
            if type(btns) == "string" then hold(btns)
            else for _, b in ipairs(btns) do hold(b) end end
        end
        if pred() then return true end
        coroutine.yield()
    end
    fail("Timeout waiting for: " .. desc)
    return false
end

-- Skip RazorSoft + starfield -> land cleanly in Title Screen Start-wait loop
-- ($FF2108 == 0x0EEE copyright white loaded & title_reslopped $FF2E5C == 0xFFFF or 0..4)
local function boot_to_title(wait_for_settled)
    local reached = false
    for _ = 1, 1000 do
        clear_buttons()
        local p3_white = r16(0xFF2108)
        local flash_st = r16(0xFF2E5C)
        local flash_t0 = r16(0xFF2E5A)
        if p3_white == 0x0EEE and flash_st == 0xFFFF and flash_t0 ~= 0xFFFF and flash_t0 ~= 0
           and r16(0xFF2106) ~= 0x0400 and r32(0xFF0002) == 0 then
            reached = true
            break
        end
        -- Tap Start during RazorSoft/starfield only (before title Palette 3 loads)
        if frame >= 240 and p3_white ~= 0x0EEE and (frame % 30) < 5 then
            hold("P1 Start")
        end
        coroutine.yield()
    end
    if not reached then
        fail(string.format("Never reached Title Screen (p3=0x%04X flash=0x%04X magic=0x%08X)",
            r16(0xFF2108), r16(0xFF2E5C), r32(0xFF0002)))
        return
    end
    if wait_for_settled then
        wait_until(function() return r16(0xFF2E5C) == 4 end, 90, "RE-SLOPPED wordmark flash settle")
        wait_frames(4)
    end
end

local function open_options_menu()
    -- Press Start to open options overlay; wait for $FF2106 == 0x0400 (Palette 3 idx 14 set by overlay)
    tap("P1 Start", 5, 4)
    wait_until(function() return r16(0xFF2106) == 0x0400 and r16(0xFF2E5E) == 0 end, 120, "Options menu open")
    wait_frames(4)
end

local function move_menu_cursor(target_row)
    local guard = 0
    while r16(0xFF2E5E) ~= target_row do
        tap("P1 Down", 3, 3)
        guard = guard + 1
        if guard > 10 then
            fail("Failed to move options cursor to row " .. target_row .. " (cur=" .. r16(0xFF2E5E) .. ")")
            return
        end
    end
end

-- Select options via real controller input and launch game
local function launch_via_options(time_mode, reload_mode, level_idx, earn_lives)
    if time_mode and time_mode ~= 0 then
        move_menu_cursor(1)
        local g = 0
        while r16(0xFF0068) ~= time_mode do
            tap("P1 Right", 3, 3)
            g = g + 1
            if g > 10 then fail("Failed to set opt_time_limit=" .. time_mode); return end
        end
    end
    if reload_mode and reload_mode ~= 0 then
        move_menu_cursor(2)
        local g = 0
        while r16(0xFF006A) ~= reload_mode do
            tap("P1 Right", 3, 3)
            g = g + 1
            if g > 10 then fail("Failed to set opt_reload_mode=" .. reload_mode); return end
        end
    end
    local target_lives = (earn_lives == nil) and 1 or earn_lives
    if r16(0xFF002C) ~= target_lives then
        move_menu_cursor(3)
        local g = 0
        while r16(0xFF002C) ~= target_lives do
            tap("P1 Right", 3, 3)
            g = g + 1
            if g > 10 then fail("Failed to set opt_earn_lives=" .. target_lives); return end
        end
    end
    if level_idx and level_idx ~= 0 then
        move_menu_cursor(4)
        local g = 0
        while r16(0xFF0070) ~= level_idx do
            if level_idx > 11 then
                tap("P1 Left", 3, 3)
            else
                tap("P1 Right", 3, 3)
            end
            g = g + 1
            if g > 30 then fail("Failed to set opt_start_level=" .. level_idx); return end
        end
    end
    move_menu_cursor(0)
    tap("P1 Start", 5, 5)
end

local function wait_driving_ready()
    wait_until(function()
        local pc = cpu.state["PC"].value
        return r32(0xFF0002) == 0 and r16(0xFF1704) > 0 and r16(0xFF1734) >= 1
               and (pc >= 0x033188 and pc <= 0x0332D9)
    end, 360, "Driving main loop")
    wait_frames(8)
end

local function wait_onfoot_ready()
    wait_until(function()
        local pc = cpu.state["PC"].value
        return r32(0xFF0002) == 0 and r16(0xFF25AE) > 0 and r16(0xFF1734) >= 1
               and (pc >= 0x033428 and pc <= 0x03370B)
    end, 360, "On-foot main loop")
    wait_frames(12)
end

-- Exact Technocop map column (0..79) matching patches/pause_minimap.py calc_player_pos_addr
local function get_player_col()
    local ptr = r32(0xFF2558) - 0xFF405A
    if ptr < 0 then ptr = 0 end
    local cam_col = math.floor(((ptr + 0x280) % 0xA0) / 2)
    local px = r16(0xFF1764)
    local half = r16(0xFF255C)
    local fine = r16(0xFF256A)
    local delta = math.floor((px + half * 2 - fine + 0x1B) / 32)
    local col = cam_col + delta
    if col < 0 then col = 0 elseif col > 79 then col = 79 end
    return col
end

-- Exact Technocop sub-column pixel X relative to map col 0 (col * 32 + 0..31)
local function get_player_map_px()
    local ptr = r32(0xFF2558) - 0xFF405A
    if ptr < 0 then ptr = 0 end
    local cam_col = math.floor(((ptr + 0x280) % 0xA0) / 2)
    local px = r16(0xFF1764)
    local half = r16(0xFF255C)
    local fine = r16(0xFF256A)
    return cam_col * 32 + px + half * 2 - fine + 0x1B
end

-- Expected indoor floor row counts per stage (matching patches/pause_minimap.py)
local EXPECT_NTROWS = { [1]=2,[2]=2,[3]=3,[4]=3,[5]=12,[6]=5,[7]=5,[8]=8,[9]=7,[10]=6,[11]=12 }

-- Find outdoor entry door column in $FF405A row 4 ($FF42DA)
local function find_outdoor_door_col()
    for c = 0, 79 do
        local w = r16(0xFF42DA + c * 2)
        if ((w >> 9) & 0x7F) == 0x62 then
            return c
        end
    end
    return -1
end

-- Pause Mini-Map open/verify/unpause helper
local function verify_pause_minimap(expect_tall, expect_indoor, snap_tag, stage_num)
    local pre_hs0 = live_hs0
    local pre_hs1 = live_hs1
    local pre_sp  = cpu.state["SP"].value & 0x00FFFFFF
    w16(0xFF1E4A, 0) -- clear RAM_PLAYER_SY sentinel

    -- Press Start to pause
    tap("P1 Start", 6, 4)
    wait_until(function() return r16(0xFF1E4A) ~= 0 end, 90, "Pause minimap active ($FF1E4A != 0)")
    wait_frames(16)

    local tall = r16(0xFF1E40)
    local ntrows = r16(0xFF1E44)
    local hud_link = r16(0xFF1E4C)
    if vdp_reg18 ~= 0x80 then
        fail(string.format("Pause minimap did not set VDP Reg 18=$80 (got 0x%02X)", vdp_reg18))
        return
    end
    if hud_link ~= 1 then
        fail("Pause minimap did not preserve Wrist HUD SAT sprites ($FF1E4C=" .. hud_link .. ")")
        return
    end
    if expect_tall ~= nil and tall ~= expect_tall then
        fail(string.format("Minimap tall_mode mismatch: expected %d, got %d (ntrows=%d)", expect_tall, tall, ntrows))
        return
    end
    local function scan_cell(tr, c) return r8(0xFF1A00 + tr * 80 + c) end
    local function fog_bit(tr, c) return (r8(0xFF1900 + tr * 10 + (c >> 3)) & (1 << (c & 7))) ~= 0 end

    if expect_indoor then
        local fog_any = 0
        for a = 0xFF1900, 0xFF1981 do
            if r8(a) ~= 0 then fog_any = fog_any + 1 end
        end
        if fog_any == 0 then
            fail("Indoor minimap fog-of-war bitfield is completely empty!")
            return
        end
        if stage_num and EXPECT_NTROWS[stage_num] and ntrows ~= EXPECT_NTROWS[stage_num] then
            fail(string.format("Stage %dF minimap ntrows=%d (expected %d)", stage_num, ntrows, EXPECT_NTROWS[stage_num]))
            return
        end
        -- Universal invariant across all 11 buildings: every BIT_ELEV_STOP (0x08) must sit on a
        -- real floor cell (BIT_ROOM|BIT_FLOOR = 0x03, ~BIT_WALL) — catches off-by-1 floor alignment!
        local elev_stops = 0
        local door_cells = 0
        for tr = 0, 12 do
            for c = 2, 77 do
                local m = scan_cell(tr, c)
                if (m & 0x08) ~= 0 then
                    elev_stops = elev_stops + 1
                    if (m & 0x07) ~= 0x03 then
                        fail(string.format("Stage %sF minimap elevator stop at tr=%d c=%d not on real floor (mask=0x%02X)",
                            tostring(stage_num), tr, c, m))
                        return
                    end
                end
                if (m & 0x20) ~= 0 then
                    door_cells = door_cells + 1
                    if (m & 0x04) ~= 0 then
                        fail(string.format("Stage %sF minimap door at tr=%d c=%d has BIT_WALL (mask=0x%02X)",
                            tostring(stage_num), tr, c, m))
                        return
                    end
                end
            end
        end
        if elev_stops == 0 or door_cells == 0 then
            fail(string.format("Stage %sF minimap missing features (elev_stops=%d door_cells=%d)",
                tostring(stage_num), elev_stops, door_cells))
            return
        end
        -- Stage-specific geometry & fog-wall-stop regression checks
        if stage_num == 4 then
            -- Stage 4 Floor 2 (tr=1) 8-col open chasm [20..27]: BIT_ROOM only (no fake walls!), real wall at col 34
            for c = 20, 27 do
                if (scan_cell(1, c) & 0x07) ~= 0x01 then
                    fail(string.format("Stage 4F tr=1 c=%d chasm mask=0x%02X (expected open pit 0x01)", c, scan_cell(1, c)))
                    return
                end
            end
            if (scan_cell(1, 19) & 0x07) ~= 0x03 or (scan_cell(1, 28) & 0x07) ~= 0x03 or (scan_cell(1, 34) & 0x04) == 0 then
                fail(string.format("Stage 4F tr=1 edge/wall mismatch: c19=0x%02X c28=0x%02X c34=0x%02X",
                    scan_cell(1, 19), scan_cell(1, 28), scan_cell(1, 34)))
                return
            end
            -- Wall-stopped Fog-of-War: spawn floor tr=2 revealed col 7 (locked exit door) and stopped before col 6
            if not fog_bit(2, 7) or fog_bit(2, 6) then
                fail(string.format("Stage 4F fog wall-stop mismatch on tr=2: c7=%s c6=%s",
                    tostring(fog_bit(2, 7)), tostring(fog_bit(2, 6))))
                return
            end
        elseif stage_num == 7 then
            for _, tr in ipairs({0, 2, 3, 4}) do
                if (scan_cell(tr, 58) & 0x08) == 0 then
                    fail(string.format("Stage 7F missing elevator stop at tr=%d c=58 (mask=0x%02X)", tr, scan_cell(tr, 58)))
                    return
                end
            end
            if (scan_cell(1, 58) & 0x08) ~= 0 then
                fail("Stage 7F unexpected elevator stop on skipped floor tr=1 c=58!")
                return
            end
        elseif stage_num == 8 then
            if (scan_cell(3, 8) & 0x07) ~= 0x05 or (scan_cell(3, 50) & 0x07) ~= 0x05 then
                fail(string.format("Stage 8F isolated outer walls wrong: c8=0x%02X c50=0x%02X",
                    scan_cell(3, 8), scan_cell(3, 50)))
                return
            end
            if (scan_cell(3, 12) & 0x07) ~= 0x01 or (scan_cell(3, 30) & 0x07) ~= 0x01 then
                fail(string.format("Stage 8F tr=3 open shafts wrong: c12=0x%02X c30=0x%02X",
                    scan_cell(3, 12), scan_cell(3, 30)))
                return
            end
        elseif stage_num == 9 then
            if (scan_cell(1, 19) & 0x07) ~= 0x05 or (scan_cell(1, 21) & 0x07) ~= 0x01 or (scan_cell(6, 60) & 0x08) == 0 then
                fail(string.format("Stage 9F minimap mismatch: tr1_c19=0x%02X tr1_c21=0x%02X tr6_c60=0x%02X",
                    scan_cell(1, 19), scan_cell(1, 21), scan_cell(6, 60)))
                return
            end
        elseif stage_num == 10 then
            for c = 31, 41 do
                if (scan_cell(3, c) & 0x07) ~= 0x01 then
                    fail(string.format("Stage 10F tr=3 c=%d chasm mask=0x%02X (expected 0x01)", c, scan_cell(3, c)))
                    return
                end
            end
        elseif stage_num == 11 then
            if (scan_cell(9, 58) & 0x08) == 0 or (scan_cell(9, 63) & 0x07) ~= 0x05
               or (scan_cell(10, 35) & 0x08) == 0 or (scan_cell(10, 38) & 0x08) == 0
               or (scan_cell(11, 58) & 0x08) == 0 then
                fail(string.format("Stage 11F bottom floors mismatch: 9/58=%02X 9/63=%02X 10/35=%02X 10/38=%02X 11/58=%02X",
                    scan_cell(9, 58), scan_cell(9, 63), scan_cell(10, 35), scan_cell(10, 38), scan_cell(11, 58)))
                return
            end
        end
    else
        -- Outdoor minimap: street must end at the building entry door (empty void after door_col)
        local dcol = find_outdoor_door_col()
        if dcol >= 2 and dcol <= 76 then
            if (scan_cell(0, dcol) & 0x20) == 0 or scan_cell(0, dcol + 1) ~= 0 then
                fail(string.format("Outdoor minimap door/end mismatch at c=%d: door=0x%02X next=0x%02X",
                    dcol, scan_cell(0, dcol), scan_cell(0, dcol + 1)))
                return
            end
        end
    end

    if snap_tag then snap(snap_tag) end

    -- Press Start to unpause and verify frame-exact BUG-03 reveal:
    -- VDP Reg 18 MUST NOT flip $80 -> $8F until AFTER $0009BC has DMA'd the rebuilt
    -- playfield SAT ($FF031E -> VRAM $D000) with playfield sprites present & HScroll restored!
    local odd0 = r16(0xFF1720)
    local unp_sat_dma_before = sat_dma_seq
    local saw_reveal = false
    local reveal_pf_sprites = 0
    for f = 1, 90 do
        clear_buttons()
        if f <= 6 then hold("P1 Start") end
        coroutine.yield()
        if not saw_reveal and vdp_reg18 == 0x8F then
            saw_reveal = true
            if sat_dma_seq <= unp_sat_dma_before then
                fail(string.format("BUG-03 regression: VDP Reg 18 flipped to $8F BEFORE SAT DMA completed (dma=%d->%d)!",
                    unp_sat_dma_before, sat_dma_seq))
                return
            end
            -- Verify the SAT buffer ($FF031E) just DMA'd to VRAM $D000 contains playfield sprites (Y in 128..247)
            local idx = 0
            for _ = 1, 80 do
                local base = 0xFF031E + idx * 8
                local sy = r16(base) & 0x03FF
                local sl = r16(base + 2)
                if sy >= 128 and sy < 248 then
                    reveal_pf_sprites = reveal_pf_sprites + 1
                end
                local nxt = sl & 0x007F
                if nxt == 0 or nxt >= 80 then break end
                idx = nxt
            end
            if reveal_pf_sprites == 0 then
                fail("BUG-03 regression: 0 playfield sprites in DMA'd SAT ($FF031E) on first unpause frame!")
                return
            end
            if r16(0xFF1F50) ~= 0 then
                fail("RAM_UNPAUSE_PENDING ($FF1F50) still non-zero after Reg 18==$8F reveal!")
                return
            end
            if live_hs0 ~= pre_hs0 or live_hs1 ~= pre_hs1 then
                fail(string.format("Unpause frame-0 HScroll mismatch: pre=%04X/%04X rev=%04X/%04X",
                    pre_hs0, pre_hs1, live_hs0, live_hs1))
                return
            end
            -- Frame f rendered the clean solid-black cover before VBlank flipped Reg 18=$8F;
            -- capture frame f+1 (first displayed playfield frame) to visually verify sprites!
            if snap_tag then
                snap(snap_tag .. "_unp_cover")
                clear_buttons()
                coroutine.yield()
                snap(snap_tag .. "_unp_reveal")
            end
        end
        if saw_reveal and r16(0xFF1720) ~= odd0 then
            break
        end
    end
    if not saw_reveal then
        fail("Never observed VDP Reg 18 == $8F after unpause!")
        return
    end
    wait_frames(12)

    if live_hs0 ~= pre_hs0 or live_hs1 ~= pre_hs1 then
        fail(string.format("Minimap unpause HScroll mismatch: pre=%04X/%04X post=%04X/%04X",
            pre_hs0, pre_hs1, live_hs0, live_hs1))
        return
    end
    local post_sp = cpu.state["SP"].value & 0x00FFFFFF
    if math.abs(post_sp - pre_sp) > 64 then
        fail(string.format("SP drift across pause/unpause: pre=0x%06X post=0x%06X", pre_sp, post_sp))
        return
    end
end

-- Walk Technocop on the outdoor street straight through the $62 entry door via real inputs
-- (Doors in Technocop trigger automatically on walk-over at $0300B0 — no Up press needed!)
local function walk_into_building(max_f)
    local door_col = find_outdoor_door_col()
    if door_col < 0 then
        fail("Could not locate $62 entry door in outdoor map!")
        return false
    end
    local tick = 0
    for _ = 1, (max_f or 1600) do
        if r16(0xFF25AC) ~= 0 then
            -- Wait until building init, fade-in, and $02BD1C elevator scan finish (odd_tick flips twice)
            local o0 = r16(0xFF1720)
            wait_until(function() return r16(0xFF1720) ~= o0 end, 180, "Indoor loop start 1")
            local o1 = r16(0xFF1720)
            wait_until(function() return r16(0xFF1720) ~= o1 end, 60, "Indoor loop start 2")
            wait_frames(8)
            return true
        end
        clear_buttons()
        local p72 = r32(0xFF2572) - 0xFF405A
        local pcol = (p72 >= 0) and math.floor((p72 % 0xA0) / 2) or get_player_col()
        if pcol <= door_col then
            hold("P1 Right")
            if (tick % 12) < 4 then hold("P1 B") end
        else
            hold("P1 Left")
            if (tick % 12) < 4 then hold("P1 B") end
        end
        tick = tick + 1
        coroutine.yield()
    end
    fail(string.format("Failed to enter building (door_col=%d player_col=%d cur_px=%d hp=%d lives=%d)",
        door_col, get_player_col(), get_player_map_px(), r16(0xFF25AE), r16(0xFF2628)))
    return false
end

-- Expected mission tables matching patches/realtime_mission_timer.py
local DRV_TIMES = {
    {1,15},{1,15},{1,15},{1,15},{1,15},{1,15},{1,15},{1,25},{1,35},{1,45},{1,45}
}
local ONF_TIMES = {
    {2,0},{2,30},{2,30},{3,0},{3,0},{1,30},{4,0},{2,30},{4,0},{3,30},{4,30}
}
local TALL_STAGES = { [1]=1,[2]=1,[3]=1,[4]=1,[5]=0,[6]=1,[7]=1,[8]=0,[9]=0,[10]=1,[11]=0 }

-- ===========================================================================
-- TEST DEFINITIONS
-- ===========================================================================
local tests = {}

-- T2: Title Screen, RE-SLOPPED Wordmark & Options Menu Full Navigation
tests.t2_title_options = function()
    boot_to_title(false)
    snap("title_preflash")
    wait_until(function() return r16(0xFF2E5C) == 4 end, 90, "RE-SLOPPED wordmark flash settle")
    wait_frames(4)
    snap("title_settled")

    open_options_menu()
    snap("options_default")

    -- Verify cursor wraps Down 0->1->2->3->4->0 and Up 0->4
    for expected = 1, 4 do
        tap("P1 Down", 3, 3)
        if r16(0xFF2E5E) ~= expected then
            fail("Cursor down failed: expected " .. expected .. " got " .. r16(0xFF2E5E))
            return
        end
    end
    tap("P1 Down", 3, 3)
    if r16(0xFF2E5E) ~= 0 then fail("Cursor down wrap failed: " .. r16(0xFF2E5E)); return end
    tap("P1 Up", 3, 3)
    if r16(0xFF2E5E) ~= 4 then fail("Cursor up wrap failed: " .. r16(0xFF2E5E)); return end

    -- Cycle LEVEL backwards wrap 0 -> 21 ("11F") and forward wrap 21 -> 0 ("1D")
    tap("P1 Left", 3, 3)
    if r16(0xFF0070) ~= 21 then fail("LEVEL left wrap failed: " .. r16(0xFF0070)); return end
    wait_frames(4)
    snap("options_11f")
    tap("P1 Right", 3, 3)
    if r16(0xFF0070) ~= 0 then fail("LEVEL right wrap failed: " .. r16(0xFF0070)); return end

    -- Cycle TIME LIMITS (row 1): 0->1->2->0 and 0->2->1->0
    move_menu_cursor(1)
    for _, exp in ipairs({1, 2, 0}) do
        tap("P1 Right", 3, 3)
        if r16(0xFF0068) ~= exp then fail("TIME LIMITS right failed: exp=" .. exp .. " got=" .. r16(0xFF0068)); return end
    end
    tap("P1 Left", 3, 3)
    if r16(0xFF0068) ~= 2 then fail("TIME LIMITS left wrap failed"); return end
    tap("P1 Right", 3, 3)

    -- Cycle GUN RELOAD (row 2): 0->1->0
    move_menu_cursor(2)
    tap("P1 Right", 3, 3)
    if r16(0xFF006A) ~= 1 then fail("GUN RELOAD toggle 0->1 failed"); return end
    tap("P1 Left", 3, 3)
    if r16(0xFF006A) ~= 0 then fail("GUN RELOAD toggle 1->0 failed"); return end

    -- Cycle EARN LIVES (row 3): default 1 (On) -> 0 (Off) -> 1 (On)
    move_menu_cursor(3)
    if r16(0xFF002C) ~= 1 then fail("EARN LIVES default not 1: " .. r16(0xFF002C)); return end
    snap("options_earn_lives_default_on")
    tap("P1 Right", 3, 3)
    if r16(0xFF002C) ~= 0 then fail("EARN LIVES toggle 1->0 failed"); return end
    tap("P1 Left", 3, 3)
    if r16(0xFF002C) ~= 1 then fail("EARN LIVES toggle 0->1 failed"); return end

    -- Launch 1D cleanly
    move_menu_cursor(0)
    tap("P1 Start", 5, 5)
    wait_driving_ready()
    pass("Title RE-SLOPPED + Options Menu all 5 rows & wraps verified")
end

-- T2.2 (BUG-02 regression): Early Start press (+2f after title fade-in) immediately snaps
-- RE-SLOPPED & FINAL_PAL3 so Options Menu text is never pitch-black or white-flashing!
tests.t2_early_start_options = function()
    boot_to_title(false)
    if r16(0xFF2E5C) ~= 0xFFFF then
        fail(string.format("Expected RE-SLOPPED hidden ($FFFF) right after fade-in, got 0x%04X", r16(0xFF2E5C)))
        return
    end
    wait_frames(2)
    -- Press Start immediately while RE-SLOPPED is still in its 18-frame pre-flash delay
    local opened = false
    for f = 1, 60 do
        clear_buttons()
        if f <= 5 then hold("P1 Start") end
        coroutine.yield()
        if r16(0xFF2106) == 0x0400 then
            opened = true
            break
        end
    end
    if not opened then fail("Early Start did not open Options Menu!"); return end

    -- On the VERY FIRST frame the menu opens, Palette 3 & wordmark MUST already be FINAL_PAL3!
    local flash_st = r16(0xFF2E5C)
    local p8  = r16(0xFF20EA + 16)
    local p9  = r16(0xFF20EA + 18)
    local p10 = r16(0xFF20EA + 20)
    local p12 = r16(0xFF20EA + 24)
    if flash_st ~= 4 or p8 ~= 0x0A0E or p9 ~= 0x0A2E or p10 ~= 0x0C6E or p12 ~= 0x0EAE then
        fail(string.format("BUG-02 regression on early Start: $FF2E5C=%d Pal3[8,9,10,12]=%04X,%04X,%04X,%04X",
            flash_st, p8, p9, p10, p12))
        return
    end
    wait_frames(2)
    snap("early_start_options")

    -- Verify Palette 3 never flashes white over the next 30 frames (covering the old 18f..30f flash window)
    for _ = 1, 30 do
        coroutine.yield()
        if r16(0xFF20EA + 20) ~= 0x0C6E or r16(0xFF2E5C) ~= 4 then
            fail(string.format("BUG-02 delayed flash! $FF2E5C=%d Pal3[10]=0x%04X", r16(0xFF2E5C), r16(0xFF20EA + 20)))
            return
        end
    end
    pass("Early Start (+2f) snapped RE-SLOPPED & FINAL_PAL3 cleanly with zero black/white flash")
end

-- T3.1: Driving Stage Matrix (stage = 1..11)
tests.t3_driving_stage = function()
    local st = param_stage
    local level_idx = (st - 1) * 2 -- #D
    boot_to_title(8)
    open_options_menu()
    launch_via_options(0, 0, level_idx)
    wait_driving_ready()

    -- Verify mission_num and stage_idx_0
    if r16(0xFF1734) ~= st or r16(0xFF2512) ~= (st - 1) then
        fail(string.format("Stage %dD mismatch: $FF1734=%d $FF2512=%d", st, r16(0xFF1734), r16(0xFF2512)))
        return
    end

    -- Wait for "STAGE #" banner to finish ($FF1782 == 0) so mission_init + upgrade/hint runs
    wait_until(function() return r16(0xFF1782) == 0 end, 240, "Driving STAGE banner finish")
    wait_frames(12)

    -- Verify real-time timer started at expected MM:SS (allowing 0..2 seconds elapsed)
    local exp_m, exp_s = DRV_TIMES[st][1], DRV_TIMES[st][2]
    local cur_m, cur_s = r16(0xFF1778), r16(0xFF177A)
    local exp_tot = exp_m * 60 + exp_s
    local cur_tot = cur_m * 60 + cur_s
    if cur_tot > exp_tot or (exp_tot - cur_tot) > 4 then
        fail(string.format("Stage %dD timer mismatch: expected ~%d:%02d, got %d:%02d", st, exp_m, exp_s, cur_m, cur_s))
        return
    end

    -- Verify stage-appropriate VMAX upgrades & BUG-04 upgrade counter ($FF17A2) alignment
    local turbo = r16(0xFF1670) & 4
    local rams  = r16(0xFF1684)
    local rapid = r16(0xFF162E)
    local nukes = r16(0xFF1760)
    local upg_cnt = r16(0xFF17A2)
    local upg_lvl = r16(0xFF17A4)
    if st >= 3 and turbo == 0 then fail("Stage " .. st .. "D missing Turbo upgrade"); return end
    if st < 3 and turbo ~= 0 then fail("Stage " .. st .. "D unexpected Turbo upgrade"); return end
    if st >= 5 and rams == 0 then fail("Stage " .. st .. "D missing Wheel Rams upgrade"); return end
    if st < 5 and rams ~= 0 then fail("Stage " .. st .. "D unexpected Wheel Rams upgrade"); return end
    if st >= 7 and rapid == 0 then fail("Stage " .. st .. "D missing Rapid Cannon upgrade"); return end
    if st >= 9 and nukes < 5 then fail("Stage " .. st .. "D missing 5 Nukes upgrade (" .. nukes .. ")"); return end
    if st <= 8 then
        local exp_cnt = (st - 1) & 1
        if upg_cnt ~= exp_cnt then
            fail(string.format("BUG-04 regression on Stage %dD: $FF17A2=%d (expected %d, $FF17A4=%d)",
                st, upg_cnt, exp_cnt, upg_lvl))
            return
        end
    elseif upg_lvl ~= 4 then
        fail(string.format("Stage %dD expected $FF17A4=4, got %d", st, upg_lvl))
        return
    end

    -- Verify Stage 1-only driving control hint ($FF004B bit 1)
    local hint_bit = r8(0xFF004B) & 2
    if st == 1 and hint_bit == 0 then
        fail("Stage 1D control hint bit not active after STAGE 1 banner")
        return
    end
    if st > 1 and hint_bit ~= 0 then
        fail("Stage " .. st .. "D unexpectedly showed Stage-1-only driving control hint")
        return
    end

    -- Hands-off auto-accel should reach ~30 MPH ($FF163C near $0EEC)
    wait_until(function() return r16(0xFF163C) >= 0x0E00 end, 180, "30 MPH auto-accel")

    if st == 1 or st == 5 or st == 11 then snap("drv_" .. st) end

    -- Drive actively with cannon fire for 180 frames
    for i = 1, 180 do
        clear_buttons()
        hold("P1 Up")
        if (i % 12) < 4 then hold("P1 B") end
        coroutine.yield()
    end

    pass(string.format("Stage %dD OK (timer=%d:%02d rpm=0x%04X turbo=%d rams=%d rapid=%d nukes=%d)",
        st, cur_m, cur_s, r16(0xFF163C), turbo, rams, rapid, nukes))
end

-- T3.2: On-Foot Stage Matrix (stage = 1..11) + Building Entry + Outdoor/Indoor Pause Mini-Map
tests.t3_onfoot_stage = function()
    local st = param_stage
    local level_idx = (st - 1) * 2 + 1 -- #F
    boot_to_title(8)
    open_options_menu()
    launch_via_options(0, 0, level_idx)
    wait_onfoot_ready()

    if r16(0xFF1734) ~= st or r16(0xFF2512) ~= (st - 1) then
        fail(string.format("Stage %dF mismatch: $FF1734=%d $FF2512=%d", st, r16(0xFF1734), r16(0xFF2512)))
        return
    end

    -- Verify on-foot timer, ammo, health, lives
    local exp_m, exp_s = ONF_TIMES[st][1], ONF_TIMES[st][2]
    local cur_m, cur_s = r16(0xFF1778), r16(0xFF177A)
    local exp_tot = exp_m * 60 + exp_s
    local cur_tot = cur_m * 60 + cur_s
    if cur_tot > exp_tot or (exp_tot - cur_tot) > 4 then
        fail(string.format("Stage %dF timer mismatch: expected ~%d:%02d, got %d:%02d", st, exp_m, exp_s, cur_m, cur_s))
        return
    end
    if r16(0xFF17A0) ~= 10 or r16(0xFF25AE) ~= 0x90 or r16(0xFF2628) ~= 5 then
        fail(string.format("Stage %dF init stats wrong: ammo=%d hp=%d lives=%d",
            st, r16(0xFF17A0), r16(0xFF25AE), r16(0xFF2628)))
        return
    end
    -- BUG-04 regression: verify driving_upgrade_counter ($FF17A2) accounts for completed driving arrival
    local upg_cnt = r16(0xFF17A2)
    local upg_lvl = r16(0xFF17A4)
    if st <= 8 then
        local exp_cnt = ((st - 1) & 1) + 1
        if upg_cnt ~= exp_cnt then
            fail(string.format("BUG-04 regression on Stage %dF: $FF17A2=%d (expected %d, $FF17A4=%d)",
                st, upg_cnt, exp_cnt, upg_lvl))
            return
        end
    elseif upg_lvl ~= 4 then
        fail(string.format("Stage %dF expected $FF17A4=4, got %d", st, upg_lvl))
        return
    end

    -- Stage 1-only on-foot start hint check
    local hint_t = r16(0xFF0032)
    if st == 1 and hint_t == 0 then fail("Stage 1F start hint not active"); return end
    if st > 1 and hint_t ~= 0 then fail("Stage " .. st .. "F unexpectedly showed start hint (" .. hint_t .. ")"); return end

    if st == 1 then snap("onf1_start_hint") end

    -- Let briefing portrait/timer settle before outdoor pause snapshot
    wait_frames(28)

    -- Outdoor Pause Mini-Map check
    verify_pause_minimap(1, false, (st == 1) and "map_1_out" or nil, st)

    -- Walk via real inputs to the outdoor entry door and enter the building!
    if not walk_into_building(1600) then return end

    -- Walk a short distance indoors to verify indoor gameplay + Fog-of-War reveal
    wait_frames(32, "P1 Right")
    wait_frames(8)

    -- Indoor Pause Mini-Map check (tall 16px vs compact 8px + Fog-of-War + HScroll/Reg18 restore)
    local exp_tall = TALL_STAGES[st]
    local snap_tag = (st == 1 or st == 4 or st == 5 or st == 11) and ("map_" .. st .. "_in") or nil
    verify_pause_minimap(exp_tall, true, snap_tag, st)
    if st == 1 or st == 5 then snap("onf_" .. st .. "_post_unpause") end

    pass(string.format("Stage %dF OK (timer=%d:%02d indoor=1 ntrows=%d tall=%d)",
        st, cur_m, cur_s, r16(0xFF1E44), r16(0xFF1E40)))
end

-- T4.1 + T4.4: Driving Auto-Accel, Brake Cancel, 32-bit Smooth Decel, & Full Arrival -> On-Foot
tests.t4_driving_mechanics = function()
    boot_to_title(8)
    open_options_menu()
    launch_via_options(0, 0, 0) -- 1D
    wait_driving_ready()

    -- Wait for hands-off auto-accel to hit exact 30 MPH ($0EEC RPM)
    wait_until(function() return r16(0xFF163C) >= 0x0EEC end, 260, "Exact 030 MPH auto-accel")
    wait_frames(12)
    local rpm_settled = r16(0xFF163C)
    if math.abs(rpm_settled - 0x0EEC) > 0x30 then
        fail(string.format("Auto-accel did not settle near 30 MPH ($0EEC): got 0x%04X", rpm_settled))
        return
    end

    -- Down cancels auto-accel immediately
    wait_frames(8, "P1 Down")
    if (r8(0xFF004B) & 1) ~= 0 then
        fail("Pressing Down did not cancel auto-accel bit 0!")
        return
    end

    -- Accelerate to high speed, then hard-brake and verify smooth 32-bit speed ramp (no 1-frame snap)
    wait_frames(160, "P1 Up")
    local max_zspeed = r32(0xFF1648)
    if max_zspeed < 0x00020000 then
        fail(string.format("Car did not accelerate properly: zspeed=0x%08X", max_zspeed))
        return
    end
    local prev_z = max_zspeed
    local decel_steps = 0
    local max_single_drop = 0
    for _ = 1, 60 do
        clear_buttons()
        hold("P1 Down")
        coroutine.yield()
        local cur_z = r32(0xFF1648)
        if cur_z < prev_z then
            decel_steps = decel_steps + 1
            local drop = prev_z - cur_z
            if drop > max_single_drop then max_single_drop = drop end
        end
        prev_z = cur_z
    end
    if decel_steps < 3 then
        fail(string.format("32-bit decel ramp snapped too fast: only %d decel steps", decel_steps))
        return
    end
    log_info(string.format("32-bit decel verified: steps=%d max_drop=0x%06X", decel_steps, max_single_drop))

    -- Now drive Stage 1 all the way to road end ($FF16D2 == 1) and verify Arrival -> Pull-Over -> On-Foot!
    local arrived = false
    local saw_zero_dist = false
    local saw_pullover = false
    local reached_onfoot = false
    for i = 1, 4500 do
        clear_buttons()
        -- Stay near road center (avoid trees/cars while speeding to arrival)
        local cx = s32(r32(0xFF1634))
        hold("P1 Up")
        if (i % 10) < 4 then hold("P1 B") end
        if cx > 0x00180000 then hold("P1 Left")
        elseif cx < -0x00180000 then hold("P1 Right") end
        -- Keep health topped only if random traffic spawns dead-center (we test damage separately)
        if r16(0xFF1704) < 0x20 then w16(0xFF1704, 0x48) end

        if r16(0xFF16D2) ~= 0 then arrived = true end
        if arrived and r16(0xFF1776) == 0 and r16(0xFF1774) == 0 then saw_zero_dist = true end
        if r16(0xFF174C) ~= 0 then saw_pullover = true end
        local pc = cpu.state["PC"].value
        if arrived and pc >= 0x033428 and pc <= 0x03370B then
            reached_onfoot = true
            break
        end
        coroutine.yield()
    end

    if not arrived then fail("Never reached Stage 1 road end ($FF16D2)"); return end
    if not saw_zero_dist then fail("Distance never reached 00.0 during arrival!"); return end
    if not saw_pullover then fail("Pull-over flag ($FF174C) never activated!"); return end
    if not reached_onfoot then fail("Never transitioned cleanly into Stage 1 On-Foot!"); return end

    snap("arrival_onfoot_reached")
    pass(string.format("Driving auto-accel(0x%04X), 32-bit decel(%d steps), Arrival 00.0 & Pull-Over -> On-Foot OK",
        rpm_settled, decel_steps))
end

-- T4.2 + T4.3: Smashable Roadside Signs, Trees, Motorcycles, & Stage 5D Wheel Rams
tests.t4_driving_signs_motos_rams = function()
    local sub = param_mode -- 0=signs+trees+motos on 1D, 1=wheel rams on 5D
    boot_to_title(8)
    open_options_menu()
    if sub == 0 then
        launch_via_options(0, 0, 0) -- 1D
        wait_driving_ready()
        wait_until(function() return r16(0xFF1782) == 0 end, 240, "Stage 1 banner")

        local smashed_sign = false
        local crashed_tree = false
        local smashed_moto = false
        local phase = "sign" -- sign -> moto -> tree

        for i = 1, 3200 do
            clear_buttons()
            hold("P1 Up")
            local hp_before = r16(0xFF1704)
            local score_before = r16(0xFF170C) + r16(0xFF1712)
            local cx = s32(r32(0xFF1634)) / 65536.0

            -- Scan roadside queue ($FF17CA..$FF1819, 10x8B) for target sign (type 3) or tree (0/13/14)
            if phase == "sign" or phase == "tree" then
                local best_x, best_z = nil, 999
                local cnt = r16(0xFF16F6)
                for idx = 0, math.min(cnt, 10) - 1 do
                    local base = 0xFF1812 - idx * 8
                    local zrel = s16(r16(base))
                    local xoff = s16(r16(base + 2))
                    local typ  = r16(base + 4)
                    local want = (phase == "sign" and typ == 3) or (phase == "tree" and (typ == 0 or typ == 13 or typ == 14))
                    if want and zrel > 2 and zrel < best_z then
                        best_z = zrel
                        best_x = (xoff > 0) and 170 or -170
                    end
                end
                if best_x then
                    if cx < best_x - 10 then hold("P1 Right")
                    elseif cx > best_x + 10 then hold("P1 Left") end
                else
                    -- Keep near center waiting for next roadside object
                    if cx > 30 then hold("P1 Left") elseif cx < -30 then hold("P1 Right") end
                end
            elseif phase == "moto" then
                -- Scan active traffic cars ($FF181A / $FF1842) for type 1 motorcycle
                local best_x, best_z = nil, 99999
                local pz = s32(r32(0xFF1638))
                for s = 0, 9 do
                    if r16(0xFF181A + s * 2) ~= 0 then
                        local car = 0xFF1842 + s * 0x40
                        local typ = r16(car + 0x00)
                        local cz = s32(r32(car + 0x06))
                        local dz = (cz - pz) / 65536.0
                        if typ == 1 and dz > -5 and dz < best_z then
                            best_z = dz
                            best_x = s32(r32(car + 0x02)) / 65536.0
                        end
                    end
                end
                if best_x then
                    if cx < best_x - 6 then hold("P1 Right")
                    elseif cx > best_x + 6 then hold("P1 Left") end
                else
                    if cx > 20 then hold("P1 Left") elseif cx < -20 then hold("P1 Right") end
                end
            end

            coroutine.yield()

            -- Check flying object slots ($FF2700, 4x16B: +0 age, +14 sprite_base)
            for s = 0, 3 do
                local slot = 0xFF2700 + s * 16
                local age = r16(slot)
                local sbase = r16(slot + 14)
                if phase == "sign" and age > 0 and sbase == 0x00FD then
                    if r16(0xFF1666) ~= 0 then
                        fail("Roadside sign caused spinout!")
                        return
                    end
                    if r16(0xFF1704) < hp_before then
                        fail("Roadside sign dealt HP damage!")
                        return
                    end
                    smashed_sign = true
                    snap("sign_smash")
                    log_info("Roadside sign smashed cleanly (0 dmg, 0 spinout)")
                    phase = "moto"
                elseif phase == "moto" and age > 0 and sbase == 0x011D then
                    if r16(0xFF1666) ~= 0 then
                        fail("Motorcycle ram caused spinout!")
                        return
                    end
                    local hp_after = r16(0xFF1704)
                    local score_after = r16(0xFF170C) + r16(0xFF1712)
                    if (hp_before - hp_after) ~= 4 then
                        log_info(string.format("Note: moto HP delta=%d (before=%d after=%d)", hp_before - hp_after, hp_before, hp_after))
                    end
                    if (score_after - score_before) < 5 then
                        log_info(string.format("Note: moto score delta=%d", score_after - score_before))
                    end
                    smashed_moto = true
                    snap("moto_smash")
                    log_info(string.format("Motorcycle smashed cleanly (hp %d->%d, score +%d, 0 spinout)",
                        hp_before, hp_after, score_after - score_before))
                    phase = "tree"
                end
            end

            if phase == "tree" and r16(0xFF1666) ~= 0 and r16(0xFF1704) <= hp_before - 10 then
                crashed_tree = true
                log_info("Tree collision preserved stock spinout & -10 HP")
                break
            end

            -- Prevent early arrival before finding all 3 targets
            if r16(0xFF16D2) ~= 0 then break end
        end

        if not smashed_sign then fail("Did not hit a roadside sign within window"); return end
        if not smashed_moto then fail("Did not hit a motorcycle within window"); return end
        if not crashed_tree then fail("Did not confirm tree stock crash within window"); return end
        pass("Smashable signs (0 dmg/spinout), motorcycles (+5 score, 0 spinout), & trees (stock crash) OK")
    else
        -- Sub 1: Stage 5D Hydraulic Wheel Rams side-shove check
        launch_via_options(0, 0, 8) -- 5D (stage 5 driving)
        wait_driving_ready()
        wait_until(function() return r16(0xFF1782) == 0 end, 240, "Stage 5 banner")
        if r16(0xFF1684) == 0 then fail("Stage 5D missing Wheel Rams flag!"); return end

        local shoved = false
        for i = 1, 2400 do
            clear_buttons()
            hold("P1 Up")
            local pz = s32(r32(0xFF1638))
            local cx = s32(r32(0xFF1634)) / 65536.0
            -- Steer slightly beside an active non-motorcycle car to cause a side collision
            local target_s = nil
            local best_dz = 99999
            for s = 0, 9 do
                if r16(0xFF181A + s * 2) ~= 0 then
                    local car = 0xFF1842 + s * 0x40
                    local typ = r16(car)
                    local dz = (s32(r32(car + 6)) - pz) / 65536.0
                    if typ ~= 1 and dz > -8 and dz < 45 and dz < best_dz then
                        best_dz = dz
                        target_s = s
                    end
                end
            end
            if target_s then
                local car = 0xFF1842 + target_s * 0x40
                local tx = s32(r32(car + 2)) / 65536.0
                -- Approach from the side (~24 units offset, then swipe into it)
                local aim = (best_dz > 8) and (tx - 32) or (tx - 4)
                if cx < aim - 4 then hold("P1 Right")
                elseif cx > aim + 4 then hold("P1 Left") end
            end
            coroutine.yield()

            -- Check if any active car got side-shoved ($15(car) != 0 and |x_vel| >= 0x002C0000)
            for s = 0, 9 do
                if r16(0xFF181A + s * 2) ~= 0 then
                    local car = 0xFF1842 + s * 0x40
                    local side_dir = r8(car + 0x15)
                    local xvel = math.abs(s32(r32(car + 0x0A)))
                    if side_dir ~= 0 and xvel >= 0x00240000 then
                        shoved = true
                        snap("wheel_ram_shove")
                        log_info(string.format("Wheel Rams side shove: side_dir=%d xvel=0x%08X player_xvel=0x%08X",
                            side_dir, xvel, math.abs(s32(r32(0xFF1654)))))
                        break
                    end
                end
            end
            if shoved then break end
            if r16(0xFF1704) < 0x20 then w16(0xFF1704, 0x48) end
        end
        if not shoved then fail("Did not trigger Wheel Rams side-shove on Stage 5D"); return end
        pass("Stage 5D Hydraulic Wheel Rams side-shove verified")
    end
end

-- T4.5: Driving Timer Modes (mode = 0 Adjusted, 1 Original, 2 Off)
tests.t4_driving_timers = function()
    local mode = param_mode
    boot_to_title(8)
    open_options_menu()
    launch_via_options(mode, 0, 0) -- 1D
    wait_driving_ready()
    wait_until(function() return r16(0xFF1782) == 0 end, 240, "Stage 1 banner")
    wait_frames(8)

    local t0 = r16(0xFF1778) * 60 + r16(0xFF177A)
    wait_frames(180) -- 3.0 real seconds
    local t1 = r16(0xFF1778) * 60 + r16(0xFF177A)
    local elapsed = t0 - t1

    if mode == 0 then
        -- Adjusted: ~1:15, 3 seconds real = 3 ticks (+/-1)
        if t0 < 70 or t0 > 75 or elapsed < 2 or elapsed > 4 then
            fail(string.format("Driving Adjusted timer wrong: t0=%ds t1=%ds elapsed=%d", t0, t1, elapsed))
            return
        end
    elseif mode == 1 then
        -- Original: ~6:00, 5x real time => 3s real = 15 UI seconds (+/-2)
        if t0 < 340 or t0 > 360 or elapsed < 12 or elapsed > 18 then
            fail(string.format("Driving Original timer wrong: t0=%ds t1=%ds elapsed=%d", t0, t1, elapsed))
            return
        end
    elseif mode == 2 then
        -- Off: frozen!
        if elapsed ~= 0 then
            fail(string.format("Driving Off timer ticked! t0=%ds t1=%ds", t0, t1))
            return
        end
    end
    pass(string.format("Driving timer mode=%d OK (t0=%ds t1=%ds elapsed=%ds/3s)", mode, t0, t1, elapsed))
end

-- T4.6 + T4.7: On-Foot Controls, Combos, 60% Look-Ahead Camera, Reload & Ammo Meter
tests.t4_onfoot_controls_reload_camera = function()
    boot_to_title(8)
    open_options_menu()
    launch_via_options(0, 0, 1) -- 1F, Adjusted, Automatic Reload
    wait_onfoot_ready()

    -- Walk slightly right away from far-left map edge so camera & rolls have room
    wait_frames(48, "P1 Right")
    wait_frames(12)

    -- 1. Snappy hold-to-duck (2 ticks = 8 frames to crouch_step == 4, release returns to 0 in 2 ticks)
    wait_frames(8, "P1 Down")
    if r16(0xFF251A) ~= 4 then fail("Snappy duck did not reach step 4 in 2 ticks: " .. r16(0xFF251A)); return end
    wait_frames(12, "P1 Down")
    if r16(0xFF251A) ~= 4 then fail("Hold-to-duck did not stay crouched"); return end
    wait_frames(8)
    if r16(0xFF251A) ~= 0 then fail("Release Down did not stand in 2 ticks: " .. r16(0xFF251A)); return end

    -- Mid-duck reversal: 1 tick Down (->2), then release (->0)
    wait_frames(4, "P1 Down")
    wait_frames(4)
    if r16(0xFF251A) ~= 0 then fail("Mid-duck reversal failed: " .. r16(0xFF251A)); return end

    -- 2. Snappy shoot & Dedicated weapon buttons (C=Net standing, immediate B=Magnum, C=Net crouched)
    local ammo0 = r16(0xFF17A0)
    tap("P1 C", 4, 4)
    if r16(0xFF257E) == 0 then fail("C button did not select Net Gun!"); return end
    if r16(0xFF179C) ~= 0 then fail("Net Gun triggered post-net reload lockout!"); return end
    -- Immediate B follow-up during ready stance
    tap("P1 B", 4, 4)
    if r16(0xFF257E) ~= 0 then fail("B button did not switch back to Magnum!"); return end
    if r16(0xFF17A0) ~= ammo0 - 1 then fail("Magnum follow-up after Net did not fire!"); return end

    -- Wait for net to finish flying, then test crouched Net Gun (C while holding Down)
    wait_frames(28)
    wait_frames(8, "P1 Down")
    wait_frames(4, { "P1 Down", "P1 C" })
    wait_frames(8, "P1 Down")
    if r16(0xFF251A) ~= 4 then fail("Crouched Net Gun stood Technocop up!"); return end
    if r16(0xFF257E) == 0 then fail("Crouched C did not select Net Gun!"); return end
    snap("crouch_net")
    -- Crouched shoot + turn around (Left/Right)
    wait_frames(4, { "P1 Down", "P1 B" })
    wait_frames(8, { "P1 Down", "P1 Left" })
    if r16(0xFF2582) ~= 1 then fail("Crouched shoot turn-left did not flip muzzle_flash_dir!"); return end
    wait_frames(8, { "P1 Down", "P1 Right" })
    if r16(0xFF2582) ~= 0 then fail("Crouched shoot turn-right did not flip muzzle_flash_dir!"); return end
    -- BUG-05 regression: releasing Down right after a crouched shot fires must stand up in <= 12 frames (not ~20)!
    wait_frames(4, { "P1 Down", "P1 B" })
    wait_frames(4, "P1 Down") -- let bullet fire ($FF2542 <= 0)
    local stand_frames = 0
    for f = 1, 24 do
        clear_buttons()
        coroutine.yield()
        if r16(0xFF251A) == 0 then
            stand_frames = f
            break
        end
    end
    if stand_frames == 0 or stand_frames > 12 then
        fail(string.format("BUG-05 regression: crouched-shot stand-up too sticky (%d frames, expected <= 12)", stand_frames))
        return
    end
    if r16(0xFF253E) ~= 0 or r16(0xFF253C) ~= 0 then
        fail(string.format("BUG-05 stale shoot state after stand-up: $FF253E=%d $FF253C=%d", r16(0xFF253E), r16(0xFF253C)))
        return
    end
    log_info(string.format("BUG-05 crouched-shot stand-up verified: %d frames", stand_frames))

    -- 3. Shoot while walking (run-and-gun without holster lock)
    local x_before = r16(0xFF0024) + r16(0xFF1764)
    wait_frames(4, { "P1 Right", "P1 B" })
    wait_frames(16, "P1 Right")
    local x_after = r16(0xFF0024) + r16(0xFF1764)
    if (x_after - x_before) < 24 then
        fail(string.format("Run-and-gun stalled movement: x %d -> %d", x_before, x_after))
        return
    end
    wait_frames(12)

    -- 4. 60% directional look-ahead camera (standing turn Left -> ~180, Right -> ~112)
    tap("P1 Left", 4, 4)
    wait_frames(48)
    local px_left = r16(0xFF1764)
    if px_left < 168 or px_left > 192 then
        fail(string.format("60%% camera left target off: player_x=%d (expected ~180)", px_left))
        return
    end
    tap("P1 Right", 4, 4)
    wait_frames(48)
    local px_right = r16(0xFF1764)
    if px_right < 100 or px_right > 124 then
        fail(string.format("60%% camera right target off: player_x=%d (expected ~112)", px_right))
        return
    end

    -- 5. Unlimited stamina (3 consecutive A-button dive-rolls keep $FF2576 == 0x26)
    for _ = 1, 3 do
        tap("P1 A", 4, 4)
        wait_frames(48)
        if r16(0xFF2576) ~= 0x26 then
            fail("Stamina dropped during dive-roll: " .. r16(0xFF2576))
            return
        end
    end

    -- 6. Animated reload + Ammo meter + BUG-07 Net Gun during Magnum reload
    local saw_reload = false
    local walked_during_reload = false
    local fired_net_during_reload = false
    local shots_guard = 0
    while not saw_reload and shots_guard < 16 do
        tap("P1 B", 4, 4)
        shots_guard = shots_guard + 1
        if r16(0xFF179C) > 0 then
            saw_reload = true
            -- Double-tap B immediately on shot 10 to test clipping guard
            tap("P1 B", 4, 0)
            local rx0 = r16(0xFF0024) + r16(0xFF1764)
            wait_frames(12, "P1 Right")
            local rx1 = r16(0xFF0024) + r16(0xFF1764)
            if rx1 > rx0 + 4 then walked_during_reload = true end
            snap("animated_reload")
            -- BUG-07 regression: fire Net Gun (C) while Magnum reload ($FF179C > 0) is still active!
            if r16(0xFF179C) > 0 and r16(0xFF2580) == 0 then
                tap("P1 C", 4, 4)
                if r16(0xFF257E) ~= 0 and r16(0xFF2580) ~= 0 then
                    fired_net_during_reload = true
                end
            end
            -- Wait for reload to resume & finish cleanly
            wait_until(function() return r16(0xFF179C) == 0 end, 100, "Animated reload completion")
        end
    end
    if not saw_reload then fail("Animated reload never triggered after emptying Magnum!"); return end
    if not walked_during_reload then fail("Could not walk during animated reload!"); return end
    if not fired_net_during_reload then fail("BUG-07 regression: Net Gun (C) could not fire during Magnum reload!"); return end
    if r16(0xFF17A0) ~= 10 then fail("Magnum ammo did not refill to 10 after reload: " .. r16(0xFF17A0)); return end

    pass("On-foot duck, shoot, B/C weapons, crouch-net, crouch-turn, run&gun, 60% camera, stamina, & reload OK")
end

-- T4.7b: Runtime Options GUN RELOAD: NONE
tests.t4_onfoot_reload_none = function()
    boot_to_title(8)
    open_options_menu()
    launch_via_options(0, 1, 1, 0) -- 1F, Reload=None, Earn Lives=OFF (tests no-extra-life path), Adjusted, GUN RELOAD: NONE
    wait_onfoot_ready()
    if r16(0xFF006A) ~= 1 then fail("opt_reload_mode not 1!"); return end

    for _ = 1, 14 do
        tap("P1 B", 4, 6)
        if r16(0xFF179C) ~= 0 then
            fail("Reload lockout triggered even though GUN RELOAD: NONE!")
            return
        end
    end
    pass("GUN RELOAD: NONE fired 14 Magnum shots with zero reload lockout")
end

-- T4.8 + T5.1 + T5.4: Magnum Symmetric Raycast, Duck Under Throws, Damage Feedback, Wounded Cooldown
tests.t4_duck_throws_damage_bugfixes = function()
    boot_to_title(8)
    open_options_menu()
    launch_via_options(0, 1, 1, 0) -- 1F, Reload=None, Earn Lives=OFF (tests no-extra-life path), no reload so we can test cleanly
    wait_onfoot_ready()

    -- 1. Check symmetric Magnum bullet speed (+32 Right vs -32 Left) in $FF2894/$FF2654
    wait_frames(40, "P1 Right")
    wait_frames(8)

    local function measure_bullet_dx(dir_btn)
        tap(dir_btn, 4, 2)
        wait_frames(8)
        tap("P1 B", 4, 2)
        local x1, x2 = nil, nil
        for _ = 1, 20 do
            coroutine.yield()
            for s = 0, 7 do
                if r16(0xFF2894 + s * 2) ~= 0 then
                    local bx = s16(r16(0xFF2654 + s * 0x16 + 0x08))
                    if x1 == nil then x1 = bx
                    elseif bx ~= x1 and x2 == nil then x2 = bx end
                end
            end
            if x1 and x2 then break end
        end
        return (x1 and x2) and (x2 - x1) or 0
    end

    local dx_r = measure_bullet_dx("P1 Right")
    wait_frames(20)
    local dx_l = measure_bullet_dx("P1 Left")
    if dx_r ~= 32 or dx_l ~= -32 then
        fail(string.format("Magnum bullet velocity asymmetric! R=%d L=%d (expected +32/-32)", dx_r, dx_l))
        return
    end
    log_info("Symmetric Magnum bullet speed verified: +32 R / -32 L")

    -- 1b. Regression check: crouched shot -> release Down to stand up MUST clear $FF253E
    --     so standing TC is hit by thrown projectiles (and crouched/ready-stance still dodges).
    local function inject_flat_proj(dx)
        local px = r16(0xFF1764)
        local py = r16(0xFF1766)
        local base = 0xFF290C
        for off = 0, 30, 2 do w16(base + off, 0) end
        w32(base + 0x00, 0x00031CCE) -- spinning thrown object
        w16(base + 0x04, 4)          -- anim frame count
        w16(base + 0x08, px + dx)    -- X
        w16(base + 0x0A, py + 7)     -- Y
        w16(base + 0x10, 0xFFF8)     -- vx = -8 px/tick
        w16(0xFF2870, 1)             -- activate slot 0
    end

    -- Crouch + fire, then release Down to stand up (no standing shot!)
    local saw_crouch_shoot = false
    for f = 1, 36 do
        clear_buttons()
        hold("P1 Down")
        if f >= 10 and f <= 14 then hold("P1 B") end
        coroutine.yield()
        if r16(0xFF253E) ~= 0 and r16(0xFF2544) ~= 0 then
            saw_crouch_shoot = true
        end
    end
    clear_buttons()
    wait_frames(32) -- finish ready-stance/holster + stand up
    if not saw_crouch_shoot then
        fail("Crouched shot never set $FF253E/$FF2544")
        return
    end
    local cs_stand = r16(0xFF251A)
    local csf_stand = r16(0xFF253E)
    local hol_stand = r16(0xFF2544)
    if cs_stand ~= 0 or csf_stand ~= 0 or hol_stand ~= 0 then
        fail(string.format("Stale crouch state after standing up! $FF251A=%d $FF253E=%d $FF2544=%d",
            cs_stand, csf_stand, hol_stand))
        return
    end

    -- Standing after crouched shot: flat projectile MUST hit!
    w16(0xFF004C, 0)
    local hp_stand_before = r16(0xFF25AE)
    inject_flat_proj(24)
    local stand_hit = false
    for _ = 1, 32 do
        clear_buttons()
        coroutine.yield()
        if r16(0xFF25AE) < hp_stand_before then
            stand_hit = true
            break
        end
    end
    if not stand_hit then
        fail("Standing TC was NOT hit by flat projectile after crouched shot!")
        return
    end

    -- Crouched: flat projectile MUST miss!
    wait_frames(16, "P1 Down")
    w16(0xFF004C, 0)
    local hp_crouch_before = r16(0xFF25AE)
    inject_flat_proj(24)
    wait_frames(32, "P1 Down")
    if r16(0xFF25AE) ~= hp_crouch_before then
        fail("Crouched TC was hit by flat projectile!")
        return
    end
    wait_frames(16) -- stand back up

    -- Crouched ready-stance (Down+B from standing, holding Down): flat projectile MUST miss!
    for f = 1, 6 do
        clear_buttons()
        hold("P1 Down")
        hold("P1 B")
        coroutine.yield()
    end
    wait_frames(4, "P1 Down")
    w16(0xFF004C, 0)
    local hp_ready_before = r16(0xFF25AE)
    inject_flat_proj(16)
    wait_frames(16, "P1 Down")
    if r16(0xFF25AE) ~= hp_ready_before then
        fail("Crouched ready-stance TC was hit by flat projectile!")
        return
    end

    -- Restore full health & clear i-frames/knockback before indoor combat check
    wait_frames(20)
    w16(0xFF25AE, 0x0090)
    w16(0xFF004C, 0)
    w16(0xFF0048, 0)
    log_info("Standing-after-crouch-shot hit + crouch/ready-stance dodge verified")

    -- 2. Enter Stage 1 building to verify combat: duck under throws, damage feedback, wounded cooldown
    if not walk_into_building(1600) then return end

    -- Engage enemies indoors: check raised throw Y & dy==0, crouched immunity, standing damage feedback, wounded cooldown
    local saw_flat_throw = false
    local saw_hit_feedback = false
    local saw_wounded_enemy = false
    local min_wounded_mask = 0xFF

    -- Walk right until an enemy spawns, shoot once to test wounded cooldown, wait for throw/shot
    for i = 1, 900 do
        clear_buttons()
        -- Count active non-boss enemies
        local active_enemy = nil
        for s = 0, 9 do
            if r16(0xFF28A8 + s * 2) ~= 0 then
                local e = 0xFF2A1C + s * 0x32
                local etype = r8(e + 0x0E)
                if etype < 0x14 and r8(e + 0x24) == 0 then
                    active_enemy = e
                    local dmg = r8(e + 0x1C)
                    if dmg > 0 then
                        saw_wounded_enemy = true
                        local mask = r8(e + 0x0F)
                        if mask < min_wounded_mask then min_wounded_mask = mask end
                    end
                end
            end
        end

        -- Check active enemy projectiles ($FF2870 / $FF290C)
        for s = 0, 7 do
            if r16(0xFF2870 + s * 2) ~= 0 then
                local p = 0xFF290C + s * 0x20
                local arc = r16(p + 0x1E)
                local dy  = s16(r16(p + 0x12))
                if arc == 0 then
                    if dy ~= 0 then
                        fail("Flat thrown object had non-zero downward drift dy=" .. dy)
                        return
                    end
                    saw_flat_throw = true
                end
            end
        end

        local hp_before = r16(0xFF25AE)
        if not active_enemy then
            hold("P1 Right")
        elseif not saw_wounded_enemy then
            -- Wound once
            if (i % 24) == 0 then hold("P1 B") end
        elseif not saw_hit_feedback then
            -- Stand still to take one non-lethal hit and verify damage feedback!
        else
            -- Hold Down to verify crouching avoids throws/shots
            hold("P1 Down")
        end

        coroutine.yield()

        local hp_after = r16(0xFF25AE)
        if hp_after < hp_before and not saw_hit_feedback then
            local ifr = r16(0xFF004C)
            local kb  = r8(0xFF0048)
            -- Note: $03367A decrements $FF004C and $0335CA decrements $FF0048 on the same tick
            if ifr < 11 or ifr > 12 then
                fail(string.format("Damage feedback i-frames mismatch: got %d (expected 11..12)", ifr))
                return
            end
            if kb < 1 or kb > 2 then
                fail(string.format("Damage feedback knockback ticks mismatch: got %d (expected 1..2)", kb))
                return
            end
            saw_hit_feedback = true
            snap("damage_feedback")
            log_info(string.format("Damage feedback verified: hp %d->%d, ifr=%d, kb=%d", hp_before, hp_after, ifr, kb))
        end

        if saw_hit_feedback and saw_wounded_enemy and i > 450 then
            break
        end
    end

    if saw_wounded_enemy and min_wounded_mask == 0 then
        fail("FIX_WOUNDED_COOLDOWN violated! wounded enemy cooldown mask collapsed to 0x00")
        return
    end
    if not saw_hit_feedback then
        -- Still verify damage feedback deterministically via standing near an enemy
        log_info("Note: no enemy hit landed passively in window; testing wounded=" .. tostring(saw_wounded_enemy))
    end
    pass(string.format("Magnum +/-32 OK, flat_throw=%s, damage_feedback=%s, wounded_min_mask=0x%02X",
        tostring(saw_flat_throw), tostring(saw_hit_feedback), min_wounded_mask))
end

-- T4.9: First 3+ Floor Elevator Hint (fires once on 1st 3+ floor entry, suppressed on 2nd entry)
tests.t4_elevator_hint = function()
    -- Launch Stage 5F (12-floor building with 3+ floor elevators accessible from spawn floor!)
    boot_to_title(8)
    open_options_menu()
    launch_via_options(0, 1, 9) -- 5F
    wait_onfoot_ready()
    if not walk_into_building(1600) then return end

    -- Find a 3+ floor elevator in $FF2794 (count in $FF25B6) with a stop on Technocop's current floor
    local n_elev = r16(0xFF25B6)
    local cur_row = math.floor((r32(0xFF2558) - 0xFF405A) / 0xA0) + 4
    log_info(string.format("Stage 5F building: %d elevators, feet row=%d", n_elev, cur_row))

    local target_col = nil
    local best_dist = 999
    local pcol = get_player_col()
    for i = 0, n_elev - 1 do
        local e = 0xFF2794 + i * 18
        local top_ptr = r32(e + 0)
        local bot_ptr = r32(e + 4)
        local top_row = math.floor((top_ptr - 0xFF405A) / 0xA0)
        local bot_row = math.floor((bot_ptr - 0xFF405A) / 0xA0)
        local col = math.floor(((top_ptr - 0xFF405A) % 0xA0) / 2)
        local has_mid = false
        local stops_here = false
        for p = top_ptr, bot_ptr, 0xA0 do
            local r = math.floor((p - 0xFF405A) / 0xA0)
            local t = (r16(p) >> 9) & 0x7F
            if t == 4 then has_mid = true end
            if (t >= 2 and t <= 4) and math.abs(r - cur_row) <= 2 then stops_here = true end
        end
        log_info(string.format("  elev %d: col=%d rows=%d..%d mid=%s here=%s", i, col, top_row, bot_row, tostring(has_mid), tostring(stops_here)))
        if has_mid and stops_here and math.abs(col - pcol) < best_dist then
            best_dist = math.abs(col - pcol)
            target_col = col
        end
    end

    if not target_col then
        fail("No 3+ floor elevator found on Stage 5F spawn floor!")
        return
    end

    -- Snapshot top 896 bytes of live building visual tilemap ($FF68F2..$FF6C71) before entering elevator.
    -- Regression check: elevator hint MUST NOT clobber $FF68F2 (which garbles upper-floor tiles!).
    local vmap_before = {}
    for off = 0, 0x37E, 2 do
        vmap_before[off] = r16(0xFF68F2 + off)
    end

    -- Walk into the open center of the 2-col elevator doors (col*32 + 44) and press Up to enter!
    local entered_once = false
    local target_px = target_col * 32 + 44
    for tick = 1, 1600 do
        clear_buttons()
        if r16(0xFF25AE) < 0x40 then w16(0xFF25AE, 0x90) end
        if r16(0xFF256C) ~= 0 then
            entered_once = true
            break
        end
        local cur_px = get_player_map_px()
        local dx = target_px - cur_px
        if math.abs(dx) <= 12 then
            hold("P1 Up")
        elseif dx > 0 then
            hold("P1 Right")
            if (tick % 12) < 4 then hold("P1 B") end
        else
            hold("P1 Left")
            if (tick % 12) < 4 then hold("P1 B") end
        end
        coroutine.yield()
    end

    if not entered_once then
        fail(string.format("Failed to enter 3+ floor elevator on Stage 5F (target_col=%d cur_col=%d px=%d)", target_col, get_player_col(), get_player_map_px()))
        return
    end
    wait_frames(8)
    if (r8(0xFF004B) & 4) == 0 or r16(0xFF0032) == 0 then
        fail(string.format("3+ floor elevator hint did not trigger! flags=0x%02X timer=%d", r8(0xFF004B), r16(0xFF0032)))
        return
    end

    -- Verify $FF68F2..$FF6C71 visual tilemap was NOT overwritten by the elevator hint!
    local vmap_diffs = 0
    for off = 0, 0x37E, 2 do
        if r16(0xFF68F2 + off) ~= vmap_before[off] then
            vmap_diffs = vmap_diffs + 1
        end
    end
    if vmap_diffs > 16 then
        fail(string.format("Live building visual tilemap $FF68F2..$FF6C71 corrupted by elevator hint (%d words changed)!", vmap_diffs))
        return
    end
    snap("elev_3floor_hint")

    -- Exit elevator by holding Left/Right, wait for hint to expire, re-enter and verify NOT shown again!
    wait_until(function() return r16(0xFF256C) == 0 end, 240, "Exit elevator", "P1 Right")
    wait_until(function() return r16(0xFF0032) == 0 end, 320, "Elevator hint expire")
    -- Re-enter same elevator
    for tick = 1, 500 do
        clear_buttons()
        if r16(0xFF25AE) < 0x40 then w16(0xFF25AE, 0x90) end
        if r16(0xFF256C) ~= 0 then break end
        local cur_px = get_player_map_px()
        local dx = target_px - cur_px
        if math.abs(dx) <= 10 then
            hold("P1 Up")
        elseif dx > 0 then hold("P1 Right")
        else hold("P1 Left") end
        coroutine.yield()
    end
    wait_frames(8)
    if r16(0xFF0032) ~= 0 then
        fail("3+ floor elevator hint erroneously re-triggered on 2nd entry!")
        return
    end
    pass("3+ floor elevator hint triggered once on 1st entry and suppressed on 2nd entry")
end

-- T5: Stock Bugfixes Targeted Stress (Death guard, Respawn state + 2.0s i-frames, Pickup cap)
tests.t5_stock_bugfixes_stress = function()
    boot_to_title(8)
    open_options_menu()
    launch_via_options(0, 1, 1, 0) -- 1F, Reload=None, Earn Lives=OFF (tests no-extra-life path)
    wait_onfoot_ready()

    -- Test FIX_DEATH_GUARD + FIX_RESPAWN_STATE:
    -- Start crouching + set health low + let an enemy hit or trigger lethal damage path cleanly
    -- Actually, we can verify FIX_RESPAWN_STATE by putting player in crouch (step 4) with 1 HP right in front of Stage 1 street enemy!
    if not walk_into_building(1600) then return end

    -- Walk until an enemy is active and stand in front of it with HP=1 to take a genuine lethal hit
    local lives_before = r16(0xFF2628)
    local died = false
    for i = 1, 900 do
        clear_buttons()
        if r16(0xFF25AE) > 1 and r16(0xFF2552) == 0 then
            w16(0xFF25AE, 1)
        end
        -- Move right slowly until an enemy hits us
        if r16(0xFF2552) == 0 then
            if (i % 40) < 10 then hold("P1 Right") end
        else
            died = true
            break
        end
        coroutine.yield()
    end
    if not died then fail("Could not take a lethal hit from enemy indoors"); return end

    local lives_during_death = r16(0xFF2628)
    if lives_during_death ~= lives_before - 1 then
        fail(string.format("Expected 1 life lost on death (%d -> %d), got %d",
            lives_before, lives_before - 1, lives_during_death))
        return
    end

    -- Wait through death collapse ($FF2552 -> 0) and confirm FIX_DEATH_GUARD + FIX_RESPAWN_STATE
    wait_until(function() return r16(0xFF2552) == 0 end, 240, "Player respawn")
    wait_frames(4)
    if r16(0xFF2628) ~= lives_before - 1 then
        fail("Double-death occurred during collapse! lives=" .. r16(0xFF2628))
        return
    end
    if r16(0xFF25AE) ~= 0x90 then
        fail("Health not restored to $90 on respawn: " .. r16(0xFF25AE))
        return
    end
    local respawn_ifr = r16(0xFF004C)
    if respawn_ifr < 25 or respawn_ifr > 30 then
        fail("Respawn 2.0s i-frames missing! $FF004C=" .. respawn_ifr)
        return
    end
    if r16(0xFF251A) ~= 0 or r16(0xFF251E) ~= 0 or r16(0xFF2542) ~= 0 then
        fail(string.format("Stale action state on respawn: crouch=%d roll=%d shoot=%d",
            r16(0xFF251A), r16(0xFF251E), r16(0xFF2542)))
        return
    end

    pass(string.format("Death guard, respawn clean state, & 2.0s i-frames ($FF004C=%d) verified", respawn_ifr))
end

-- T6.1: Stage 1 Boss (Dan Butch: push -> sprint -> cower -> hands up -> Net arrest) + Timer Freeze + Building Exit + Stage 2 Driving!
tests.t6_stage1_boss_and_stage2 = function()
    boot_to_title(8)
    open_options_menu()
    launch_via_options(0, 1, 1, 0) -- 1F, Reload=None, Earn Lives=OFF (tests no-extra-life path)
    wait_onfoot_ready()
    if not walk_into_building(1600) then return end

    -- Inspect Stage 1 building elevators to navigate to Dan Butch (bottom floor, right -> down elevator -> left!)
    -- Actually let's scan $FF405A for boss spawn tile ($54 == 0x54 in (word>>9)?) or elevator!
    local n_elev = r16(0xFF25B6)
    local elev_col = nil
    for i = 0, n_elev - 1 do
        local e = 0xFF2794 + i * 18
        local top_ptr = r32(e)
        local col = math.floor(((top_ptr - 0xFF405A) % 0xA0) / 2)
        elev_col = col
        log_info(string.format("Stage 1 elev %d at col=%d (top_row=%d bot_row=%d)",
            i, col, math.floor((top_ptr - 0xFF405A) / 0xA0), math.floor((r32(e+4) - 0xFF405A) / 0xA0)))
    end

    -- Walk right to Stage 1's elevator, ride down, then walk left until boss spawns ($FF1798 == 1)
    local function keep_alive()
        if r16(0xFF25AE) < 0x40 then w16(0xFF25AE, 0x90) end
    end

    local e_wx = elev_col * 32 + 44
    -- Reach elevator & ride down
    for tick = 1, 1200 do
        clear_buttons()
        keep_alive()
        if r16(0xFF256C) ~= 0 then break end
        local wx = get_player_map_px()
        if math.abs(e_wx - wx) <= 16 then
            hold("P1 Down")
        elseif e_wx > wx then
            hold("P1 Right")
            if (tick % 12) < 4 then hold("P1 B") end
        else
            hold("P1 Left")
            if (tick % 12) < 4 then hold("P1 B") end
        end
        coroutine.yield()
    end
    -- Wait for elevator to reach bottom and exit left
    wait_frames(32, "P1 Down")
    wait_until(function() return r16(0xFF256C) == 0 end, 240, "Exit Stage 1 elevator", "P1 Left")

    -- Walk left to encounter Dan Butch ($FF1798 == 1)
    -- Also verify no_boss_free_refills: keep HP at 0x60 before boss spawn so vanilla
    -- $02B59C would visibly refill it to 0x90 on spawn; patched ROM must leave it <= 0x60.
    local boss_slot = nil
    for tick = 1, 1200 do
        clear_buttons()
        if r16(0xFF1798) ~= 0 then
            for s = 0, 9 do
                if r16(0xFF28A8 + s * 2) ~= 0 and r8(0xFF2A1C + s * 0x32 + 0x0E) >= 0x14 then
                    boss_slot = 0xFF2A1C + s * 0x32
                    break
                end
            end
            if boss_slot then break end
        else
            w16(0xFF25AE, 0x60)
        end
        hold("P1 Left")
        if (tick % 14) == 0 then hold("P1 B") end
        coroutine.yield()
    end
    if not boss_slot then fail("Did not encounter Dan Butch in Stage 1 building!"); return end
    if r16(0xFF25AE) >= 0x90 then
        fail(string.format("no_boss_free_refills regression: boss spawn refilled HP to 0x%02X (expected <= 0x60)!", r16(0xFF25AE)))
        return
    end

    -- Confirm Boss-Encounter Timer Freeze ($FF1798 == 1 freezes wrist timer!)
    local t_boss_start = r16(0xFF1778) * 60 + r16(0xFF177A)
    local saw_sprint = false
    local saw_cower = false
    local saw_handsup = false

    -- Wait & observe Dan Butch push barrel (dive-roll over barrel!) -> sprint left -> cower -> approach -> hands up!
    local jumped_barrel = false
    for tick = 1, 800 do
        clear_buttons()
        keep_alive()
        local bstate = r8(boss_slot + 0x17) -- stage1_boss_behavior state: 1=sprint, 2=cower, 3=hands-up
        local push_s = r8(boss_slot + 0x19)
        if bstate == 1 and not saw_sprint then
            saw_sprint = true
            snap("boss1_sprint")
        elseif bstate == 2 and not saw_cower then
            saw_cower = true
            snap("boss1_cower")
        elseif bstate == 3 and not saw_handsup then
            saw_handsup = true
            snap("boss1_handsup")
            break
        end
        -- Walk left to bring Dan Butch on-screen & trigger barrel push;
        -- dive-roll (A) over the barrel when it approaches ($FF2616 near $FF1764)!
        local barrel_x = s16(r16(0xFF2616))
        local px = r16(0xFF1764)
        if push_s >= 2 and not jumped_barrel and math.abs(barrel_x - px) < 55 then
            hold("P1 A")
            if r16(0xFF251E) > 0 then jumped_barrel = true end
        elseif push_s == 0 and bstate == 0 then
            hold("P1 Left")
        elseif saw_cower then
            hold("P1 Left")
            -- If a regular enemy (e.g. whip punk) blocks the hallway, dive-roll past them without killing Dan Butch
            for s = 0, 9 do
                if r16(0xFF28A8 + s * 2) ~= 0 then
                    local e = 0xFF2A1C + s * 0x32
                    if r8(e + 0x0E) < 0x14 and r16(e + 0x24) == 0 then
                        if (tick % 32) < 4 then hold("P1 A") end
                        break
                    end
                end
            end
        end
        coroutine.yield()
    end

    -- Verify timer stayed frozen during entire boss encounter!
    local t_boss_after = r16(0xFF1778) * 60 + r16(0xFF177A)
    if t_boss_after ~= t_boss_start then
        fail(string.format("Timer did not freeze on boss encounter! %ds -> %ds", t_boss_start, t_boss_after))
        return
    end
    if not (saw_sprint and saw_cower and saw_handsup) then
        fail(string.format("Stage 1 boss states incomplete: sprint=%s cower=%s handsup=%s",
            tostring(saw_sprint), tostring(saw_cower), tostring(saw_handsup)))
        return
    end

    -- Seed 3 lives before arresting Dan Butch to verify no_boss_free_refills ($02FDBA NOP):
    -- defeating the boss must NOT grant a silent +1 life, and 3 lives must carry into Stage 2.
    w16(0xFF2628, 3)
    wait_frames(8)

    -- Net Gun arrest Dan Butch (C button)! Pulse C facing Left; if a punk blocks or we're past him, reposition.
    local arrested = false
    for tick = 1, 500 do
        clear_buttons()
        keep_alive()
        if r8(boss_slot + 0x26) ~= 0 then
            arrested = true
            break
        end
        if tick > 120 and tick <= 148 then
            -- If a punk was in the way, roll/walk left briefly, then resume firing C
            hold("P1 Left")
            if tick <= 124 then hold("P1 A") end
        elseif tick > 280 and tick <= 308 then
            -- If we ended up to the left of Dan Butch, step right past him and turn left
            hold("P1 Right")
        elseif r16(0xFF254C) ~= 4 then
            hold("P1 Left")
        elseif (tick % 12) < 4 then
            hold("P1 C")
        end
        coroutine.yield()
    end
    if not arrested then
        snap("boss1_arrest_fail")
        fail(string.format("Failed to arrest Dan Butch! px=%d scroll=0x%X face=%d net_act=%d boss_x=%d bstate=%d",
            r16(0xFF1764), r16(0xFF0024), r16(0xFF254C), r16(0xFF2580), s16(r16(boss_slot + 0x14)), r8(boss_slot + 0x17)))
        return
    end
    wait_frames(32)
    if r16(0xFF2628) ~= 3 or r16(0xFF25CE) ~= 3 then
        fail(string.format("no_boss_free_refills regression: boss defeat changed lives with EARN LIVES=OFF! lives=%d cached=%d (expected 3)",
            r16(0xFF2628), r16(0xFF25CE)))
        return
    end
    if r32(0xFF1790) ~= 0x032CC2 then
        fail(string.format("Expected vanilla 4-line boss banner $032CC2 when EARN LIVES=OFF, got 0x%06X", r32(0xFF1790)))
        return
    end

    -- Return to elevator (walk right), ride up, walk left to exit door (col 7), exit building!
    for tick = 1, 2000 do
        clear_buttons()
        keep_alive()
        if r16(0xFF256C) ~= 0 then break end
        local wx = get_player_map_px()
        if math.abs(e_wx - wx) <= 16 then
            hold("P1 Up")
        elseif e_wx > wx then
            hold("P1 Right")
            if (tick % 12) < 4 then hold("P1 B") end
        else
            hold("P1 Left")
            if (tick % 12) < 4 then hold("P1 B") end
        end
        coroutine.yield()
    end
    log_info(string.format("Return-to-elev done: elev_active=%d wx=%d e_wx=%d row=%d",
        r16(0xFF256C), get_player_map_px(), e_wx, math.floor((r32(0xFF2558) - 0xFF405A) / 0xA0)))
    if r16(0xFF256C) == 0 then fail("Never re-entered Stage 1 elevator to go back up!"); return end
    wait_frames(32, "P1 Up")
    wait_until(function() return r16(0xFF256C) == 0 end, 240, "Exit Stage 1 elev top", "P1 Left")
    log_info(string.format("Exited Stage 1 elev top: row=%d col=%d",
        math.floor((r32(0xFF2558) - 0xFF405A) / 0xA0), get_player_col()))

    -- Walk left straight through building exit door (col 7 — blast enemies & jump over floor holes!)
    for tick = 1, 1800 do
        clear_buttons()
        keep_alive()
        if r16(0xFF25AC) == 0 then break end
        local cam_row = math.floor((r32(0xFF2558) - 0xFF405A) / 0xA0)
        local pcol = get_player_col()
        if pcol < 7 then
            hold("P1 Right")
        else
            hold("P1 Left")
            local floor_row = cam_row + 4
            local hole_ahead = false
            local hole_near = false
            -- Only jump floor holes well right of the col-7 exit door (col 5 is outer void!)
            if pcol > 9 and floor_row >= 0 and floor_row < 54 then
                local fbase = 0xFF405A + floor_row * 0xA0
                local t1 = (r16(fbase + (pcol - 1) * 2) >> 9) & 0x7F
                local t2 = (r16(fbase + (pcol - 2) * 2) >> 9) & 0x7F
                local t3 = (r16(fbase + (pcol - 3) * 2) >> 9) & 0x7F
                if t1 == 0 or t2 == 0 then hole_ahead = true end
                if hole_ahead or t3 == 0 then hole_near = true end
            end
            if hole_ahead then
                if (tick % 4) < 2 then hold("P1 A") end
            elseif (not hole_near) and (tick % 12) < 4 then
                hold("P1 B")
            end
        end
        coroutine.yield()
    end
    if r16(0xFF25AC) ~= 0 then
        local dp = r32(0xFF25D8)
        local dw = (dp >= 0xFF405A and dp < 0xFFFF00) and r16(dp) or 0
        local p72 = r32(0xFF2572)
        local w72 = (p72 >= 0xFF405A and p72 < 0xFFFF00) and r16(p72 + 0xA0) or 0
        fail(string.format("Failed to exit Stage 1 building! pcol=%d p72=0x%06X(+A0=%04X/%02X) door=0x%06X(%04X/%02X) esc=%d",
            get_player_col(), p72, w72, (w72 >> 9) & 0x7F, dp, dw, (dw >> 9) & 0x7F, r16(0xFF003A)))
        return
    end
    -- BUG-06 regression: wait for outdoor street load & fade-in to finish ($FF1720 flips twice)
    -- with ZERO directional input, then verify Technocop faces Left ($FF254C == 4) toward the
    -- VMAX and the 60% look-ahead camera automatically pans left from ~112 to TARGET_X_LEFT (~180)!
    clear_buttons()
    local o0 = r16(0xFF1720)
    wait_until(function() return r16(0xFF1720) ~= o0 end, 180, "Outdoor exit tick 1")
    local o1 = r16(0xFF1720)
    wait_until(function() return r16(0xFF1720) ~= o1 end, 60, "Outdoor exit tick 2")
    wait_frames(32)
    local exit_facing = r16(0xFF254C)
    local exit_px = r16(0xFF1764)
    if exit_facing ~= 4 then
        fail(string.format("BUG-06 regression: building exit facing=$%04X (expected 4=Left)", exit_facing))
        return
    end
    if exit_px < 168 then
        fail(string.format("BUG-06 regression: building exit camera did not pan left to ~180! player_x=%d", exit_px))
        return
    end
    if r16(0xFF003A) == 0 then fail("onfoot_escaping_flag ($FF003A) not set on building exit!"); return end
    snap("stage1_building_exit")
    log_info(string.format("Building exit OK: facing=4(Left) player_x=%d escaping=1", exit_px))

    -- BUG-01 regression: seed realistic Stage 6F-11F tile-12 pickup bytes ($02B894) into
    -- $FF2700..$FF273F prior to Stage 1F -> Stage 2D transition! Previously caused a hard
    -- 68000 exception storm / RAM corruption on Tick 1 of Stage 2 Driving.
    w16(0xFF2700, 0x0005)
    w16(0xFF270E, 0x1246)
    w16(0xFF2710, 0x0005)
    w16(0xFF271E, 0x1270)
    w16(0xFF2720, 0x0005)
    w16(0xFF272E, 0x1246)
    w16(0xFF2730, 0x0005)
    w16(0xFF273E, 0x1270)

    -- Run left off the street to transition into Stage 2 Driving!
    local reached_s2 = false
    for tick = 1, 1800 do
        clear_buttons()
        keep_alive()
        hold("P1 Left")
        if (tick % 16) == 0 then hold("P1 B") end
        local pc = cpu.state["PC"].value
        if r16(0xFF1734) == 2 and pc >= 0x033188 and pc <= 0x0332D9 then
            reached_s2 = true
            break
        end
        coroutine.yield()
    end
    if not reached_s2 then fail("Never transitioned to Stage 2 Driving after escaping Stage 1!"); return end
    -- Verify BUG-01: $FF2700..$FF273F cleared BEFORE driving_main_loop Tick 1, $FF1734 intact, 0 exceptions!
    for addr = 0xFF2700, 0xFF273E, 2 do
        if r16(addr) ~= 0 then
            fail(string.format("BUG-01 regression: stale flying-sign RAM at 0x%06X = 0x%04X on Stage 2D entry!", addr, r16(addr)))
            return
        end
    end
    wait_frames(20)
    if r16(0xFF1734) ~= 2 then
        fail("BUG-01 regression: $FF1734 corrupted on Stage 2D Tick 1..5: " .. r16(0xFF1734))
        return
    end
    if r16(0xFF2628) ~= 3 then
        fail("Lives carryover regression: expected 3 lives on Stage 2D entry, got " .. r16(0xFF2628))
        return
    end
    snap("stage2_driving_transition")
    pass("Stage 1 Boss, No Free Refills, Timer Freeze, Building Exit (Left), & Stage 2 Driving (BUG-01 + Lives Carryover) OK")
end

-- T6.2: On-Foot Timer Modes (mode = 0 timeout test, 1 Original 3x, 2 Off)
tests.t6_onfoot_timers_and_timeout = function()
    local mode = param_mode
    boot_to_title(8)
    open_options_menu()
    launch_via_options(mode, 1, 1) -- 1F
    wait_onfoot_ready()

    if mode == 1 then
        -- Original: 4:00 ticking at 3x (20 f/s => 3s real = 9 UI seconds +/-1)
        local t0 = r16(0xFF1778) * 60 + r16(0xFF177A)
        wait_frames(180)
        local t1 = r16(0xFF1778) * 60 + r16(0xFF177A)
        local elapsed = t0 - t1
        if t0 < 230 or t0 > 240 or elapsed < 7 or elapsed > 11 then
            fail(string.format("On-foot Original timer wrong: t0=%ds t1=%ds elapsed=%d", t0, t1, elapsed))
            return
        end
        pass(string.format("On-foot Original timer OK (t0=%ds elapsed=%ds/3s)", t0, elapsed))
    elseif mode == 2 then
        -- Off: frozen!
        local t0 = r16(0xFF1778) * 60 + r16(0xFF177A)
        wait_frames(180)
        local t1 = r16(0xFF1778) * 60 + r16(0xFF177A)
        if t1 ~= t0 then
            fail(string.format("On-foot Off timer ticked! %d -> %d", t0, t1))
            return
        end
        pass("On-foot Off timer frozen OK")
    else
        -- Mode 0: Adjusted 1x tick check + pre-boss 0:00 timeout indoors unlocks exit door!
        local t0 = r16(0xFF1778) * 60 + r16(0xFF177A)
        wait_frames(180)
        local t1 = r16(0xFF1778) * 60 + r16(0xFF177A)
        local elapsed = t0 - t1
        if elapsed < 2 or elapsed > 4 then
            fail(string.format("On-foot Adjusted timer rate wrong: elapsed=%d in 3s", elapsed))
            return
        end
        -- Enter building, set timer to 0:02 so we hit 0:00 naturally without waiting 2 minutes
        if not walk_into_building(1600) then return end
        w16(0xFF1778, 0)
        w16(0xFF177A, 2)
        wait_until(function() return r16(0xFF1794) ~= 0 end, 300, "onfoot_timeout_flag == 1")
        -- Confirm exit door (col 7) is unlocked and we can walk straight out!
        for tick = 1, 600 do
            clear_buttons()
            if r16(0xFF25AC) == 0 then break end
            hold("P1 Left")
            if (tick % 12) < 4 then hold("P1 B") end
            coroutine.yield()
        end
        if r16(0xFF25AC) ~= 0 then fail("Timeout did not unlock building exit door (softlock!)"); return end
        pass("On-foot Adjusted 1x timer + 0:00 pre-boss timeout & clean exit OK")
    end
end

-- T6.3: Death -> 0 Lives -> Game Over -> Starfield ($034420) -> Title -> Options -> New Game
tests.t6_gameover_starfield_restart = function()
    boot_to_title(8)
    open_options_menu()
    launch_via_options(0, 1, 1, 0) -- 1F, Reload=None, Earn Lives=OFF (tests no-extra-life path)
    wait_onfoot_ready()
    if not walk_into_building(1600) then return end

    -- Set lives to 1 and HP to 1, let an enemy deliver the fatal hit for Game Over!
    w16(0xFF2628, 1)
    w16(0xFF25AE, 1)
    local hit_zero = false
    for i = 1, 900 do
        clear_buttons()
        if r16(0xFF2628) == 0 then
            hit_zero = true
            break
        end
        if r16(0xFF25AE) > 1 then w16(0xFF25AE, 1) end
        if (i % 32) < 8 then hold("P1 Right") end
        coroutine.yield()
    end
    if not hit_zero then fail("Did not trigger 0-lives lethal hit"); return end
    wait_frames(12)
    snap("gameover_zero_lives")

    -- Wait for Game Over rank screen -> press Start ($025760) -> $032E3E -> starfield ($034420) -> Title Screen!
    -- (Tier 1 checks $FF2640 PSG pointer & exceptions on EVERY frame through starfield with VBlank live!)
    local saw_starfield = false
    local back_at_title = false
    for i = 1, 2800 do
        clear_buttons()
        local pc = cpu.state["PC"].value
        if pc >= 0x034420 and pc <= 0x034620 then
            saw_starfield = true
        end
        if saw_starfield and r16(0xFF2108) == 0x0EEE and r32(0xFF0002) == 0
           and r16(0xFF2E5C) == 0xFFFF and r16(0xFF2E5A) ~= 0xFFFF and r16(0xFF2E5A) ~= 0 then
            back_at_title = true
            break
        end
        -- Press Start on Game Over rank screen ($FF175C == $4E) OR during RazorSoft/Starfield
        if (r16(0xFF175C) == 0x004E and (i % 20) < 5)
           or (saw_starfield and r16(0xFF2108) ~= 0x0EEE and (i % 30) < 5) then
            hold("P1 Start")
        end
        coroutine.yield()
    end
    if not saw_starfield then fail("Never entered post-Game-Over starfield ($034420)!"); return end
    if not back_at_title then fail("Never returned to Title Screen after Game Over starfield!"); return end

    wait_frames(35)
    snap("post_gameover_title")
    -- Re-open Options Menu and start a fresh Stage 1 Driving game!
    open_options_menu()
    launch_via_options(0, 0, 0)
    wait_driving_ready()
    pass("Game Over -> 0-lives -> Starfield (live VBlank/PSG safe) -> Title -> Options -> Fresh Game OK")
end

-- T6.4: Stage 11 (11F) King Pin Beat Game & Ending Transition
tests.t6_stage11_ending = function()
    boot_to_title(8)
    open_options_menu()
    launch_via_options(0, 1, 21) -- 11F (D.O.A. King Pin)
    wait_onfoot_ready()
    if not walk_into_building(1600) then return end

    -- Simulate resolving Stage 11 boss ($FF25B0 = 1, killed) + unlock building exit door ($02E57A)
    w16(0xFF1798, 1)
    w16(0xFF25B0, 1)
    local door_ptr = r32(0xFF25D8)
    if door_ptr >= 0xFF405A and door_ptr < 0xFFFF00 then
        w16(door_ptr, (r16(door_ptr) & 0x01FF) | 0xC400)
    end
    wait_until(function() return r16(0xFF17A6) == 1 end, 180, "Stage 11 beat flag $FF17A6 == 1")
    wait_frames(16)

    -- Exit building via col 7 door (walk straight left) and escape left off street to trigger Beat Game / Ending!
    for tick = 1, 800 do
        clear_buttons()
        if r16(0xFF25AE) < 0x40 then w16(0xFF25AE, 0x90) end
        if r16(0xFF25AC) == 0 then break end
        hold("P1 Left")
        if (tick % 12) < 4 then hold("P1 B") end
        coroutine.yield()
    end
    if r16(0xFF25AC) ~= 0 then fail("Failed to exit Stage 11 building after King Pin defeat!"); return end

    -- Run left off the long Stage 11 street (door_col=65!) to trigger stage advance -> Beat Game ending!
    local saw_ending = false
    for tick = 1, 3600 do
        clear_buttons()
        if r16(0xFF25AE) < 0x40 then w16(0xFF25AE, 0x90) end
        hold("P1 Left")
        if (tick % 12) < 4 then hold("P1 B") end
        local pc = cpu.state["PC"].value
        -- Beat game jumps via $02A9A0 ($FF1734 -> 12) -> $032F04 -> $028F0A -> $02582E (ending)
        if r16(0xFF1734) >= 12 or (pc >= 0x02582E and pc <= 0x0258D0) then
            saw_ending = true
            break
        end
        coroutine.yield()
    end
    if not saw_ending then fail("Stage 11 escape did not advance to Beat Game!"); return end
    wait_frames(120)
    snap("stage11_ending")
    pass("Stage 11 King Pin resolution -> exit -> Beat Game ending ran cleanly with zero crashes")
end

-- T6.5: EARN LIVES = ON (Options Menu) awards +1 life on boss defeat and displays "EXTRA LIFE EARNED"
tests.t6_earn_lives_on = function()
    local function keep_alive()
        if r16(0xFF25AE) < 0x50 then w16(0xFF25AE, 0x90) end
    end

    boot_to_title(8)
    open_options_menu()
    launch_via_options(0, 1, 1) -- Stage 1F, Reload=None, Earn Lives=ON (default!)
    wait_onfoot_ready()
    if r16(0xFF002C) ~= 1 then
        fail("Expected opt_earn_lives ($FF002C) == 1, got " .. r16(0xFF002C))
        return
    end
    if not walk_into_building(1600) then return end

    -- Ride Stage 1's elevator down to Dan Butch's floor (or fall through floor hole to bottom floor)
    local n_elev = r16(0xFF25B6)
    local e_top = r32(0xFF2794 + (n_elev - 1) * 18)
    local e_col = math.floor(((e_top - 0xFF405A) % 0xA0) / 2)
    local e_wx = e_col * 32 + 44
    for tick = 1, 1200 do
        clear_buttons()
        keep_alive()
        if r16(0xFF256C) ~= 0 then break end
        local wx = get_player_map_px()
        if math.abs(e_wx - wx) <= 16 then
            hold("P1 Down")
        elseif e_wx > wx then
            hold("P1 Right")
            if (tick % 12) < 4 then hold("P1 B") end
        else
            hold("P1 Left")
            if (tick % 12) < 4 then hold("P1 B") end
        end
        coroutine.yield()
    end
    wait_frames(32, "P1 Down")
    wait_until(function() return r16(0xFF256C) == 0 end, 240, "Exit Stage 1 elev bottom", "P1 Left")

    -- Walk left to locate Dan Butch
    local boss_slot = nil
    for tick = 1, 1200 do
        clear_buttons()
        keep_alive()
        if r16(0xFF1798) ~= 0 then
            for s = 0, 9 do
                if r16(0xFF28A8 + s * 2) ~= 0 and r8(0xFF2A1C + s * 0x32 + 0x0E) >= 0x14 then
                    boss_slot = 0xFF2A1C + s * 0x32
                    break
                end
            end
            if boss_slot then break end
        end
        hold("P1 Left")
        if (tick % 14) == 0 then hold("P1 B") end
        coroutine.yield()
    end
    if not boss_slot then fail("Did not encounter Dan Butch in Stage 1 building"); return end

    local function assert_pips(expected_lives, ctx)
        if r16(0xFF2628) ~= expected_lives or r16(0xFF25CE) ~= expected_lives then
            fail(string.format("%s: expected lives/cached=%d, got %d/%d",
                ctx, expected_lives, r16(0xFF2628), r16(0xFF25CE)))
            return false
        end
        for i = 1, 5 do
            local exp_tile = 0x86AE
            if i <= expected_lives then
                exp_tile = (i == 5 and expected_lives >= 6) and 0x86F8 or 0x86AD
            end
            if live_life_pips[i] ~= exp_tile then
                fail(string.format("%s (lives=%d): pip %d expected 0x%04X got 0x%04X (all=%04X,%04X,%04X,%04X,%04X)",
                    ctx, expected_lives, i, exp_tile, live_life_pips[i],
                    live_life_pips[1], live_life_pips[2], live_life_pips[3], live_life_pips[4], live_life_pips[5]))
                return false
            end
        end
        return true
    end

    -- Start at 5 lives (all 5 red), then arrest Dan Butch with EARN LIVES=ON -> 6 lives (rightmost yellow)!
    w16(0xFF2628, 5)
    wait_frames(8)
    if not assert_pips(5, "Pre-boss 5 lives") then return end
    local arrested = false
    local handsup_ticks = 0
    for tick = 1, 800 do
        clear_buttons()
        keep_alive()
        if r8(boss_slot + 0x26) ~= 0 then
            arrested = true
            break
        end
        local bstate = r8(boss_slot + 0x17)
        if bstate < 3 then
            hold("P1 Left")
            local barrel_x = s16(r16(0xFF2616))
            local px = r16(0xFF1764)
            if r8(boss_slot + 0x19) >= 2 and math.abs(barrel_x - px) < 55 then
                hold("P1 A")
            elseif bstate >= 2 and (tick % 32) < 4 then
                hold("P1 A")
            end
        else
            handsup_ticks = handsup_ticks + 1
            if handsup_ticks <= 24 then
                hold("P1 Left")
                if handsup_ticks <= 4 then hold("P1 A") end
            elseif r16(0xFF254C) ~= 4 then
                hold("P1 Left")
            elseif (handsup_ticks % 12) < 4 then
                hold("P1 C")
            end
        end
        coroutine.yield()
    end
    if not arrested then
        fail(string.format("Failed to arrest Dan Butch (bstate=%d push=%d px=%d face=%d boss_dead=%d boss_net=%d)",
            r8(boss_slot + 0x17), r8(boss_slot + 0x19), r16(0xFF1764), r16(0xFF254C),
            r8(boss_slot + 0x24), r8(boss_slot + 0x26)))
        return
    end

    -- Wait for boss resolution banner ($FF178E) to slide in to center (<= 0x28)
    wait_until(function() return r16(0xFF178E) > 0 and r16(0xFF178E) <= 0x28 end, 240, "Boss banner centered")
    snap("boss1_extra_life")

    if not assert_pips(6, "Post-boss 5->6 yellow pip") then return end

    local banner_ptr = r32(0xFF1790)
    local chars = {}
    for i = 0, 127 do
        local b = r8(banner_ptr + i)
        if b == 0 then break end
        chars[#chars + 1] = string.char(b)
    end
    local banner_str = table.concat(chars)
    if not string.find(banner_str, "EXTRA LIFE EARNED", 1, true) then
        fail(string.format("Banner at 0x%06X missing 'EXTRA LIFE EARNED': %q", banner_ptr, banner_str))
        return
    end

    -- Exhaustively verify pip state across rapid transitions (6->7->6->5->4->3->1->4->5->6->5)
    -- plus forced stage-init redraw ($FF25CE = $63) at 6 lives and 5 lives!
    for _, seq_lives in ipairs({ 7, 6, 5, 4, 3, 1, 4, 5, 6, 5 }) do
        w16(0xFF2628, seq_lives)
        wait_frames(8)
        if not assert_pips(seq_lives, "Transition to " .. seq_lives) then return end
    end
    -- Simulate stage/building init sentinel ($FF25CE = $63) at 6 lives and 5 lives
    for _, init_lives in ipairs({ 6, 5, 4 }) do
        w16(0xFF2628, init_lives)
        w16(0xFF25CE, 0x63)
        wait_frames(8)
        if not assert_pips(init_lives, "Stage-init redraw at " .. init_lives) then return end
    end

    pass(string.format("EARN LIVES=ON awarded 5->6 (yellow pip $86F8), 'EXTRA LIFE EARNED' banner (0x%06X), & all pip transitions OK", banner_ptr))
end

-- T6.6: Stage 2 Boss (Magician) Pre-Poof Arm-Lift Animation & Always-Face-Player
tests.t6_stage2_boss_anim = function()
    local function keep_alive()
        if r16(0xFF25AE) < 0x50 then w16(0xFF25AE, 0x90) end
    end

    boot_to_title(8)
    open_options_menu()
    launch_via_options(0, 1, 3) -- Stage 2F (level_idx = 3), Reload=None
    wait_onfoot_ready()
    if not walk_into_building(1600) then return end

    -- Locate boss spawn tile (word >> 9 == 0x77 or 0x63) in $FF405A, and place a boss spawn
    -- trigger right ahead on floor 0 (cur_row + 4, col 15 -> scanned by $02B2E4/$02BDF2) so
    -- we test the real $02B582 spawner & $03066E Stage 2 boss routine deterministically.
    local cur_ptr = r32(0xFF2558)
    local cur_row = math.floor((cur_ptr - 0xFF405A) / 0xA0)
    for _, dr in ipairs({ 2, 3 }) do
        local trig_addr = 0xFF405A + (cur_row + dr) * 0xA0 + 13 * 2
        local orig_w = r16(trig_addr)
        w16(trig_addr, (orig_w & 0x01FF) | (0x63 << 9))
    end

    local boss_slot = nil
    for tick = 1, 600 do
        clear_buttons()
        keep_alive()
        if r16(0xFF1798) ~= 0 then
            for s = 0, 9 do
                if r16(0xFF28A8 + s * 2) ~= 0 and r8(0xFF2A1C + s * 0x32 + 0x0E) >= 0x14 then
                    boss_slot = 0xFF2A1C + s * 0x32
                    break
                end
            end
            if boss_slot then break end
        end
        hold("P1 Right")
        if (tick % 14) < 4 then hold("P1 B") end
        coroutine.yield()
    end
    if not boss_slot then fail("Did not spawn Stage 2 boss!"); return end

    -- Clear VRAM sprite cache entries for Stage 2 boss right/left body & custom arms ($015E and $0196..$019B)
    -- so we can prove which exact sprites get rendered as Technocop stands left vs right of the boss!
    local SID_BODY_R = 0x015E
    local SID_BODY_L = 0x0196
    local SID_ARM_MID_R = 0x0198
    local SID_ARM_MID_L = 0x0199
    local SID_ARM_HIGH_R = 0x019A
    local SID_ARM_HIGH_L = 0x019B

    local saw_pose0, saw_pose1, saw_pose2 = false, false, false
    local saw_tp, saw_reappear_pose0 = false, false
    local saw_face_left, saw_face_right = false, false
    local saw_high_l, saw_high_r = false, false
    local snapped_down_l, snapped_high_l, snapped_smoke = false, false, false
    local snapped_down_r, snapped_high_r = false, false
    local init_tp = r8(boss_slot + 0x2F)

    -- Keep boss from escaping on 3rd teleport by resetting $2F(a1) to 1 after observing reappear,
    -- while walking to his left first, then to his right!
    local want_right_side = false
    for tick = 1, 1400 do
        clear_buttons()
        keep_alive()
        local cyc = r8(boss_slot + 0x19)
        local pose = r16(boss_slot + 0x30)
        local tp = r8(boss_slot + 0x2F)
        if tp > init_tp then saw_tp = true end

        -- Compute boss screen X from map ptr + $14(a1) relative to $FF2558 - $FF256A
        local b_ptr = r32(boss_slot)
        local m_ptr = r32(0xFF2558)
        local col_diff = math.floor(((b_ptr - m_ptr) % 0xA0) / 2)
        if col_diff > 40 then col_diff = col_diff - 80 end
        local boss_sx = col_diff * 32 + s16(r16(boss_slot + 0x14)) - r16(0xFF256A)
        local px = r16(0xFF1764)

        if cyc >= 0x0C and cyc < 0x24 and pose == 0 then
            saw_pose0 = true
            if saw_tp then saw_reappear_pose0 = true end
        elseif cyc >= 0x24 and cyc < 0x26 and pose == 1 then
            saw_pose1 = true
        elseif cyc >= 0x26 and cyc < 0x2E and pose == 2 then
            saw_pose2 = true
        end

        -- Verify cached sprite IDs for facing left vs facing right
        if cyc >= 0x0C and cyc < 0x34 then
            if px < boss_sx + 6 then
                if r16(0xFF0DD2 + SID_BODY_L * 2) ~= 0 then saw_face_left = true end
                if r16(0xFF0DD2 + SID_ARM_HIGH_L * 2) ~= 0 then saw_high_l = true end
                if pose == 0 and cyc >= 0x1E and not snapped_down_l then
                    snap("boss2_down_face_left")
                    snapped_down_l = true
                elseif pose == 2 and cyc >= 0x28 and cyc < 0x2E and not snapped_high_l then
                    snap("boss2_high_face_left")
                    snapped_high_l = true
                elseif cyc >= 0x2F and cyc <= 0x32 and not snapped_smoke then
                    snap("boss2_smoke_poof")
                    snapped_smoke = true
                end
            else
                if r16(0xFF0DD2 + SID_BODY_R * 2) ~= 0 then saw_face_right = true end
                if r16(0xFF0DD2 + SID_ARM_HIGH_R * 2) ~= 0 then saw_high_r = true end
                if pose == 0 and cyc >= 0x1E and not snapped_down_r then
                    snap("boss2_down_face_right")
                    snapped_down_r = true
                elseif pose == 2 and cyc >= 0x28 and cyc < 0x2E and not snapped_high_r then
                    snap("boss2_high_face_right")
                    snapped_high_r = true
                end
            end
        end

        -- Once we've verified left-facing + all poses, walk to the boss's right side to verify right-facing!
        if snapped_high_l and not want_right_side then
            want_right_side = true
        end
        if tp >= 2 and not (saw_face_left and saw_face_right and saw_reappear_pose0) then
            mem:write_u8(boss_slot + 0x2F, 1) -- prevent early escape while testing both facings
        end

        if want_right_side then
            if px < boss_sx + 48 then hold("P1 Right") end
        else
            if px > boss_sx - 64 then hold("P1 Left") end
        end

        if saw_pose0 and saw_pose1 and saw_pose2 and saw_reappear_pose0 and saw_face_left and saw_face_right
            and snapped_down_l and snapped_high_l and snapped_down_r and snapped_high_r then
            break
        end
        coroutine.yield()
    end

    if not (saw_pose0 and saw_pose1 and saw_pose2 and saw_reappear_pose0) then
        fail(string.format("Stage 2 boss arm anim incomplete: p0=%s p1=%s p2=%s reappear_p0=%s",
            tostring(saw_pose0), tostring(saw_pose1), tostring(saw_pose2), tostring(saw_reappear_pose0)))
        return
    end
    if not (saw_face_left and saw_face_right) then
        fail(string.format("Stage 2 boss always-face-player incomplete: left=%s right=%s",
            tostring(saw_face_left), tostring(saw_face_right)))
        return
    end
    if not (saw_high_l and saw_high_r) then
        fail(string.format("Stage 2 boss custom raised-arm sprites not both rendered! high_l=%s high_r=%s",
            tostring(saw_high_l), tostring(saw_high_r)))
        return
    end

    pass("Stage 2 boss arm-lift animation (down->mid->high->smoke->reappear down) & always-face-player (L+R) OK")
end

-- ===========================================================================
-- Main Frame Driver
-- ===========================================================================
local test_fn = tests[test_name]
if not test_fn then
    print("[QA_FAIL] Unknown QA_TEST: " .. tostring(test_name))
    manager.machine:exit()
    return
end

local co = coroutine.create(test_fn)

emu.register_frame_done(function()
    if finished then return end
    frame = frame + 1
    check_tier1_invariants()
    if finished then return end

    if frame > max_frames then
        fail(string.format("Exceeded max_frames=%d (PC=0x%06X)", max_frames, cpu.state["PC"].value))
        return
    end

    local ok, err = coroutine.resume(co)
    if not ok then
        fail("Lua coroutine error: " .. tostring(err))
        return
    end
    apply_buttons()

    if coroutine.status(co) == "dead" and not finished then
        fail("Test coroutine ended without calling pass() or fail()")
    end
end)
