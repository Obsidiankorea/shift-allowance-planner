import unittest, datetime as dt, tempfile, os, glob, copy, math
from pathlib import Path
from domain import *
import importer
from importer import import_excel

class EngineTest(unittest.TestCase):
    def setUp(self):self.p=demo_project();self.id='demo'
    def test_cycle_continues_across_month_and_year(self):
        for date in [dt.date(2026,10,1),dt.date(2027,1,1),dt.date(2028,2,29)]:
            self.assertEqual(event(self.p,self.p['people'][0],date)['code'],CYCLE[(date-dt.date(2026,9,1)).days%4])
    def test_negative_and_crossing(self):
        r=calculate(self.p,self.id,2026,9);self.p['adjustments']={self.id:{'2026-09':{'hours':-r['signed']-50}}}
        a=calculate(self.p,self.id,2026,9);b=calculate(self.p,self.id,2026,9,extra=8);c=calculate(self.p,self.id,2026,9,extra=51)
        self.assertEqual(a['signed'],-50);self.assertEqual(b['overtime'],0);self.assertEqual(c['signed'],1);self.assertEqual(a['night_pay'],b['night_pay']);self.assertEqual(a['holiday_pay'],b['holiday_pay'])
    def test_fraction_floor(self):
        a=calculate(self.p,self.id,2026,9,extra=.5);b=calculate(self.p,self.id,2026,9,extra=1)
        self.assertEqual(b['total']-a['total'],1)
    def test_user_isolation_and_roundtrip(self):
        self.p['people'].append(dict(id='second',name='나',grade='일반6',team='1팀',salary=0))
        self.p['overrides']={'demo':{'2026-11-01':{'code':'교육','hours':6}}}
        self.assertNotEqual(event(self.p,self.p['people'][1],dt.date(2026,11,1))['code'],'교육')
        with tempfile.TemporaryDirectory() as d:
            path=os.path.join(d,'save.json');save_project(self.p,path);self.assertEqual(load_project(path),self.p)
    def test_leave_distinction(self):self.assertEqual(leave_credit('야연','소방경'),8);self.assertEqual(leave_credit('야연','일반6'),15)
    def test_holiday_override(self):
        a=calculate(self.p,self.id,2026,9);self.p['holidays_add']['2026-09-01']='임시';b=calculate(self.p,self.id,2026,9)
        self.assertEqual(a['base_days']-b['base_days'],1);self.assertEqual(b['holiday']-a['holiday'],1)
    def test_replace_vs_add(self):
        d='2026-09-01';a=calculate(self.p,self.id,2026,9)
        self.p['overrides']={self.id:{d:{'code':'주','education':8}}};b=calculate(self.p,self.id,2026,9)
        self.assertEqual(b['raw']-a['raw'],8)
        self.p['overrides'][self.id][d]={'code':'교육','hours':8};c=calculate(self.p,self.id,2026,9);self.assertEqual(c['raw']-a['raw'],-1.5)
    def test_salary_table_and_leave_comp(self):
        person=self.p['people'][0]
        self.assertEqual(salary_of(person),(3580000.0,'직접 입력 본봉'))
        person['step']=11;self.assertEqual(salary_of(person)[0],3580000)
        for g,step,pay in [('일반6',14,3890000),('일반7',14,3514500),('일반8',18,3444300),('일반9',17,3070800),('소방경',14,4261000),('소방위',14,3909100),('일반6',32,4967800)]:
            self.assertEqual(salary_of({'grade':g,'step':step})[0],pay)
        self.assertAlmostEqual(leave_comp_daily(self.p,person),3580000*.86/30)
        person['leave_comp']=False;self.assertEqual(leave_comp_daily(self.p,person),0)
    def leave_on_night(self,code='야연'):
        person=self.p['people'][0];d=next(x for x in dates(2026,10) if event(self.p,person,x)['code']=='야' and x.weekday()<5)
        self.p['overrides']={self.id:{str(d):{'code':code}}};return d
    def test_leave_day_vs_unused_negative_month(self):
        # User example: overtime -10h without the leave; 일반직 야연 adds 15h -> only 5h payable, less than one day's 연가보상비.
        d=self.leave_on_night();empty=calculate(with_code(self.p,self.id,d,'비'),self.id,2026,10)
        self.p['adjustments']={self.id:{'2026-10':{'hours':-10-empty['signed']}}}
        before=copy.deepcopy(self.p);lv=leave_value(self.p,self.id,d);self.assertEqual(self.p,before)
        # 일반직 야연 deducts 15h of leave = 15/8 days, so 15/8 days of 연가보상비 are given up (not 1 day).
        self.assertEqual((lv['code'],lv['without'],lv['signed'],lv['hours'],lv['days']),('야연',-10,5,15,1.875));self.assertEqual(lv['gain'],68460)
        self.assertAlmostEqual(lv['net'],68460-3580000*.86/30*1.875);self.assertLess(lv['net'],0);self.assertAlmostEqual(lv['need_hours'],3580000*.86/30*1.875/13692)
        self.p['adjustments'][self.id]['2026-10']['hours']+=10;self.assertGreater(leave_value(self.p,self.id,d)['net'],0)
        self.p['people'][0]['grade']='소방위';lv=leave_value(self.p,self.id,d);self.assertEqual((lv['hours'],lv['days']),(8,1))  # 소방 야연 8h = 1일
        self.assertAlmostEqual(lv['comp'],3580000*.86/30)
        self.p['people'][0]['leave_comp']=False;lv=leave_value(self.p,self.id,d);self.assertEqual((lv['comp'],lv['net']),(0,lv['gain']))
    def test_leave_compare_only_for_annual_leave(self):
        person=self.p['people'][0];d=self.leave_on_night('야특')
        self.assertIsNone(leave_value(self.p,self.id,d));self.assertIsNone(month_leave_value(self.p,self.id,2026,10))
        work=next(x for x in dates(2026,10) if event(self.p,person,x)['code']=='주');self.assertIsNone(leave_value(self.p,self.id,work))
        self.p['overrides'][self.id][str(d)]={'code':'야연'};self.p['overrides'][self.id][str(work)]={'code':'주연'}
        mv=month_leave_value(self.p,self.id,2026,10);self.assertEqual((mv['days'],sorted(mv['dates'])),(2.875,sorted([d,work])))  # 야연 15/8 + 주연 8/8
        self.assertEqual(mv['hours'],23);self.assertAlmostEqual(mv['comp'],2.875*3580000*.86/30)
        self.p['overrides'][self.id][str(work)]={'code':'당연2'};self.assertEqual(month_leave_value(self.p,self.id,2026,10)['days'],3.875)
    def test_old_save_without_leave_settings(self):
        for k in ['leave_days','leave_comp']:self.p.pop(k)
        d=self.leave_on_night();self.assertEqual(leave_value(self.p,self.id,d)['days'],1.875)
    def test_leave_days_setting_and_migration(self):
        d=self.leave_on_night()
        self.p['leave_days']=dict(LEAVE_DAYS,야연=1);self.assertEqual(leave_value(self.p,self.id,d)['days'],1)  # a fixed number in 설정 still wins
        with tempfile.TemporaryDirectory() as t:
            path=os.path.join(t,'old.json');self.p['leave_days']=dict(OLD_LEAVE_DAYS);save_project(self.p,path)
            self.assertEqual(load_project(path)['leave_days'],LEAVE_DAYS)  # untouched 1.1~1.8 default -> hours-based
            self.p['leave_days']=dict(OLD_LEAVE_DAYS,야연=2);save_project(self.p,path);self.assertEqual(load_project(path)['leave_days']['야연'],2)  # user's own value kept
    def test_sub_hour_activity_counts(self):
        # 수당규정 제15조⑤: minutes are added up and 1시간 미만 is dropped once, from the month total — not per 비번활동 sum.
        ds=[d for d in dates(2026,10) if event(self.p,self.p['people'][0],d)['code']=='비'];base=calculate(self.p,self.id,2026,10)
        self.p['overrides']={self.id:{str(ds[0]):{'code':'비','activity':0.5}}}
        self.assertEqual(calculate(self.p,self.id,2026,10)['raw']-base['raw'],0.5)
        self.p['overrides'][self.id][str(ds[1])]={'code':'비','activity':0.5}
        self.assertEqual(calculate(self.p,self.id,2026,10)['total']-base['total'],1)
    def test_old_double_duty_becomes_dang(self):
        d=str(dates(2026,10)[0]);self.p['baseline'][self.id]={d:{'code':'복합','credit':25,'night':8,'holiday':0,'memo':'동일 날짜의 주간·야간 근무 합산'}}
        self.p['overrides']={self.id:{str(dates(2026,10)[1]):{'code':'복합','credit':20,'night':4}}}  # hand-made: left alone
        with tempfile.TemporaryDirectory() as t:
            path=os.path.join(t,'old.json');save_project(self.p,path);q=load_project(path)
        self.assertEqual(q['baseline'][self.id][d]['code'],'당');self.assertNotIn('credit',q['baseline'][self.id][d])
        self.assertEqual(q['overrides'][self.id][str(dates(2026,10)[1])]['code'],'복합')
    def test_month_formula_parts(self):
        self.p['adjustments']={self.id:{'2026-10':{'basic':3}}};r=calculate(self.p,self.id,2026,10)
        self.assertEqual(r['basic'],3);self.assertEqual(r['signed'],math.trunc(r['total']-r['base_days']*8-r['holiday']*8+3))
    def test_change_vs_untouched_roster(self):
        person=self.p['people'][0];self.assertEqual(change_value(self.p,self.id,2026,10)['changed'],[])
        night=next(x for x in dates(2026,10) if event(self.p,person,x)['code']=='야' and x.weekday()<5)
        rest=next(x for x in dates(2026,10) if event(self.p,person,x)['code']=='비' and x.weekday()==5)
        self.p['overrides']={self.id:{str(night):{'code':'야연'},str(rest):{'code':'주'}}}
        cv=change_value(self.p,self.id,2026,10);before=calculate(self.p,self.id,2026,10,False);after=calculate(self.p,self.id,2026,10)
        self.assertEqual(cv['changed'],[(night,'야','야연'),(rest,'비','주')] if night<rest else [(rest,'비','주'),(night,'야','야연')])
        self.assertEqual(cv['gain'],after['pay']-before['pay']);self.assertEqual(cv['leave_days'],1.875)
        self.assertAlmostEqual(cv['net'],cv['gain']-1.875*3580000*.86/30);self.assertEqual(after['holiday']-before['holiday'],1)
        self.p['baseline'][self.id]={str(night):{'code':'야연'}};self.assertEqual(change_value(self.p,self.id,2026,10)['leave_days'],0)
        self.p['overrides'][self.id][str(night)]={'code':'야'};self.assertEqual(change_value(self.p,self.id,2026,10)['leave_days'],-1.875)
    def test_change_vs_cycle_and_vs_roster(self):
        # Excel month already has a leave and a swap; my extra edit is compared separately.
        person=self.p['people'][0];ds=dates(2026,10);work=next(x for x in ds if event(self.p,person,x)['code']=='주' and x.weekday()<5)
        rest=next(x for x in ds if event(self.p,person,x)['code']=='비' and x.weekday()==5);night=next(x for x in ds if event(self.p,person,x)['code']=='야' and x>rest)
        self.p['baseline'][self.id]={str(d):{'code':event(self.p,person,d)['code']} for d in ds};self.p['baseline'][self.id][str(work)]={'code':'주연','memo':'엑셀 비고'};self.p['baseline'][self.id][str(rest)]={'code':'주'}
        self.assertTrue(has_roster(self.p,self.id,2026,10));self.assertFalse(has_roster(self.p,self.id,2026,11))
        self.assertEqual(change_value(self.p,self.id,2026,10)['changed'],[])
        cyc=change_value(self.p,self.id,2026,10,'cycle');self.assertEqual([c[0] for c in cyc['changed']],sorted([work,rest]));self.assertEqual(cyc['leave_days'],1)
        self.assertEqual(cyc['before'],calculate(self.p,self.id,2026,10,False,roster=False))
        self.p['overrides']={self.id:{str(night):{'code':'야연'}}}
        ros=change_value(self.p,self.id,2026,10);self.assertEqual(ros['changed'],[(night,'야','야연')]);self.assertEqual(ros['leave_days'],1.875)
        cyc=change_value(self.p,self.id,2026,10,'cycle');self.assertEqual(len(cyc['changed']),3);self.assertEqual(cyc['leave_days'],2.875)
        self.assertEqual(cyc['gain']-ros['gain'],calculate(self.p,self.id,2026,10,False)['pay']-calculate(self.p,self.id,2026,10,False,roster=False)['pay'])
        strip=lambda r:{k:v for k,v in r.items() if k!='base'};self.assertEqual(strip(change_value(self.p,self.id,2026,11,'cycle')),strip(change_value(self.p,self.id,2026,11)))
    def test_saved_file_comparison(self):
        person=self.p['people'][0];ds=dates(2026,10);night=next(x for x in ds if event(self.p,person,x)['code']=='야' and x.weekday()<5)
        with tempfile.TemporaryDirectory() as d:
            path=os.path.join(d,'10-07 홍길동 수정.json');self.p['overrides']={self.id:{str(night):{'code':'야연'}}};save_project(self.p,path);ref=load_project(path)
        self.assertEqual(file_change_value(self.p,self.id,2026,10,ref)['changed'],[])
        rest=next(x for x in ds if event(self.p,person,x)['code']=='비' and x.weekday()==5);self.p['overrides'][self.id][str(rest)]={'code':'주'}
        cv=file_change_value(self.p,self.id,2026,10,ref);self.assertEqual(cv['changed'],[(rest,'비','주')]);self.assertEqual(cv['leave_days'],0)
        self.assertEqual(cv['gain'],calculate(self.p,self.id,2026,10)['pay']-calculate(ref,self.id,2026,10)['pay'])
        self.p['overrides'][self.id].pop(str(night));self.assertEqual(file_change_value(self.p,self.id,2026,10,ref)['leave_days'],-1.875)
        other=copy.deepcopy(ref);other['people'][0]['id']='renamed';self.assertEqual(find_person(other,person)['id'],'renamed')
        other['people'][0]['name']='다른 사람';self.assertIsNone(file_change_value(self.p,self.id,2026,10,other))
    def test_project_salary_table_and_year_check(self):
        person=dict(self.p['people'][0],step=11)
        self.assertFalse(salary_outdated(self.p,dt.date(2026,12,31)));self.assertTrue(salary_outdated(self.p,dt.date(2027,1,1)))
        self.p['salary_table']={'year':2027,'table':{'일반6':[100]*11+[3700000]}}
        self.assertFalse(salary_outdated(self.p,dt.date(2027,1,1)));self.assertEqual(salary_of(person,self.p)[0],100);self.assertEqual(salary_of(dict(person,step=12),self.p),(3700000.0,'2027 봉급표 일반6 12호봉'))
        self.assertEqual(salary_of(person)[0],3580000);self.assertAlmostEqual(leave_comp_daily(self.p,dict(person,step=12)),3700000*.86/30)
    def test_explain_popup_numbers(self):
        from explain import explain_html
        d=self.leave_on_night();empty=calculate(with_code(self.p,self.id,d,'비'),self.id,2026,10)
        self.p['adjustments']={self.id:{'2026-10':{'hours':-10-empty['signed']}}};lv=leave_value(self.p,self.id,d)
        html=explain_html(self.p,self.id,2026,10,lv,'연가 안 쓰고 비움','설명')
        for text in ['68,460원','192,425원','-123,965원','1.875일','3,580,000원','손해','10시간 모자랐습니다','남은 5시간만']:self.assertIn(text,html)
        cv=change_value(self.p,self.id,2026,10,'cycle');self.assertIn('야연',explain_html(self.p,self.id,2026,10,cv,'주야비비','설명'))
    def test_time_and_money_together(self):
        from explain import time_money,hours_text
        person=self.p['people'][0];ds=dates(2026,10);ot,nr=13692,4564
        night=next(x for x in ds if event(self.p,person,x)['code']=='야' and x.weekday()<5);sat=next(x for x in ds if event(self.p,person,x)['code']=='비' and x.weekday()==5)
        self.p['overrides']={self.id:{str(night):{'code':'비'},str(sat):{'code':'주'}}}
        cv=change_value(self.p,self.id,2026,10,'cycle');self.assertEqual((cv['worked'],cv['worked_night']),(-6,-8))  # -15.5 night (8h of it 22~06) + 9.5 Saturday day
        t=time_money(cv);self.assertEqual((t['day'],t['value']),(2,2*ot-8*(ot+nr)))  # 야간 1시간 = 시간외 + 야간 단가
        self.assertEqual(hours_text(t),'-6시간 (야간 -8 · 일반 +2)')
        if cv['net']>=0:self.assertEqual(t['kind'],'both_gain')
        self.p['overrides']={self.id:{str(night):{'code':'야연'}}};cv=change_value(self.p,self.id,2026,10,'cycle')
        self.assertEqual((cv['worked'],cv['worked_night']),(-15.5,-8));self.assertEqual(time_money(cv)['kind'],'less_work_less_pay')  # leave: no work, pay and 보상비 down
        self.p['overrides']={self.id:{str(night):{'code':'야연','education':4}}};self.assertEqual(change_value(self.p,self.id,2026,10,'cycle')['worked'],-11.5)
        self.p['overrides']={};self.assertEqual(time_money(change_value(self.p,self.id,2026,10,'cycle'))['kind'],'money_only')
        # User example: 비→당 in a month already above zero = 시간외 24h + 야간 8h, i.e. the 제값 — not "more than overtime"
        rest=next(x for x in ds if event(self.p,person,x)['code']=='비' and x.weekday()<5 and str(x) not in holiday_map(self.p,2026))
        self.p['adjustments']={self.id:{'2026-10':{'hours':60}}};self.p['overrides']={self.id:{str(rest):{'code':'당'}}}
        cv=change_value(self.p,self.id,2026,10,'cycle');t=time_money(cv)
        self.assertEqual((t['worked'],t['night'],t['value']),(24.5,8,16.5*ot+8*(ot+nr)));self.assertLess(abs(cv['net']-t['value']),ot)  # 월 소수점 버림 정도의 차이
        self.assertTrue(t['verdict'].startswith('제값'),t['verdict'])
    def test_guide_documents_render(self):
        import documents
        intro,src=documents.render('시작 안내');self.assertEqual([p.stem for p in src],['시작 안내','만든 이유','훈령 제5조 정리','작성자 해석','근거 계통 요약'])
        self.assertIn('href="doc:'+documents.quote('여름휴가 검토')+'"',intro);self.assertIn('<table',intro)
        help_html,src=documents.render('도움말');self.assertIn('산식과 근거',[p.stem for p in src]);self.assertIn('<span style="color:#107c41">[공식 확인]</span>',help_html)
        summer,_=documents.render(documents.doc_target(documents.quote('여름휴가 검토')))
        for text in ['<h2>','<table','제4항 제2호','유권해석']:self.assertIn(text,summer)  # user-edited document: check structure, not wording
        self.assertIn('찾을 수 없습니다',documents.render('없는 문서')[0])
        with tempfile.TemporaryDirectory() as d:
            old=documents.doc_dir;documents.doc_dir=lambda:Path(d)
            try:
                Path(d,'a.md').write_text('---\ntags: x\n---\n![[b]] [[c|씨]]',encoding='utf-8');Path(d,'b.md').write_text('![[a]] B본문',encoding='utf-8')
                html,src=documents.render('a');self.assertIn('B본문',html);self.assertIn('반복',html);self.assertIn('>씨</a>',html);self.assertNotIn('tags:',html)
            finally:documents.doc_dir=old
    def test_updater_versions_and_swap(self):
        import updater
        self.assertTrue(updater.newer('v1.10.0','1.9.3'));self.assertFalse(updater.newer('1.8.0','1.8.0'));self.assertFalse(updater.newer('','1.8.0'))
        with tempfile.TemporaryDirectory() as d:
            app,new=Path(d,'교대근무수당플래너'),Path(d,'staged')
            for folder,text in [(app,'old'),(new,'new')]:(folder/'문서').mkdir(parents=True);(folder/'문서'/'만든 이유.md').write_text(text,encoding='utf-8');(folder/'교대근무수당플래너.exe').write_text(text)
            exe=updater.finish(app,0,source=new)
            self.assertEqual(exe.read_text(),'new');self.assertEqual((app/'문서'/'만든 이유.md').read_text(encoding='utf-8'),'new')
            self.assertEqual((Path(d,'교대근무수당플래너_이전버전')/'문서'/'만든 이유.md').read_text(encoding='utf-8'),'old')
    def four_teams(self):
        """Synthetic office: 4 teams x 3 people (no real names), 주야비비 phases 0..3."""
        p=empty_project();p['teams']={f'{t}팀':{'anchor':'2026-09-01','phase':(1-t)%4} for t in range(1,5)}
        for t in range(1,5):
            for k in range(3):p['people'].append({'id':f'p{t}{k}','name':f'가{t}나{k}','grade':'소방위' if k==0 else '일반7','team':f'{t}팀','salary':0,'slot':k})
        return p
    def roundtrip(self,p,year,month):
        from exporter import export_schedule
        with tempfile.TemporaryDirectory() as d:
            path=os.path.join(d,'out.xlsx');r=export_schedule(p,year,month,path);q=import_excel(path)
            import openpyxl;w=openpyxl.load_workbook(path)
            self.assertEqual(w.sheetnames,['근무편성표'])  # 근무자 입력 시트 dropped, nothing left pointing at it
            self.assertFalse([c.coordinate for row in w['근무편성표'].iter_rows() for c in row if isinstance(c.value,str) and '입력 시트' in c.value])
        return r,q
    def test_export_roster_roundtrip(self):
        p=self.four_teams();ds=dates(2026,10);me,other,third=p['people'][0],p['people'][7],p['people'][1]
        work=next(d for d in ds if event(p,me,d)['code']=='주' and d.weekday()<5)
        night=next(d for d in ds if event(p,me,d)['code']=='야' and d>work)
        assert event(p,other,work)['code']=='비'
        edu=next(d for d in ds if event(p,third,d)['code']=='주' and d>night)
        p['overrides']={me['id']:{str(work):{'code':'비'},str(night):{'code':'야연'}},other['id']:{str(work):{'code':'주'}},third['id']:{str(edu):{'code':'교육','hours':6}}}
        before=copy.deepcopy(p);r,q=self.roundtrip(p,2026,10);self.assertEqual(p,before)
        self.assertEqual((r['rows'],r['vacant'],r['extra']),(62,2,0))  # 야연 and 교육 (replacing 주) each leave a slot empty
        byname={x['name']:x for x in q['people']}
        for x in p['people']:
            y=byname[x['name']];self.assertEqual((y['team'],y['grade'],y['slot']),(x['team'],x['grade'],x['slot']))
            for d in ds:
                a,b=event(p,x,d),event(q,y,d);self.assertEqual((a['code'],a.get('hours')),(b['code'],b.get('hours')),(x['name'],d))
            ra,rb=calculate(p,x['id'],2026,10),calculate(q,y['id'],2026,10)
            self.assertEqual([ra[k] for k in ['raw','signed','night','holiday']],[rb[k] for k in ['raw','signed','night','holiday']])
        for d in [dt.date(2026,11,1),dt.date(2027,1,1)]:  # imported cycle continues the same way
            for x in p['people']:self.assertEqual(event(p,x,d)['code'],event(q,byname[x['name']],d)['code'])
        fourth=p['people'][8];p['overrides'][fourth['id']]={str(work):{'code':'주'}};r,q=self.roundtrip(p,2026,10)  # 4th person on a 3-slot shift
        self.assertEqual(r['extra'],1);self.assertEqual(event(q,next(y for y in q['people'] if y['name']==fourth['name']),work)['code'],'주')
        r,q=self.roundtrip(p,2027,2);self.assertEqual(r['rows'],56);self.assertEqual(q['import_month'],'2027-02')  # short month: rows past the 28th blanked
    def edited_four_teams(self):
        """Every kind of edit the 산출내역서 has to carry: 연가 (일반직 1.875 / 소방 1), 교육 6h, 비번 추가시간,
        근무일 추가 교육, 특휴·공가·출장, 비번활동 2.5h, 월 조정값(시간·야간·기본), 임시공휴일."""
        p=self.four_teams();ds=dates(2026,10);a,b,c=p['people'][0],p['people'][1],p['people'][4]
        pick=lambda x,code:[d for d in ds if event(p,x,d)['code']==code]
        p['overrides']={a['id']:{str(pick(a,'야')[0]):{'code':'야연'},str(pick(a,'주')[1]):{'code':'주','education':2}},
                        b['id']:{str(pick(b,'야')[1]):{'code':'야연'},str(pick(b,'비')[0]):{'code':'교육','hours':6},str(pick(b,'비')[3]):{'code':'비','extra':3}},
                        c['id']:{str(pick(c,'주')[0]):{'code':'주특'},str(pick(c,'야')[2]):{'code':'야공'},str(pick(c,'비')[1]):{'code':'출장'},str(pick(c,'주')[2]):{'code':'주','activity':2.5}}}
        p['adjustments']={b['id']:{'2026-10':{'hours':-4,'night':-2,'basic':1}},c['id']:{'2026-10':{'hours':3}}}
        p['holidays_add']={'2026-10-14':'임시공휴일'};return p
    def test_export_allowance(self):
        import openpyxl
        from exporter import export_allowance,allowance_entry,sheet_result
        p=self.edited_four_teams();before=copy.deepcopy(p)
        with tempfile.TemporaryDirectory() as d:
            path=os.path.join(d,'산출.xlsx');r=export_allowance(p,2026,10,path,p['people'][1]);w=openpyxl.load_workbook(path)
            feb=export_allowance(p,2027,2,os.path.join(d,'feb.xlsx'));wf=openpyxl.load_workbook(os.path.join(d,'feb.xlsx'))
        self.assertEqual(p,before);self.assertEqual((r['rows'],r['acts']),(12,3))
        for x in r['people']+feb['people']:self.assertEqual((x['mismatch'],x['issues']),([],[]),x['name'])  # office formulas = app for every edit kind
        m=w['월중 근무내역'];self.assertEqual([m.cell(6+i,4).value for i in range(3)],['가1나0','가1나1','가1나2'])
        self.assertIn('"야연")*1+',m['AN6'].value);self.assertIn('"야연")*1.875+',m['AN7'].value)  # 소방위 / 일반7
        b=allowance_entry(p,p['people'][1],2026,10);self.assertEqual((b['dayx'],b['nightx'],b['basic']),(2,2,1))  # -4h = 야간제외 2 + 주간제외 2
        self.assertIn(6.0,b['cells']);self.assertIn(3.0,b['cells']);self.assertTrue(any('교육 6h' in n for n in b['notes']))
        self.assertEqual(w['비번활동 내역']['B9'].value,'가1나0');self.assertEqual(w['달력(개인별)']['L3'].value,'가1나1')
        self.assertEqual(w['초과근무수당산출내역서']['K1'].value,dt.datetime(2026,10,1));self.assertIn('2026-10-14',[str(c.value)[:10] for c in w['휴일']['A']])
        self.assertEqual([wf['월중 근무내역'].cell(2,c).value for c in (36,37,38)],[None]*3)  # February: days 29-31 have no header date
        hol=wf['휴일'];self.assertEqual(hol['A1'].value,'2027년 공휴일 입력(토, 일 제외)')  # holiday sheet follows the exported year
        self.assertEqual([str(hol.cell(r,1).value)[:10] for r in range(2,5)],['2027-01-01','2027-02-08','2027-02-09'])
        self.assertTrue(m['AT6'].value.startswith('=SUMIF('))  # 비번활동 hours added without rounding them down first
        self.assertFalse([c for ws in w for row in ws.iter_rows() for c in row if c.comment])
        p['baseline'][p['people'][0]['id']]={str(dates(2026,10)[0]):{'code':'복합','credit':25,'night':8,'holiday':0}}
        e=allowance_entry(p,p['people'][0],2026,10);self.assertEqual(e['cells'][0],'당');self.assertTrue(e['issues'])  # 주+야 double → 당 24.5h, reported
        res=sheet_result(p,p['people'][0],2026,10,e);self.assertIn(calculate(p,p['people'][0]['id'],2026,10)['total']-res['total'],(0,1))
    def test_export_allowance_in_excel(self):
        """Optional (TEST_EXCEL=1, Windows + Excel): Excel itself recalculates the exported file; nothing is saved."""
        if not os.environ.get('TEST_EXCEL'):self.skipTest('TEST_EXCEL 미지정')
        import subprocess,json
        from exporter import export_allowance
        p=self.edited_four_teams()
        with tempfile.TemporaryDirectory() as d:
            path=os.path.join(d,'산출.xlsx');r=export_allowance(p,2026,10,path)
            tool=str(Path(__file__).resolve().parent.parent/'tools'/'excel_values.ps1')
            subprocess.run(['powershell','-NoProfile','-ExecutionPolicy','Bypass','-File',tool,path,path+'.json','초과근무수당산출내역서',f'A5:X{4+r["rows"]}'],check=True)
            rows=json.loads(Path(path+'.json').read_text(encoding='utf-8'))
        for row,x in zip(rows,r['people']):
            a=calculate(p,next(y for y in p['people'] if y['name']==x['name'])['id'],2026,10)
            self.assertEqual([row[9],row[13],row[14],row[16],row[17],row[19]],[a[k] for k in ['holiday','total','base_days','signed','night','pay']],x['name'])
    def test_roster_notes(self):
        from exporter import note_text,reason
        self.assertEqual(note_text({'연가':['가1나1'],'교육(6시간)':['가2나0','가3나2']}),'가1나1 연가 / 가2나0, 가3나2 교육(6시간)')
        self.assertEqual([reason(c) for c in ['주연','야특','야공','교육','야']],['연가','특휴','공가','교육',''])
    def test_supplied_workbooks(self):
        legacy=os.environ.get('TEST_ALLOWANCE_XLSX');schedule=os.environ.get('TEST_SCHEDULE_XLSX')
        if not legacy or not schedule:self.skipTest('실제 파일 경로 미지정')
        p=import_excel(legacy);self.assertEqual(len(p['people']),12)
        for person in p['people']:
            result=calculate(p,person['id'],2026,9)
            for k,v in p['reference'][person['id']].items():self.assertEqual(result[k],v,(person['name'],k))
        p=import_excel(schedule);self.assertEqual(len(p['people']),12)
        main=os.environ.get('TEST_MAIN_PERSON')  # optional: name of the user whose October was hand-checked (signed 0, 11/1 야)
        ji=next((x for x in p['people'] if x['name']==main),None)
        if ji:self.assertEqual(calculate(p,ji['id'],2026,10)['signed'],0);self.assertEqual(event(p,ji,dt.date(2026,11,1))['code'],'야')
        for x in p['people']:  # months without Excel continue each team's 주야비비 cycle
            t=p['teams'][x['team']];self.assertEqual(event(p,x,dt.date(2026,11,1))['code'],CYCLE[((dt.date(2026,11,1)-dt.date.fromisoformat(t['anchor'])).days+t['phase'])%4])
        doubles=[x for x in p['people'] if event(p,x,dt.date(2026,10,1)).get('memo')==importer.DANG_MEMO];self.assertEqual(len(doubles),1)  # 10/1 주간+야간 = 당 24.5h
        self.assertEqual(event(p,doubles[0],dt.date(2026,10,1))['code'],'당');self.assertFalse([d for x in p['people'] for d in dates(2026,10) if event(p,x,d)['code']=='복합'])
        roster=os.environ.get('TEST_ROSTER_XLSX')  # optional: latest office roster (v4) for the export round trip
        for src in filter(None,[schedule,roster]):
            p=import_excel(src);y,m=map(int,p['import_month'].split('-'));r,q=self.roundtrip(p,y,m)
            byname={x['name']:x for x in q['people']}
            for x in p['people']:
                for d in dates(y,m):self.assertEqual(event(p,x,d)['code'],event(q,byname[x['name']],d)['code'],(src,d))
                self.assertEqual(calculate(p,x['id'],y,m)['signed'],calculate(q,byname[x['name']]['id'],y,m)['signed'])
        from exporter import export_allowance
        p=import_excel(legacy)
        with tempfile.TemporaryDirectory() as d:r=export_allowance(p,2026,9,os.path.join(d,'sep.xlsx'))
        self.assertEqual((r['rows'],r['acts']),(12,6))
        self.assertEqual([x['mismatch'] for x in r['people']],[[]]*12)  # mirrored office formulas reproduce the stored September results
        self.assertEqual(sorted(x['pay'] for x in r['people']),sorted(v['pay'] for v in p['reference'].values()))
        p=import_excel(roster or schedule)
        with tempfile.TemporaryDirectory() as d:r=export_allowance(p,2026,10,os.path.join(d,'oct.xlsx'))
        self.assertEqual([(x['mismatch'],x['issues']) for x in r['people']],[([],[])]*12)  # 주간+야간 doubles are 당 now: the office form gives the app's numbers

if __name__=='__main__':unittest.main()
