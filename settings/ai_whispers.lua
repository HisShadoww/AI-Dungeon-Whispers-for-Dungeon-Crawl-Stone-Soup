-- AI Dungeon Whispers v0.3.0 (Overlay Edition) for Dungeon Crawl Stone Soup 0.35+

local last_req_id = 0
local last_talk_turn = -50
local last_advisor_turn = -50
local last_advisor_threat = 0
local last_advisor_hp_pct = 1.0
local last_spectator_turn = 0
local last_spec_loc = ""
local seen_uniques = {}
local last_taunt_turn = -30
local last_inner_turn = -25
local last_branch = ""
local last_god = ""
local last_piety = -1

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

local function send_event(ev_type, extra)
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

    local msg = string.format(
        "AI_REQ|ID:%d|EVENT:%s|NAME:%s|RACE:%s|CLASS:%s|XL:%d|GOD:%s|PIETY:%d|HP:%d/%d|MP:%d/%d|LOC:%s:%d|STATUS:%s|%s|END",
        unique_id, ev_type, sanitize(name), sanitize(race), sanitize(cls), xl,
        sanitize(god), piety, hp, mhp, mp, mmp, sanitize(branch), depth, status, extra or ""
    )
    print(msg)
    last_talk_turn = safe_call(you.turns, 0)
end

local function get_inventory_summary()
    local inv = {}
    if not items or type(items.inventory) ~= "function" then
        return "unknown"
    end
    for _, item in ipairs(items.inventory()) do
        if item then
            local cls = safe_call(item.class, "", item, true)
            if cls == "potion" or cls == "scroll" or cls == "wand" or cls == "evocable" then
                table.insert(inv, string.format("%dx %s", item.quantity or 1, sanitize(item:name())))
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
                    if lvl and fail then
                        table.insert(lib_list, string.format("%s(L%d,fail:%d%%)", sname, lvl, fail))
                    elseif lvl then
                        table.insert(lib_list, string.format("%s(L%d)", sname, lvl))
                    else
                        table.insert(lib_list, sname)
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

local function scan_environment()
    local r = safe_call(you.los, 7)
    local max_threat = 0
    local total_threat_score = 0
    local enemy_list = {}
    local new_unique = nil
    local talkative_foe = nil
    local best_foe_threat = -1
    local ally_candidate = nil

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
                elseif not ally_candidate then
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

    if not talkative_foe and ally_candidate then
        talkative_foe = ally_candidate
    end


    return {
        max_threat = max_threat,
        total_score = total_threat_score,
        enemies = table.concat(enemy_list, "; "),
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

    -- 1. Смена бога или рост/падение благочестия
    if last_god ~= "" and god ~= last_god and god ~= "No God" then
        last_god = god
        last_piety = piety
        send_event("NEW_GOD", "DETAIL:Converted to " .. sanitize(god))
        return
    end
    last_god = god

    if god ~= "No God" and last_piety >= 0 and piety ~= last_piety then
        local diff = (piety > last_piety) and "gained" or "lost"
        last_piety = piety
        if (turn - last_talk_turn) >= 6 then
            send_event("PIETY_CHANGE", string.format("DETAIL:Piety %s (now rank %d/6)", diff, piety))
            return
        end
    end
    last_piety = piety

    local env = scan_environment()

    -- 2. Появление Unique-босса в поле зрения
    if env.new_unique then
        send_event("UNIQUE_SIGHTED", string.format(
            "TARGET:%s|THREAT:%d|TARGET_DESC:%s",
            env.new_unique.name, env.new_unique.threat, env.new_unique.desc
        ))
        return
    end

    -- 2.5. Реакция Бога / Внутреннего голоса на критическое ранение (HP <= 35% в бою)
    if hp_pct <= 0.35 and env.enemy_count > 0 and (turn - last_talk_turn) >= 25 then
        send_event("PIETY_CHANGE", string.format("DETAIL:Critically wounded in battle (%d/%d HP) facing %s", hp, mhp, env.enemies))
        return
    end

    -- 3. Превентивный Тактический Советник (с заклинаниями и навыками)
    local psurv = safe_call(you.poison_survival, hp)
    local poison_danger = (psurv < hp) and (mhp > 0 and (psurv / mhp) <= 0.45)
    local status_str = safe_call(you.status, "")
    local bad_debuff = status_str:find("slow") or status_str:find("conf") or status_str:find("petr") or status_str:find("para")
    local emergency_danger = (env.max_threat >= 3) or (hp_pct <= 0.35 and env.enemy_count > 0) or poison_danger or bad_debuff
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

    -- 4. Спуск на новый этаж / ветку
    if cur_loc ~= last_branch then
        local first_enter = (last_branch == "")
        last_branch = cur_loc
        if not first_enter and (turn - last_talk_turn) >= 8 then
            send_event("ENTER_FLOOR", "DETAIL:Descended to " .. cur_loc)
            return
        end
    end

    -- 5. Реакция / выкрик самого опасного обычного врага (с биологическим реализмом в промпте)
    if env.talkative_foe and (turn - last_taunt_turn) >= 16 and math.random(1, 100) <= 65 then
        last_taunt_turn = turn
        send_event("MONSTER_TAUNT", string.format(
            "TARGET:%s|THREAT:%d|ALLY:%s|TARGET_DESC:%s",
            env.talkative_foe.name, env.talkative_foe.threat, tostring(env.talkative_foe.ally or false), env.talkative_foe.desc or ""
        ))
        return
    end


    if is_running then
        return
    end

    -- 5.5. Внутренний голос героя (работает независимо от наличия Бога)
    if (turn - last_inner_turn) >= 35 and turn > 12 then
        local has_notable_state = (hp_pct <= 0.65) or (status_str ~= "") or (env.enemy_count > 0)
        if has_notable_state or math.random(1, 100) <= 50 then
            last_inner_turn = turn
            send_event("INNER_THOUGHT", string.format("ENEMIES:%s", env.enemies))
            return
        end
    end

    -- 6. Проактивный Зритель
    if (turn - last_spectator_turn) >= 45 and turn > 10 then
        local px, py = safe_call(you.pos, 0)
        local pos_sig = string.format("%s:%s,%s", cur_loc, tostring(px), tostring(py))
        if pos_sig ~= last_spec_loc or env.enemy_count > 0 then
            last_spec_loc = pos_sig
            last_spectator_turn = turn
            send_event("SPECTATOR_TICK", string.format("ENEMIES:%s", env.enemies))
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
        send_event("MUTATION", "LOG:" .. clean)
    end
end
