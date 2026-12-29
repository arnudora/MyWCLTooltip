local _, ns = ...

-- 전투/인스턴스 중에는 클라이언트가 값을 숨길(secret) 수 있고, 숨겨진 값을 비교하면 오류가 난다
local isSecret = issecretvalue or function() return false end

local function GetParseColor(pct)
    if pct >= 100 then
        return 0.898, 0.800, 0.502 -- #e5cc80 (100 골드)
    elseif pct >= 99 then
        return 0.886, 0.408, 0.659 -- #e268a8 (99 핑크)
    elseif pct >= 95 then
        return 1.000, 0.502, 0.000 -- #ff8000 (95~98 주황)
    elseif pct >= 75 then
        return 0.639, 0.208, 0.933 -- #a335ee (75~94 보라)
    elseif pct >= 50 then
        return 0.000, 0.439, 1.000 -- #0070ff (50~74 파랑)
    elseif pct >= 25 then
        return 0.118, 1.000, 0.000 -- #1eff00 (25~49 초록)
    else
        return 0.400, 0.400, 0.400 -- #666666 (0~24 회색)
    end
end


-- 직업별 특성 트리 순서대로
local SPECS = {
    WARRIOR = { "무전", "분전", "방전" },
    PALADIN = { "신기", "보기", "징기" },
    HUNTER  = { "야냥", "격냥", "생냥" },
    ROGUE   = { "암살", "전투", "잠행" },
    PRIEST  = { "수사", "신사", "암사" },
    SHAMAN  = { "정술", "고술", "복술" },
    MAGE    = { "비법", "화법", "냉법" },
    WARLOCK = { "고흑", "악흑", "파흑" },
    DRUID   = { "조드", "드루이드", "회드" }, -- 야성은 탱과 딜을 구분했을 때만 탱야드, 딜야드로 쓴다
}

-- Gearscore_Forever는 내 캐릭터를 기록하지 않는다. 대신 길드나 파티에 내 점수를 공유할 때
-- 나에게도 돌아오는 메시지에서 읽는다.
local me
local listener = CreateFrame("Frame")
listener:RegisterEvent("CHAT_MSG_ADDON")
listener:SetScript("OnEvent", function(_, _, prefix, text)
    if isSecret(prefix) or isSecret(text) or prefix ~= "GearscoreFEV" then return end
    local guid, score, class, tree = text:match("^G:(Player%-[^:]+):(%d+):%d+:(%u+):(%d+):")
    if guid and guid == UnitGUID("player") then
        me = { guid = guid, s = tonumber(score), c = class, tr = tonumber(tree) }
    end
end)

---------------------------------------------------------------------------
-- 야성 드루이드의 탱/딜 구분. 한쪽 특성만 찍었으면 특성으로, 둘 다 찍었으면 입은 장비로 정한다.
-- 둘 다 안 찍었거나 장비도 애매하면 정하지 않는다.
-- 로그에 남은 실제 야드의 특성(136명)과 장비(약 100명)로 확인한 기준이다(2026-12-28).
---------------------------------------------------------------------------
local BEAR_NODES = { 104954, 104942, 104956 } -- 자연의 반응력, 두꺼운 가죽, 원시 이빨
local CAT_NODES = { 113563, 104951 }          -- 힘의 전환, 포식자의 절제
local BEAR, CAT, HYBRID = "탱야드", "딜야드", "둘 다"

-- 탱 장비는 방어 숙련도가 25 이상, 딜 장비는 15 이하였다. 레벨 60 레이드 장비로만 확인해서 그 아래 레벨은 보지 않는다.
local BEAR_DEFENSE, CAT_DEFENSE, GEAR_LEVEL, MIN_ITEMS = 25, 15, 60, 12
local GEAR_SLOTS = { 1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18 } -- 속옷과 휘장은 뺀다
local ON_EQUIP = ITEM_SPELL_TRIGGER_ONEQUIP or "착용 효과:"
local GEAR_STATS = { ["체력"] = "stamina", ["힘"] = "damage", ["민첩"] = "damage", ["민첩성"] = "damage" }

local function HasAny(configID, nodeIDs)
    for _, nodeID in ipairs(nodeIDs or {}) do
        local info = C_Traits.GetNodeInfo(configID, nodeID)
        local rank = not isSecret(info) and info and info.currentRank
        if not isSecret(rank) and rank and rank > 0 then return true end
    end
    return false
end

-- 특성이 채워졌는지: 찍은 특성이 하나라도 있으면 참
local function IsLoaded(configID)
    local config = C_Traits.GetConfigInfo(configID)
    if isSecret(config) or not config or isSecret(config.treeIDs) then return false end
    for _, treeID in ipairs(config.treeIDs or {}) do
        if HasAny(configID, C_Traits.GetTreeNodes(treeID)) then return true end
    end
    return false
end

local function ReadTalents(configID)
    local bear, cat = HasAny(configID, BEAR_NODES), HasAny(configID, CAT_NODES)
    if bear and cat then return HYBRID end
    return bear and BEAR or cat and CAT or nil
end

-- 입은 장비의 링크. 마법부여는 빼고 아이템 자체만 본다. 아직 다 받지 못했거나 볼 수 없으면 nil
local function ReadLinks(unit)
    local level = UnitLevel(unit)
    if isSecret(level) or not level or level < GEAR_LEVEL then return nil end
    local links = {}
    for _, slot in ipairs(GEAR_SLOTS) do
        local link, id = GetInventoryItemLink(unit, slot), GetInventoryItemID(unit, slot)
        if isSecret(link) or isSecret(id) or id and not link then return nil end
        local item = link and link:match("item:[%-%d:]+")
        if item then links[#links + 1] = item:gsub("^item:(%d+):%d*:", "item:%1::") end
    end
    return #links >= MIN_ITEMS and links or nil
end

local itemStats = {} -- 링크 → { stamina, damage(힘+민첩), defense }

local function ReadItem(link)
    if itemStats[link] then return itemStats[link] end
    local id = tonumber(link:match("%d+"))
    if not C_Item.IsItemDataCachedByID(id) then
        C_Item.RequestLoadItemDataByID(id)
        return nil
    end
    local data = C_TooltipInfo.GetHyperlink(link)
    if isSecret(data) or not data or not data.lines then return nil end
    local stats = { stamina = 0, damage = 0, defense = 0 }
    for _, line in ipairs(data.lines) do
        local text = line.leftText
        if isSecret(text) then return nil end
        text = (text or ""):gsub("|c%x%x%x%x%x%x%x%x", ""):gsub("|cn[^:]*:", ""):gsub("|r", "")
        if text:sub(1, #ON_EQUIP) == ON_EQUIP then
            local defense = text:sub(#ON_EQUIP + 1):match("^%s*방어 숙련도가%s*(%d+)만큼 증가")
            stats.defense = stats.defense + (tonumber(defense) or 0)
        else
            local value, name = text:match("^%+(%d+) (.+)$") -- "+16 체력" 또는 "체력 +16"
            if not value then name, value = text:match("^(.+) %+(%d+)$") end
            local key = GEAR_STATS[name]
            if key then stats[key] = stats[key] + tonumber(value) end
        end
    end
    itemStats[link] = stats
    return stats
end

-- 장비로 본 역할(애매하면 nil), 장비를 다 읽었는지
local function JudgeGear(links)
    local stamina, damage, defense, complete = 0, 0, 0, true
    for _, link in ipairs(links) do
        local stats = ReadItem(link)
        if stats then
            stamina, damage, defense = stamina + stats.stamina, damage + stats.damage, defense + stats.defense
        else
            complete = false -- 나머지도 한꺼번에 요청하도록 끝까지 돈다
        end
    end
    if not complete then return nil, false end
    if defense >= BEAR_DEFENSE then return BEAR, true end
    if defense <= CAT_DEFENSE and stamina < damage then return CAT, true end
    return nil, true
end

local function SaveFeral(guid, role)
    WCLTooltipDB.feral = WCLTooltipDB.feral or {}
    WCLTooltipDB.feral[guid] = role
end

-- 누군가(게임, Gearscore_Forever 등) 살펴보기를 하면 그 결과를 읽어 저장한다. 직접 살펴보지는 않는다.
-- 특성은 INSPECT_READY보다 조금 늦게 채워질 수 있어 세 번 읽고, 장비 정보는 더 늦을 수 있어 몇 번 더 확인한다.
local TALENT_DELAYS, GEAR_DELAYS = { 0, 0.3, 1 }, { 2, 4 }
local inspectCount = 0
local newest = {} -- guid → 그 유저를 마지막으로 살펴본 순번
local inspector = CreateFrame("Frame")
inspector:RegisterEvent("INSPECT_READY")
inspector:SetScript("OnEvent", function(_, _, guid)
    inspectCount = inspectCount + 1
    if isSecret(guid) or not guid then return end
    local _, class = GetPlayerInfoByGUID(guid)
    if isSecret(class) or class ~= "DRUID" then return end
    local count = inspectCount
    newest[guid] = count
    local talents, links, done

    -- 하이브리드의 장비를 본다. 끝까지 못 읽었으면 정하지 않은 것으로 둔다
    local function TryGear(last)
        if done or talents ~= HYBRID then return end
        local role, complete
        if links then role, complete = JudgeGear(links) end
        if complete or last then
            done = complete
            SaveFeral(guid, role)
        end
    end

    for _, delay in ipairs(TALENT_DELAYS) do
        C_Timer.After(delay, function()
            -- 그사이 다른 유저를 살펴봤다면 그 유저의 특성이 읽히므로 그만둔다
            local configID = Constants.TraitConsts.INSPECT_TRAIT_CONFIG_ID
            if count ~= inspectCount or not IsLoaded(configID) then return end
            talents = ReadTalents(configID)
            if talents ~= HYBRID then return SaveFeral(guid, talents) end
            local unit = UnitTokenFromGUID and UnitTokenFromGUID(guid)
            if isSecret(unit) then unit = nil end
            links, done = unit and ReadLinks(unit) or links, false
            TryGear()
        end)
    end
    for i, delay in ipairs(GEAR_DELAYS) do
        C_Timer.After(delay, function()
            if newest[guid] == count then TryGear(i == #GEAR_DELAYS) end -- 다시 살펴봤으면 그쪽에 맡긴다
        end)
    end
end)

local function GetFeralSpec(guid)
    if guid == UnitGUID("player") then
        local configID = C_ClassTalents.GetActiveConfigID()
        local talents = configID and ReadTalents(configID)
        if talents ~= HYBRID then return talents end
        local links = ReadLinks("player")
        return links and (JudgeGear(links)) -- 괄호: 첫 번째 값만
    end
    return WCLTooltipDB and WCLTooltipDB.feral and WCLTooltipDB.feral[guid]
end

-- Gear.lua: 전투정보실의 장비로 미리 계산해 둔 값. 점수 * 100 + 직업(1~9) * 10 + 특성 트리(1~3)
local GEAR_CLASSES = { "WARRIOR", "PALADIN", "HUNTER", "ROGUE", "PRIEST", "SHAMAN", "MAGE", "WARLOCK", "DRUID" }

local function GetArmoryGear(guid, name)
    local value = name and WCLTooltipGear and WCLTooltipGear[name]
    if not value then return nil end
    local class, tree = GEAR_CLASSES[math.floor(value / 10) % 10], value % 10
    -- 이름이 같은 다른 직업이면(지우고 새로 만든 캐릭터 등) 쓰지 않는다
    local _, current = GetPlayerInfoByGUID(guid)
    if not class or not isSecret(current) and current and current ~= class then return nil end
    local spec = SPECS[class][tree]
    if class == "DRUID" and tree == 2 then spec = GetFeralSpec(guid) or spec end
    return math.floor(value / 100), spec, class
end

-- 직접 본 지 3일이 넘으면 절반 가까이가 장비를 올린 뒤였다(2026-12-29, 101명)
local OLD_RECORD = 3 * 24 * 60 * 60

-- 유저의 점수, 특성, 직업("PRIEST"). Gearscore_Forever가 기록한(살펴봤거나 공유받은) 것이 먼저다.
-- 기록이 없거나 점수를 모르거나 오래됐으면 전체 이름으로 전투정보실 값을 찾고, 그것도 없으면 있는 기록을 쓴다.
function ns.GetGearAndSpec(guid, name)
    local saved = GearscoreForeverDB
    local player = me and me.guid == guid and me or saved and saved.players and saved.players[guid]
    if not player or not player.s or player.t and time() - player.t > OLD_RECORD then
        local score, spec, class = GetArmoryGear(guid, name)
        if score or not player then return score, spec, class end
    end
    local spec = SPECS[player.c] and SPECS[player.c][player.tr] -- tr: 점수를 가장 많이 준 트리
    if player.c == "DRUID" and player.tr == 2 then spec = GetFeralSpec(guid) or spec end
    return player.s, spec, player.c
end

local function Paint(text, r, g, b)
    return string.format("|cff%02x%02x%02x%s|r", math.floor(r * 255 + 0.5), math.floor(g * 255 + 0.5), math.floor(b * 255 + 0.5), text)
end

local function PaintUnknown(text)
    return Paint(text, 0.5, 0.5, 0.5) -- 모르는 값은 회색
end

-- Gearscore_Forever와 같은 점수 색: 회색 → 흰색 → 초록 → 파랑 → 보라 → 주황, 2000점 위는 분홍.
-- 단계마다 { 빨강, 초록, 파랑 }이고 각 색은 { 처음 값, 1점마다 바뀌는 양 }
local SCORE_COLORS = {
    { { 0.55, 0.00045 },  { 0.55, 0.00045 },  { 0.55, 0.00045 } },
    { { 1, -0.00088 },    { 1, 0 },           { 1, -0.001 } },
    { { 0.12, -0.00012 }, { 1, -0.0005 },     { 0, 0.001 } },
    { { 0, 0.00069 },     { 0.5, -0.00022 },  { 1, -0.00003 } },
    { { 0.69, 0.00025 },  { 0.28, 0.00019 },  { 0.97, -0.00096 } },
    { { 0.94, 0.00006 },  { 0.47, -0.00047 }, { 0, 0 } },
}

local function GetScoreColor(score)
    if score <= 0 then return 0.55, 0.55, 0.55 end
    if score > 2000 then return 1, 0.41, 0.71 end
    -- 한 단계의 점수 폭은 그 애드온이 지금까지 본 최고 점수에 따라 넓어진다
    local best = tonumber(GearscoreForeverDB and GearscoreForeverDB.maxScoreSeen) or 0
    local step = math.min(325, math.max(200, math.ceil(best / 5.5 / 25) * 25))
    score = math.min(score, step * 6 - 1)
    local tier = math.ceil(score / step)
    local over = score - (tier - 1) * step
    local function Channel(c)
        return math.max(0, math.min(1, c[1] + over * c[2]))
    end
    local color = SCORE_COLORS[tier]
    return Channel(color[1]), Channel(color[2]), Channel(color[3])
end

-- 색을 입힌 기어스코어. 모르면 회색 ---
function ns.FormatScore(score)
    if not score then return PaintUnknown("---") end
    return Paint(score, GetScoreColor(score))
end

local ZONES_ORDER = {
    { key = "hyjal",  label = "하이잘" },
    { key = "barrow", label = "지하굴" },
    { key = "onyxia", label = "오닉시아" },
}
local COLUMN_GAP = 14 -- 레이드 사이의 간격

-- 포에버의 UnitName은 "사제", "뉨"처럼 이름과 성씨를 따로 반환한다.
-- 이름만 같은 사람이 많으므로 반드시 전체 이름으로만 찾는다.
local function GetFullName(unit)
    local first, surname = UnitName(unit)
    if isSecret(first) or isSecret(surname) or not first then return nil end
    if surname and surname ~= "" then
        return first .. " " .. surname
    end
    return first
end

local ruler = CreateFrame("Frame"):CreateFontString(nil, "ARTWORK", "GameTooltipText")

local function GetTextWidth(text)
    ruler:SetText(text)
    return ruler:GetStringWidth()
end

-- 투명한 그림으로 만든 빈칸. 띄어쓰기보다 정확하게 너비를 맞출 수 있다.
local function Gap(width)
    width = math.floor(width + 0.5)
    return width > 0 and string.format("|TInterface\\AddOns\\WCLTooltip\\blank:1:%d|t", width) or ""
end

local added = false -- 같은 툴팁에 중복 출력 방지

local function AddWCLToTooltip(tooltip)
    if added then return end

    local _, unit = tooltip:GetUnit()
    if isSecret(unit) or not unit then return end
    local isPlayer = UnitIsPlayer(unit)
    if isSecret(isPlayer) or not isPlayer then return end

    local name = GetFullName(unit)
    if not name then return end
    local data = WCLTooltipData and WCLTooltipData[name] or {}

    -- 윗줄은 레이드 이름, 아랫줄은 퍼센트. 열마다 넓은 쪽에 맞춰 가운데로 정렬한다
    local labels, values = "", ""
    for i, z in ipairs(ZONES_ORDER) do
        -- Est가 붙은 값은 기록이 비슷한 사람들로 추정한 것이라 물결표를 붙인다
        local pct = data[z.key] or data[z.key .. "Est"]
        local value = pct and string.format("%s%.1f%%", data[z.key] and "" or "~", pct) or "--.-%"
        local labelWidth, valueWidth = GetTextWidth(z.label), GetTextWidth(value)
        local width = math.max(labelWidth, valueWidth)
        local before = i > 1 and COLUMN_GAP or 0
        local function Center(text, textWidth)
            local left = math.floor((width - textWidth) / 2 + 0.5)
            return Gap(before + left) .. text .. Gap(width - textWidth - left)
        end
        labels = labels .. Center(z.label, labelWidth)
        values = values .. Center(pct and Paint(value, GetParseColor(pct)) or PaintUnknown(value), valueWidth)
    end
    tooltip:AddLine(labels, 1, 1, 1)
    tooltip:AddLine(values, 1, 1, 1)
    added = true
    tooltip:Show()
end

---------------------------------------------------------------------------
-- 유저 툴팁을 이렇게 정리한다. 직업과 "전쟁 참여 중" 줄은 없앤다.
--   기루 사제 (774암사)
--   <길드명>
--   얼라이언스 인간
--   레벨 60
-- NPC도 세력을 레벨 위에 쓰고 칭호는 <굴뚝나무 목장조합>처럼 묶는다. 세력이 없으면 레벨 줄은 그대로 둔다.
---------------------------------------------------------------------------
local FACTIONS = { [FACTION_ALLIANCE] = true, [FACTION_HORDE] = true }

local CLASS_NAMES = {} -- "성기사" → "PALADIN"
for _, names in ipairs({ LOCALIZED_CLASS_NAMES_MALE, LOCALIZED_CLASS_NAMES_FEMALE }) do
    for class, name in pairs(names) do CLASS_NAMES[name] = class end
end

local LEVEL_PATTERN = "^(%S+ %S+) (.+) %(" .. PLAYER .. "%)$" -- "레벨 58", "인간"

local LEVEL = LEVEL or "레벨"
local NPC_LEVEL_PATTERN = "^" .. LEVEL .. " (%S+)%s*(.*)$" -- "55", "야수"
local NPC_GUIDS = { Creature = true, Vehicle = true, Pet = true }

local NOT_FACTION = {} -- 레벨 바로 아래에 올 수 있지만 세력 이름이 아닌 줄
for _, name in ipairs({ "PVP_ENABLED", "CORPSE", "TAMEABLE", "NOT_TAMEABLE", "PVP_RANK_CIVILIAN", "UNIT_SKINNABLE_LEATHER",
    "UNIT_SKINNABLE_HERB", "UNIT_SKINNABLE_ROCK", "UNIT_SKINNABLE_BOLTS" }) do
    if _G[name] then NOT_FACTION[_G[name]] = true end
end

-- 지금 툴팁에서 정리할 줄: { guid, class, name, guild, title, level, faction, pvp }
-- 게임은 레벨을 먼저, 진영을 나중에 쓰므로 두 줄의 글자를 바꿔 쓴다: top = 레벨 줄에, bottom = 진영 줄에 쓸 글자
local merged

local function FindNPCLines(guid, lines)
    local found
    for i = 2, #lines do
        local line = lines[i]
        local text = line.leftText
        if isSecret(text) then return end
        if text and not found then
            local level, kind = text:match(NPC_LEVEL_PATTERN)
            if level then
                local below = lines[i + 1]
                local faction = below and below.leftText
                if isSecret(faction) then return end
                if not faction or faction == "" or NOT_FACTION[faction]
                    or (below.type or 0) ~= Enum.TooltipDataLineType.None then
                    faction, below = nil, nil
                end
                found = {
                    guid = guid, level = line, faction = below,
                    top = faction and faction .. (kind ~= "" and " " .. kind or "") or text,
                    bottom = LEVEL .. " " .. level,
                }
                -- 이름과 레벨 사이의 줄이 칭호다. "기루의 소환수" 같은 주인 표시는 종류가 달라서 빠진다.
                local title = i > 2 and lines[i - 1]
                if title and title.leftText and title.leftText ~= "" and title.leftText:sub(1, 1) ~= "<"
                    and (title.type or 0) == Enum.TooltipDataLineType.None then
                    found.title = title
                end
            end
        elseif text == PVP_ENABLED then
            found.pvp = line
        end
    end
    merged = found
end

-- 툴팁을 그리기 전에 줄을 찾는다. 길드 이름이 직업 이름과 같을 수 있어 진영 줄에서 거꾸로 찾는다.
local function FindLines(tooltip, data)
    if tooltip ~= GameTooltip then return end
    merged = nil
    local guid = data.guid
    if isSecret(guid) or type(guid) ~= "string" then return end
    if NPC_GUIDS[guid:match("^%a+")] then return FindNPCLines(guid, data.lines) end
    if guid:sub(1, 7) ~= "Player-" then return end
    local faction, class, pvp
    for i = #data.lines, 1, -1 do
        local line = data.lines[i]
        local text = line.leftText
        if isSecret(text) then return end
        if text and not faction and text == PVP_ENABLED then
            pvp = line
        elseif text and not faction and FACTIONS[text] then
            faction = line
        elseif text and faction and not class and CLASS_NAMES[text] then
            class = line
        elseif text and class then
            local level, race = text:match(LEVEL_PATTERN)
            if level then
                local name = data.lines[1]
                if i == 1 or isSecret(name.leftText) or not name.leftText then return end
                merged = {
                    guid = guid, class = class, faction = faction, pvp = pvp, level = line, name = name,
                    guild = i > 2 and data.lines[i - 1] or nil, -- 이름(첫 줄)과 레벨 사이
                    top = faction.leftText .. " " .. race, bottom = level,
                }
                return
            end
        end
    end
end

-- true를 돌려주면 그 줄은 툴팁에 들어가지 않는다
local function SkipLine(tooltip, line)
    return tooltip == GameTooltip and merged ~= nil
        and (line == merged.class or line == merged.pvp)
end

local function SetLine(line, text)
    if line.lineIndex then _G["GameTooltipTextLeft" .. line.lineIndex]:SetText(text) end
end

-- "기루 사제 (774암사)", 이름과 특성은 직업 색. 점수를 모르면 ---, 특성을 모르면 직업. 바뀐 것이 없으면 false
local function WriteName()
    local score, spec = ns.GetGearAndSpec(merged.guid, merged.fullName)
    local class = merged.class.leftText
    local color = RAID_CLASS_COLORS[CLASS_NAMES[class]]
    -- 게임은 이 줄을 관계에 따라 초록, 파랑 등으로 칠하므로 색을 모두 직접 정한다
    local text = color:WrapTextInColorCode(merged.name.leftText) .. "|cffffffff (|r" .. ns.FormatScore(score)
        .. color:WrapTextInColorCode(spec or class) .. "|cffffffff)|r"
    if text == merged.nameText then return false end
    merged.nameText = text
    SetLine(merged.name, text)
    return true
end

local function WriteGuild(tooltip)
    local _, unit = tooltip:GetUnit()
    if not merged.guild or isSecret(unit) or not unit then return end
    local guild = GetGuildInfo(unit)
    if isSecret(guild) or not guild then return end
    SetLine(merged.guild, "<" .. merged.guild.leftText .. ">")
end

-- 마우스를 올린 동안 살펴보기가 끝나 점수나 특성을 알게 되면 바로 바꾼다
local elapsed = 0
GameTooltip:HookScript("OnUpdate", function(tooltip, delta)
    elapsed = elapsed + delta
    if elapsed < 0.3 then return end
    elapsed = 0
    if merged and merged.nameText and WriteName() then tooltip:Show() end
end)

GameTooltip:HookScript("OnTooltipCleared", function()
    added = false
    merged = nil
end)

TooltipDataProcessor.AddTooltipPreCall(Enum.TooltipDataType.Unit, FindLines)
TooltipDataProcessor.AddLinePreCall(TooltipDataProcessor.AllTypes, SkipLine)
TooltipDataProcessor.AddTooltipPostCall(Enum.TooltipDataType.Unit, function(tooltip)
    if tooltip ~= GameTooltip then return end
    if merged then
        if merged.class then -- 유저
            local _, unit = tooltip:GetUnit()
            merged.fullName = not isSecret(unit) and unit and GetFullName(unit) or nil
            WriteName()
            WriteGuild(tooltip)
        end
        if merged.title then SetLine(merged.title, "<" .. merged.title.leftText .. ">") end
        SetLine(merged.level, merged.top)
        if merged.faction then SetLine(merged.faction, merged.bottom) end
    end
    AddWCLToTooltip(tooltip)
end)

-- 점수는 이름 뒤에 나오므로 Gearscore_Forever의 점수 줄과 대상 줄은 처음 한 번 끈다.
-- 나중에 /gs 설정에서 다시 켜면 그대로 유지된다.
local loader = CreateFrame("Frame")
loader:RegisterEvent("PLAYER_LOGIN")
loader:SetScript("OnEvent", function()
    WCLTooltipDB = WCLTooltipDB or {}
    if WCLTooltipDB.linesHidden or not GearscoreForeverDB then return end
    GearscoreForeverDB.showUnitTooltip = false
    GearscoreForeverDB.showTargetTooltip = false
    WCLTooltipDB.linesHidden = true
end)
