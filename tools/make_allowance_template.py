r"""Build 서식/초과근무수당 산출내역서 서식.xlsx from an office allowance workbook (developer tool, run once per new office form).

    .venv\Scripts\python.exe tools\make_allowance_template.py "<9월 … 산출내역서.xlsx>"

The source workbook is only read. Steps:
1. openpyxl: copy without people — names/grades/teams, day codes, 제외시간·비고, 비번활동 rows, 기본시간, the 달력 name,
   every cell comment (old notes name other staff) and the document author fields are removed; formulas stay.
2. Excel (COM, macros disabled, links not updated): insert one day column inside H:AK so the form has 31 day columns
   (H:AL). The supplied September form had 30; its 달력(개인별) sheet still expects 31. Excel itself rewrites every
   reference (ranges H:AK → H:AL, AM… → AN…, other sheets, validations, conditional formats).
3. openpyxl: fix the header chain of the two last day columns, let 추가시간 add 비번활동 hours without rounding them
   down first (1시간 미만 is dropped once, from the month total: 수당규정 제15조⑤), and clear the author fields.
"""
import re, subprocess, sys, tempfile
from pathlib import Path
import openpyxl

ROOT=Path(__file__).resolve().parent.parent
OUT=ROOT/'서식'/'초과근무수당 산출내역서 서식.xlsx'
MAIN,SUM,ACT,CAL='월중 근무내역','초과근무수당산출내역서','비번활동 내역','달력(개인별)'

def is_formula(v):return isinstance(v,str) and v.startswith('=')

def scrub(src,dst):
    w=openpyxl.load_workbook(src)
    for s in w:
        for row in s.iter_rows():
            for c in row:
                if c.comment:c.comment=None
    s=w[MAIN]
    dept=s['A6'].value
    for r in range(6,s.max_row+1):
        for c in list(range(1,6))+list(range(8,38))+[43,44,46]:
            cell=s.cell(r,c)
            if not is_formula(cell.value):cell.value=None
        am=s.cell(r,39)
        if is_formula(am.value):am.value=re.sub(r'"야연"\)\*[\d.]+','"야연")*1.875',am.value)  # per-person coefficient is written on export
    s['A6']=dept  # department name (not personal) kept as the export default
    sm=w[SUM]
    for r in range(5,sm.max_row+1):
        if not is_formula(sm.cell(r,13).value):sm.cell(r,13).value=None  # 기본시간
    a=w[ACT]
    for r in range(9,a.max_row+1):
        for c in range(1,11):
            if not is_formula(a.cell(r,c).value):a.cell(r,c).value=None
    w[CAL]['L3']=None
    w.properties.creator=w.properties.lastModifiedBy='';w.properties.title='초과근무수당 산출내역서 서식'
    w.save(dst)

PS=r'''
$ErrorActionPreference='Stop'
$xl=New-Object -ComObject Excel.Application
try {
  $xl.Visible=$false;$xl.DisplayAlerts=$false;$xl.AutomationSecurity=3
  $wb=$xl.Workbooks.Open($args[0],0,$false)
  $ws=$wb.Worksheets.Item('월중 근무내역')
  [void]$ws.Columns('AK').Insert()
  $wb.SaveAs($args[1],51);$wb.Close($false)
} finally { $xl.Quit();[void][Runtime.InteropServices.Marshal]::ReleaseComObject($xl) }
'''

def widen(src,dst):
    ps=Path(tempfile.mkdtemp())/'insert.ps1';ps.write_text(PS,encoding='utf-8-sig')
    subprocess.run(['powershell','-NoProfile','-ExecutionPolicy','Bypass','-File',str(ps),str(src),str(dst)],check=True)

ACT_NOTE='인정시간은 분 단위(예: 0.5시간)까지 적습니다. 월 합계에 그대로 더하고, 1시간 미만은 월 총근무시간에서 한 번만 버립니다(수당규정 제15조⑤).'

def no_activity_rounding(w):
    """추가시간 = SUMIF(비번활동) instead of ROUNDDOWN(SUMIF(…),0): 0.5h of 비번활동 is no longer lost on its own."""
    s=w[MAIN];n=0
    for r in range(6,s.max_row+1):
        for c in range(40,50):
            v=s.cell(r,c).value
            if isinstance(v,str) and v.startswith('=ROUNDDOWN(SUMIF(') and v.endswith(',0)'):s.cell(r,c).value='='+v[len('=ROUNDDOWN('):-len(',0)')];n+=1
    w[ACT]['A4']=ACT_NOTE
    return n

def finish(path):
    w=openpyxl.load_workbook(path);s=w[MAIN]
    for col,prev in [('AK','AJ'),('AL','AK')]:
        s[f'{col}2']=f'={prev}2+1';s[f'{col}3']=f'={prev}3+1'
        s[f'{col}5']=f'=IF(COUNTIF(휴일!$A$1:$A$200,{col}2)>=1,8,WEEKDAY({col}2))'
    no_activity_rounding(w)
    w.properties.creator=w.properties.lastModifiedBy='';w.properties.title='초과근무수당 산출내역서 서식'
    w.save(OUT)

if __name__=='__main__':
    if sys.argv[1:]==['--activity-only']:  # apply step 3's 비번활동 change to the existing template (no Excel needed)
        w=openpyxl.load_workbook(OUT);print('추가시간 formulas changed:',no_activity_rounding(w));w.save(OUT);sys.exit()
    tmp=Path(tempfile.mkdtemp());a,b=tmp/'blank30.xlsx',tmp/'blank31.xlsx'
    scrub(sys.argv[1],a);widen(a,b);finish(b);print('written',OUT)
