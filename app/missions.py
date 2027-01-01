"""Recorded raids in the daily queue and the final idle destination."""
import re

import diagnostics as diag
from auto_raid import Choice, read_block
from card_session import Stop
from labels import bars, result_bars, matches, retry_button, cooldown_return, title_height, team_panel, team_tab, masks
from tower import TeamSelector, auto_sword, city_button, lines, lobby, locate, region, mount_state, remember_mount
from zones import raid_rooms, read_hud
from victories import Victories


def options(raw):
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError('Invalid daily settings.')
    settings = {}
    for kind in ('holiday', 'regular'):
        row = raw.get(kind, {})
        if not isinstance(row, dict):
            raise ValueError('Invalid daily settings.')
        tier = row.get('tier', 15)
        key = row.get('keyChest', False)
        check = row.get('checkRaidKey', False)
        if (type(tier) is not int or not 1 <= tier <= 50 or
                type(key) is not bool or type(check) is not bool):
            raise ValueError('Invalid daily settings.')
        settings[kind] = dict(tier=tier, keyChest=key, checkRaidKey=check and key)
    return settings


def result_remaining(frame, limit):
    """Only trust a labelled count with the expected denominator on the results panel."""
    label = r'wins\s*left' if limit == 25 else r'small\s*chests\s*left\s*today'
    for level in (160, 140, 180):
        for text, score, _ in lines(frame, region(frame, (.40,.065,.82,.18)), level, normalize=str):
            found = re.search(label+r'\s*(\d+)\s*/\s*'+str(limit)+r'\b', text, re.I)
            if found and score >= 40 and int(found[1]) <= limit:
                return int(found[1])
    return None


def return_button(frame, reason):
    """Locate the red Return aligned with a verified result, including the small banner."""
    retry = retry_button(frame, reason)
    if not retry:
        disabled = cooldown_return(frame, reason)
        return disabled[1:] if disabled else None
    _, rx, ry = retry
    w, h = frame.size
    area = (.01, max(0,ry/h-.061), min(.51,rx/w), min(1,ry/h+.061))
    for x, y, r, b in result_bars(frame, area, .045, .44):
        d = r-x
        if not (y <= ry < b and .85*d < rx-(x+r)/2 < 1.36*d):
            continue
        if (matches(frame, (x+.18*d,y,r-.28*d,b), {'return'}) or
                any(s=='return' and score>35 for s,score,_ in lines(frame,(x,y,r,b),160))):
            return (x+r)//2, (y+b)//2
    return None


def return_lobby(player, reason):
    flow = TeamSelector(player, '')
    def control(image):
        return return_button(image, reason)
    def previous(image):
        return control(image) or ('lobby' if lobby(image) else None)
    image, point = flow.until('Returning to the lobby', previous, retry=flow.close_travel, seconds=18)
    if point == 'lobby':
        return
    flow.click(image, point)
    diag.image_event(image, 'raid.return', point=point, reason=reason)
    def retry(image):
        point = control(image)
        if not point:
            if flow.close_travel(image):
                return True
            # Only the confirmation explicitly about returning to the lobby.
            if not any(locate(image, name, (.21,.21,.79,.60))
                       for name in ('returntolobby','returntolobbyquestion','returntochampioncity')):
                return False
            point = green_action(image, {'return','confirm','yes'})
        return bool(point and flow.click(image, point))
    flow.until('Returning to the lobby', lobby, retry=retry, seconds=140, interval=.55)


MAPS = {'deadmansrun':'desert', 'deadmanrun':'desert', 'anthive':'ants',
        'marines':'marine', 'marineford':'marine', 'fireclan':'ninja', 'cursecity':'curse'}


def map_name(image, right=False):
    # The carousel shows two titles. Only consider the right one. After the
    # click the selected world appears to the left of the tier list.
    from buffs import code
    cx, cy = image.width/2, (image.height+title_height(image))/2
    d = min(image.width/6.74, (image.height-title_height(image))/3.67)
    area = (.47,.46,2.18,.79) if right else (-1.78,.46,-.08,.79)
    for level in (155, 175, 135):
        for text, score, _ in read_block(image,cx,cy,d,area,level):
            if code(text) in MAPS:
                return MAPS[code(text)]
        box = (.51,.60,.82,.755) if right else (.2,.60,.49,.755)
        for text, score, _ in lines(image,region(image,box),level):
            if text in MAPS:
                return MAPS[text]
    return None


def exact_tier(flow, image, panel, goal):
    """A clipped tier may require several scrolls. Never substitute another tier."""
    for attempt in range(24):
        if panel.remaining == 0:
            return image, panel
        if panel.selected == goal and panel.select:
            image, fresh = flow.until('Reading raid tiers', flow.panel)
            if fresh.selected == goal and fresh.select:
                return image, fresh
            panel = fresh
            continue
        if goal in panel.rows:
            flow.click(image, panel.rows[goal])
        else:
            # Keep one selected row visible for the next measurement.
            direction = 1 if goal > max(panel.rows) else -1
            near = panel.selected + direction if panel.selected else None
            if near in panel.rows:
                flow.click(image, panel.rows[near])
            else:
                flow.player.checkpoint()
                flow.player.screen.scroll_at(flow.player.rect, panel.scroll, 2*direction)
        flow.wait(.55)
        image, panel = flow.until('Reading raid tiers', flow.panel)
    raise Stop(f'Tier {goal} unavailable.')


def green_action(frame, labels):
    for x,y,r,b in bars(frame, 'bright_green', (.16,.42,.91,.98), .042, .42):
        d=r-x
        for pad in (.13,.22,.04):
            if matches(frame,(x+pad*d,y,r-pad*d,b+.02*d),labels):
                return (x+r)//2,(y+b)//2
    return None


def enter(flow, image, panel, theme):
    flow.click(image, panel.select)
    target=raid_rooms(theme)
    streak=0
    def arrived(frame):
        nonlocal streak
        hud=read_hud(frame,allow_partial=True)
        live=hud and hud[:2]==(1,target) and hud[2] is not None and hud[2]>0
        streak=streak+1 if live else 0
        return streak>=2
    def advance(frame):
        if streak:return False
        current=flow.panel(frame)
        if current:
            if current.remaining==0 or current.selected!=panel.selected:
                raise Stop('Raid selection changed.')
            point=current.select
        else:
            point=green_action(frame,{'start','startraid','play','enterraid','createraid'})
        if point:
            diag.image_event(frame,'cycle.enter',point=point,theme=theme)
            return flow.click(frame, point)
        return False
    flow.until('Waiting for room 1', arrived, retry=advance, seconds=120, interval=.4)


def run_raid(flow, task):
    """Run the regular ACX player on this queue's capture and stop/pause controls."""
    p=flow.player
    settings=p.daily_options[task]
    regular=Victories(p.victories_path,theme='desert') if task=='regular' else None
    exhausted=regular is not None and regular.regular_done
    if exhausted:
        p.show('Regular raids · daily limit reached.')
        diag.event('cycle.limit',task=task,count=regular.status()[0])
    if getattr(flow,'resume_menu',False) is True:
        # The menu was already open, so re-read it before selecting a tier.
        frame,menu=flow.until('Reading raid tiers',flow.read_menu)
        if exhausted:
            flow.leave_empty(frame,menu,local_limit=True)
            return
    elif exhausted:
        return
    else:
        flow.travel()
        # XP or a Tower team may be equipped at the start of the queue.
        picker=TeamSelector(p,p.team_names['raid'])
        picker.open_picker(flow.prompt)
        picker.verify_team()
        frame,menu=flow.open_menu(flow.read_menu)
    if menu.remaining==0:
        if regular:regular.observe_remaining(0)
        flow.leave_empty(frame,menu)
        return
    theme='holiday' if flow.holiday else None
    if isinstance(menu, Choice):
        theme=map_name(frame,right=True)
        def right(image):
            current=flow.read_menu(image)
            return current.point if isinstance(current,Choice) and current.remaining else None
        flow.click(frame,menu.point)
        frame,menu=flow.until('Reading raid tiers',flow.panel,retry=flow.retry_click(right))
    frame, panel=exact_tier(flow,frame,menu,settings['tier'])
    if panel.remaining==0:
        if regular:regular.observe_remaining(0)
        flow.leave_empty(frame,panel)
        return
    if not flow.holiday:
        selected=map_name(frame)
        if theme and selected and theme!=selected:
            raise Stop('The featured raid changed.')
        theme=selected or theme
    if not theme or theme not in p.daily_routes:
        raise Stop('Missing route for the selected raid.')
    child=route_player(p,task,theme)
    wins=child.raid.victories
    wins.observe_remaining(panel.remaining if panel.remaining is not None else menu.remaining)
    diag.event('cycle.raid',task=task,theme=theme,remaining=panel.remaining,**settings)
    if p.queue_progress:p.queue_progress.save(p.queue_progress.index,theme=theme)
    enter(flow,frame,panel,theme)
    wins.new_raid()
    play_route(p,child)


def route_player(p,task,theme):
    from playback import Playback
    settings=p.daily_options[task]
    msg=dict(token=p.token,mode='holiday',theme=theme,parts=p.daily_routes[theme],
             structured=True,guard=True,loop=True,teams=p.team_names,
             keyChest=settings['keyChest'],checkRaidKey=settings['checkRaidKey'])
    child=Playback(msg,p.send,p.window,victories_path=p.victories_path)
    if not child.raid or not child.parts[-1].get('visualEnding'):
        raise Stop('Incomplete daily raid.')
    return child


def play_route(p,child,*,resume=False):
    from recovery import Returned
    child.screen,child.rect=p.screen,p.rect
    child.stop,child.paused,child.skip_zone=p.stop,p.paused,p.skip_zone
    child.held=p.held
    child.started=True
    child.task_progress=p.task_progress
    try:
        if resume:child.restore_stage()
        child.screen.observer=child.raid.observe
        child.play()
    except Returned:
        pass
    finally:
        child.release()
        child.raid.finish_scan(wait=True,discard=True)
        child.end_zones()
        child.screen.observer=None
        p.delay+=child.delay
        p.skip_zone.clear()


def last_world(frame):
    """The last unlocked row on the left, after scrolling to the bottom."""
    choices=[]
    for level in (165,140,185):
        for word,score,(x,y) in lines(frame,region(frame,(.075,.15,.265,.995)),level):
            if (score<40 or len(word)<5 or word in
                    ('championcity','homebase','comingsoon','locked','travel','unlock')):
                continue
            if not (.085*frame.width<x<.24*frame.width):
                continue
            # A green completion bar or check on this row indicates travel is unlocked.
            u=min(frame.width/1853,(frame.height-title_height(frame))/1010)
            tile=frame.crop((round(.085*frame.width),y+round(10*u),
                             round(.262*frame.width),y+round(50*u)))
            if masks(tile,'green').histogram()[255] > 45*u*u:
                choices.append((x,y))
        if choices:
            return max(choices,key=lambda p:p[1])
    return None


def travel_button(frame):
    for label in ('travel','return'):
        hit=locate(frame,label,(.35,.61,.8,.93),(155,185,130))
        if hit:return hit


def park(player):
    flow=TeamSelector(player,'XP Genious')
    flow.until('Waiting for the lobby',lobby,retry=flow.close_travel,seconds=75)
    flow.open_picker(lobby)
    flow.verify_team()
    flow.until('Closing Teams',lambda im:not team_panel(im) and not team_tab(im) and lobby(im))
    flow.before_travel()
    flow.hold(50)
    flow.until('Finding the last world',city_button,retry=flow.retry_key(lobby,50))
    player.checkpoint()
    player.screen.scroll_at(player.rect,(.145,.55),18)
    flow.wait(.8)
    image,world=flow.until('Finding the last world',last_world)
    flow.click(image,world)
    image,point=flow.until('Travelling to the last world',travel_button,
                           retry=flow.retry_click(last_world))
    flow.click(image,point)
    flow.until('Travelling to the last world',lobby,retry=flow.retry_click(travel_button),
               seconds=100,interval=.55)
    flow.wait(10)
    arrived,_=flow.until('Waiting for the lobby',lobby,seconds=85)
    if getattr(player,'return_after_raid',False) is True:return
    # T toggles Auto. Preserve it when it is already enabled.
    if auto_sword(arrived)!='on':flow.hold(20)
    if mount_state(arrived) != 'on':
        flow.hold(34)  # G
        remember_mount(player)
    flow.hold(57,5)  # Space
    # Keep W pressed for the whole run, releasing D after the diagonal.
    player.checkpoint()
    try:
        player.button(17,True)  # W
        player.button(32,True)  # D
        flow.wait(15)
        player.button(32,False)
        flow.wait(3)
    finally:
        player.release()
    diag.event('cycle.parked')


def live_map(frame):
    """Use only the result card or title. Side quests can name unrelated maps."""
    for area in ((.17,.30,.53,.42), (.28,.025,.72,.125)):
        for text, score, _ in lines(frame, region(frame,area), 155):
            if score < 40:
                continue
            name=re.sub(r'tier\d*$', '', text)
            if name in ('holiday','holidayvillage','holidayraid'):
                return 'holiday'
            if name in MAPS:
                return MAPS[name]


def resume_screen(frame, progress):
    """Resolve the running activity before attempting any lobby shortcut."""
    from buffs import bounds, transition
    from labels import confirm_retry
    from recovery import RaidRecovery
    from tower import tower_result, in_arena, entry_menu

    hud=read_hud(frame,allow_partial=True)
    if hud and hud[1] in (9,5):
        return 'route','holiday'
    if hud and hud[1] in (7,3):
        return 'route','regular'
    if RaidRecovery.result_at(frame) or confirm_retry(frame):
        return 'route',live_map(frame) or 'unknown'
    if tower_result(frame) or in_arena(frame):
        return 'tower_live',None
    if entry_menu(frame):
        return 'tower_menu',None
    from auto_raid import raid_choice, tier_panel
    for task in ('holiday','regular'):
        if tier_panel(frame,task=='holiday',allow_unselected=True):
            return 'raid_menu',task
    if raid_choice(frame):
        return 'raid_menu','regular'
    if (hud and hud[1] in (1,4) or bounds(frame,3) or transition(frame,'Fight Boss')):
        return 'route',live_map(frame) or 'unknown'
    return None


def resolve_route(progress, detected):
    """An unambiguous room count takes priority over an old queue position."""
    player=progress.player
    routes=player.daily_routes
    saved=progress.theme
    hint=player.route_hint
    if detected=='unknown':
        if saved:
            detected=saved
        elif progress.index<len(progress.tasks) and progress.tasks[progress.index] in ('holiday','regular'):
            detected=progress.tasks[progress.index]
        else:
            detected=hint
    if detected=='regular':
        candidates=[t for t in routes if t!='holiday']
        detected=next((t for t in (saved,hint) if t in candidates),None)
        if not detected and len(candidates)==1:
            detected=candidates[0]
    if detected not in routes:
        raise Stop('Could not identify the active raid. No route started.')
    task='holiday' if detected=='holiday' else 'regular'
    index=progress.locate((task,))
    if index is None:
        raise Stop('A different raid is already in progress.')
    return index,detected
