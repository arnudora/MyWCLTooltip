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

local function AddWCLToTooltip(tooltip, unit)
    if not unit or not UnitIsPlayer(unit) then return end
    if not MyWCLData then return end

    local fullName = UnitName(unit)
    if not fullName then return end

    -- 전체 이름("기루 사제") 또는 첫 단어("기루") 모두 조회
    local shortName = strsplit(" ", fullName)
    local pct = MyWCLData[fullName] or MyWCLData[shortName]

    if pct then
        -- 중복 출력 방지
        for i = 1, tooltip:NumLines() do
            local left = _G[tooltip:GetName() .. "TextLeft" .. i]
            if left and left:GetText() == "Warcraft Logs:" then
                return
            end
        end

        local r, g, b = GetParseColor(pct)
        tooltip:AddDoubleLine("Warcraft Logs:", string.format("%.1f%%", pct), 1, 1, 1, r, g, b)
        tooltip:Show()
    end
end

-- 최신 16001(TooltipDataProcessor) 및 구버전(OnTooltipSetUnit) 동시 지원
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
