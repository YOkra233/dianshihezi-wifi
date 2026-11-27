param([string]$Cmd)
$adb='E:\program\WorkBuddyAI\koreader_read\_adb\platform-tools\adb.exe'
& $adb -s 192.168.137.21:5555 shell $Cmd