"""Offline victory panel, team selection and retry regression tests."""
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image,ImageDraw,ImageFilter

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import labels
import recovery
from recovery import RaidRecovery


def word(im,name,cx,cy,height):
    ratio,signature=labels.bank()[name]
    mask=Image.frombytes('L',(60,14),bytes(255*int(bit) for bit in f'{signature:0840b}'))
    mask=mask.resize((round(height*ratio),height))
    im.paste('white',(cx-mask.width//2,cy-height//2,cx-mask.width//2+mask.width,
                      cy-height//2+height),mask)


def panel():
    """Only the relevant controls, drawn from the English label signatures."""
    im=Image.new('RGB',(1720,910),'#152034')
    draw=ImageDraw.Draw(im)
    draw.rectangle((289,710,583,757),fill='#fd1229')
    draw.rectangle((610,710,902,757),fill='#fed61f')
    draw.rectangle((930,710,1400,757),fill='#53ff20')
    word(im,'raidcompleted_panel0',415,101,32)
    word(im,'retry_panel0',737,736,24)
    return im


def teams_menu(slots=None,*,title=True,cross=True,numbers=5):
    """Variable-height Teams menu over a still-readable Champions tab."""
    im=Image.new('RGB',(1920,1009),'#152034')
    draw=ImageDraw.Draw(im)
    draw.rectangle((223,899,392,936),fill='#1374d7')
    word(im,'teamstab',326,918,16)
    if slots is None:return im,[]
    cy=round(241+(4-len(slots))*27.5)
    draw.rectangle((690,cy+4,1230,1008-cy),outline=(4,105,154),width=4)
    if cross:
        draw.ellipse((1190,cy-26,1238,cy+26),fill=(234,20,74))
        draw.line((1204,cy-9,1223,cy+9),'white',width=6)
        draw.line((1204,cy+9,1223,cy-9),'white',width=6)
    if title:word(im,'teams',960,cy-15,21)
    centres=[]
    top=cy+31
    for i in range(1,6):
        height=111 if i in slots else 56
        y=top+height//2
        centres.append(y)
        top+=height
        if i<=numbers:draw.rectangle((728,y-7,735,y+7),fill=(135,182,240))
        if i in slots:
            draw.rectangle((758,y-18,1128,y+18),fill='#b42ed6')
            draw.ellipse((1168,y-15,1200,y+15),outline=(99,140,172),width=4)
    return im,centres


class Results(unittest.TestCase):
    def test_dismiss_reward_on_colourful_background_requires_prompt(self):
        for w,h in ((1292,678),(800,637),(2401,1341)):
            im=Image.new('RGB',(w,h),'#173aff')
            with patch.multiple(labels,team_panel=lambda _:None,team_tab=lambda _:None,
                    timeout_choice=lambda _:None,confirm_retry=lambda _:None,
                    result_choice=lambda *_:None,title_height=lambda _:0), \
                    patch('inventory.panel',return_value=None), \
                    patch('zones.read_hud',return_value=(1,1,0)):
                with patch.object(labels,'reward_prompt',return_value=False):
                    self.assertIsNone(labels.reward_space(im))
                with patch.object(labels,'reward_prompt',return_value=True):
                    self.assertEqual(labels.reward_space(im),('Reward',round(.31*w),round(.53*h)))
                    for name in ('team_panel','team_tab','confirm_retry','timeout_choice'):
                        with patch.object(labels,name,return_value=True):
                            self.assertIsNone(labels.reward_space(im))
                    with patch('inventory.panel',return_value=True):
                        self.assertIsNone(labels.reward_space(im))
                    with patch('zones.read_hud',return_value=(1,1,2)):
                        self.assertIsNone(labels.reward_space(im))

    def test_hovered_timeout_button_keeps_its_centre(self):
        # Only the button scales. The heading and panel do not move.
        def loss(zoom,heading=True,button=True):
            im=Image.new('RGB',(945,637),'#132433')
            d=ImageDraw.Draw(im)
            d.rectangle((160,476,467,501),fill='#fd1229')
            w,h=round(153*zoom),round(12*zoom)
            d.rectangle((635-w,488-h,635+w,488+h),fill='#ffc200')
            if heading:word(im,'outoftime',218,133,14)
            if button:word(im,'retry',round(635-10*zoom),489,round(16*zoom))
            return im
        for size in [(945,637),(800,539),(1890,1274)]:
            target=labels.timeout_choice(loss(1).resize(size))
            self.assertIsNotNone(target)
            self.assertAlmostEqual(target[1],size[0]*635.5/945,delta=2)
            for zoom in (1.04,1.10,1.15):
                im=loss(zoom).resize(size)
                self.assertEqual(labels.timeout_choice(im),target)
                self.assertIsNone(labels.retry_button(im,'completed'))
        self.assertIsNone(labels.timeout_choice(loss(1.10,heading=False)))
        self.assertIsNone(labels.timeout_choice(loss(1.10,button=False)))

    def test_unfamiliar_defeat_needs_red_panel_and_both_labels(self):
        # Use the measured Fire Clan control positions, with a different
        # title. Stub only the Return OCR. Retry is read from pixels.
        def loss(colour='#ef1032',heading=True,retry=True,bar=True):
            im=Image.new('RGB',(1853,1048),'#101933')
            d=ImageDraw.Draw(im)
            d.rectangle((224,111,817,197),fill=colour)
            if heading:d.rectangle((350,138,507,154),fill='white')
            if bar:d.rectangle((333,806,916,856),fill='#ed1436')
            d.rectangle((944,806,1527,856),fill='#ffc200')
            if retry:word(im,'retry',1204,831,30)
            return im
        original=labels.matches
        def read(frame,box,names,*args,**kwargs):
            if names=={'return'}:return 'return' if box[0]<602<box[2] else None
            return original(frame,box,names,*args,**kwargs)
        with patch.object(labels,'matches',read):
            self.assertEqual(labels.timeout_choice(loss()),('Retry',1236,832))
            for variant in (loss('#13da29'),loss(heading=False),loss(retry=False),loss(bar=False),panel()):
                self.assertIsNone(labels.timeout_choice(variant))
        self.assertIsNone(labels.timeout_choice(loss()))
        self.assertIsNone(labels.defeat_panel(panel()))

    def test_retry_is_separate_from_lime_even_on_a_wide_client(self):
        for lime in [(175,254,32),(220,230,30)]:
            im=Image.new('RGB',(2401,1341),'#132433')
            draw=ImageDraw.Draw(im)
            draw.rectangle((744,293,1011,335),fill='#fd1229')
            draw.rectangle((1039,293,1306,335),fill='#ffc200')
            draw.rectangle((1329,292,1650,335),fill='#35ff18')
            draw.rectangle((1329,292,1650,308),fill=lime)
            word(im,'raidcompleted',1201,197,31)
            self.assertTrue(labels.banner_hint(im))
            self.assertIsNone(labels.retry_button(im,'completed'))
            word(im,'retry_banner0',1155,314,22)
            for w,h in [(2401,1341),(1633,1106),(3440,1351),(800,637)]:
                scale=min(w/im.width,h/im.height)
                canvas=Image.new('RGB',(w,h),'#132433')
                scaled=im.resize((round(im.width*scale),round(im.height*scale)))
                left=(w-scaled.width)//2
                canvas.paste(scaled,(left,0))
                name,x,y=labels.retry_button(canvas,'completed')
                self.assertEqual(name,'Retry')
                self.assertTrue(1039*scale+left<x<1307*scale+left)
                self.assertTrue(293*scale<y<336*scale)
                self.assertIsNone(labels.timeout_choice(canvas))
            for zoom in (1.04,1.08,1.15):
                hovered=im.copy()
                w,h=round(268*zoom),round(43*zoom)
                hovered.paste(im.crop((1039,293,1307,336)).resize((w,h)),(1173-w//2,314-h//2))
                self.assertEqual(labels.retry_button(hovered,'completed'),('Retry',1173,314))
            # The neighbouring controls alone are a veto, not a clickable result.
            draw.rectangle((1039,293,1306,335),fill='black')
            self.assertTrue(labels.banner_hint(im))
            self.assertIsNone(labels.retry_button(im,'completed'))

    def test_top_banner_not_clipped(self):
        im=Image.new('RGB',(927,1048),'#132433')
        ImageDraw.Draw(im).rectangle((412,152,515,170),fill='#ffc200')
        word(im,'raidcompleted',464,115,13)
        word(im,'retry_banner0',456,161,9)
        self.assertEqual(labels.retry_button(im,'completed'),('Retry',464,161))
        self.assertIsNone(labels.result_choice(im,'completed'))
        self.assertIsNone(labels.timeout_choice(im))

    def test_small_retry_banner_requires_both_labels(self):
        def banner(width,heading='raidcompleted',button='retry_banner0'):
            frame=Image.new('RGB',(945,637),'#112233')
            draw=ImageDraw.Draw(frame)
            x,y=472,172
            u=width/104
            h=round(19*u)
            draw.rectangle((x-width//2,y-h//2,x+width//2,y+(h-1)//2),fill='#ffc200')
            if heading:word(frame,heading,x,round(y-46*u),round(12*u))
            if button:word(frame,button,round(x-7.5*u),y,round(8.7*u))
            # Neighbouring bright HUD text can contaminate the original title box.
            draw.rectangle((x+round(80*u),round(y-37*u),x+round(84*u),round(y-31*u)),fill='#cbd7d1')
            return frame.filter(ImageFilter.GaussianBlur(.35))
        with patch.object(labels,'_text',return_value=('',0)):
            for width in (50,62,70,80,96):
                im=banner(width)
                hit=labels.retry_button(im,'completed')
                self.assertIsNotNone(hit,width)
                self.assertLess(abs(hit[1]-472),width/2)
                self.assertAlmostEqual(hit[2],172,delta=1)
                self.assertIsNone(labels.timeout_choice(im))
            for bad in [banner(70,None),banner(70,button=None),banner(70,'outoftime'),
                        banner(70,button='teams'),banner(70,button='nextstage')]:
                self.assertIsNone(labels.retry_button(bad,'completed'))
            self.resume(banner(70),small=True)

    def test_result_panel_offset_in_window(self):
        # The left control can be a few percent nearer the window centre.
        # The heading must still be found relative to the measured bar.
        for shift in (-28,16,30):
            image=Image.new('RGB',(1853,1048),'#102033')
            image.paste(panel(),(67+shift,86))
            hit=labels.retry_button(image,'completed')
            self.assertIsNotNone(hit)
            self.assertAlmostEqual(hit[1],67+shift+756,delta=2)
            self.assertAlmostEqual(hit[2],820,delta=2)
            self.assertIsNone(labels.timeout_choice(image))
            self.assertIsNone(labels.dismiss_results(image,'completed'))
            self.resume(image)

    def test_red_scenery_touching_return_does_not_hide_retry(self):
        for red in ('#a12837','#ea1234'):
            im=panel()
            # A continuous red strip spills into the background. The old
            # row scan joined it to Return and discarded the whole panel.
            ImageDraw.Draw(im).rectangle((63,600,288,860),fill=red)
            self.assertFalse(labels.bars(im,'red',(.035,.52,.45,.98),.06,.31))
            for w in (1720,945):
                frame=im.resize((w,round(910*w/1720)))
                hit=labels.retry_button(frame,'completed')
                self.assertIsNotNone(hit,(w,red))
                self.assertAlmostEqual(hit[1],756*w/1720,delta=2)
                self.assertAlmostEqual(hit[2],734*w/1720,delta=2)
                self.assertIsNone(labels.timeout_choice(frame))
            for box in ((745,712,820,754),(220,52,608,122),(289,710,583,757),
                        (930,710,1400,757)):
                blocked=im.copy()
                ImageDraw.Draw(blocked).rectangle(box,fill='#142031')
                self.assertIsNone(labels.retry_button(blocked,'completed'),(red,box))

    def test_only_middle_button(self):
        image=panel()
        for size in [(1720,910),(860,455)]:
            im=image.resize(size)
            name,x,y=labels.retry_button(im,'completed')
            self.assertEqual(name,'Retry')
            self.assertTrue(.36*im.width<x<.52*im.width and .78*im.height<y<.83*im.height)
            self.assertIsNone(labels.timeout_choice(im))
            self.assertIsNone(labels.dismiss_results(im,'completed'))
            self.assertIsNone(labels.key_results_close(im))
            self.assertEqual(labels.reward_space(im),('Reward',im.width//2,im.height//2))
        for box in [(270,69,559,130),(680,716,801,753),(926,700,1404,761)]:
            missing=image.copy()
            missing.paste('black',box)
            self.assertIsNone(labels.retry_button(missing,'completed'))

    def test_resume_victory_over_champions(self):
        self.resume(panel())

    def test_retry_teams_if_tab_still_visible(self):
        self.resume(panel(),miss_first=True)

    def test_teams_detects_variable_row_heights_and_blocks_background_tab(self):
        champions,_=teams_menu()
        self.assertEqual(labels.team_tab(champions,retry=True),('Teams',301,918))
        self.assertEqual(labels.team_tab(champions),('Teams',325,918))
        for slots in [(),(3,),(1,3),(1,2,3),(1,2,4,5),(1,2,3,4,5)]:
            panel,ys=teams_menu(slots)
            for size in [(1920,1009),(960,505)]:
                with self.subTest(slots=slots,size=size):
                    im=panel.resize(size)
                    self.assertTrue(labels.team_panel(im))
                    self.assertIsNone(labels.team_tab(im,retry=True))
                    for i,y in enumerate(ys,1):
                        hit=labels.team_control(im,i)
                        if i not in slots:
                            self.assertIsNone(hit)
                            continue
                        self.assertEqual(hit[0],'Equip')
                        self.assertAlmostEqual(hit[1],1184*size[0]/1920,delta=2)
                        self.assertAlmostEqual(hit[2],y*size[1]/1009,delta=2)

    def test_covered_title_needs_cross_and_complete_number_column(self):
        for cross,numbers in [(True,5),(True,4),(False,5)]:
            im,_=teams_menu((1,3),title=False,cross=cross,numbers=numbers)
            self.assertIsNone(labels.team_tab(im,retry=True))
            self.assertEqual(bool(labels.team_control(im,3)),cross and numbers==5)

    def test_team_row_must_have_all_five_positions(self):
        image=Image.new('RGB',(440,440),'black')
        positions=[92,150,210,270,330]
        for y in positions:
            ImageDraw.Draw(image).rectangle((48,y-5,52,y+5),fill=(65,116,132))
        self.assertEqual(labels._team_rows(image,(220,220,200)),positions)
        ImageDraw.Draw(image).rectangle((48,260,52,280),fill='black')
        self.assertIsNone(labels._team_rows(image,(220,220,200)))

    def test_obscured_picker_never_toggles_teams_again(self):
        self.resume(panel(),unreadable=True)

    def resume(self,image,small=False,miss_first=False,unreadable=False):
        now=0.
        state='results'
        slot=4
        actions=[]
        def wait(seconds):
            nonlocal now
            now+=seconds
            self.assertLess(now,25)
        def frame(rect):
            if state=='results':return image
            return SimpleNamespace(kind=state,size=image.size)
        def button(key,down):
            nonlocal state
            self.assertEqual(key,46)
            if down:
                actions.append('C')
                state={'results':'champions','champions':'results'}[state]
        def click(rect,size,pt,allowed):
            nonlocal state,slot
            self.assertTrue(allowed())
            if state=='results' and pt==(image.width//2,image.height//2):
                actions.append('reward')
            elif state=='results':
                self.assertEqual(slot,1)
                self.assertEqual(pt,labels.retry_button(image,'completed')[1:])
                actions.append('Retry')
                state='confirm'
            elif state=='champions':
                self.assertEqual(pt,(60 if 'Teams' in actions else 20,32))
                actions.append('Teams')
                if not miss_first or actions.count('Teams')>1:state='picker'
            elif state=='picker' and slot==4:
                actions.append('equip')
                slot=1
            elif state=='picker':
                actions.append('close picker')
                state='champions'
            elif state=='confirm':
                actions.append('Retry Raid')
                state='loaded'
            else:self.fail(state)
            return True
        def row(im,n):
            if state=='picker':
                if unreadable:return None
                if n=='close':return ('Close',30,20)
                return ('Equipped' if n==slot else 'Equip',22,20)
        def result(im,reason):
            if im is image:return labels.retry_button(im,reason)
        stop=threading.Event()
        stop.wait=wait
        p=SimpleNamespace(loop=True,stop=stop,delay=0,paused=threading.Event(),rect=None,
            held=[],button=button,show=lambda *_:None,checkpoint=lambda:None,
            wait_until=lambda until:wait(until-now),screen=SimpleNamespace(frame=frame,click=click))
        raid=RaidRecovery(p,True)
        raid.configure(1,4,True)
        with patch.multiple(recovery,raid_tiers=lambda im:set(),time=SimpleNamespace(monotonic=lambda:now),
                team_tab=lambda im,*,retry=False:('Teams',60 if retry else 20,32) if state=='champions' or (unreadable and state=='picker') else None,
                team_panel=lambda im:state=='picker',team_control=row,
                retry_button=result,result_choice=(lambda im,why:None) if small else result,
                reward_prompt=lambda im:False,timeout_choice=lambda im:None,
                confirm_retry=lambda im:('Confirm',18,18) if state=='confirm' else None,
                read_hud=lambda im,**kw:(1,3,7) if state=='loaded' else None):
            self.assertEqual(raid.result_at(image)[0],'completed')
            if small:
                # The reward has already been dismissed on the compact banner.
                raid.slot=4
                raid.restore_pending=True
            if unreadable:
                with self.assertRaises(recovery.Stop):raid.restart('completed',initial=True)
                self.assertEqual(actions,['reward','C','Teams'])
                return
            raid.restart('completed',initial=not small)
        self.assertEqual(actions,([] if small else ['reward'])+['C']+['Teams']*(1+int(miss_first))+['equip','close picker','C','Retry','Retry Raid'])
        self.assertEqual(state,'loaded')
        self.assertEqual(raid.slot,1)
        self.assertFalse(raid.restore_pending)
        self.assertEqual(raid.victories.status()[0],1)
