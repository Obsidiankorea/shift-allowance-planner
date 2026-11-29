# Verification only: open a workbook written by exporter.py in Excel, recalculate, and write one range's values to JSON.
# Nothing is saved back (works even when Excel cannot save, e.g. an expired licence). Macros disabled, links not updated.
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File tools\excel_values.ps1 <in.xlsx> <out.json> <sheet> <range>
$ErrorActionPreference='Stop'
$xl=New-Object -ComObject Excel.Application
try {
  $xl.Visible=$false;$xl.DisplayAlerts=$false;$xl.AutomationSecurity=3
  $wb=$xl.Workbooks.Open($args[0],0,$true)
  $xl.CalculateFull()
  $v=$wb.Worksheets.Item($args[2]).Range($args[3]).Value2
  $rows=@();for($r=1;$r -le $v.GetLength(0);$r++){$row=@();for($c=1;$c -le $v.GetLength(1);$c++){$row+=,$v[$r,$c]};$rows+=,$row}
  [IO.File]::WriteAllText($args[1],(ConvertTo-Json -InputObject $rows -Depth 4 -Compress),[Text.UTF8Encoding]::new($false))
  $wb.Close($false)
} finally { $xl.Quit();[void][Runtime.InteropServices.Marshal]::ReleaseComObject($xl) }
