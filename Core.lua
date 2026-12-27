local function GetParseColor(pct)
    if pct >= 100 then return 0.90, 0.80, 0.50
    elseif pct >= 99 then return 0.89, 0.41, 0.66
    elseif pct >= 95 then return 1.00, 0.50, 0.00
    elseif pct >= 75 then return 0.64, 0.21, 0.93
    elseif pct >= 50 then return 0.00, 0.44, 0.87
    elseif pct >= 25 then return 0.12, 1.00, 0.00
    else return 0.62, 0.62, 0.62
    end
end

local ZONES_ORDER = {
    { key = "hyjal",  label = "WCL 하이잘:" },
    { key = "barrow", label = "WCL 지하굴:" },
    { key = "onyxia", label = "WCL 오닉시아:" }
}

local function AddWCLToTooltip(tooltip, unit)
    if not unit or not UnitIsPlayer(unit) then return end
    if not MyWCLData then return end

    local fullName = UnitName(unit)
    if not fullName then return end

    local shortName = strsplit(" ", fullName)
    local data = MyWCLData[fullName] or MyWCLData[shortName]
    if not data then return end

    -- 중복 출력 방지
    for i = 1, tooltip:NumLines() do
        local left = _G[tooltip:GetName() .. "TextLeft" .. i]
        if left and left:GetText() and string.find(left:GetText(), "^WCL ") then
            return
        end
    end

    -- 구버전 단일 숫자 데이터 호환 + 신규 3개 레이드 분리 출력
    if type(data) == "number" then
        local r, g, b = GetParseColor(data)
        tooltip:AddDoubleLine("Warcraft Logs:", string.format("%.1f%%", data), 1, 1, 1, r, g, b)
    elseif type(data) == "table" then
        local added = false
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
end

if TooltipDataProcessor and TooltipDataProcessor.AddTooltipPostCall then
    TooltipDataProcessor.AddTooltipPostCall(Enum.TooltipDataType.Unit, function(tooltip)
        if tooltip == GameTooltip then
            local _, unit = tooltip:GetUnit()
            AddWCLToTooltip(tooltip, unit)
        end
    end)
else
    GameTooltip:HookScript("OnTooltipSetUnit", function(self)
        local _, unit = self:GetUnit()
        AddWCLToTooltip(self, unit)
    end)
end
