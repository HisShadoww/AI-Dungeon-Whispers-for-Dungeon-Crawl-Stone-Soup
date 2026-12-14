-- AI Dungeon Whispers v0.4.1 (Overlay Edition) for Dungeon Crawl Stone Soup 0.35+

local last_req_id = 0
local last_talk_turn = -50
local last_advisor_turn = -50
local last_advisor_threat = 0
local last_advisor_hp_pct = 1.0
local last_spectator_turn = 0
local last_spec_loc = ""
local seen_uniques = {}
local seen_unrands = {}
local last_unrand_turn = -20
local last_mut_turn = -10
local last_temp_muts = 0
local last_taunt_turn = -30
local last_inner_turn = -25
local last_god_turn = -35
local last_branch = ""
local last_depth = 0
local last_god = ""
local last_piety = -1
local speaker_logs = {
    SPECTATOR = {},
    GOD = {},
    HERO = {}
}
local speaker_notable = {
    SPECTATOR = 0,
    GOD = 0,
    HERO = 0
}


local function is_notable_msg(msg)
    local m = msg:lower()
    if m:find("^there is a stone staircase") or m:find("^there is an escape hatch")
        or m:find("^you open the") or m:find("^you close the")
        or m:find("^you enter the shallow water") or m:find("^moving in this stuff")
        or m:find("^you climb ") or m:find("^your mindless puppets")
        or m:find("^this square is wreathed") or m:find("^you can't see that place")
        or m:find("^you now have %d+ gold") then
        return false
    end
    return true
end

local function consume_speaker_log(role_key)
    local buf = speaker_logs[role_key]
    speaker_notable[role_key] = 0
    if not buf or #buf == 0 then
        return "none"
    end
    local res = table.concat(buf, "; ")
    speaker_logs[role_key] = {}
    return res
end


local function peek_all_logs()
    local seen = {}
    local merged = {}
    for _, key in ipairs({"SPECTATOR", "GOD", "HERO"}) do
        for _, line in ipairs(speaker_logs[key]) do
            if not seen[line] then
                seen[line] = true
                table.insert(merged, line)
            end
        end
    end
    if #merged == 0 then return "none" end
    return table.concat(merged, "; ")
end




local function sanitize(s)
    if not s then return "" end
    return tostring(s):gsub("<[^>]+>", ""):gsub("[\r\n|]+", " "):gsub("%s+", " "):match("^%s*(.-)%s*$")
end

local function safe_call(fn, default_val, ...)
    if type(fn) ~= "function" then
        return default_val
    end
    local ok, res = pcall(fn, ...)
    if ok and res ~= nil then
        return res
    end
    return default_val
end

local function get_god_name()
    local g = safe_call(you.god, "No God")
    if not g or g == "" then return "No God" end
    return g
end

local session_salt = (os and type(os.time) == "function" and (os.time() % 100000)) or math.random(10000, 99999)
local sent_boot_gear = false

local function get_inventory_summary()
    local inv = {}
    if not items or type(items.inventory) ~= "function" then
        return "unknown"
    end
    for _, item in ipairs(items.inventory()) do
        if item then
            local cls = tostring(safe_call(item.class, "", item, true)):lower()
            if cls:find("potion") or cls:find("scroll") or cls:find("wand") or cls:find("evoc") or cls:find("misc") then
                table.insert(inv, sanitize(item:name()))
            end
        end
    end
    if #inv == 0 then return "no consumables" end
    return table.concat(inv, ", ")
end

local function get_spells_and_skills()
    local sp_list = {}
    if type(you.spells) == "function" then
        local ok, spells = pcall(you.spells)
        if ok and type(spells) == "table" then
            for _, sp in ipairs(spells) do
                local fail = safe_call(you.spell_fail, nil, sp)
                if fail ~= nil then
                    table.insert(sp_list, string.format("%s(fail:%d%%)", sanitize(sp), fail))
                else
                    table.insert(sp_list, sanitize(sp))
                end
            end
        end
    end
    local mem_set = {}
    for _, s in ipairs(sp_list) do
        local base_name = s:match("^(.-)%(") or s
        mem_set[base_name] = true
    end
    local lib_list = {}
    if you and type(you.mem_spells) == "function" then
        local ok, lib = pcall(you.mem_spells)
        if ok and type(lib) == "table" then
            for _, sp in ipairs(lib) do
                local sname = sanitize(sp)
                if not mem_set[sname] then
                    local lvl = safe_call(spells.level, nil, sp)
                    local fail = safe_call(spells.fail, nil, sp)
                    if lvl and fail and fail < 75 then
                        table.insert(lib_list, string.format("%s(L%d,fail:%d%%)", sname, lvl, fail))
                    elseif lvl and not fail then
                        table.insert(lib_list, string.format("%s(L%d)", sname, lvl))
                    end
                end
            end
        end
    end

    local mem_str = (#sp_list > 0) and table.concat(sp_list, ", ") or "none"
    local lib_str = (#lib_list > 0) and table.concat(lib_list, ", ") or "none"
    local spells_str = string.format("Memorised: [%s] | Library (unlearned): [%s]", mem_str, lib_str)

    local skill_names = {
        "Fighting", "Short Blades", "Long Blades", "Axes", "Maces & Flails", "Polearms",
        "Staves", "Unarmed Combat", "Ranged Weapons", "Throwing", "Armour", "Dodging",
        "Shields", "Spellcasting", "Conjurations", "Hexes", "Summonings", "Necromancy",
        "Translocations", "Transmutations", "Fire Magic", "Ice Magic", "Air Magic",
        "Earth Magic", "Alchemy", "Invocations", "Evocations", "Stealth", "Shapeshifting"
    }
    local top_skills = {}
    for _, sk in ipairs(skill_names) do
        local lvl = safe_call(you.skill, 0, sk)
        if type(lvl) == "number" and lvl >= 2.0 then
            table.insert(top_skills, { name = sk, lvl = lvl })
        end
    end
    table.sort(top_skills, function(a, b) return a.lvl > b.lvl end)
    local sk_out = {}
    for i = 1, math.min(5, #top_skills) do
        table.insert(sk_out, string.format("%s %.1f", top_skills[i].name, top_skills[i].lvl))
    end
    local skills_str = (#sk_out > 0) and table.concat(sk_out, ", ") or "novice"
    return spells_str, skills_str
end

local function send_event(ev_type, extra, log_role, skip_log)
    last_req_id = last_req_id + 1
    local unique_id = session_salt * 1000 + last_req_id
    local god = get_god_name()
    local piety = safe_call(you.piety_rank, 0)
    local race = safe_call(you.race, "Human")
    local cls = safe_call(you.class, "Wanderer")
    local name = safe_call(you.name, "Adventurer")
    local xl = safe_call(you.xl, 1)
    local hp, mhp = you.hp()
    local mp, mmp = you.mp()
    local branch = safe_call(you.branch, "Dungeon")
    local depth = safe_call(you.depth, 1)
    local status = sanitize(safe_call(you.status, ""))

    local boot_extra = ""
    if not sent_boot_gear then
        sent_boot_gear = true
        local sp_s, sk_s = get_spells_and_skills()
        boot_extra = string.format("|INV:%s|SPELLS:%s|SKILLS:%s", get_inventory_summary(), sp_s, sk_s)
    end
    local log_hist = skip_log and "none" or (log_role and consume_speaker_log(log_role) or peek_all_logs())
    local msg = string.format(
        "AI_REQ|ID:%d|EVENT:%s|NAME:%s|RACE:%s|CLASS:%s|XL:%d|GOD:%s|PIETY:%d|HP:%d/%d|MP:%d/%d|LOC:%s:%d|STATUS:%s|LOG_HIST:%s|%s%s|END",
        unique_id, ev_type, sanitize(name), sanitize(race), sanitize(cls), xl,
        sanitize(god), piety, hp, mhp, mp, mmp, sanitize(branch), depth, status, log_hist, extra or "", boot_extra
    )

    print(msg)
    last_talk_turn = safe_call(you.turns, 0)
end

local function scan_environment()
    local r = safe_call(you.los, 7)
    local max_threat = 0
    local total_threat_score = 0
    local enemy_list = {}
    local ally_list = {}
    local new_unique = nil
    local talkative_foe = nil
    local best_foe_threat = -1
    local ally_candidate = nil
    local best_ally_score = -1


    for x = -r, r do
        for y = -r, r do
            local m = monster.get_monster_at(x, y)
            if m then
                local is_ally = m:is_safe() or safe_call(m.friendly, false, m)
                local mname = sanitize(m:name())
                local threat = safe_call(m.threat, 0, m)
                local dist = math.max(math.abs(x), math.abs(y))

                if not is_ally then
                    if threat > max_threat then max_threat = threat end
                    total_threat_score = total_threat_score + (threat + 1)
                    table.insert(enemy_list, string.format("%s(threat:%d,dist:%d)", mname, threat, dist))

                    if safe_call(m.is_unique, false, m) and not seen_uniques[mname] then
                        seen_uniques[mname] = true
                        new_unique = {
                            name = mname,
                            threat = threat,
                            desc = sanitize(safe_call(m.desc, "", m))
                        }
                    elseif not safe_call(m.is_unique, false, m) and threat > best_foe_threat then
                        best_foe_threat = threat
                        talkative_foe = {
                            name = mname,
                            threat = threat,
                            ally = false,
                            desc = sanitize(safe_call(m.desc, "", m))
                        }
                    end
                else
                    local m_low = mname:lower()
                    local is_flora = m_low:find("plant") or m_low:find("fungus") or m_low:find("bush") or m_low:find("toadstool") or m_low:find("debris") or m_low:find("block of ice")
                    if not is_flora then
                        local is_uniq = (safe_call(m.is_unique, false, m) or mname:find("^[A-Z]")) and 1 or 0
                        table.insert(ally_list, string.format("%s(uniq:%d,threat:%d,dist:%d)", mname, is_uniq, threat, dist))
                        local a_score = is_uniq * 100 + threat
                        if a_score > best_ally_score then
                            best_ally_score = a_score
                            ally_candidate = {
                                name = mname,
                                threat = threat,
                                ally = true,
                                desc = sanitize(safe_call(m.desc, "", m))
                            }
                        end
                    end
                end


            end
        end
    end

    if not talkative_foe and ally_candidate then
        talkative_foe = ally_candidate
    end


    return {
        max_threat = max_threat,
        total_score = total_threat_score,
        enemies = table.concat(enemy_list, "; "),
        allies = table.concat(ally_list, "; "),
        enemy_count = #enemy_list,
        new_unique = new_unique,
        talkative_foe = talkative_foe
    }

end

local pending_xom_lines = {}
local xom_active_this_turn = false

function ready()
    if xom_active_this_turn and #pending_xom_lines > 0 then
        local full_xom_log = table.concat(pending_xom_lines, " | ")
        pending_xom_lines = {}
        xom_active_this_turn = false
        send_event("XOM_ACT", "LOG:" .. full_xom_log)
    end

    local turn = safe_call(you.turns, 0)
    local run_state = safe_call(you.running, 0)
    local is_running = (type(run_state) == "number" and run_state > 0) or (run_state == true)
    local hp, mhp = you.hp()
    local hp_pct = (mhp > 0) and (hp / mhp) or 1.0
    local god = get_god_name()
    local piety = safe_call(you.piety_rank, 0)
    local cur_loc = safe_call(you.branch, "D") .. ":" .. safe_call(you.depth, 1)

    -- 1. God conversion or piety rank change
    if last_god ~= "" and god ~= last_god and god ~= "No God" then
        last_god = god
        last_piety = piety
        send_event("NEW_GOD", "DETAIL:Converted to " .. sanitize(god), "GOD")
        return
    end
    last_god = god

    if god ~= "No God" and last_piety >= 0 and piety ~= last_piety then
        local diff = (piety > last_piety) and "gained" or "lost"
        last_piety = piety
        if (turn - last_talk_turn) >= 6 then
            send_event("PIETY_CHANGE", string.format("DETAIL:Piety %s (now rank %d/6)", diff, piety), (god ~= "No God") and "GOD" or "HERO")
            return
        end
    end
    last_piety = piety

    local env = scan_environment()

    -- 2. Unique boss sighted
    if env.new_unique then
        send_event("UNIQUE_SIGHTED", string.format(
            "TARGET:%s|THREAT:%d|TARGET_DESC:%s|ENEMIES:%s",
            env.new_unique.name, env.new_unique.threat, env.new_unique.desc, env.enemies
        ))
        return
    end



    -- 2.5. God / Inner Voice reaction to critical injury (HP <= 35% in combat)
    if hp_pct <= 0.35 and env.enemy_count > 0 and (turn - last_talk_turn) >= 25 then
        send_event("PIETY_CHANGE", string.format("DETAIL:Critically wounded in battle (%d/%d HP) facing %s", hp, mhp, env.enemies), (god ~= "No God") and "GOD" or "HERO")
        return
    end

    -- 3. Pre-emptive Tactical Advisor (with spells and skills)
    local psurv = safe_call(you.poison_survival, hp)
    local poison_danger = (psurv < hp) and (mhp > 0 and (psurv / mhp) <= 0.45)
    local status_str = safe_call(you.status, "")
    local bad_debuff = (status_str:find("slow") or status_str:find("conf") or status_str:find("petr") or status_str:find("para")) ~= nil
    local emergency_danger = ((env.max_threat >= 3) or (hp_pct <= 0.35 and env.enemy_count > 0) or poison_danger or bad_debuff) and true or false
    local high_danger = emergency_danger or (env.total_score >= 6)

    if high_danger then
        local turns_since_adv = turn - last_advisor_turn
        local escalated = (last_advisor_turn >= 0) and (turns_since_adv >= 4) and ((hp_pct <= last_advisor_hp_pct - 0.18) or (env.total_score > last_advisor_threat + 2))
        if (turns_since_adv >= 15) or escalated then
            last_advisor_turn = turn
            last_advisor_threat = env.total_score
            last_advisor_hp_pct = hp_pct
            local spells_str, skills_str = get_spells_and_skills()
            send_event("ADVISOR_ALERT", string.format(
                "EMERGENCY:%s|ESCALATED:%s|MAX_THREAT:%d|THREAT_SCORE:%d|ENEMIES:%s|INV:%s|SPELLS:%s|SKILLS:%s",
                tostring(emergency_danger), tostring(escalated), env.max_threat, env.total_score, env.enemies, get_inventory_summary(), spells_str, skills_str
            ))
            return
        end
    end

    -- 4. Descending or ascending to a new floor / branch
    local cur_branch_name = safe_call(you.branch, "D")
    local cur_depth_num = safe_call(you.depth, 1)
    if cur_loc ~= last_branch then
        local first_enter = (last_branch == "")
        local prev_branch = last_branch:match("^([^:]+)") or ""
        local move_verb = (not first_enter and cur_branch_name == prev_branch and cur_depth_num < last_depth) and "Ascended to " or "Descended to "
        last_branch = cur_loc
        last_depth = cur_depth_num
        if not first_enter and (turn - last_talk_turn) >= 8 then
            send_event("ENTER_FLOOR", "DETAIL:" .. move_verb .. cur_loc, (god ~= "No God") and "GOD" or "HERO", true)
            return
        end
    end

    -- 5. Reaction / taunt from the most dangerous ordinary foe or ally
    if env.talkative_foe and (turn - last_taunt_turn) >= 16 and math.random(1, 100) <= 65 then
        last_taunt_turn = turn
        send_event("MONSTER_TAUNT", string.format(
            "TARGET:%s|THREAT:%d|ALLY:%s|TARGET_DESC:%s|ENEMIES:%s|ALLIES:%s",
            env.talkative_foe.name, env.talkative_foe.threat, tostring(env.talkative_foe.ally or false), env.talkative_foe.desc or "", env.enemies, env.allies
        ))
        return
    end


    if is_running then
        return
    end

    -- 5.2. Periodic God whisper (for any worshipped god; quieter in empty corridors)
    local god_active = (hp_pct <= 0.70) or (env.enemy_count > 0) or (speaker_notable.GOD >= 2)
    local god_cd = god_active and 32 or 80
    if god ~= "No God" and (turn - last_god_turn) >= god_cd then
        if god_active or math.random(1, 100) <= 35 then
            last_god_turn = turn
            send_event("GOD_WHISPER", string.format("ENEMIES:%s|ALLIES:%s", env.enemies, env.allies), "GOD")
            return
        end
    end

    -- 5.5. Hero inner monologue (active regardless of God worship; quieter when idle)
    local inner_active = (hp_pct <= 0.65) or (status_str ~= "") or (env.enemy_count > 0) or (speaker_notable.HERO >= 2)
    local inner_cd = inner_active and 35 or 85
    if (turn - last_inner_turn) >= inner_cd and turn > 12 then
        if inner_active or math.random(1, 100) <= 30 then
            last_inner_turn = turn
            send_event("INNER_THOUGHT", string.format("ENEMIES:%s", env.enemies), "HERO")
            return
        end
    end

    -- 6. Proactive AI Spectator (quieter when exploring empty halls with no events)
    local spec_active = (hp_pct <= 0.70) or (env.enemy_count > 0) or (speaker_notable.SPECTATOR >= 2)
    local spec_cd = spec_active and 28 or 70
    if (turn - last_spectator_turn) >= spec_cd and turn > 8 then
        local px, py = safe_call(you.pos, 0)
        local pos_sig = string.format("%s:%s,%s", cur_loc, tostring(px), tostring(py))
        if pos_sig ~= last_spec_loc or env.enemy_count > 0 or speaker_notable.SPECTATOR >= 2 then
            last_spec_loc = pos_sig
            last_spectator_turn = turn
            send_event("SPECTATOR_TICK", string.format("ENEMIES:%s|ALLIES:%s", env.enemies, env.allies), "SPECTATOR")
            return
        end
    end
end

function c_message(text, channel)
    local clean = sanitize(text)
    if clean == "" then return end
    if channel == "god" and (get_god_name() == "Xom") then
        xom_active_this_turn = true
        table.insert(pending_xom_lines, clean)
    elseif xom_active_this_turn and #pending_xom_lines < 4 then
        table.insert(pending_xom_lines, clean)
    elseif channel == "mutation" then
        local cur_turn = safe_call(you.turns, 0)
        local cur_temp = safe_call(you.temp_mutations, 0)
        local is_temp = (cur_temp > last_temp_muts)
        local is_fade = (cur_temp < last_temp_muts)
        last_temp_muts = cur_temp
        if is_fade then
            return
        end
        if is_temp then
            if (cur_turn - last_mut_turn) >= 4 then
                last_mut_turn = cur_turn
                send_event("MUTATION", "KIND:temporary|LOG:" .. clean)
            end
        else
            send_event("MUTATION", "KIND:permanent|LOG:" .. clean)
        end
    elseif clean:find("^You die") then
        send_event("PLAYER_DEATH", "LOG:" .. clean)
    elseif clean:find("^You have escaped") then
        if safe_call(you.have_orb, false) then
            send_event("PLAYER_WIN", "LOG:" .. clean)
        else
            send_event("PLAYER_FLEE", "LOG:" .. clean)
        end
    elseif channel ~= "prompt" and channel ~= "tutorial" and channel ~= "diagnostic" and channel ~= "sound" then

        -- Detect named unrandart artefacts spotted on the ground (with 15-turn anti-spam cooldown for Dungeon Sprint)
        local unrand_name = clean:match("(the [%+%-%d]+ [A-Z][%w%s'%-]+)") or clean:match("(the [A-Z][%w'%-]+ of [A-Z][%w%s'%-]+)")
        local is_skip_msg = clean:find("^Welcome ") or clean:find("^Entering ") or clean:find("^You enter ") or clean:find("of the ") or clean:find("black torch") or clean:find("stricken with") or clean:find("Dungeon Crawl Stone Soup") or clean:find("wield") or clean:find("putting on") or clean:find("removing") or clean:find("^[a-zA-Z] %- ")
        if unrand_name and not is_skip_msg and not seen_unrands[unrand_name] then
            seen_unrands[unrand_name] = true
            local cur_turn = safe_call(you.turns, 0)
            if (cur_turn - last_unrand_turn) >= 15 then
                last_unrand_turn = cur_turn
                local _, skills = get_spells_and_skills()
                send_event("UNRAND_SIGHTED", string.format(
                    "ITEM:%s|INV:%s|SKILLS:%s",
                    sanitize(clean), get_inventory_summary(), skills
                ), nil, true)
            end
        end


        -- Record meaningful game log events independently for each speaker (Spectator, God, Hero)
        local is_floor_item = (clean:find("^an? ") or clean:find("^the ") or clean:find("^%d+ ")) and not clean:find("^[a-zA-Z] %- ")
        local is_noise = is_floor_item or clean:find("^You swap places with") or clean:find("^Items? here:") or clean:find("^There are no items here") or clean:find("^Unknown command") or clean:find("^Press or > to pray") or clean:find("^Found ") or clean:find("^Welcome back") or clean:find("^Press %? for") or clean:find("^Move the cursor") or clean:find("^Returning to the game") or clean:find("^Done exploring") or clean:find("^Partly explored") or clean:find("^You see here") or clean:find("^Things that are here") or clean:find("^There is an open door") or clean:find("^There is a closed door") or clean:find("^There are monsters nearby") or clean:find("^the floor%.?$") or clean:find("misses you") or clean:find("miss the") or clean:find("misses the") or clean:find("but do no damage")
        if not is_noise and #clean >= 6 then
            local notable = is_notable_msg(clean)
            for _, key in ipairs({"SPECTATOR", "GOD", "HERO"}) do
                local buf = speaker_logs[key]
                if buf[#buf] ~= clean then
                    table.insert(buf, clean)
                    if #buf > 50 then
                        table.remove(buf, 1)
                    end
                    if notable then
                        speaker_notable[key] = (speaker_notable[key] or 0) + 1
                    end
                end
            end
        end
    end


end

