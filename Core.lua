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

ns.GetParseColor = GetParseColor

local ZONES_ORDER = {
    { key = "hyjal",  label = "WCL 하이잘:" },
    { key = "barrow", label = "WCL 지하굴:" },
    { key = "onyxia", label = "WCL 오닉시아:" }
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
            tooltip:AddDoubleLine(z.label, string.format("%.1f%%", pct), 1, 1, 1, r, g, b)
            added = true
        end
    end
    if added then
        tooltip:Show()
    end
end

GameTooltip:HookScript("OnTooltipCleared", function()
    added = false
end)

if TooltipDataProcessor and TooltipDataProcessor.AddTooltipPostCall then
    TooltipDataProcessor.AddTooltipPostCall(Enum.TooltipDataType.Unit, function(tooltip)
        if tooltip == GameTooltip then
            AddWCLToTooltip(tooltip)
        end
    end)
else
    GameTooltip:HookScript("OnTooltipSetUnit", AddWCLToTooltip)
end
