"""Offline checks for the raid editor, timing, shared ending and zone gates."""
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

APP=Path(__file__).resolve().parents[1]/'app'
sys.path.insert(0,str(APP))
import playback
from zones import ClearGate


class Checkpoints(unittest.TestCase):
    def test_scoped_limit_requires_two_fresh_samples(self):
        gate=ClearGate(1,point=[1,3])
        self.assertFalse(gate.applies((2,3,7)))
        for sample in [(1,3,4),(1,3,2),None,(1,3,3),(1,3,None),(1,3,3)]:
            self.assertFalse(gate.observe(sample))
        self.assertTrue(gate.observe((1,3,2)))
        self.assertTrue(ClearGate(2,point=[2,4]).observe((3,3,9)))

    def test_current_room_can_advance_without_a_zero_frame(self):
        gate=ClearGate('point',point=[0,0])
        for sample in [(1,5,4),(2,5,9),None,(2,5,8)]:
            self.assertFalse(gate.observe(sample))
        self.assertTrue(gate.observe((2,5,7)))

    def test_only_two_integer_limits_on_a_standard_route(self):
        route=dict(events=[[0,'KP',17],[1000,'KR',17]],duration=1000,
                   zones=True,cards=True,stageStops=True,points=[100,500])
        playback.validate([route])
        playback.validate([dict(route,zoneLimits=[0,99])])
        for invalid in [None,True,[2],[0,2,1],[0,True],[0,-1],[0,100],['1',0]]:
            with self.assertRaises(ValueError):
                playback.validate([dict(route,zoneLimits=invalid)])
        with self.assertRaises(ValueError):
            playback.validate([dict(route,stageStops=False,zoneLimits=[0,1])])

    def editor(self,tests):
        js=(APP/'Curse.html').read_text(encoding='utf-8').split('<script>')[1].split('</script>')[0]
        stub="""const stub={addEventListener(){},querySelector(){return stub},
                    documentElement:{dataset:{host:'windows'}}};
                const document=stub,window=stub;
                function fixture(theme){
                    const q=blank(raidTitle(theme),raidTemplates.includes(theme)?'holiday':'standard',theme);
                    last(q.parts).tail=0;
                    return {...q,loop:true,autoCards:true,keyChest:false}
                }
        """
        legacy=Path(__file__).with_name('legacy_routes.json').read_text(encoding='utf-8')
        stub+='const legacy='+legacy+'; const legacyRaid=k=>copy(legacy[k]);'
        result=subprocess.run(['node','-'],input=(stub+js+tests).encode(),capture_output=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr[-1400:].decode(errors='replace'))

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_two_segment_maps_and_independent_local_variants(self):
        self.editor("""
        const assert=require('node:assert/strict');
        db=fresh();db.routeSources={};
        for(const theme of ['curse','marine','ants','ninja','holiday','holiday']){
          const id='route'+Object.keys(db.routeSources).length;
          const q=blank(id,'holiday',theme);
          q.routeId=id;q.stepGap=null;
          for(let i=0;i<3;i++)q.parts[i].moves=[[0,'KP',17],[100000,'KR',17]];
          q.parts[0].zonePoints=[100000];q.parts[0].waitRules=[[1,4]];
          if(theme==='marine')q.parts[2].afterBoss=[[0,'KP',32],[70000,'KR',32]];
          prepareProject(q);db.routeSources[id]=copy(q);
          assert.equal(defaultKey(q),id);
          const parts=playbackPlan(q);
          assert.deepEqual(parts[0].waitRules,[[1,4],[1,0],[2,0],[3,0],[4,0]]);
          assert.equal(parts[1].waitRules.length,theme==='holiday'?5:3);
          assert.equal(parts[2].bossAt,theme==='marine'?2:undefined);
          assert.deepEqual(parts[3].events.map(e=>e[2]),[18,18]);
          assert.ok(parts[4].visualEnding && visibleProject(q) && hasDailyChest(q));
          const edited=copy(q);edited.parts[0].moves[1][0]++;
          rememberRoute(edited);
          assert.deepEqual(newRaid(id).parts,edited.parts);
          assert.deepEqual(db.routeSources[id],q);
          assert.equal(newRaid(id).theme,theme);
        }
        assert.equal(templateOptions().length,6);
        delete db.localRoutes.route4;
        assert.notDeepEqual(newRaid('route4').parts,newRaid('route5').parts);
        const invalid=newRaid('route1');
        invalid.parts[2].afterBoss=[[0,'KP',18],[1000,'KR',18]];
        assert.throws(()=>playbackPlan(invalid));
        assert.ok(!visibleProject(legacyRaid('curse')));
        """)

    def test_approach_only_at_released_marine_boss_boundary(self):
        empty=dict(events=[],duration=0,cards=False)
        boss=dict(events=[[0,'KP',17],[10,'KR',17],[10,'KP',32],[50,'KR',32]],
                  duration=50,cards=False,bossClear=True,bossAt=2)
        def plan(**changes):
            return [empty,empty,dict(boss,**changes),empty,empty]
        playback.validate(plan(),'marine')
        for bad in (True,1,-1,4,None):
            with self.assertRaises(ValueError):playback.validate(plan(bossAt=bad),'marine')
        with self.assertRaises(ValueError):playback.validate(plan(),'curse')
        with self.assertRaises(ValueError):
            playback.validate(plan(events=boss['events'][:2]+[[10,'KP',18],[50,'KR',18]]),'marine')

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_device_presets_and_saved_queue(self):
        self.editor("""
        const assert=require('node:assert/strict');
        db=fresh(); installTemplates(db);
        const original=JSON.stringify(db.projects);
        assert.deepEqual(taskQueue(),['holiday','regular','tower']);
        db.tasks=['regular','holiday','tower3','tower1'];
        const snapshot=taskQueue();
        db.tasks.shift();
        assert.equal(snapshot[0],'regular');
        for(const broken of [[],['wrong'],['__proto__'],['tower4'],Array(33).fill('tower')])
          assert.throws(()=>taskQueue(broken));
        db.teamNames={raid:'Red 1',chest:'Gold',tower3:'Red 2'};
        assert.equal(taskNames().tower3,'Tower · Red 2');
        assert.equal(teamNames().tower2,'Sub DPS');
        assert.throws(()=>teamNames({tower2:'main-dps'}));
        assert.throws(()=>teamNames({chest:' '}));
        assert.equal(JSON.stringify(db.projects),original);
        const q=copy(db.projects[0]);
        q.stepGap=150000;
        q.keyChest=true;
        q.parts[2].moves[1][0]++;
        rememberRoute(q);
        const local=newRaid('holiday');
        assert.deepEqual(local.parts,q.parts);
        assert.equal(local.keyChest,false);
        assert.notEqual(local.parts[2].moves[1][0],builtIn.holiday.parts[2].moves[1][0]);
        assert.equal(local.stepGap,150000);
        q.parts[2].moves[1][0]--;
        resetRoute(q);
        assert.deepEqual(q.parts,local.parts);
        assert.equal(JSON.stringify(db.projects),original);
        assert.equal(installTemplates(db),false);
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_import_stage_movements_and_checkpoints_without_menu_inputs(self):
        self.editor(r"""
        const assert=require('node:assert/strict');
        db=fresh();
        const original=JSON.stringify(db);
        function sample(map,sizes){
         const lines=['ACX-RAID-MACRO 1','[settings]','raid='+map,'hotkey=F1','chest=big'];
         for(const [i,n] of sizes.entries()){
          lines.push('[section] Stage '+(i+1),'when=always','enabled=1');
          for(let j=1;j<=n;j++){
           lines.push('down W','wait '+(i+10),'hold A 100 ; diagonal','up W','wait fight_s'+(i+1)+'_r'+j)
          }
          lines.push('press NAV','click 1 5 3 800','wait load_stage');
         }
         return lines.concat(['[section] Boss + small chest','when=chest:small','hold D 400',
           'wait fight_boss-250','press INTERACT 5 300','click 10 20']).join('\r\n')
        }
        for(const [map,theme,sizes] of [['curse','curse',[3,3,3]],['ant','ants',[3,3,3]],
         ['fire','ninja',[3,3,3]],['marines','marine',[4,4,4]],
         ['deadmansrun','desert',[4,3]],['holiday','holiday',[4,5]]]){
         const q=parseRaidMacro(sample(map,sizes));
         assert.equal(q.theme,theme);
         assert.ok(visibleProject(q));
         assert.equal(q.keyChest,false);
         const plan=playbackPlan(q);
         assert.equal(plan.length,sizes.length+3);
         assert.deepEqual(editorParts(q),sizes.map((_,i)=>i).concat(sizes.length));
         for(const [i,n] of sizes.entries()){
          const t=(110+i)*1000;
          assert.equal(plan[i].duration,t*n);
          assert.deepEqual(plan[i].points,Array.from({length:n},(_,k)=>t*(k+1)));
          assert.equal(plan[i].events.length,n*4);
          assert.deepEqual(plan[i].events.slice(0,4),[[0,'KP',17],[(10+i)*1000,'KP',30],[t,'KR',30],[t,'KR',17]]);
         }
         assert.deepEqual(plan.at(-3).events,[[0,'KP',32],[400000,'KR',32]]);
         assert.deepEqual(plan.at(-2).events,[[0,'KP',18],[104915,'KR',18]]);
         assert.deepEqual(plan.at(-1).events,[]);
        }
        const src=sample('ant',[3,3,3]);
        for(const bad of ['down E','wait -1','up W','press Enter','hold W 99999999','click 20 60','hold A 0'])
          assert.throws(()=>parseRaidMacro(src.replace('hold A 100',bad)));
        assert.throws(()=>parseRaidMacro(src.replace('fight_s1_r1','fight_s1_r2')));
        assert.throws(()=>parseRaidMacro(sample('desert',[3,3,3])));
        assert.equal(JSON.stringify(db),original);
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_playback_shortcut_profiles(self):
        self.editor("""
        const assert=require('node:assert/strict');
        db=fresh();
        assert.equal(keyName('play'),'F7');
        db.bindings={play:'F9'};
        for(const [profile,key] of [['classic','F7'],['other','F6'],['off',''],['custom','F9']]){
            db.keys=profile;
            assert.equal(keyName('play'),key);
        }
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_desert_blank_then_record_reload_and_reset(self):
        self.editor("""
        const assert=require('node:assert/strict');
        db=fresh();installTemplates(db);
        const before=JSON.stringify(db.projects[0]);
        p=db.projects[1];
        const empty=copy(p);
        validate(prepareProject(p));
        assert.equal(p.theme,'desert');
        assert.equal(routeCount(p),2);
        assert.equal(p.parts.length,5);
        assert.deepEqual(p,empty);
        assert.ok(p.parts.every(s=>!s.moves.length&&!s.cards.length&&!s.lead.length&&
            !s.wait&&!s.tail&&!s.link&&!s.zonePoints&&!s.waitRules));
        assert.throws(startPlay,/Record or import actions/);
        for(const [i,s] of p.parts.slice(0,3).entries()){
            s.moves=[[0,'KP',17],[(i+1)*1000000,'KR',17]];
        }
        validate(prepareProject(p));
        const plan=playbackPlan(p);
        assert.deepEqual(plan[0].waitRules,[[1,0],[2,0],[3,0],[4,0]]);
        assert.deepEqual(plan[1].waitRules,[[5,0],[6,0],[7,0]]);
        assert.equal(labels(p)[1],'Rooms 5–7');
        assert.ok(plan[2].bossClear&&plan[4].visualEnding);
        assert.deepEqual(plan[3].events,[[0,'KP',18],[104915,'KR',18]]);
        const reopened=copy(db);
        assert.equal(installTemplates(reopened),false);
        assert.deepEqual(reopened.projects[1],p);
        assert.deepEqual(newRaid('desert'),empty);
        resetRoute(p);
        assert.deepEqual(p,empty);
        assert.equal(JSON.stringify(db.projects[0]),before);
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_holiday_room_five_jump_offsets_during_rightward_move(self):
        self.editor("""
        const assert=require('node:assert/strict');
        db=fresh();
        for(const stepGap of [null,100000,300000]){
            const route=newRaid('holiday');
            route.stepGap=stepGap;
            const events=playbackPlan(route)[1].events;
            const start=events[110][0];
            assert.deepEqual(events.slice(110,118).map(([time,op,key])=>[time-start,op,key]),[
                [0,'KP',32],
                [700000,'KP',57],[883134,'KR',57],
                [1000000,'KP',57],[1153471,'KR',57],
                [1300000,'KP',57],[1445597,'KR',57],
                [2864797,'KR',32]
            ]);
        }
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_recorded_and_legacy_routes_are_playable_and_independent(self):
        self.editor("""
        const assert=require('node:assert/strict');
        db=fresh();
        assert.equal(installTemplates(db),true);
        assert.equal(installTemplates(db),false);
        for(const theme of ['curse','holiday','marine']){
            const q=theme==='holiday'?db.projects[0]:legacyRaid(theme);
            validate(prepareProject(q));
            const plan=playbackPlan(q),boss=routeCount(q);
            assert.equal(q.keyChest,false);
            assert.ok(plan[boss].bossClear && plan[boss+2].visualEnding);
            for(const keyChest of [false,true]){
                const chest=playbackPlan({...q,keyChest})[boss+1];
                assert.deepEqual(chest.events,[[0,'KP',18],[104915,'KR',18]]);
                assert.equal(chest.duration,104915);
            }
            for(const s of plan.slice(0,boss+1)){
                assert.ok(s.events.length && s.duration>0);
                assert.ok(s.events.every(([t,op,k])=>['KP','KR'].includes(op)&&[17,30,31,32,57].includes(k)));
            }
            const ends=plan.slice(0,boss).flatMap(s=>s.waitRules.filter(r=>!r[1]).map(r=>r[0]));
            assert.deepEqual(ends,theme==='holiday'?[1,2,3,4,5,6,7,8,9]:theme==='marine'?[1,2,3,4,1,2,3,4,1,2,3,4]:[1,2,3,1,2,3,1,2,3]);
            q.parts[0].moves=[];
            assert.ok((theme==='holiday'?newRaid(theme):legacyRaid(theme)).parts[0].moves.length);
        }
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_marine_waits_follow_releases_and_cover_three_stages(self):
        self.editor("""
        const assert=require('node:assert/strict');
        const q=legacyRaid('marine');
        assert.deepEqual(editorParts(q),[0,3]);
        assert.deepEqual(q.parts[0].zonePoints,[12341173,20149443,40768278,53877203]);
        for(const gap of [undefined,0,250000,null]){
            q.stepGap=gap;
            const plan=playbackPlan(q);
            for(const s of plan.slice(0,3)){
                assert.equal(s.events.length,28);
                const durations=s.events.filter(e=>e[1]==='KR').map((e,i)=>e[0]-s.events[i*2][0]);
                assert.deepEqual(durations,[4000000,667911,3000000,1226713,223152,1467925,6000000,
                    1422261,4685833,3000000,1500000,132304,1975563,5117835]);
                assert.deepEqual(s.events,plan[0].events);
                assert.equal(s.stageRooms,4);
                assert.deepEqual(s.waitRules,[[1,0],[2,0],[3,0],[4,0]]);
                assert.deepEqual(s.points,[11,15,25,27].map(i=>s.events[i][0]));
                assert.deepEqual([11,15,25,27].map(i=>s.events[i].slice(1)),[['KR',30],['KR',31],['KR',17],['KR',17]]);
                if(gap!==null){
                    assert.equal(s.points[0],s.events[12][0]);
                    assert.equal(s.points[1],s.events[16][0]);
                    assert.equal(s.points[2],s.events[26][0]);
                }
                if(gap===undefined)assert.deepEqual(s.points,[11085701,18607962,30301662,35419497]);
                assert.equal(s.points[3],s.duration);
                assert.ok(s.cards&&s.stageStops);
            }
            const boss=plan[3];
            assert.deepEqual(boss.events.filter(e=>e[1]==='KP').map(e=>e[2]),[30,17,31,32,17]);
            assert.ok(boss.bossClear);
            const reach=boss.events.slice(-4);
            assert.deepEqual(reach.map(e=>e.slice(1)),[['KP',32],['KR',32],['KP',17],['KR',17]]);
            assert.equal(reach[1][0]-reach[0][0],3300000);
            assert.equal(reach[3][0]-reach[2][0],1100000);
            assert.equal(reach[3][0],boss.duration);
            assert.deepEqual(plan[4].events,[[0,'KP',18],[104915,'KR',18]]);
            assert.ok(plan[5].visualEnding&&!plan[5].events.length);
        }
        // Never substitute legacy searches or imported clicks for the verified chest.
        q.parts[4].moves.push([2000000,'KP',18],[2090000,'KR',18]);
        assert.deepEqual(playbackPlan(q)[4].events,legacy.curse.parts[4].moves);
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_marine_boss_edit_survives_reload_without_retiming_rooms_or_chest(self):
        self.editor("""
        const assert=require('node:assert/strict');
        db=fresh();
        installTemplates(db);
        db.projects.push(legacyRaid('marine'));
        p=db.projects.find(x=>x.theme==='marine');
        part=3;tab='moves';
        const before=playbackPlan(p),rooms=copy(p.parts.slice(0,3));
        // Run the real row editor with only the UI commit stubbed.
        commit=fn=>fn(p);
        const rows=activeRows();
        assert.equal(rows.length,5);
        rows.at(-2).seq[1][0]+=100000;
        setGroups(rows);
        const reopened=JSON.parse(JSON.stringify(db));
        assert.equal(installTemplates(reopened),false);
        const updated=reopened.projects.find(x=>x.id===p.id);
        const plan=playbackPlan(updated);
        assert.equal(plan[3].duration,before[3].duration+100000);
        assert.deepEqual(updated.parts.slice(0,3),rooms);
        assert.deepEqual(plan.slice(0,3),before.slice(0,3));
        assert.deepEqual(plan.slice(4),before.slice(4));
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_existing_libraries_never_gain_extra_raids_on_update(self):
        self.editor("""
        const assert=require('node:assert/strict');
        for(const kind of ['absent','empty','edited','copy']){
            db=fresh();db.bundledRoutes={};db.chestTeam=3;
            const q=fixture('marine');
            if(kind==='copy')q.name='Private';
            if(kind==='edited'||kind==='copy')q.parts[0].moves=[[0,'KP',17],[300000,'KR',17]];
            if(kind!=='absent'){db.projects.push(q);db.current=q.id}
            const before=JSON.stringify(q),selected=db.current;
            assert.ok(installTemplates(db));
            assert.equal(db.current,selected);
            assert.equal(db.chestTeam,3);
            assert.equal(db.projects.length,kind==='absent'?2:3);
            assert.equal(JSON.stringify(q),before);
            assert.ok(!visibleProject(q));
            assert.equal(installTemplates(db),false);
            db.projects=db.projects.filter(x=>x.theme!=='marine');
            assert.equal(installTemplates(db),false);
            assert.equal(db.projects.length,2);
        }
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_reset_in_place_preserves_settings_and_undo(self):
        self.editor("""
        const assert=require('node:assert/strict');
        db=fresh();installTemplates(db);
        draw=save=toast=close=()=>{};
        for(const theme of raidTemplates){
            p=db.projects.find(q=>q.theme===theme);
            if(theme==='desert'){
                for(const s of p.parts.slice(0,3))s.moves=[[0,'KP',17],[1000000,'KR',17]];
                prepareProject(p);
            }
            p.name='My route';p.keyChest=true;p.stepGap=333000;
            p.buffOrder=['Legacy priority'];
            p.parts[0].moves[1][0]++;
            p.parts[routeCount(p)].moves[1][0]++;
            p.parts[0].zonePoints[0]--;
            const prior=copy(p),baseline=copy(builtIn[theme]);
            undo=[];redo=[];
            const count=db.projects.length;
            assert.equal(hasDailyChest(p),true);
            assert.ok(dailyButton().includes('dailyChest'));
            assert.ok(transportButtons().includes('resetRoute'));
            commit(resetRoute);
            assert.equal(db.projects.length,count);
            assert.equal(p.id,prior.id);
            assert.equal(p.name,prior.name);
            assert.equal(p.keyChest,true);
            assert.deepEqual(p.buffOrder,prior.buffOrder);
            assert.equal(p.stepGap,baseline.stepGap);
            assert.deepEqual(p.parts,baseline.parts);
            historyStep(undo,redo);
            assert.deepEqual(p,prior);
            assert.deepEqual(builtIn[theme],baseline);
        }
        p=macroProject('Macro');
        assert.equal(hasDailyChest(p),false);
        assert.ok(!transportButtons().includes('resetRoute'));
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_upgrade_fills_the_old_empty_holiday_and_preserves_edits(self):
        self.editor("""
        const assert=require('node:assert/strict');
        const q=fixture('holiday');q.keyChest=true;q.stepGap=300000;
        db={...fresh(),raidTemplatesV2:true,roomWaitsV1:true,current:q.id};
        db.projects[0]=q;
        const manual=fixture('holiday');
        manual.parts[0].moves=[[0,'KP',17],[230000,'KR',17]];
        const previous=JSON.stringify(manual);
        const existing={projects:[manual],raidTemplatesV2:true};
        installTemplates(existing);
        assert.equal(JSON.stringify(manual),previous);
        assert.equal(existing.projects.filter(x=>x.theme==='holiday').length,1);
        assert.equal(installTemplates(db),true);
        assert.equal(db.current,q.id);
        assert.equal(q.keyChest,true);
        assert.equal(q.stepGap,300000);
        assert.deepEqual(q.parts,holidayProject.parts);
        assert.equal(installTemplates(db),false);
        const untouched=copy(db), user=copy(db);
        const changed=user.projects[0];
        changed.parts[0].moves[1][0]++;
        const editedSnapshot=JSON.stringify(changed);
        holidayProject.parts[0].moves[1][0]+=2;
        assert.equal(installTemplates(untouched),true);
        assert.deepEqual(untouched.projects[0].parts,holidayProject.parts);
        assert.equal(installTemplates(untouched),false);
        installTemplates(user);
        assert.equal(JSON.stringify(changed),editedSnapshot);
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_catalogues_and_system_locales(self):
        self.editor("""
        const assert=require('node:assert/strict');
        for(const dict of [labelsByLanguage,hostMessages]){
            for(const [key,row] of Object.entries(dict)){
                assert.equal(row.length,Object.keys(languageColumns).length,key);
                for(const text of row){
                    assert.ok(text.trim().length,key);
                    assert.deepEqual(text.match(numberPattern),key.match(numberPattern),key);
                }
            }
        }
        db=fresh();installTemplates(db);
        for(const [code,expected,settings,msg] of [
          ['pt_BR.UTF-8','pt','Configurações','Sala 2/5 · Restam 4'],
          ['pt-PT','pt','Configurações','Sala 2/5 · Restam 4'],
          ['fr-CA','fr','Paramètres','Salle 2/5 · Restants 4'],
          ['es_MX','es','Ajustes','Sala 2/5 · Quedan 4'],
          ['ja-JP','en','Settings','Room 2/5 · Remaining 4']]){
            systemLocale=code;appearance();
            assert.equal(document.documentElement.lang,expected);
            assert.equal(T('Settings'),settings);
            assert.equal(messageText('Room 2/5 · Remaining 4'),msg);
        }
        db.language='pt';appearance();
        assert.equal(T('Settings'),'Configurações');
        assert.equal(messageText('Retry · checking attempt 2 of 3…'),'Retry · verificando a tentativa 2 de 3…');
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_languages_appearance_and_hidden_templates(self):
        self.editor("""
        const assert=require('node:assert/strict');
        assert.equal(localeCode('ca_ES.UTF-8'),'ca');
        assert.equal(localeCode('es-MX'),'es');
        assert.equal(localeCode('de-DE'),'en');
        assert.equal(localeCode('en_US'),'en');
        db=fresh();installTemplates(db);
        assert.deepEqual(db.projects.map(q=>q.theme),['holiday','desert']);
        for(const theme of ['ants','ninja','marine','curse'])db.projects.push(fixture(theme));
        assert.deepEqual(db.projects.filter(visibleProject).map(q=>q.theme),['holiday','desert']);
        const before=JSON.stringify(db.projects);
        window.pywebview=null;
        systemLocale='ca_ES';systemDark=true;appearance();
        assert.equal(document.documentElement.dataset.theme,'dark');
        assert.equal(labels(db.projects[0])[1],'Sales 5–9');
        assert.equal(labels(db.projects[1])[1],'Sales 5–7');
        assert.equal(keyNames[57],'Espai');
        assert.equal(messageText('Room 2/5 · Remaining 4'),'Sala 2/5 · En queden 4');
        db.language='en';db.appearance='light';appearance();
        assert.equal(document.documentElement.dataset.theme,'light');
        assert.equal(messageText('Room 2/5 · Remaining 4'),'Room 2/5 · Remaining 4');
        assert.equal(messageText('Could not verify slot 4 in Teams. Playback stopped.'),
                     'Could not verify slot 4 in Teams. Playback stopped.');
        assert.equal(keyNames[57],'Space');
        assert.equal(JSON.stringify(db.projects),before);
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_required_room_waits_and_intermediate_edits(self):
        self.editor("""
        const assert=require('node:assert/strict');
        const q=fixture('holiday');
        for(const s of q.parts.slice(0,2))s.moves=[[0,'KP',17],[1000,'KR',17]];
        const [a,b]=q.parts;
        a.zonePoints=[100,200,300,450,700];
        a.pointRules={100:[1,0],200:[2,4],300:[2,0],450:[3,0],700:[4,2]};
        b.zonePoints=[100,400,700,1000];
        b.pointRules={400:[7,0],700:[8,0],1000:[9,0]};
        validate(prepareProject(q));
        assert.deepEqual(a.waitRules,[[1,0],[2,4],[2,0],[3,0],[4,2],[4,0]]);
        assert.deepEqual(b.zonePoints,[100,400,700,1000,1000]);
        assert.deepEqual(b.waitRules,[[5,0],[7,0],[8,0],[9,0],[6,0]]);
        assert.equal(misplacedWait(b),4);
        const first=JSON.stringify(q);
        validate(prepareProject(q));
        assert.equal(JSON.stringify(q),first);
        p=q;part=1;
        commit=fn=>{fn(q);validate(prepareProject(q))};jumpStop=()=>{};
        moveStop(4,250);
        assert.equal(misplacedWait(b),-1);
        assert.deepEqual(b.waitRules,[[5,0],[6,0],[7,0],[8,0],[9,0]]);
        moveStop(-1,180,[6,4]);
        moveStop(-1,200,[6,2]);
        assert.deepEqual(b.waitRules.slice(1,4),[[6,4],[6,2],[6,0]]);
        assert.throws(()=>moveStop(3,250,[6,3]));
        assert.throws(()=>moveStop(3,160));
        removeStop(3);
        assert.equal(b.waitRules.length,7);
        removeStop(2);
        assert.deepEqual(playbackPlan(q)[1].waitRules,[[5,0],[6,4],[6,0],[7,0],[8,0],[9,0]]);
        assert.equal(q.parts[2].zonePoints,undefined);
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_deleting_actions_keeps_each_wait_before_its_successor(self):
        self.editor("""
        const assert=require('node:assert/strict');
        p=fixture('holiday');part=1;db={projects:[p]};
        draw=save=close=toast=()=>{};
        const s=p.parts[1];
        s.moves=[17,30,32,31,17,30].flatMap((key,i)=>
            [[i*150,'KP',key],[i*150+100,'KR',key]]);
        s.zonePoints=[100,110,150,400,700,850];
        s.waitRules=[[5,4],[5,0],[6,0],[7,0],[8,0],[9,0]];
        validate(prepareProject(p));
        const original=copy(p);
        const check=times=>{
            const b=p.parts[1];
            assert.deepEqual(b.zonePoints,times);
            assert.deepEqual(b.waitRules,s.waitRules);
            assert.equal(misplacedWait(b),-1);
            if(b.moves.length)assert.deepEqual(playbackPlan(p)[1].waitRules,s.waitRules);
        };
        // Delete the row before a cluster of waits, then its successor.
        mainAction('remove','0');check([0,10,50,300,600,750]);
        mainAction('remove','0');check([0,0,0,150,450,600]);
        mainAction('undo');check([0,10,50,300,600,750]);
        mainAction('undo');assert.deepEqual(p,original);
        mainAction('redo');mainAction('redo');
        mainAction('remove','3');check([0,0,0,150,450,450]);
        mainAction('remove','1');check([0,0,0,150,300,300]);
        mainAction('remove','1');check([0,0,0,150,150,150]);
        mainAction('remove','0');check([0,0,0,0,0,0]);
        setGroups([{gap:0,seq:[[0,'KP',17],[80,'KR',17]]}]);
        check([80,80,80,80,80,80]);
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_waits_in_split_steps_and_shared_routes(self):
        self.editor("""
        const assert=require('node:assert/strict');
        p=legacyRaid('curse');part=0;db={projects:[p]};
        draw=save=close=toast=()=>{};
        const s=p.parts[0];
        s.moves=[[0,'KP',17],[300,'KR',17],[330,'KP',32],[430,'KR',32]];
        s.cuts=[100,200];
        s.zonePoints=[50,100,150,200,430];
        s.waitRules=[[1,4],[1,0],[2,2],[2,0],[3,0]];
        validate(prepareProject(p));
        mainAction('remove','1');
        assert.deepEqual(p.parts[0].zonePoints,[50,100,100,100,330]);
        assert.deepEqual(p.parts[0].waitRules,s.waitRules);
        mainAction('remove','0');
        assert.deepEqual(p.parts[0].zonePoints,[0,0,0,0,230]);
        for(const section of playbackPlan(p).slice(0,3)){
            assert.deepEqual(section.waitRules,s.waitRules);
            assert.deepEqual(section.points.slice(0,4),[0,0,0,0]);
        }
        mainAction('undo');mainAction('undo');
        const rows=activeRows();
        rows[0].seq.at(-1)[0]=200;
        setGroups(rows);
        assert.deepEqual(p.parts[0].zonePoints,[100,200,250,300,530]);
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the editor')
    def test_new_stops_stack_at_end_without_splitting_or_adding_time(self):
        self.editor("""
        const assert=require('node:assert/strict');
        const q=legacyRaid('curse'),s=q.parts[0];
        s.moves=[[0,'KP',17],[800000,'KR',17]];delete s.cuts;delete s.zonePoints;delete s.waitRules;
        validate(prepareProject(q));
        for(const part of playbackPlan(q).slice(0,3)){
          assert.deepEqual(part.points,[800000,800000,800000]);
          assert.deepEqual(part.waitRules,[[1,0],[2,0],[3,0]]);
          assert.equal(part.duration,800000)
        }
        p=q;part=0;commit=fn=>{fn(q);validate(prepareProject(q))};jumpStop=()=>{};
        moveStop(0,200000);moveStop(1,600000);moveStop(-1,300000,[2,4]);
        for(const part of playbackPlan(q).slice(0,3)){
          assert.deepEqual(part.points,[200000,300000,600000,800000]);
          assert.deepEqual(part.waitRules,[[1,0],[2,4],[2,0],[3,0]]);
        }
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the embedded raid editor')
    def test_project_to_playback(self):
        self.editor("""
        const assert=require('node:assert/strict');
        const q=prepareProject(fixture('holiday'));
        assert.deepEqual(editorParts(q),[0,1,2]);
        const s=q.parts[0];
        s.moves=[[2000000,'KP',17],[3000000,'KR',17],
                 [6000000,'KP',32],[7000000,'KR',32],
                 [9000000,'KP',30],[10000000,'KR',30]];
        s.zonePoints=[5000000];
        s.pointRules={'5000000':[2,4]};
        s.wait=3000000;
        s.tail=7000000;
        s.cuts=[2500000];
        q.parts[2].tail=9000000;
        q.parts[3].moves=q.parts[4].moves=copy(s.moves);
        const original=JSON.stringify(q);
        const plan=playbackPlan(q);
        assert.equal(JSON.stringify(q),original);
        assert.deepEqual(plan[0].events.map(e=>e[0]),[0,1000000,1000000,2000000,2100000,3100000]);
        assert.equal(plan[0].duration,3100000);
        assert.deepEqual(plan[0].points,[1000000,...Array(4).fill(3100000)]);
        assert.deepEqual(plan[0].waitRules,[[2,4],[1,0],[2,0],[3,0],[4,0]]);
        assert.ok(plan[0].finalClear && plan[0].cards);
        assert.ok(plan[2].bossClear && !plan[2].duration);
        assert.deepEqual(plan[3].events,legacy.curse.parts[4].moves);
        assert.ok(plan[4].visualEnding && !plan[4].events.length);
        q.stepGap=250000;
        assert.equal(playbackPlan(q)[0].duration,3250000);
        q.stepGap=null;
        assert.deepEqual(playbackPlan(q)[0].events,s.moves);
        assert.deepEqual(playbackPlan(q)[0].points,[5000000,...Array(4).fill(10000000)]);
        const c=legacyRaid('curse');
        assert.deepEqual(editorParts(c),[0,3]);
        assert.deepEqual(playbackPlan(c)[0].waitRules,[[1,0],[2,0],[3,0]]);
        delete c.parts[0].waitRules;c.parts[0].zonePoints.length=2;c.zoneLimits=[1,3];
        for(const route of playbackPlan(c).slice(0,3)){
          assert.ok(route.stageStops && route.cards);
          assert.deepEqual(route.waitRules,[[1,1],[2,3],[1,0],[2,0],[3,0]]);
        }
        const m=macroProject('Macro');
        m.parts=[onePart(s.moves,1234)];
        assert.deepEqual(playbackPlan(m)[0].events,s.moves);
        assert.equal(playbackPlan(m)[0].duration,10001234);
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the embedded raid editor')
    def test_merge_keeps_other_inputs_and_moves_checkpoints(self):
        self.editor("""
        const assert=require('node:assert/strict');
        const q=fixture('holiday'),s=q.parts[1];
        s.moves=[[100,'KP',17],[150,'KP',57],[175,'KR',57],[200,'KR',17],
                 [280,'KP',17],[285,'KP',32],[305,'KR',32],[330,'KR',17],
                 [440,'KP',30],[540,'KR',30]];
        s.zonePoints=[120,360];
        s.pointRules={'120':[5,4],'360':[6,2]};
        s.cuts=[500];
        q.stepGap=300000;
        const before=playbackPlan(q)[1];
        mergeStep(s,1);
        assert.deepEqual(s.moves,[[100,'KP',17],[150,'KP',57],[175,'KR',57],
          [205,'KP',32],[225,'KR',32],[250,'KR',17],[360,'KP',30],[460,'KR',30]]);
        assert.deepEqual(s.zonePoints,[120,280]);
        assert.deepEqual(s.pointRules,{'120':[5,4],'280':[6,2]});
        assert.deepEqual(s.cuts,[420]);
        assert.equal(before.duration-playbackPlan(q)[1].duration,300000);
        assert.equal(playbackPlan(q)[1].points[1],150);
        assert.equal(playbackPlan(q)[1].points[0],20);
        const snapshot=JSON.stringify(s);
        assert.throws(()=>mergeStep(s,1));
        assert.equal(JSON.stringify(s),snapshot);
        const joinedMacro=onePart([[20,'KP',32],[25,'KR',32],[25,'KP',32],[55,'KR',32]],50);
        mergeStep(joinedMacro,1);
        assert.deepEqual(joinedMacro.moves,[[20,'KP',32],[55,'KR',32]]);
        assert.equal(joinedMacro.tail,50);
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the embedded raid editor')
    def test_rejoin_scissor_cuts_and_protect_separators(self):
        self.editor("""
        const assert=require('node:assert/strict');
        const keys=onePart([[0,'KP',17],[10,'KR',17],[18,'KP',17],[45,'KR',17]],0);
        for(const t of [10,14,18]){
          keys.zonePoints=[t];
          assert.throws(()=>mergeStep(keys,1));
        }
        const drag=onePart([[0,'P','abs',5,9,'Left'],[20,'M','abs',6,10],
          [90,'R','abs',8,14,'Left']],11);
        const original=copy(drag);
        drag.cuts=[25,60];
        mergeStep(drag,2);
        assert.deepEqual(drag.cuts,[25]);
        mergeStep(drag,1);
        assert.deepEqual(drag,original);
        const different=onePart([[0,'KP',17],[20,'KR',17],[35,'KP',32],[70,'KR',32]],0);
        assert.throws(()=>mergeStep(different,1));
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the embedded raid editor')
    def test_pulses_fit_inside_original_row_and_keep_checkpoints(self):
        self.editor("""
        const assert=require('node:assert/strict');
        const q=prepareProject(fixture('holiday')), s=q.parts[1];
        s.moves=[[0,'KP',30],[300000,'KR',30],[600000,'KP',17],[850000,'KP',32],
                 [1200000,'KR',17],[1550000,'KR',32]];
        s.zonePoints=[400000];s.pointRules={'400000':[5,0]};
        const before=playbackPlan(q)[1],row=groups(s.moves)[1];
        addToRow(q,1,row,doubleJump(row.seq));
        assert.deepEqual(s.moves.filter(e=>e[2]===57),[[970000,'KP',57],[1030000,'KR',57],
          [1120000,'KP',57],[1180000,'KR',57]]);
        assert.throws(()=>doubleJump(groups(s.moves)[1].seq));
        assert.deepEqual(s.zonePoints,[400000]);
        const after=playbackPlan(q)[1];
        assert.deepEqual({...after,events:after.events.filter(e=>e[2]!==57)},before);
        for(const [key,start,duration] of [[17,1,1],[57,-1,1],[57,1,0],[57,900000,60000],[999,1,2]]){
          assert.throws(()=>addToRow(q,1,row,[{key,start,duration}]));
        }
        assert.throws(()=>doubleJump([[0,'KP',17],[100000,'KR',17]]));
        assert.throws(()=>doubleJump([[0,'KP',30],[500000,'KR',30]]));
        const cut=1050000;
        s.cuts=[cut];
        const tail=stepRows(s.moves,s.cuts).at(-1);
        addToRow(q,1,tail,[{key:30,start:0,duration:20000}]);
        assert.deepEqual(s.cuts,[cut]);
        assert.deepEqual(s.moves.filter(e=>e[2]===30).slice(-2),[[cut,'KP',30],[cut+20000,'KR',30]]);
        assert.equal(groups(s.moves).length,2);
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the embedded raid editor')
    def test_insert_before_or_after_holiday_checkpoint(self):
        self.editor("""
        const assert=require('node:assert/strict');
        const base=fixture('holiday'),s=base.parts[1];
        s.moves=[[0,'KP',17],[300000,'KR',17],[600000,'KP',32],[900000,'KR',32]];
        s.zonePoints=[400000,850000];
        s.pointRules={'400000':[5,4],'850000':[6,0]};
        const take=[[0,'KP',30],[200000,'KR',30]];
        const places=takePositions(base,1);
        assert.deepEqual(places.map(t=>t.n),[0,1,1,2]);
        for(const [index,first] of [[1,700000],[2,400000]]){
          const q=copy(base);
          insertTake(q,1,places[index],take,null,[150000]);
          validate(q);
          const r=q.parts[1],plan=playbackPlan(q)[1];
          assert.equal(r.moves[4][0],900000);
          assert.deepEqual(r.pointRules,{[first]:[5,4],1150000:[6,0]});
          assert.deepEqual(r.zonePoints,index===1?[550000,700000,1150000]:[400000,650000,1150000]);
          assert.equal(plan.events[2][2],30);
          assert.equal(plan.points[index===1?1:0],index===1?600000:300000);
          assert.deepEqual(q.parts[0],base.parts[0]);
        }
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the embedded raid editor')
    def test_insert_inside_split_hold_and_shared_route(self):
        self.editor("""
        const assert=require('node:assert/strict');
        const q=legacyRaid('curse'),s=q.parts[0];
        s.moves=[[0,'KP',17],[400000,'KP',57],[600000,'KR',57],[1000000,'KR',17]];
        s.cuts=[200000,500000,800000];
        s.zonePoints=[300000,700000];
        delete s.waitRules;q.zoneLimits=[3,1];
        prepareProject(q);
        const take=[[0,'KP',32],[100000,'KR',32]];
        insertTake(q,0,takePositions(q,0)[2],take,null,[10000,50000]);
        validate(prepareProject(q));
        assert.deepEqual(s.cuts,[200000,1100000]);
        assert.deepEqual(s.zonePoints,[300000,610000,650000,1000000,1300000,1300000,1300000]);
        assert.deepEqual(s.moves,[[0,'KP',17],[400000,'KP',57],[500000,'KR',17],
            [500000,'KR',57],[600000,'KP',32],[700000,'KR',32],[800000,'KP',17],
            [800000,'KP',57],[900000,'KR',57],[1300000,'KR',17]]);
        const routes=playbackPlan(q).slice(0,3);
        for(const r of routes){
          assert.deepEqual(r.waitRules,[[1,3],[1,1],[1,1],[2,1],[1,0],[2,0],[3,0]]);
          assert.deepEqual(r.events,s.moves);
          assert.deepEqual(r.points,s.zonePoints);
        }
        """)

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the embedded raid editor')
    def test_insert_macro_endpoints_and_window_projection(self):
        self.editor("""
        const assert=require('node:assert/strict');
        const base=macroProject('Macro'),s=base.parts[0];
        s.moves=[[0,'P','abs',10,20,'Left'],[90000,'R','abs',10,20,'Left']];
        s.sourceRect=[10,20,101,201];s.tail=3000000;
        const take=[[0,'P','abs',100,100,'Left'],[90000,'R','abs',200,200,'Left']];
        const slots=takePositions(base,0);
        for(const index of [0,1]){
          const q=copy(base);
          insertTake(q,0,slots[index],take,[0,0,201,201],[],500000);
          validate(q);
          const out=q.parts[0];
          assert.deepEqual(out.sourceRect,s.sourceRect);
          assert.deepEqual(out.moves[2*index].slice(3,5),[60,120]);
          assert.deepEqual(out.moves[2*index+1].slice(3,5),[110,220]);
          assert.equal(out.tail,index?500000:3000000);
          assert.equal(lengthUs(out.moves),280000);
        }
        const boss=fixture('holiday');
        boss.parts[2].moves=copy(s.moves);
        insertTake(boss,2,takePositions(boss,2)[0],[[0,'KP',30],[120000,'KR',30]],null);
        validate(boss);
        assert.equal(boss.parts[2].moves.length,4);
        assert.equal(boss.parts[2].zonePoints,undefined);
        """)


if __name__=='__main__':unittest.main()
