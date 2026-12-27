-- 채팅의 캐릭터 이름 뒤에 기어스코어와 WCL 퍼센트를 붙인다.
-- 예: [기루 사제(GS774 지82하75오91)]: 안녕하세요

local _, ns = ...
local isSecret = issecretvalue or function() return false end

local ZONES = {
    { key = "barrow", label = "지" },
    { key = "hyjal",  label = "하" },
    { key = "onyxia", label = "오" },
}

local function GetGearScore(guid)
    local saved = GearscoreForeverDB -- Gearscore_Forever가 기록한, 살펴봤거나 공유받은 유저
    local player = saved and saved.players and saved.players[guid]
    return player and player.s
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
    local score, parses = GetGearScore(guid), GetParses(name)
    local parts = {}
    if score then parts[1] = "GS" .. score end
    if parses ~= "" then parts[#parts + 1] = parses end
    if #parts == 0 then return decoratedName end
    return decoratedName .. "(" .. table.concat(parts, " ") .. ")"
end

ChatFrameUtil.AddSenderNameFilter(AddScores)
