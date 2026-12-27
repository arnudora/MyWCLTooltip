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

GameTooltip:HookScript("OnTooltipSetUnit", function(self)
    local _, unit = self:GetUnit()
    if not unit or not UnitIsPlayer(unit) then return end

    local name = UnitName(unit)
    if name and MyWCLData and MyWCLData[name] then
        local pct = MyWCLData[name]
        local r, g, b = GetParseColor(pct)
        self:AddDoubleLine("Warcraft Logs:", string.format("%.1f%%", pct), 1, 1, 1, r, g, b)
    end
end)
