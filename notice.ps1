# WCLTooltip 점검 알림. wow실행.bat이 부른다. 손볼 일이 있을 때만 창을 띄우고, 평소에는 아무것도 하지 않는다.
param(
    [string]$Url = "https://raw.githubusercontent.com/arnudora/WCLTooltip/main/notice.txt",
    [string]$Folder = $PSScriptRoot,
    [string]$BuildInfo = "C:\Program Files (x86)\World of Warcraft\.build.info",
    [switch]$Print   # 시험용: 창 대신 글로 보여준다
)
$found = @()
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $web = New-Object Net.WebClient
    $web.Encoding = [Text.Encoding]::UTF8
    $lines = @($web.DownloadString($Url) -split "`r?`n" | Where-Object { $_.Trim() })
    $age = ([DateTime]::UtcNow - ([DateTime]"1970-01-01").AddSeconds([double]$lines[0])).TotalHours
    if ($age -gt 24) { $found += "GitHub의 점수 수집이 {0:N0}시간째 멈춰 있습니다." -f $age }
    if ($lines.Count -gt 1) { $found += $lines[1..($lines.Count - 1)] }
} catch {
    # 인터넷이 잠깐 끊긴 것일 수 있으니, 점수 파일까지 오래됐을 때만 알린다
    $data = Get-Item -LiteralPath (Join-Path $Folder "Data.lua") -ErrorAction SilentlyContinue
    if (-not $data -or $data.LastWriteTime -lt (Get-Date).AddDays(-3)) { $found += "점수를 3일 넘게 새로 받지 못했습니다." }
}
try {
    $toc = [int]([regex]::Match([IO.File]::ReadAllText((Join-Path $Folder "WCLTooltip.toc")), "## Interface:\s*(\d+)").Groups[1].Value)
    $line = [IO.File]::ReadAllLines($BuildInfo) | Where-Object { $_ -match "\|wowf(\||$)" } | Select-Object -First 1
    if ($toc -and $line -match "\|(\d+)\.(\d+)\.(\d+)\.\d+\|") {
        $game = [int]$Matches[1] * 10000 + [int]$Matches[2] * 100 + [int]$Matches[3]
        if ($game -ne $toc) { $found += "게임이 {0}.{1}.{2} 버전으로 바뀌어 애드온 버전업이 필요합니다." -f $Matches[1], $Matches[2], $Matches[3] }
    }
} catch {}
if (-not $found) { if ($Print) { "NOTHING" }; return }
$text = "로그 애드온에 손볼 일이 생겼습니다.`n`n- " + ($found -join "`n- ") + "`n`nClaude Code를 열고 이렇게 말하세요:`n`"로그애드온 점검해줘`""
if ($Print) { $text } else { [void](New-Object -ComObject WScript.Shell).Popup($text, 0, "WCLTooltip", 0x1040) }
