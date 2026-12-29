-- 채팅의 캐릭터 이름 뒤에 기어스코어와 특성을 붙인다. 점수는 점수 색, 특성은 직업 색으로 쓴다.
-- 804복술: 둘 다 앎 / ---복술: 점수를 모름 / ---주술사: 특성을 모름

local _, ns = ...
local isSecret = issecretvalue or function() return false end

local function AddGear(_, decoratedName, _, name, _, _, _, _, _, _, _, _, _, guid)
    if isSecret(name) or isSecret(guid) or type(guid) ~= "string" or guid:sub(1, 7) ~= "Player-" then
        return decoratedName
    end
    local score, spec, class = ns.GetGearAndSpec(guid, type(name) == "string" and name:match("^[^%-]+") or nil) -- 서버 이름은 뗀다
    local className, classToken = GetPlayerInfoByGUID(guid)
    if not isSecret(classToken) and not isSecret(className) then
        spec, class = spec or className, class or classToken
    end
    local color = class and RAID_CLASS_COLORS[class]
    if not spec or not color then return decoratedName end
    return decoratedName .. " (" .. ns.FormatScore(score) .. color:WrapTextInColorCode(spec) .. ")"
end

ChatFrameUtil.AddSenderNameFilter(AddGear)
