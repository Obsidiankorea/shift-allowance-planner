"""Export the current plan (every person, edits included) for one month in two office forms.

1. 근무 편성표 (서식/근무편성표 서식.xlsx, a blank copy of the office roster: no names). Each date has a 주간 row and
   a 야간 row; 반장·반원1·반원2 slots follow the team roster order, an absent member's slot is taken by whoever
   actually works that shift, and the 비고 says why members are absent ("이름 연가", "이름1, 이름2 교육"). Values are
   written as plain values; the 법정공휴일 및 근무자 입력 시트 is dropped (not needed once names are written).
2. 초과근무수당 산출내역서 (서식/초과근무수당 산출내역서 서식.xlsx, see tools/make_allowance_template.py): day codes
   go into 월중 근무내역 and the office formulas compute the allowance when Excel opens the file. `sheet_result`
   mirrors those formulas so every export is checked against `calculate` before the user sees it.
"""
import datetime as dt, math, re, sys
from collections import Counter
from pathlib import Path
import openpyxl
from openpyxl.cell.cell import MergedCell
from domain import *

DAY_CODES={'주','주반','당','당주반'}
NIGHT_CODES={'야','야반','당','당야반'}
WEEKDAYS='월화수목금토일'

ROSTER_FORM='근무편성표 서식.xlsx'
ALLOWANCE_FORM='초과근무수당 산출내역서 서식.xlsx'
INPUT_SHEET='법정공휴일 및 근무자 입력 시트'

def template_path(name=ROSTER_FORM):
    base=Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parent
    return base/'서식'/name

def reason(code):
    """Why someone is not on their scheduled shift, in the roster's own words; '' for a plain swap."""
    if code in LEAVE:return {'연':'연가','특':'특휴','공':'공가','병':'병가'}.get(code[1] if len(code)>1 else '', '휴가')
    return code if code in ('교육','출장') else ''

def spaced(name):return ' '.join(name) if len(name)<=4 else name

def grade_text(person):
    label=person.get('grade_label')
    if label:return label
    g=person['grade'];return g.replace('일반','')+'급' if g.startswith('일반') else g

def works(e,shift):
    c=e['code']
    if c=='복합':return True  # importer merged a 주간+야간 double duty
    return c in (DAY_CODES if shift=='주' else NIGHT_CODES)

def shift_team(p,d,shift):
    """Team whose 주야비비 cycle puts it on this shift that day."""
    for name,t in p['teams'].items():
        if CYCLE[((d-dt.date.fromisoformat(t['anchor'])).days+t['phase'])%4]==shift:return name
    return ''

def roster(p,team):
    people=[x for x in p['people'] if x['team']==team]
    return sorted(people,key=lambda x:(x.get('slot',9),p['people'].index(x)))

def note_text(groups):
    """{'연가':['김철수'], '교육(6시간)':[...]} -> '김철수 연가 / 이영희, 박민수 교육(6시간)'"""
    return ' / '.join(f'{", ".join(names)} {why}' for why,names in groups.items())

def month_rows(p,year,month):
    """Per date and shift: team, three slots (person or None), extra workers, absence groups. Also used by tests."""
    out=[]
    for d in dates(year,month):
        evs={x['id']:event(p,x,d) for x in p['people']}
        for shift in ('주','야'):
            team=shift_team(p,d,shift);members=roster(p,team)
            working=[x for x in p['people'] if works(evs[x['id']],shift)]
            slots=[m if m in working else None for m in members][:3]+[None]*(3-min(3,len(members)))
            subs=[x for x in working if x not in members]
            for i in range(3):
                if slots[i] is None and subs:slots[i]=subs.pop(0)
            groups={}
            for m in members:
                if m in working:continue
                e=evs[m['id']];why=reason(e['code'])
                if not why:continue
                if why in ('교육','출장') and float(e.get('hours',8))!=8:why+=f'({float(e["hours"]):g}시간)'
                groups.setdefault(why,[]).append(m['name'])
            if shift=='주':  # 비번일 교육·출장 (not replacing a scheduled shift) are noted on the 주간 row
                for x in p['people']:
                    e=evs[x['id']];code=e['code']
                    if code in ('교육','출장') and x not in members and shift_team(p,d,'야')!=x['team']:
                        why=code+(f'({float(e.get("hours",8)):g}시간)' if float(e.get('hours',8))!=8 else '')
                        groups.setdefault(why,[]).append(x['name'])
            out.append(dict(date=d,shift=shift,team=team,slots=slots,extra=subs,groups=groups,vacant=sum(s is None for s in slots[:len(members)])))  # only a rostered member's slot can be left empty
    return out

def export_schedule(p,year,month,path,template=None):
    """Write the month to `path` in the 근무 편성표 layout; returns {'rows','vacant','extra'} for a summary message."""
    wb=openpyxl.load_workbook(template or template_path());ws=wb['근무편성표']
    ws['M2']=year;ws['N2']=month
    rows=month_rows(p,year,month);vacant=extra=0;hs=holiday_map(p,year)
    for i,row in enumerate(rows):
        r=5+i;d=row['date']
        if row['shift']=='주':
            ws.cell(r,1).value=dt.datetime(d.year,d.month,d.day);ws.cell(r,2).value=WEEKDAYS[d.weekday()]
        ws.cell(r,3).value='주간' if row['shift']=='주' else '야간';ws.cell(r,4).value=row['team']
        ws.cell(r,15).value=row['team']+('주간' if row['shift']=='주' else '야간')
        for c in (16,18,19):ws.cell(r,c).value=None  # cycle helpers that looked up the input sheet
        if row['shift']=='주':ws.cell(r,17).value='휴일' if str(d) in hs else WEEKDAYS[d.weekday()]  # drives the 토/일·휴일 colours
        for k,person in enumerate(row['slots']):
            ws.cell(r,5+2*k).value=grade_text(person) if person else None
            ws.cell(r,6+2*k).value=spaced(person['name']) if person else None
        text=note_text(row['groups'])
        if row['extra']:text=(text+' / ' if text else '')+'추가 근무: '+', '.join(x['name'] for x in row['extra'])
        if not isinstance(ws.cell(r,11),MergedCell):ws.cell(r,11).value=text or None
        vacant+=row['vacant'];extra+=len(row['extra'])
    for r in range(5+len(rows),67):  # months shorter than 31 days: blank the rest, keep the cell styles
        for c in range(1,20):
            cell=ws.cell(r,c)
            if not isinstance(cell,MergedCell):cell.value=None
    for row in ws.iter_rows():  # nothing may point at the dropped sheet (would show #REF!)
        for cell in row:
            if isinstance(cell.value,str) and cell.value.startswith('=') and INPUT_SHEET in cell.value:cell.value=None
    del wb[INPUT_SHEET]
    wb.calculation.fullCalcOnLoad=True
    wb.save(path)
    return dict(rows=len(rows),vacant=vacant,extra=extra,people=len(p['people']))

# ---------------------------------------------------------------- 초과근무수당 산출내역서
SHEET_CODES=set(WORK)-{'비'}|set(LEAVE)|{'교육','출장'}  # codes the office formulas count (주반·야비 etc. included)
WORK_HOURS={'주':9.5,'야':15.5,'당':24.5,'주반':4.5,'야반':7.5,'당주반':12,'당야반':12}  # fixed in the 총근무시간 formula
DAY_COL=8  # H: day 1 … AL: day 31

def sheet_grade(person):
    """계급 for the 비번활동 sheet: '행정 6급' -> '행정6', otherwise the app grade."""
    label=(person.get('grade_label') or '').replace(' ','')
    return label[:-1] if label.endswith('급') and label[:-1][-1:].isdigit() else person['grade']

def night_leave_coef(p,person):return code_credit(p,person,'야연')/8  # 일반직 15/8 = 1.875, 소방 8/8 = 1

def allowance_entry(p,person,year,month):
    """How one person's month is written in 월중 근무내역: day cells, 제외시간, 비번활동 lines, 비고, 기본시간,
    and what cannot be written exactly (issues)."""
    cells=[];acts=[];notes=[];issues=[];dayx=0.
    for d in dates(year,month):
        e=event(p,person,d);c=e['code'];add=sum(float(e.get(k,0)) for k in ('education','travel','extra'))
        what='·'.join(n for k,n in (('education','교육'),('travel','출장'),('extra','추가근무')) if float(e.get(k,0)))
        if c=='비':
            cell=add or None
            if add:notes.append(f'{d.day}일 {what} {add:g}h');add=0
        elif c in ('교육','출장'):
            h=float(e.get('hours',8));cell=c if h==8 else h
            if h!=8:notes.append(f'{d.day}일 {c} {h:g}h')
        elif c=='복합':
            cell='당';issues.append(f'{d.day}일 주간+야간 2회 근무({float(e.get("credit",25)):g}시간)를 당(24.5시간)으로 적음')
        else:
            cell=c
            if c not in SHEET_CODES:issues.append(f'{d.day}일 {c}: 산출표 근무코드가 아님')
        if c!='복합' and any(k in e for k in ('credit','night','holiday')):issues.append(f'{d.day}일 직접 지정한 인정시간·야간·휴일은 근무코드 기준으로 적음')
        if add:acts.append((d,add,'관외출장' if what=='출장' else '기타',f'{what} (근무 외 추가)'))
        if float(e.get('activity',0)):acts.append((d,float(e['activity']),'기타',e.get('memo','').replace('엑셀 비고: ','') or '비번활동'))
        dayx+=float(e.get('deduction',0));cells.append(cell)
    adj=p['adjustments'].get(person['id'],{}).get(f'{year}-{month:02}',{})
    nightx=max(0.,-float(adj.get('night',0)))
    if float(adj.get('night',0))>0:issues.append(f'월 조정값 야간 +{float(adj["night"]):g}h는 산출표에 칸이 없음')
    rest=-float(adj.get('hours',0))-nightx  # 야간제외시간 also comes off the total, like 월 조정 hours
    if rest>=0:dayx+=rest
    else:acts.append((dt.date(year,month,1),-rest,'기타','월 조정값'))
    return dict(cells=cells,dayx=dayx,nightx=nightx,acts=acts,notes=notes,issues=issues,basic=float(adj.get('basic',0)))

def sheet_result(p,person,year,month,entry):
    """What the office formulas give for this entry (월중 근무내역 → 초과근무수당산출내역서), mirrored in Python."""
    hs=set(holiday_map(p,year));ds=dates(year,month);cells=entry['cells']
    n=Counter(c for c in cells if isinstance(c,str));coef=night_leave_coef(p,person)
    leave=(n['주연']+n['야연']*coef+n['당연1']+n['당연2']*2+math.trunc(n['주특']+n['야특']+n['당특1']+n['당특2']*2)
           +n['주병']+n['야병']*1.875+n['당병1']+n['당병2']*2+n['주공']+n['야공']*1.875+n['당공1']+n['당공2']*2+n['당병']*2)
    other=sum(c for c in cells if isinstance(c,(int,float)))-entry['dayx']-entry['nightx']+sum(a[1] for a in entry['acts'])  # 추가시간 = 비번활동 합계 (버리지 않음)
    total=math.trunc(other+(leave+n['교육']+n['출장'])*8+sum(WORK_HOURS[k]*n[k] for k in WORK_HOURS))
    base=sum(d.weekday()<5 and str(d) not in hs for d in ds)
    hd=sum(c in ('주','당') and (d.weekday()>=5 or str(d) in hs) for d,c in zip(ds,cells))
    signed=math.trunc(total-base*8+entry['basic']-8*hd);night=(n['당']+n['야']+n['야비'])*8-entry['nightx']
    rates=p['rates'].get(person['grade'],[0,0,0]);money=lambda x:math.trunc(x/10)*10
    ot=money(rates[0]*signed) if rates[0]*signed>0 else 0;np_=money(rates[1]*night);hp=money(rates[2]*hd)
    return dict(total=total,base_days=base,signed=signed,night=night,holiday=hd,overtime=ot,night_pay=np_,holiday_pay=hp,pay=ot+np_+hp)

def num(v):return f'{v:,.0f}' if float(v).is_integer() else f'{v:,g}'

COMPARE=[('total','총근무','h'),('signed','초과','h'),('night','야간','h'),('holiday','휴일','일'),('pay','수당','원')]

def people_in_order(p):
    order=[x for t in sorted(p['teams']) for x in roster(p,t)]
    return order+[x for x in p['people'] if x not in order]

def export_allowance(p,year,month,path,person=None,template=None):
    """Write the month to `path` as the 초과근무수당 산출내역서. Returns rows, 비번활동 lines and, per person, what
    could not be written exactly (`issues`) and where the office formulas would differ from the app (`mismatch`)."""
    wb=openpyxl.load_workbook(template or template_path(ALLOWANCE_FORM))
    main,summary,acts_ws,cal=wb['월중 근무내역'],wb['초과근무수당산출내역서'],wb['비번활동 내역'],wb['달력(개인별)']
    head={re.sub(r'\s','',str(main.cell(2,c).value or '')):c for c in range(1,main.max_column+1)}
    summary['K1']=dt.datetime(year,month,1)
    ds=dates(year,month)
    for k in range(len(ds),31):  # shorter month: no header dates in the unused day columns
        for r in (2,3,5):main.cell(r,DAY_COL+k).value=None
    dept=main['A6'].value;people=people_in_order(p);act_row=9;report=[]
    for i,x in enumerate(people):
        r=6+i;entry=allowance_entry(p,x,year,month)
        for c,v in enumerate([dept,x['team'],x['grade'],x['name'],'4교대'],1):main.cell(r,c).value=v
        for k,v in enumerate(entry['cells']):main.cell(r,DAY_COL+k).value=v
        lv=main.cell(r,head['휴가일수'])
        lv.value=re.sub(r'"야연"\)\*[\d.]+',f'"야연")*{night_leave_coef(p,x):g}',lv.value)
        main.cell(r,head['추가시간']).value=f"=SUMIF('비번활동 내역'!$B$9:$B$299,'월중 근무내역'!D{r},'비번활동 내역'!$I$9:$I$299)"  # 버림 없이 (the form had it only on rows 6-29)
        main.cell(r,head['주간제외시간']).value=entry['dayx'] or None
        main.cell(r,head['야간제외시간']).value=entry['nightx'] or None
        main.cell(r,head['비고(추가시간요약)']).value=', '.join(entry['notes']) or None
        summary.cell(r-1,13).value=entry['basic'] or None
        for d,h,kind,text in entry['acts']:
            for c,v in enumerate([sheet_grade(x),x['name'],dt.datetime(d.year,d.month,d.day),kind,None,None,text,h,h],1):acts_ws.cell(act_row,c).value=v
            act_row+=1
        want,got=calculate(p,x['id'],year,month),sheet_result(p,x,year,month,entry)
        diff=[f'{label} 앱 {num(want[k])}{u} / 엑셀 {num(got[k])}{u}' for k,label,u in COMPARE if abs(want[k]-got[k])>1e-6]
        report.append(dict(name=x['name'],issues=entry['issues'],mismatch=diff,pay=got['pay']))
    hol=sorted((k,v) for k,v in holiday_map(p,year).items() if dt.date.fromisoformat(k).weekday()<5)
    hw=wb['휴일'];hw['A1']=f'{year}년 공휴일 입력(토, 일 제외)'
    for k in range(max(len(hol),20)):
        r=2+k
        hw.cell(r,1).value=dt.datetime.fromisoformat(hol[k][0]) if k<len(hol) else None
        hw.cell(r,2).value=hol[k][1] if k<len(hol) else None
        if k>=20:hw.cell(r,4).value=f'=WEEKDAY(A{r})'
    rt=wb['기준표'];rt['A1']=f'{p.get("rate_year",year)}년 초과근무수당 단가표'
    for r in range(4,17):
        g=rt.cell(r,1).value
        if g in p['rates']:
            for c,v in enumerate(p['rates'][g],2):rt.cell(r,c).value=v
    who=person or (people[0] if people else None)
    cal['Q2']=year;cal['S2']=month;cal['L3']=who['name'] if who else None
    wb.calculation.fullCalcOnLoad=True
    wb.save(path)
    return dict(rows=len(people),acts=act_row-9,people=report)
