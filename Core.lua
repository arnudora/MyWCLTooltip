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
    { key = "onyxia", label = "WCL 오닉시아" },
    { key = "barrow", label = "WCL 지하굴" },
    { key = "hyjal",  label = "WCL 하이잘" },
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

local ruler = CreateFrame("Frame"):CreateFontString(nil, "ARTWORK", "GameTooltipText")

local function GetTextWidth(text)
    ruler:SetText(text)
    return ruler:GetStringWidth()
end

-- 투명한 그림으로 만든 빈칸. 띄어쓰기보다 정확하게 너비를 맞출 수 있다.
local function Gap(width)
    width = math.floor(width + 0.5)
    return width > 0 and string.format("|TInterface\\AddOns\\MyWCLTooltip\\blank:1:%d|t", width) or ""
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
    local data = MyWCLData and MyWCLData[name] or {}

    -- 가장 긴 줄에 맞춰 "레이드 :"와 퍼센트 사이를 벌려 % 끝을 맞춘다
    local lines, widest = {}, 0
    for i, z in ipairs(ZONES_ORDER) do
        local pct = data[z.key]
        local line = { pct = pct, label = z.label .. " : ", value = pct and string.format("%.1f%%", pct) or "--.-%" }
        line.width = GetTextWidth(line.label) + GetTextWidth(line.value)
        widest = math.max(widest, line.width)
        lines[i] = line
    end
    for _, line in ipairs(lines) do
        local r, g, b = 0.4, 0.4, 0.4 -- 기록 없음
        if line.pct then r, g, b = GetParseColor(line.pct) end
        tooltip:AddLine(line.label .. Gap(widest - line.width) .. line.value, r, g, b)
    end
    added = true
    tooltip:Show()
end

---------------------------------------------------------------------------
-- 유저 툴팁을 이렇게 정리한다. 직업, 진영, "전쟁 참여 중" 줄은 없앤다.
--   기루 사제 (774암사)
--   <길드명>
--   얼라이언스 인간 레벨60 (진영에만 색)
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

-- 지금 툴팁에서 정리할 줄: { guid, class, name, guild, level, faction, pvp }, text = 레벨 줄에 쓸 글자
local merged

-- 툴팁을 그리기 전에 줄을 찾는다. 길드 이름이 직업 이름과 같을 수 있어 진영 줄에서 거꾸로 찾는다.
local function FindLines(tooltip, data)
    if tooltip ~= GameTooltip then return end
    merged = nil
    local guid = data.guid
    if isSecret(guid) or type(guid) ~= "string" or guid:sub(1, 7) ~= "Player-" then return end
    local faction, class, pvp
    for i = #data.lines, 1, -1 do
        local line = data.lines[i]
        local text = line.leftText
        if isSecret(text) then return end
        if text and not faction and text == PVP_ENABLED then
            pvp = line
        elseif text and not faction and FACTION_COLORS[text] then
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
                    text = FACTION_COLORS[faction.leftText] .. faction.leftText .. "|r " .. race .. " " .. level:gsub(" ", ""),
                }
                return
            end
        end
    end
end

-- true를 돌려주면 그 줄은 툴팁에 들어가지 않는다
local function SkipLine(tooltip, line)
    return tooltip == GameTooltip and merged ~= nil
        and (line == merged.faction or line == merged.class or line == merged.pvp)
end

local function SetLine(line, text)
    if line.lineIndex then _G["GameTooltipTextLeft" .. line.lineIndex]:SetText(text) end
end

-- "기루 사제 (774암사)", 이름과 특성은 직업 색. 점수를 모르면 000, 특성을 모르면 직업. 바뀐 것이 없으면 false
local function WriteName()
    local score, spec = ns.GetGearAndSpec(merged.guid)
    local class = merged.class.leftText
    local color = RAID_CLASS_COLORS[CLASS_NAMES[class]]
    -- 게임은 이 줄을 관계에 따라 초록, 파랑 등으로 칠하므로 색을 모두 직접 정한다
    local text = color:WrapTextInColorCode(merged.name.leftText) .. "|cffffffff (" .. (score or "000") .. "|r"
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
        WriteName()
        WriteGuild(tooltip)
        SetLine(merged.level, merged.text)
    end
    AddWCLToTooltip(tooltip)
end)

-- 점수는 이름 뒤에 나오므로 Gearscore_Forever의 점수 줄과 대상 줄은 처음 한 번 끈다.
-- 나중에 /gs 설정에서 다시 켜면 그대로 유지된다.
local loader = CreateFrame("Frame")
loader:RegisterEvent("PLAYER_LOGIN")
loader:SetScript("OnEvent", function()
    MyWCLTooltipDB = MyWCLTooltipDB or {}
    if MyWCLTooltipDB.linesHidden or not GearscoreForeverDB then return end
    GearscoreForeverDB.showUnitTooltip = false
    GearscoreForeverDB.showTargetTooltip = false
    MyWCLTooltipDB.linesHidden = true
end)
