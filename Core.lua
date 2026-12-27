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
