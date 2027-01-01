"""Read the English Tower menus and run the first daily mission from the lobby."""
import re
from pathlib import Path
import time
import unicodedata

from PIL import Image, ImageChops, ImageOps

import diagnostics as diag
from buffs import code, read_words, spans
from card_session import FocusLost, Stop, click_allowed
from labels import bars, masks, matches, red_cross, team_control, team_panel, team_tab, title_height, _panel_edges


def region(frame, area):
    """Use client fractions, excluding the Linux title bar."""
    w, h = frame.size
    top = title_height(frame)
    left, y, right, bottom = area
    return round(left*w), round(top+y*(h-top)), round(right*w), round(top+bottom*(h-top))


def lines(frame, box, level, *, normalize=code):
    left, top, right, bottom = map(round, box)
    rgb = frame.crop((left, top, right, bottom))
    scale = min(4, max(1, 1840 / min(frame.width, frame.height*1.78)))
    if scale > 1:
        rgb = rgb.resize((round(rgb.width*scale), round(rgb.height*scale)), Image.Resampling.BICUBIC)
    r, g, b = rgb.split()
    ink = ImageChops.darker(r, ImageChops.darker(g, b)).point(
        [0 if i >= level else 255 for i in range(256)])
    for text, confidence, (x, y) in read_words(ink, 11):
        yield normalize(text), confidence, (left+round(x/scale), top+round(y/scale))


def locate(frame, name, area, levels=(165, 135)):
    box = region(frame, area)
    for level in levels:
        for label, score, point in lines(frame, box, level):
            if label == name and score >= 35:
                return point
    return None


def lobby(frame):
    # The in-world travel shortcut is paired with Summon. The travel menu
    # itself also says Travel, but does not show both shortcuts together.
    area = region(frame, (0, .08, .19, .56))
    for level in (185, 155, 130):
        labels = {s for s, _, _ in lines(frame, area, level)}
        if any('travel' in text for text in labels) and any(
                word in text for text in labels for word in ('summon', 'store', 'champions')):
            return True
    return False


def mount_state(frame):
    """The G hint is a veto, never evidence that ACX owns the mount."""
    if not isinstance(frame, Image.Image):
        return None
    w, h = frame.size
    unit = min(w/1.78, h-title_height(frame))
    box = (w-.20*unit, h-.056*unit, w-.058*unit, h-.01*unit)
    for level in (200, 165, 145):
        for label, score, _ in lines(frame, box, level):
            if score >= 45 and label in ('mount', 'dismount'):
                return 'on' if label == 'dismount' else 'off'
    return None


def mount_marker(player):
    """Scope the one outstanding ACX mount toggle to the current Roblox window."""
    path = getattr(player, 'victories_path', None)
    rect = getattr(player, 'rect', None)
    if isinstance(path, (str, Path)) and path and isinstance(rect, (tuple, list)) and rect and rect[0]:
        return Path(path).with_name('afk-mount.txt'), str(rect[0])
    return None, None


def remember_mount(player):
    path, window = mount_marker(player)
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(window, encoding='utf-8')
        tmp.replace(path)
        diag.event('mount.enabled')


def auto_sword(frame):
    """The inactive sword has a grey disc. The active one is white on blue."""
    if not hasattr(frame,'size'):return None
    unit=min(frame.width/1.78,frame.height-title_height(frame))
    if unit<350:return None
    x,y=round(frame.width*.5+.44*unit),round(frame.height-.09*unit)
    states=set()
    for dy in (-.009,0,.009):
        row=y+round(unit*dy)
        left,sword,right=(frame.getpixel((x+round(unit*dx),row))[:3] for dx in (-.016,0,.016))
        if (max(left)<56 and 47<=min(right)<=max(right)<100
                and max(right)-min(right)<25 and 90<=sword[1]<=160
                and 105<=sword[2]<=170 and sword[1]>right[1]+28):
            states.add('off')
        elif (left[2]>left[0]+22 and right[2]>right[0]+60 and
              right[1]>right[0]+55 and min(sword)>138 and sword[2]>200):
            states.add('on')
        else:
            return None
    return states.pop() if len(states)==1 else None


def zero_dps(frame):
    """Read the fixed left-hand damage badge, retaining digits including zero."""
    if not hasattr(frame, 'size'):
        return False
    unit = min(frame.width/1.78, frame.height-title_height(frame))
    if unit < 350:
        return False
    cy = frame.height-.834*unit
    box = (.070*unit, cy-.012*unit, .136*unit, cy+.012*unit)
    tile = frame.crop(tuple(round(v) for v in box)).resize((262,94), Image.Resampling.BICUBIC)
    gray = tile.convert('L')
    for level in (185,160,210):
        words = list(read_words(gray.point([0 if n>level else 255 for n in range(256)]),7))
        if len(words)==1:
            text,score,_ = words[0]
            if score>=55 and re.fullmatch(r'[0O]\s*DPS', text.strip(), re.I):
                return True
    return False


def auto_disabled(frame):
    """During combat also verify the English label before a recovery tap."""
    if auto_sword(frame)!='off':return False
    unit=min(frame.width/1.78,frame.height-title_height(frame))
    x,y=round(frame.width*.5+.44*unit),round(frame.height-.09*unit)
    box=x-round(.055*unit),y+round(.033*unit),x+round(.055*unit),y+round(.067*unit)
    return any(name=='auto' and score>=65 and abs(cx-x)<.012*unit
               for level in (180,155) for name,score,(cx,_) in lines(frame,box,level))


def travel_icon(frame):
    """Use the green planet above Travel. The cursor may obscure part of the name."""
    area = region(frame, (0, .08, .19, .56))
    unit = min(frame.width/1.78,frame.height-title_height(frame))
    for level in (155,185,130):
        rows = list(lines(frame,area,level))
        if not any(t in ('store','quests','champions','items') for t,_,_ in rows):
            continue
        for word,_,(x,y) in rows:
            if 'travel' not in word:
                continue
            # A merged Travel/Summon label still has Store directly below it.
            col = next((sx for name,_,(sx,sy) in rows if name=='store'
                        and .07*unit<sy-y<.14*unit),x)
            centre = col,y-round(.036*unit)
            if not (0<col<.1*frame.width and .15*frame.height<y<.49*frame.height):
                continue
            r=round(.028*unit)
            tile=frame.crop((col-r,centre[1]-r,col+r,centre[1]+r))
            if masks(tile,'green').histogram()[255] > .07*tile.width*tile.height:
                return centre
    return None


def city_button(frame):
    # Hover can obscure the middle of Champion City. Only accept that
    # partial reading below the Travel heading on the left of the map.
    box = region(frame, (0, .045, .29, .45))
    heading = None
    for level in (155, 185, 130):
        labels = list(lines(frame, box, level))
        for label, score, (_, y) in labels:
            if label == 'travel' and score >= 55:
                heading = y
        for label, score, point in labels:
            if label in ('championcity', 'championcitv', 'chamgioncity') and score >= 35:
                return point
            if heading and point[1] > heading and re.fullmatch(r'champ[a-z]{1,4}ncit[yv]', label):
                return point
    return None


def champions_icon(frame):
    """Aim above the Champions caption, keeping the text readable for a retry."""
    for area in ((.06, .39, .128, .531), (0, .28, .21, .66)):
        point = locate(frame, 'champions', area, (155, 185, 130, 220))
        if point:
            x, y = point
            return x, y-round(min(frame.width/1.78, frame.height-title_height(frame))*.035)
    return None


def tower_button(frame):
    return (locate(frame, 'tower', (.5, .24, .93, .8), (185, 149)) or
            locate(frame, 'tower', (.62, .44, .77, .63), (132, 175, 205)))


def tower_prompt(frame):
    box = region(frame, (.33, .28, .69, .73))
    for level in (155, 132, 180):
        for label, _, _ in lines(frame, box, level):
            if label in ('play', 'eplay', 'elementaltower'):
                return True
    return False


def start_button(frame):
    for x, y, right, bottom in bars(frame, 'bright_green', (.5, .58, 1, 1), .10, .45):
        width = right-x
        box = (x+.18*width, y, x+.82*width, bottom+width*.04)
        for label, _, point in lines(frame, box, 170):
            if label == 'start' and locate(frame, 'elementaltower', (0, .015, .40, .26)):
                return point
    return None


TEAMS = ('Main DPS', 'Sub DPS', 'Infra DPS')


TEAM_DEFAULTS = dict(raid=TEAMS[0], chest='LOOT', tower1=TEAMS[0], tower2=TEAMS[1], tower3=TEAMS[2])


def team_code(name):
    # English game OCR often loses accents, spaces and punctuation. Preserve
    # numbers: "DPS 1" and "DPS 2" must never select the same row.
    folded = unicodedata.normalize("NFKD", name.casefold())
    return re.sub('[^a-z0-9]', '', folded)


def team_preferences(raw):
    if raw is None:
        return TEAM_DEFAULTS.copy()
    if not isinstance(raw, dict):
        raise ValueError('Invalid team settings.')
    names = {}
    for key, default in TEAM_DEFAULTS.items():
        name = raw.get(key, default)
        if (not isinstance(name, str) or not name.isprintable() or
                len(name.strip()) > 42 or not team_code(name)):
            raise ValueError('Invalid team name.')
        names[key] = name.strip()
    if len({team_code(name) for name in lineup(names)}) != 3:
        raise ValueError('Choose three distinct Tower teams.')
    return names


def lineup(names):
    return tuple(names[key] for key in ('tower1', 'tower2', 'tower3'))


def rotation(first, teams=TEAMS):
    position = teams.index(first)
    return teams[position:] + teams[:position]


def remaining_claims(frame):
    """Read the daily limit on the Tower entry panel, outside the refill timer."""
    tile = frame.crop(region(frame, (.10, .85, .247, .991)))
    for scale in (max(1, 1750/frame.width), max(1.5, 2650/frame.width)):
        rgb = tile.resize((round(tile.width*scale), round(tile.height*scale)), Image.Resampling.BICUBIC)
        r, g, b = rgb.split()
        grey = ImageChops.darker(r, ImageChops.darker(g, b))
        for level in (155, 130, 178):
            ink = grey.point([0 if i > level else 255 for i in range(256)])
            for text, confidence, _ in read_words(ink, 11):
                m = re.search(r'\b([0-3]|no)\s*claims?\s+left\b', text, re.I)
                if m and confidence >= 40:
                    return 0 if m[1].lower() == 'no' else int(m[1])
    return None


def tower_close(frame):
    """Find the red cross above the leaderboard, including its larger hover state."""
    left, top, r, b = region(frame, (.83, .012, 1, .19))
    ink = masks(frame.crop((left, top, r, b)), 'red')
    width, height = ink.size
    rows = ink.tobytes()
    active = [i for i in range(height) if rows.count(255, i*width, (i+1)*width) > .05*width]
    for y, stop in spans(active, 2):
        box = ink.crop((0, y, width, stop)).getbbox()
        if box and .7 < (box[2]-box[0])/(stop-y) < 1.65 and stop-y > .085*height:
            point = left+(box[0]+box[2])//2, top+(y+stop)//2
            if red_cross(frame, point, (stop-y)//2):
                return point
    return None


def travel_close(frame):
    """Only close the top-right X when the Travel map is still open."""
    point = tower_close(frame)
    if not point:
        # The white X can render before its red button background.
        top = title_height(frame)
        unit = min(frame.width/1.78, frame.height-top)
        x, y = round(frame.width-.065*unit), round(top+.096*unit)
        r = round(.007*unit)
        if r < 2:
            return None
        def white(i, j):
            return min(frame.getpixel((x+i*r, y+j*r))) > 165
        if (white(0,0) and all(white(i,j) for i in (-1,1) for j in (-1,1))
                and not any(white(i,0) or white(0,i) for i in (-1,1))):
            point = x,y
    if point and (locate(frame, 'travel', (0, .01, .28, .20), (155, 185, 130))
                  or city_button(frame)):
        return point
    return None


def tired_warning(frame):
    box = region(frame, (.64, .70, 1, 1))
    for level in (160, 170, 135, 185):
        for label, score, _ in lines(frame, box, level):
            # The small white lettering over red can merge "ir" into "e".
            if label in ('swaptiredchampions', 'swapteedchampions') and score >= 35:
                return True
    return False


def entry_menu(frame):
    if not locate(frame, 'elementaltower', (0, .015, .40, .26)):
        return None
    close = tower_close(frame)
    start = start_button(frame)
    left = remaining_claims(frame)
    if left == 0:
        return 'Empty', close, left
    if start:
        return 'Start', start, left
    if close and tired_warning(frame):
        return 'Swap', close, left
    return None


def starting_place(frame):
    menu = entry_menu(frame)
    if menu:
        return menu
    if lobby(frame):
        return ('Entrance' if tower_prompt(frame) else 'Lobby', None, None)
    return None


def in_arena(frame):
    # The connecting screen has the same title in the centre. Wait for
    # the small HUD title above the floor timer after the countdown.
    return bool(locate(frame, 'elementaltower', (.30, .005, .70, .12)))


def tower_result(frame):
    """Distinguish the reward tile, its confirmation and the claimed result."""
    w, h = frame.size
    mid = w/2
    # The confirmation dims the old result. Only the bright button to
    # the right of Cancel belongs to the foreground dialog.
    for x, y, right, bottom in bars(frame, 'bright_green', (.5, .50, .79, .84), .038, .19):
        d = right-x
        if not (x-mid < .32*d and 2.8 < d/(bottom-y) < 6.5):
            continue
        if (locate(frame, 'claimrewards', (.27, .29, .73, .51))
                and matches(frame, (x+.18*d, y, right-.18*d, bottom+.035*d), {'claim'})):
            return 'Confirm', (x+right)//2, (y+bottom)//2

    # Return is left of Retry before claiming and centred afterwards.
    # Measure the layout from the title and Return, not the desktop size.
    rows = bars(frame, 'red', (.06, .55, .94, .96), .10, .57)
    if not rows:
        return None
    title = locate(frame, 'elementaltower', (.05, .09, .52, .48))
    if not title:
        return None
    for x, y, right, bottom in reversed(rows):
        bx, by = (x+right)//2, (y+bottom)//2
        d = (by-title[1])/.77
        if not (.11*w < d < .56*w and .34*d < mid-title[0] < .90*d
                and .80*d < right-x < 1.24*d and .05*d < bottom-y < .125*d):
            continue
        cx = mid-.018*d
        cy = by-.144*d
        box = (cx-.115*d, cy-.042*d, cx+.115*d, cy+.04*d)
        tile = frame.crop(tuple(round(a) for a in (cx-.075*d, cy-.121*d, cx+.075*d, cy-.033*d)))
        green = masks(tile, 'bright_green').histogram()[255]/(tile.width*tile.height)
        if .33*d < mid-bx < .74*d and green > .30:
            # Keep the pointer over the gift icon and off the small label.
            if matches(frame, box, {'claim'}) or any(
                    s == 'claim' and score >= 45 for s, score, _ in lines(frame, box, 165)):
                return 'Claim', round(cx), round(cy-.065*d)
        elif abs(bx-mid) < .12*d and .03 < green < .24:
            # A green tick on black replaces the tile. The only remaining
            # button is Return. Never click the left-hand exit before Claim.
            back = locate(frame, 'return', (.24, .60, .76, .95))
            if back and abs(back[0]-bx) < d*.14 and y < back[1] < bottom:
                return 'Return', bx, by
    return None


def named_team(frame, name="Main DPS"):
    rails = _panel_edges(frame)
    if not rails or not team_panel(frame):
        return None
    cx, cy, radius = rails
    name_area = (cx-.90*radius, cy-1.16*radius, cx+.19*radius, cy+.99*radius)
    for level in (165, 135, 192):
        for text, score, (_, y) in lines(frame, name_area, level, normalize=team_code):
            if text == team_code(name) and score >= 40:
                return team_action(frame, rails, y+radius*.035)
    return None


def team_action(frame, rails, y):
    """The new selector has a green Load or grey Equipped above Save/Edit."""
    cx, cy, radius = rails
    if not cy-1.13*radius < y < cy+.96*radius:
        return None
    # Read the action colour at both ends, clear of the icon and letters.
    pixels = frame.load()
    edges = [pixels[round(cx+dx*radius), round(y+dy*radius)]
             for dx in (.413, .804) for dy in (-.03, 0, .03)]
    if all(g > 150 and g-r > 38 and g-b > 80 for r, g, b in edges):
        # Aim at the icon. The cursor would cover the new Equipped label
        # if it stayed over the centre of the button after a successful load.
        return 'Load', round(cx+.455*radius), round(y)
    if sum(min(rgb) > 98 and max(rgb)-min(rgb) < 20 for rgb in edges) >= 5:
        text_box = (cx+.50*radius, y-.058*radius, cx+.823*radius, y+.058*radius)
        found = matches(frame, text_box, {'equipped'}, levels=(125, 165, 208, 215, 196, 230, 232))
        if not found and radius < 200:
            # At small sizes the cursor or the edge of a letter can obscure
            # one of the strokes. Resolve the outline against the grey fill.
            label = frame.crop(tuple(map(round, text_box)))
            found = matches(ImageOps.invert(label), (0, 0, *label.size), {'equipped'}, levels=(115, 135))
            if not found:
                label = label.resize((label.width*4, label.height*4), Image.Resampling.LANCZOS)
                found = matches(label, (0, 0, *label.size), {'equipped'}, levels=(200, 190, 210, 220), confidence=40)
        if found:
            return 'Equipped', round(cx+.61*radius), round(y)
    return None


def team_tab_point(frame):
    tab = team_tab(frame)
    if tab:
        return tab[1:]
    # A missed click can cover the label with the cursor. The inventory
    # then shows the Teams tooltip immediately above the same blue tab.
    if team_panel(frame):
        return None
    for x, y, right, bottom in bars(frame, 'blue', (.075, .57, .32, 1), .042, .14):
        d = right-x
        if not 3.35 < d/(bottom-y) < 8 or x > .24*frame.width:
            continue
        tip = (x-.05*d, y-.72*d, x+2.35*d, y-.10*d)
        if any(s == 'saveyourteamsandswapbetweenthem' and conf >= 55
               for s, conf, _ in lines(frame, tip, 155)):
            return round(x+.29*d), (y+bottom)//2
    return None


def picker_close(frame):
    close = team_control(frame, 'close')
    return close[1:] if close else None


class TeamSelector:
    """Named team picker shared by recorded raids, Auto Raid and Tower."""

    mission = 'Raid'

    def __init__(self, player, team):
        self.player = player
        self.team = team

    def now(self):
        return time.monotonic() - self.player.delay

    def wait(self, seconds):
        self.player.wait_until(self.now()+seconds)

    def hold(self, key, seconds=.15):
        p = self.player
        p.checkpoint()
        p.button(key, True)
        try:
            self.wait(seconds)
        finally:
            if key in p.held:
                p.button(key, False)

    def capture(self):
        p = self.player
        p.checkpoint()
        return p.screen.frame(p.rect)

    def click(self, frame, point):
        p = self.player
        allowed = click_allowed(p)
        if not allowed():
            return False
        return p.screen.click(p.rect, frame.size, point, allowed)

    def until(self, message, detect, *, retry=None, seconds=15, interval=.15):
        """A retry needs a fresh read of the previous control in the same frame."""
        p = self.player
        p.show(message)
        deadline = self.now()+seconds
        next_attempt = self.now()+1.6
        attempts = 0
        while self.now() < deadline:
            # Slow recognition must not turn a pre-transition frame into
            # permission to toggle the menu shut. Start a new capture first.
            retry_due = self.now() >= next_attempt
            frame = self.capture()
            match = detect(frame)
            diag.image_event(frame, 'tower.check', step=message, found=bool(match))
            if match:
                return frame, match
            if retry and retry_due and attempts < 4:
                if retry(frame):
                    attempts += 1
                    diag.event('tower.retry', step=message, attempt=attempts)
                next_attempt = self.now()+1.6
            self.wait(interval)
        raise Stop(message+' · '+self.mission+' stopped.')

    def retry_click(self, find):
        def retry(frame):
            point = find(frame)
            return bool(point and self.click(frame, point))
        return retry

    def close_travel(self, frame):
        point = travel_close(frame)
        if not point:
            return False
        diag.image_event(frame, 'travel.close', point=point)
        return self.click(frame, point)

    def retry_key(self, visible, key):
        def retry(frame):
            if not visible(frame):
                return False
            if key==50 and visible is lobby:
                point=travel_icon(frame)
                if point:
                    return self.click(frame,point)
            self.hold(key)
            return True
        return retry

    def before_travel(self, map_open=False):
        """Undo only a previous AFK mount, once and before opening the map."""
        path, window = mount_marker(self.player)
        if not path or not path.is_file():
            return map_open
        if path.read_bytes() != window.encode('utf-8'):
            path.unlink(missing_ok=True)
            return map_open
        if map_open:
            self.close_travel(self.capture())
            frame, _ = self.until('Waiting for the lobby', lobby, retry=self.close_travel, seconds=20)
        else:
            frame = self.capture()
        state = mount_state(frame)
        if state != 'off':
            self.hold(34)
        path.unlink(missing_ok=True)
        diag.event('mount.before_travel', hint=state, pressed=state != 'off')
        if state != 'off':
            self.wait(.45)
        return False

    def open_teams(self, frame, point):
        self.click(frame, point)
        self.until('Opening Teams', picker_close, retry=self.retry_click(team_tab_point))

    def open_picker(self, prompt=None):
        def reopen(frame):
            if not (prompt or tower_prompt)(frame):
                return False
            icon = champions_icon(frame)
            if icon:
                return self.click(frame, icon)
            self.hold(46)
            return True

        self.hold(46)  # C
        frame, point = self.until('Opening Champions', team_tab_point, retry=reopen)
        self.open_teams(frame, point)

    def equipped_team(self):
        # Only needed when starting on a tired menu. There is no reliable
        # correspondence between the team name and a numbered slot.
        for steps in (None, -15, 2, 2, 2, 2, 2, 2, 2):
            if steps is not None:
                if not team_panel(self.capture()):
                    break
                self.player.screen.scroll_teams(self.player.rect, steps)
                self.wait(.60)
            frame = self.capture()
            for name in self.teams:
                action = named_team(frame, name)
                if action and action[0] == 'Equipped':
                    return name
        return None

    def verify_team(self):
        self.player.show('Checking ' + self.team)
        deadline = self.now()+30
        next_action = self.now()
        scrolls = loads = 0
        while self.now() < deadline:
            frame = self.capture()
            action = named_team(frame, self.team)
            if action and action[0] == 'Equipped':
                diag.image_event(frame, 'tower.team', team=self.team, state='equipped')
                close = picker_close(frame)
                if close:
                    self.click(frame, close)
                    self.until('Closing Teams', team_tab_point, retry=self.retry_click(picker_close))
                    self.hold(46)
                    return
            elif self.now() >= next_action:
                if action and action[0] == 'Load' and loads < 3:
                    self.click(frame, action[1:])
                    loads += 1
                    next_action = self.now()+1.8
                    diag.image_event(frame, 'tower.team', team=self.team, state='load', attempt=loads)
                elif loads and team_tab_point(frame):
                    # Some game versions close the selector after Load.
                    self.open_teams(frame, team_tab_point(frame))
                    next_action = self.now()+.35
                elif not action and team_panel(frame) and scrolls < 9:
                    # Start at the top even if the game remembered a previous scroll.
                    steps = -15 if scrolls == 0 else 2
                    self.player.screen.scroll_teams(self.player.rect, steps)
                    scrolls += 1
                    next_action = self.now()+.6
                    diag.image_event(frame, 'tower.scroll', steps=steps)
            self.wait(.2)
        raise Stop(f'Could not verify {self.team} in Teams.')


class Tower(TeamSelector):
    """Run one team or rotate through the daily Tower lineup."""

    mission = 'Tower'
    from_raids = False
    queued = False

    def __init__(self, player, *, task=None):
        self.player = player
        names = getattr(player, 'team_names', None)
        names = names if isinstance(names, dict) else TEAM_DEFAULTS
        self.teams = lineup(names)
        self.queued = task is not None
        multiple = task == 'tower' or (task is None and player.tower_team == 'All')
        self.team = self.teams[0] if multiple else (names[task] if task else player.tower_team)
        self.budget = len(self.teams) if multiple else 1

    def finish(self):
        # Each floor starts a new timer. Only the result panel ends this wait.
        def result_panel(image):
            action = tower_result(image)
            if action and action[0]=='Confirm' and getattr(self,'resume_live',False):
                return action
            return action if action and action[0] in ('Claim', 'Return') else None

        # No inputs are held during this passive wait. A temporary focus
        # change can pause polling, but must never redirect a click.
        while True:
            try:
                frame, action = self.until('Waiting for Tower results', result_panel,
                                          seconds=float('inf'), interval=1.5)
                break
            except FocusLost:
                p = self.player
                if p.held or p.stop.is_set():
                    raise
                diag.event('tower.wait_focus')
                for _ in range(120):
                    if p.stop.wait(.5):
                        raise Stop('Playback stopped.')
                    active = p.screen.active()
                    if active:
                        if active[0] != p.rect[0]:
                            raise
                        break
                else:
                    raise
                # Discard the previous observation. capture() rechecks focus
                # and the result must be detected again before any input.
        while True:
            stage = action[0]
            self.player.show('Returning to the lobby' if stage == 'Return' else 'Claiming the Tower reward')
            sent = self.click(frame, action[1:])
            diag.image_event(frame, 'tower.result', action=stage, sent=bool(sent))

            def same_control(image):
                current = tower_result(image)
                return current[1:] if current and current[0] == stage else None

            if stage == 'Return':
                self.until('Returning to the lobby', lobby, retry=self.retry_click(same_control),
                           seconds=100, interval=.6)
                return

            def advanced(image):
                current = tower_result(image)
                if current and (current[0] == 'Return' or (stage == 'Claim' and current[0] == 'Confirm')):
                    return current
                return None

            # Re-read the same control only after a missed click. Once the
            # confirmation opens, an old frame can never restart the claim.
            frame, action = self.until('Claiming the Tower reward', advanced,
                                       retry=self.retry_click(same_control), seconds=35, interval=.4)

    def travel(self):
        self.before_travel()
        self.hold(50)  # M
        image, city = self.until('Finding Champion City', city_button,
                                 retry=self.retry_key(lobby, 50))
        self.click(image, city)
        image, tower = self.until('Finding Tower', tower_button,
                                  retry=self.retry_click(city_button))
        self.click(image, tower)
        self.until('Travelling to Tower', lobby, retry=self.retry_click(tower_button), seconds=75)
        self.wait(1.05)  # The lobby UI can load before the avatar accepts movement.
        self.hold(32, 3)  # D
        self.until('Finding the Tower entrance', tower_prompt)

    def close_menu(self, frame, point):
        if not point:
            raise Stop('Could not find the Tower close button.')
        self.click(frame, point)

        def still_open(image):
            if locate(image, 'elementaltower', (0, .015, .40, .26)):
                return tower_close(image)
            return None

        self.until('Closing Tower', tower_prompt, retry=self.retry_click(still_open))

    def enter(self):
        self.verify_team()
        self.until('Finding the Tower entrance', tower_prompt,
                   retry=self.retry_key(team_tab_point, 46))
        self.hold(18)  # E
        return self.until('Finding Start', entry_menu, retry=self.retry_key(tower_prompt, 18))

    def play_floor(self, image, start):
        self.click(image, start)
        self.until('Waiting for the first floor', in_arena,
                   retry=self.retry_click(start_button), seconds=100)
        self.player.show('Activating Auto and moving forward')
        self.hold(20)  # T
        self.wait(.15)
        self.hold(17, 2)  # W
        self.finish()

    def run(self):
        progress = getattr(self.player, 'queue_progress', None) if self.queued else None
        start = progress.team if progress else 0
        if getattr(self,'resume_live',False):
            self.finish()
            self.resume_live=False
            start += 1
            if progress:progress.save(progress.index,team=start)
        if start >= self.budget:return
        self.budget -= start
        frame, (place, point, left) = self.until('Waiting for the lobby', starting_place, retry=self.close_travel)
        if place == 'Empty':
            if self.queued:self.close_menu(frame, point)
            return
        if left is not None:
            self.budget = min(self.budget, left)
        order = rotation(self.team, self.teams)[start:]
        at_entrance = place != 'Lobby' and not (self.from_raids and place == 'Entrance')
        picker_open = False
        if place in ('Start', 'Swap'):
            # Check the named team even when the game was left in its menu.
            self.close_menu(frame, point if place == 'Swap' else tower_close(frame))
            if place == 'Swap':
                self.open_picker()
                picker_open = True
                tired = self.equipped_team()
                if tired:
                    order = rotation(tired, self.teams)[1:]
                    diag.event('tower.tired', team=tired)

        for position,name in enumerate(order,start):
            if not self.budget:
                return
            if progress:progress.save(progress.index,team=position)
            self.team = name
            if not at_entrance:
                self.travel()
            if not picker_open:
                self.open_picker()
            picker_open = False
            image, (state, target, left) = self.enter()
            if left is not None:
                self.budget = min(self.budget, left)
            diag.image_event(image, 'tower.entry', team=name, state=state, remaining=left)
            if state == 'Empty':
                if self.queued:self.close_menu(image, target)
                return
            if state == 'Swap':
                self.player.show('Skipping tired team · ' + name)
                self.close_menu(image, target)
                at_entrance = True
                continue
            self.play_floor(image, target)
            self.budget -= 1
            if progress:progress.save(progress.index,team=position+1)
            at_entrance = False
            diag.event('tower.finished', team=name, remaining=self.budget)

        if self.budget:
            if self.queued:
                diag.event('cycle.empty', mission='Tower')
                return
            raise Stop('No eligible Tower teams left.')
