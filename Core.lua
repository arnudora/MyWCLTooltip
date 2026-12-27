local _, ns = ...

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
    DRUID   = { "조드", "야드", "회드" },
}

-- Gearscore_Forever는 내 캐릭터를 기록하지 않는다. 대신 길드나 파티에 내 점수를 공유할 때
-- 나에게도 돌아오는 메시지에서 읽는다.
local me
local listener = CreateFrame("Frame")
listener:RegisterEvent("CHAT_MSG_ADDON")
listener:SetScript("OnEvent", function(_, _, prefix, text)
    if issecretvalue and (issecretvalue(prefix) or issecretvalue(text)) or prefix ~= "GearscoreFEV" then return end
    local guid, score, class, tree = text:match("^G:(Player%-[^:]+):(%d+):%d+:(%u+):(%d+):")
    if guid and guid == UnitGUID("player") then
        me = { guid = guid, s = tonumber(score), c = class, tr = tonumber(tree) }
    end
end)

-- Gearscore_Forever가 기록한(살펴봤거나 공유받은) 유저의 점수, 특성, 직업("PRIEST"). 모르면 nil
function ns.GetGearAndSpec(guid)
    local saved = GearscoreForeverDB
    local player = me and me.guid == guid and me or saved and saved.players and saved.players[guid]
    if not player then return nil end
    return player.s, SPECS[player.c] and SPECS[player.c][player.tr], player.c -- tr: 점수를 가장 많이 준 트리
end

local ZONES_ORDER = {
    { key = "hyjal",  label = "WCL 하이잘" },
    { key = "barrow", label = "WCL 지하굴" },
    { key = "onyxia", label = "WCL 오닉시아" }
}

-- 전투/인스턴스 중에는 클라이언트가 값을 숨길(secret) 수 있고, 숨겨진 값을 비교하면 오류가 난다
local isSecret = issecretvalue or function() return false end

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

local added = false -- 같은 툴팁에 중복 출력 방지

local function AddWCLToTooltip(tooltip)
    if added or not MyWCLData then return end

    local _, unit = tooltip:GetUnit()
    if isSecret(unit) or not unit then return end
    local isPlayer = UnitIsPlayer(unit)
    if isSecret(isPlayer) or not isPlayer then return end

    local name = GetFullName(unit)
    local data = name and MyWCLData[name]
    if type(data) ~= "table" then return end

    for _, z in ipairs(ZONES_ORDER) do
        local pct = data[z.key]
        if pct then
            local r, g, b = GetParseColor(pct)
            tooltip:AddLine(string.format("%s : %.1f%%", z.label, pct), r, g, b)
            added = true
        end
    end
    if added then
        tooltip:Show()
    end
end

---------------------------------------------------------------------------
-- "레벨 58 인간 (플레이어)", "성기사", "얼라이언스" 세 줄을
-- "레벨 58", "얼라이언스 인간 성기사(또는 보기)" 두 줄로 정리한다
---------------------------------------------------------------------------
local FACTION_COLORS = {
    [FACTION_ALLIANCE] = "|cff20ff20", -- 초록
    [FACTION_HORDE] = "|cffff2020",    -- 빨강
}

local CLASS_NAMES = {} -- "성기사" → "PALADIN"
for _, names in ipairs({ LOCALIZED_CLASS_NAMES_MALE, LOCALIZED_CLASS_NAMES_FEMALE }) do
    for class, name in pairs(names) do CLASS_NAMES[name] = class end
end

local LEVEL_PATTERN = "^(%S+ %S+) (.+) %(" .. PLAYER .. "%)$" -- "레벨 58", "인간"

-- 지금 툴팁에서 정리할 줄: { guid, class, faction = 진영 줄, target = 직업 줄, levelLine, level, race, guildLine }
local merged

-- 툴팁을 그리기 전에 두 줄을 찾는다. 길드 이름이 직업 이름과 같을 수 있어 진영 줄에서 거꾸로 찾는다.
local function FindLines(tooltip, data)
    if tooltip ~= GameTooltip then return end
    merged = nil
    local guid = data.guid
    if isSecret(guid) or type(guid) ~= "string" or guid:sub(1, 7) ~= "Player-" then return end
    local faction
    for i = #data.lines, 1, -1 do
        local line = data.lines[i]
        local text = line.leftText
        if isSecret(text) then
            merged = nil
            return
        end
        if text and not faction and FACTION_COLORS[text] then
            faction = line
        elseif text and faction and not merged and CLASS_NAMES[text] then
            merged = { guid = guid, class = text, faction = faction, target = line }
        elseif text and merged then
            local level, race = text:match(LEVEL_PATTERN)
            if level then
                merged.levelLine, merged.level, merged.race = line, level, race
                if i > 2 then merged.guildLine = data.lines[i - 1] end -- 이름(첫 줄)과 레벨 사이
                return
            end
        end
    end
end

-- true를 돌려주면 그 줄은 툴팁에 들어가지 않는다
local function SkipFactionLine(tooltip, line)
    return tooltip == GameTooltip and merged ~= nil and line == merged.faction
end

local function WriteMergedLine()
    local _, spec = ns.GetGearAndSpec(merged.guid)
    local faction = merged.faction.leftText
    local text = FACTION_COLORS[faction] .. faction .. "|r "
        .. (merged.race and merged.race .. " " or "")
        .. RAID_CLASS_COLORS[CLASS_NAMES[merged.class]]:WrapTextInColorCode(spec or merged.class)
    if text == merged.text then return false end
    merged.text = text
    _G["GameTooltipTextLeft" .. merged.target.lineIndex]:SetText(text)
    return true
end

local function WriteGuildLine(tooltip)
    local line = merged.guildLine
    local _, unit = tooltip:GetUnit()
    if not line or not line.lineIndex or isSecret(unit) or not unit then return end
    local guild = GetGuildInfo(unit)
    if isSecret(guild) or not guild then return end
    _G["GameTooltipTextLeft" .. line.lineIndex]:SetText("<" .. line.leftText .. ">")
end

-- 마우스를 올린 동안 살펴보기가 끝나 특성을 알게 되면 바로 바꾼다
local elapsed = 0
GameTooltip:HookScript("OnUpdate", function(tooltip, delta)
    elapsed = elapsed + delta
    if elapsed < 0.3 then return end
    elapsed = 0
    if merged and merged.text and WriteMergedLine() then tooltip:Show() end
end)

GameTooltip:HookScript("OnTooltipCleared", function()
    added = false
    merged = nil
end)

TooltipDataProcessor.AddTooltipPreCall(Enum.TooltipDataType.Unit, FindLines)
TooltipDataProcessor.AddLinePreCall(TooltipDataProcessor.AllTypes, SkipFactionLine)
TooltipDataProcessor.AddTooltipPostCall(Enum.TooltipDataType.Unit, function(tooltip)
    if tooltip ~= GameTooltip then return end
    if merged and merged.target.lineIndex then
        WriteMergedLine()
        WriteGuildLine(tooltip)
        if merged.levelLine and merged.levelLine.lineIndex then
            _G["GameTooltipTextLeft" .. merged.levelLine.lineIndex]:SetText(merged.level)
        end
    end
    AddWCLToTooltip(tooltip)
end)
