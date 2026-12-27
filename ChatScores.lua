-- 채팅의 캐릭터 이름 뒤에 기어스코어, 특성, WCL 퍼센트를 붙인다.
-- 예: [기루 사제(774암사 지82하75오91)]: 안녕하세요

local _, ns = ...
local isSecret = issecretvalue or function() return false end

local ZONES = {
    { key = "barrow", label = "지" },
    { key = "hyjal",  label = "하" },
    { key = "onyxia", label = "오" },
}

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

-- "774암사". 특성을 모르면 "GS774"
local function GetGear(guid)
    local saved = GearscoreForeverDB -- Gearscore_Forever가 기록한, 살펴봤거나 공유받은 유저
    local player = saved and saved.players and saved.players[guid]
    if not player or not player.s then return nil end
    local spec = SPECS[player.c] and SPECS[player.c][player.tr] -- tr: 점수를 가장 많이 준 트리
    return spec and player.s .. spec or "GS" .. player.s
end

local function GetParses(name)
    local data = MyWCLData and MyWCLData[(name:gsub("-", " ", 1))]
    if not data then return "" end
    local text = ""
    for _, zone in ipairs(ZONES) do
        local pct = data[zone.key]
        if pct then
            local r, g, b = ns.GetParseColor(pct)
            text = text .. string.format("%s|cff%02x%02x%02x%d|r", zone.label,
                math.floor(r * 255 + 0.5), math.floor(g * 255 + 0.5), math.floor(b * 255 + 0.5), math.floor(pct))
        end
    end
    return text
end

local function AddScores(_, decoratedName, _, name, _, _, _, _, _, _, _, _, _, guid)
    if isSecret(name) or isSecret(guid) or type(name) ~= "string" or type(guid) ~= "string"
        or guid:sub(1, 7) ~= "Player-" then
        return decoratedName
    end
    local gear, parses = GetGear(guid), GetParses(name)
    local parts = {}
    if gear then parts[1] = gear end
    if parses ~= "" then parts[#parts + 1] = parses end
    if #parts == 0 then return decoratedName end
    return decoratedName .. "(" .. table.concat(parts, " ") .. ")"
end

ChatFrameUtil.AddSenderNameFilter(AddScores)
