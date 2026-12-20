-- tools/mame_verify.lua
-- Headless MAME verification harness for Technocop (USA) on Sega Genesis.
-- Configured via environment variables set by tools/verify.py:
--   VERIFY_MAX_FRAMES    (default: 1000)
--   VERIFY_SNAP_FRAMES   (comma-separated frame numbers, default: "500,960")
--   VERIFY_WATCH_ADDRS   (comma-separated hex_addr:size pairs, e.g. "0xFF0000:2,0xFF0010:1")
--   VERIFY_WATCH_CHANGES ("1" to log watched addresses whenever any value changes)
--   VERIFY_WATCH_RANGE   ("START:END" inclusive frame window to log watched addresses every frame)
--   VERIFY_SCENARIO      (optional path to a Lua file returning a table of {start_f, end_f, button} events)

local max_frames    = tonumber(os.getenv("VERIFY_MAX_FRAMES") or "1000")
local snap_str      = os.getenv("VERIFY_SNAP_FRAMES") or "500,960"
local watch_str     = os.getenv("VERIFY_WATCH_ADDRS") or ""
local watch_changes = (os.getenv("VERIFY_WATCH_CHANGES") or "0") == "1"
local watch_range_s = os.getenv("VERIFY_WATCH_RANGE") or ""
local scen_path     = os.getenv("VERIFY_SCENARIO") or ""

local snap_frames = {}
for f in snap_str:gmatch("%d+") do
    snap_frames[tonumber(f)] = true
end

local watch_list = {}
for item in watch_str:gmatch("[^,]+") do
    local addr_s, sz_s = item:match("^%s*(0x[%da-fA-F]+):(%d+)%s*$")
    if addr_s then
        table.insert(watch_list, { addr = tonumber(addr_s), size = tonumber(sz_s) })
    end
end

local range_start, range_end = nil, nil
if watch_range_s ~= "" then
    local s, e = watch_range_s:match("^(%d+):(%d+)$")
    if s and e then
        range_start, range_end = tonumber(s), tonumber(e)
    end
end

-- Default input sequence: press Start to skip intro/starfield, press Start on
-- title screen to open options overlay, then press Start on (> START) to enter Stage 1.
local inputs = {
    { start_f = 540, end_f = 555, button = "P1 Start" },
    { start_f = 760, end_f = 775, button = "P1 Start" },
    { start_f = 800, end_f = 815, button = "P1 Start" },
}

if scen_path ~= "" then
    local ok, loaded = pcall(dofile, scen_path)
    if ok and type(loaded) == "table" then
        inputs = loaded
    else
        print("[VERIFY] FAIL: could not load scenario " .. scen_path .. ": " .. tostring(loaded))
        manager.machine:exit()
        return
    end
end

local port = manager.machine.ioport.ports[":ctrl1:mdpad:PAD"]
local scr  = manager.machine.screens[":megadriv"]
local cpu  = manager.machine.devices[":maincpu"]
local mem  = cpu.spaces["program"]

local frame = 0
local unique_pcs = {}
local unique_pc_count = 0
local failed = false

-- Hang detection: track tight PC loop (<= 12 bytes span) AND frozen 68k work RAM
local window_min_pc = nil
local window_max_pc = nil
local last_ram_hash = nil
local frozen_frames = 0

local function sample_state_hash()
    -- Hash CPU registers + dense low work RAM ($FF0000-$FF03FF) + strided rest of 64KB RAM
    local h = 2166136261
    for name, st in pairs(cpu.state) do
        if name ~= "PC" and name ~= "CURPC" and name ~= "GENPC" then
            h = (h ~ st.value) * 16777619 & 0xFFFFFFFF
        end
    end
    for addr = 0xFF0000, 0xFF03FE, 2 do
        h = (h ~ mem:read_u16(addr)) * 16777619 & 0xFFFFFFFF
    end
    for addr = 0xFF0400, 0xFFFFFE, 32 do
        h = (h ~ mem:read_u16(addr)) * 16777619 & 0xFFFFFFFF
    end
    return h
end

local function read_watch(w)
    if w.size == 1 then return mem:read_u8(w.addr)
    elseif w.size == 2 then return mem:read_u16(w.addr)
    elseif w.size == 4 then return mem:read_u32(w.addr)
    else return mem:read_u8(w.addr)
    end
end

local last_watch_vals = {}

local function format_watches(vals)
    local parts = {}
    for i, w in ipairs(watch_list) do
        local fmt = string.format("0x%%0%dX", w.size * 2)
        table.insert(parts, string.format("0x%06X=" .. fmt, w.addr, vals[i]))
    end
    return table.concat(parts, " ")
end

local all_buttons = { "P1 Up", "P1 Down", "P1 Left", "P1 Right", "P1 A", "P1 B", "P1 C", "P1 Start" }

emu.register_frame_done(function()
    if failed then return end
    frame = frame + 1

    -- Reset all buttons, then apply active scenario inputs for this frame
    for _, b in ipairs(all_buttons) do
        local field = port.fields[b]
        if field then field:set_value(0) end
    end
    for _, ev in ipairs(inputs) do
        if frame >= ev.start_f and frame <= ev.end_f then
            local field = port.fields[ev.button]
            if field then field:set_value(1) end
        end
    end

    -- Health check: monitor PC progress + work RAM activity
    local pc = cpu.state["PC"].value
    if not unique_pcs[pc] then
        unique_pcs[pc] = true
        unique_pc_count = unique_pc_count + 1
    end

    local ram_hash = sample_state_hash()
    if window_min_pc == nil then
        window_min_pc, window_max_pc = pc, pc
        last_ram_hash = ram_hash
        frozen_frames = 0
    else
        local new_min = math.min(window_min_pc, pc)
        local new_max = math.max(window_max_pc, pc)
        if (new_max - new_min) <= 12 and ram_hash == last_ram_hash then
            window_min_pc, window_max_pc = new_min, new_max
            frozen_frames = frozen_frames + 1
        else
            window_min_pc, window_max_pc = pc, pc
            last_ram_hash = ram_hash
            frozen_frames = 0
        end
    end

    -- Detect hard hang / checksum red screen / exception spin loop (180+ frames frozen)
    if frozen_frames >= 180 then
        failed = true
        print(string.format(
            "[VERIFY] FAIL: CPU/RAM frozen for %d frames (PC span 0x%06X..0x%06X at frame %d)",
            frozen_frames, window_min_pc, window_max_pc, frame
        ))
        scr:snapshot(string.format("fail_frame_%04d.png", frame))
        manager.machine:exit()
        return
    end

    -- Evaluate watches
    local cur_vals = nil
    local changed = false
    if #watch_list > 0 then
        cur_vals = {}
        for i, w in ipairs(watch_list) do
            local v = read_watch(w)
            cur_vals[i] = v
            if last_watch_vals[i] ~= v then
                changed = true
            end
        end
    end

    local logged_this_frame = false
    if snap_frames[frame] then
        local fname = string.format("frame_%04d.png", frame)
        scr:snapshot(fname)
        print(string.format("[SNAP] frame=%d pc=0x%06X file=%s", frame, pc, fname))
        if cur_vals then
            print(string.format("[WATCH] frame=%d %s", frame, format_watches(cur_vals)))
            logged_this_frame = true
        end
    end

    if cur_vals and not logged_this_frame then
        local in_range = (range_start ~= nil and frame >= range_start and frame <= range_end)
        if in_range or (watch_changes and changed) then
            print(string.format("[WATCH] frame=%d %s", frame, format_watches(cur_vals)))
        end
    end

    if cur_vals then
        for i = 1, #cur_vals do
            last_watch_vals[i] = cur_vals[i]
        end
    end

    if frame >= max_frames then
        if unique_pc_count < 3 then
            print(string.format("[VERIFY] FAIL: CPU barely executed (only %d unique PCs over %d frames)", unique_pc_count, frame))
        else
            print(string.format("[VERIFY] PASS: ran %d frames, %d unique sampled PCs, final PC=0x%06X", frame, unique_pc_count, pc))
        end
        manager.machine:exit()
    end
end)
