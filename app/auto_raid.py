"""English in-game Auto Raid menus. All points belong to the current game frame."""
from dataclasses import dataclass
import re

from PIL import Image, ImageChops

import diagnostics as diag
from buffs import code, read_words, spans
from card_session import FocusLost, Stop
from labels import bars, matches, red_cross, title_height
from tower import TeamSelector, Tower, city_button, lines, lobby, locate, region, travel_close, travel_icon


def raid_portal(frame):
    return (locate(frame, 'raids', (.51,.20,.92,.74)) or
            locate(frame, 'raids', (.71,.34,.82,.473), (155,165,135)))


def city_action(frame):
    """Resolve the actual button under Champion City, not an animating caption."""
    portal=raid_portal(frame)
    if not portal:return None
    top=title_height(frame)
    unit=min(frame.width/1.78,frame.height-top)
    if unit<260:return None
    # The Raids shortcut and the city action have a fixed separation in
    # the settled card. While zooming, Travel can briefly be far above it.
    cx=frame.width/2+.12*unit
    cy=(frame.height+top)/2+.275*unit
    if abs(portal[0]-cx-.36*unit)>.055*unit or abs(portal[1]-cy+.353*unit)>.05*unit:
        return None
    box=(cx-.127*unit,cy-.05*unit,cx+.127*unit,cy+.05*unit)
    for level in (160,185,135):
        for text,score,(x,y) in lines(frame,box,level):
            if text not in ('travel','return') or score<35:continue
            if abs(x-cx)>.028*unit or abs(y-cy)>.022*unit:continue
            # Verify the exposed faces on both sides of the actual label.
            sides=[frame.getpixel((round(x+k*unit),y))[:3] for k in (-.076,.076)]
            if text=='travel' and not all(b>=165 and b-r>65 and g-r>45 for r,g,b in sides):
                continue
            if text=='return' and not all(b-r>24 and g-r>15 for r,g,b in sides):
                continue
            diag.image_event(frame,'travel.target',label=text,point=(x,y),portal=portal)
            return text,(x,y)
    # On hover the hand can hide the lettering. The two cyan gradients
    # either side of the caption survive, unlike on the muted Return button.
    for side in (-.075,.075):
        x=round(cx+side*unit)
        upper,mid,lower=[frame.getpixel((x,round(cy+k*unit)))[:3]
                         for k in (-.012,0,.012)]
        r,g,b=mid
        if not (b>=215 and b-r>140 and g-r>95 and upper[1]-lower[1]>40
                and upper[2]-lower[2]>12 and upper[0]-lower[0]>28):
            return None
    if travel_close(frame):
        # Stay inside the button and off the text so another retry can read it.
        point=round(cx-.065*unit),round(cy)
        diag.image_event(frame,'travel.target',label='travel',point=point,portal=portal,
                         evidence='cyan_button')
        return 'travel',point
    return None


def blue_planet(frame):
    return locate(frame, 'blueplanet', (0, .17, .29, .62), (165, 135, 185))


def blue_planet_travel(frame):
    # The world name on the selected card must be independent of the sidebar.
    if locate(frame, 'blueplanet', (.33, .10, .80, .69), (165, 135, 185)):
        return locate(frame, 'travel', (.35, .61, .8, .93), (155, 185, 130))


def entrance(frame, holiday, *, approached=False):
    if approached and play_outline(frame, holiday):
        return True
    # Other players' names can obscure Play. Use the smaller name above it.
    for area in ((.39, .42, .65, .59), (.30, .30, .74, .74)):
        for level in (123, 155, 182):
            for word, score, _ in lines(frame, region(frame, area), level):
                if score >= 35 and word in (('holidayraid',) if holiday else ('raids', 'raid')):
                    return True
                # Only trust the generic interaction prompt after travelling
                # to this portal. Always verify the actual menu before Auto.
                if approached and score >= 65 and word in ('play', 'eplay'):
                    return True
    return False


def button(frame, colour, text):
    for x, y, r, b in bars(frame, colour, (.17, .66, .85, .99), .073, .36):
        d = r - x
        if 3.2 < d/(b-y) < 7 and matches(frame, (x+.08*d, y, r-.08*d, b+.04*d), {text}):
            # Keep Back to Raids readable if a missed click needs a retry.
            target = x + round(.15*d) if text == 'backtoraids' else (x+r)//2
            return target, (y+b)//2
    return None


def auto_state(frame):
    """The positive Stop indicator means wait. It must never be clicked."""
    # A desktop notification can cover the heading during a long queue.
    # Stop alone is enough to wait. A result requires a separate positive match.
    if button(frame, 'red', 'stopautoraid') or locate(frame, 'stopautoraid', (.26, .72, .74, .99)):
        return 'running', None
    back = button(frame, 'blue', 'backtoraids')
    if back and (locate(frame, 'autoraidresults', (.22, .005, .78, .166)) or
                 (locate(frame, 'timeraiding', (.28, .28, .72, .515)) and
                  locate(frame, 'onlycompletedraidscount', (.22, .74, .78, .89)))):
        return 'return', back
    if not locate(frame, 'autoraid', (.30, .005, .70, .166)):
        return None
    start = button(frame, 'bright_green', 'startautoraid')
    if start:
        return 'preview', start
    return None


HOLIDAY_LABELS = {'holidayraid', 'holidayvillage', 'holiday'}
REGULAR_LABELS = {'deadmansrun', 'deadmanrun', 'desert', 'anthive', 'marines', 'marineford',
                  'fireclan', 'ninja', 'cursecity', 'curse', 'ninjas'}


def active_mission(frame):
    """Only needed when picking up a session already started in the game."""
    for level in (155, 175, 140):
        for label, score, _ in lines(frame, region(frame, (.26,.126,.74,.234)), level):
            if score < 40:
                continue
            # The OCR line can include the tier suffix at smaller sizes.
            label = label.removesuffix('tier')
            if label in HOLIDAY_LABELS:
                return 'holiday'
            if label in REGULAR_LABELS:
                return 'regular'
    return None


def read_block(frame, x, y, size, area, level):
    box = tuple(round(v+k*size) for v, k in zip((x,y,x,y), area))
    scale = 370 / size
    tile = frame.crop(box)
    tile = tile.resize((round(tile.width*scale), round(tile.height*scale)), Image.Resampling.BICUBIC)
    r, g, b = tile.split()
    mask = ImageChops.darker(r, ImageChops.darker(g,b)).point(
        [0 if i >= level else 255 for i in range(256)])
    for name, score, (tx, ty) in read_words(mask, 11):
        yield name, score, (box[0]+round(tx/scale), box[1]+round(ty/scale))


def play_outline(frame, holiday):
    """Match the two edges of the Play prompt when names cover its text."""
    left, top, right, bottom = region(frame, (.31, .34, .69, .68))
    scale = 1010/min(frame.height-title_height(frame), frame.width/1.83)
    w, h = round((right-left)*scale), round((bottom-top)*scale)
    tile = frame.crop((left, top, right, bottom)).resize((w,h), Image.Resampling.BICUBIC)

    def stripe(colour):
        red, green, blue = colour
        if holiday:
            return red > 112 and red-green > 65 and blue > green+9
        return red > 98 and red-green > 27 and green > blue+18

    low, high = (103, 180) if holiday else (61, 144)
    pixels = tile.load()
    edges = {}
    for y in range(h):
        active = [x for x in range(w) if stripe(pixels[x,y])]
        for x, r in spans(active, 4):
            if low <= r-x <= high:
                edges.setdefault(y, []).append((x,r))
    for y, intervals in edges.items():
        for bottom in range(y+56, y+66):
            for start, end in edges.get(bottom, ()):
                for x, r in intervals:
                    if abs(x-start) >= 23 or abs(r-end) >= 23:
                        continue
                    hist = tile.crop((x,y+5,r,bottom-5)).convert('L').histogram()
                    if sum(hist[:65]) > .5*sum(hist) and sum(hist[155:]) > .022*sum(hist):
                        return True
    return False


def holiday_offset(frame):
    """Find the bright pink portal to either side of the avatar."""
    left, top, right, bottom = region(frame, (.08, .12, .92, .514))
    r, g, b = frame.crop((left, top, right, bottom)).split()
    mask = ImageChops.subtract(ImageChops.darker(r,b), g).point(
        [255 if x >= 37 else 0 for x in range(256)])
    cols = mask.transpose(Image.Transpose.TRANSPOSE).tobytes()
    h = mask.height
    active = [i for i in range(mask.width) if cols.count(255,i*h,(i+1)*h) >= h*.16]
    widest = max(spans(active, round(frame.width*.045)), key=lambda a: a[1]-a[0], default=None)
    if widest and widest[1]-widest[0] >= .12*frame.width:
        return (left + sum(widest)/2)/frame.width - .5
    return None


def reconnect(frame):
    """Recover an idle lobby only on the Roblox Disconnected dialog."""
    heading = locate(frame, 'disconnected', (.28, .27, .72, .5))
    if not heading:
        return None
    x, y = heading
    cx, cy = frame.width/2, (frame.height+title_height(frame))/2
    unit = (cy-y)/100
    if unit>.18 and abs(x-cx)<=10*unit:
        box = tuple(round(v+k*unit) for v,k in zip((x,y,x,y), (16,175,170,201)))
        tile = frame.crop(box).convert('L').resize((490,84), Image.Resampling.LANCZOS)
        for name, confidence, _ in read_words(tile,7):
            if code(name) == 'reconnect' and confidence >= 55:
                return round(x+141*unit), round(y+188*unit)
    # Some layouts offset the heading or change the height of the message.
    # Find the dark Reconnect caption on the light action in the lower half.
    area=region(frame,(.30,.48,.74,.79))
    tile=frame.crop(area).convert('L')
    for text,score,(u,v) in read_words(tile,11):
        if code(text)!='reconnect' or score<55 or area[1]+v<=y:continue
        side=max(3,round(.022*tile.height))
        light=tile.crop((u-3*side,v-side,u+3*side,v+side))
        if sum(light.histogram()[175:])>.48*light.width*light.height:
            diag.image_event(frame,'cycle.reconnect_label',point=(area[0]+u,area[1]+v))
            return area[0]+u,area[1]+v
    diag.image_event(frame,'cycle.reconnect_unreadable',heading=heading)
    return None


def remaining(frame, cx, cy, d, holiday):
    """Read the daily allowance shown by the game."""
    area = (-2.21,-.81,-.83,-.63) if not holiday else (-2.21,-.81,-1.23,-.63)
    label = r'wins\s*left' if holiday else r'small\s*chests\s*left\s*today'
    for level in (155, 136, 174):
        for line, score, _ in read_block(frame, cx, cy, d, area, level):
            m = re.search(label+r'\s*(\d+)\s*/\s*(\d+)', line, re.I)
            if score >= 40 and m and 0 <= int(m[1]) <= int(m[2]):
                return int(m[1])
    return None


def menu_close(frame, cx, cy, d):
    point = round(cx+2.235*d), round(cy-.994*d)
    if red_cross(frame, point, round(d*.115)):
        return point
    return None


@dataclass
class Choice:
    point: tuple
    close: tuple
    remaining: int


def raid_choice(frame):
    """Read the rotating pair. The right-hand card outlasted the left in testing."""
    # Both screens have the same header and counter. The green Select Raid
    # bar belongs to the tier screen, even during scrolling and hover.
    if bars(frame, 'bright_green', (.49, .63, .82, .94), .07, .32):
        return None
    heading = locate(frame, 'raids', (.01, .07, .45, .37))
    if not heading:
        return None
    cx, cy = frame.width/2, (frame.height+title_height(frame))/2
    d = (cx-heading[0])/1.97
    if not .09*frame.width < d < .19*frame.width or abs(cy-heading[1]-1.06*d) > .09*d:
        return None
    close = menu_close(frame, cx, cy, d)
    if not close:
        return None
    left = remaining(frame, cx, cy, d, False)
    if left is None:
        return None
    # In the tier menu the right side contains numbers, enemies and drops.
    # Require a labelled world on each card before clicking either of them.
    for offset in (-2.21, 0):
        names = read_block(frame, cx, cy, d, (.55+offset,.46,2.1+offset,.84), 155)
        if not any(score > 45 and len(code(name)) >= 3 and not re.search(r'\d|tier|enemy',name,re.I)
                   for name, score, _ in names):
            return None
    return Choice((round(cx+1.07*d), round(cy+.19*d)), close, left)


@dataclass
class Panel:
    selected: int
    rows: dict
    auto: tuple | None
    scroll: tuple
    remaining: int | None
    close: tuple | None = None
    select: tuple | None = None


def tier_panel(frame, holiday, *, allow_unselected=False):
    """Read both launch controls separately and anchor rows on Select Raid."""
    for x, y, r, b in bars(frame, 'bright_green', (.26, .63, .82, .94), .07, .32):
        d = r - x
        if not (3.4 < d/(b-y) < 7 and -.05*d < x-frame.width/2 < .24*d):
            continue
        if not matches(frame, (x+.11*d, y, r-.11*d, b+.04*d), {'selectraid'}):
            continue
        def read(area, level=163):
            return read_block(frame, x, y, d, area, level)
        titles = {code(s) for s, score, _ in read((-2.77,-2.16,-1.30,-1.86)) if score>32}
        if not titles.intersection(HOLIDAY_LABELS if holiday else REGULAR_LABELS | {'raids', 'raid'}):
            continue
        cx, cy = frame.width/2, (frame.height+title_height(frame))/2
        left = remaining(frame, cx, cy, d, holiday)
        close = menu_close(frame, cx, cy, d)
        auto = None
        for u, v, right, bottom in bars(frame, 'blue', (.50,.63,.95,.94), .07,.32):
            if (abs(u-r-.07*d)<.09*d and abs(v-y)<.07*d and .85*d<right-u<1.17*d
                    and matches(frame, (u+.23*d, v, right-.12*d, bottom+.035*d), {'autoraid'})):
                auto = u+round(.15*d), (v+bottom)//2
        rows, selected = {}, set()
        for level in (146, 167, 190):
            for line, score, (_, row) in read((.02,-1.52,.68,-.033), level):
                m = re.fullmatch(r'tier\s*(\d{1,2})', line.strip(), re.I)
                if not m or score<32 or not 1<=int(m[1])<=50:
                    continue
                tier = int(m[1])
                # A partially covered 16 can also read as 46. Keep the
                # first reading at this height and check against its neighbours.
                if any(abs(row+round(.045*d)-v)<.16*d for _, v in rows.values()):
                    continue
                px = x+round(.72*d)
                if not (0 <= px < frame.width and 0 <= row < frame.height):
                    continue
                rows.setdefault(tier, (px, row+round(.045*d)))
                # The selected row has a blue background even when Auto is grey.
                colours = [frame.getpixel((x+round(f*d), row)) for f in (.64,.68,.73,.77)]
                if sum(blue-red>65 and blue>80 for red, green, blue in colours)>=2:
                    selected.add(tier)
            if len(selected)==1 and (auto or next(iter(selected))-1 in rows):
                break
        # Scrolling can move the selected row out of view. A visible
        # row may be clicked, but launching still requires a blue selection.
        if not selected and rows and allow_unselected:
            return Panel(0,rows,auto,((x+.72*d)/frame.width,(y-.76*d)/frame.height),left,close)
        if len(selected)==1 and all(
                abs((b[1]-a[1])/d - (j-i)*.48) < .16
                for i, a in rows.items() for j, b in rows.items()):
            current = selected.pop()
            # At the first scroll notch a partially clipped Tier label has
            # a dimmer first letter. Only accept its immediate predecessor.
            if not auto and current > 1 and current-1 not in rows:
                for level in (120, 140):
                    for line, score, (_, row) in read((.06,-1.519,.595,-1.317), level):
                        if (re.fullmatch(r'[tlf]ier\s*'+str(current-1), line.strip(), re.I)
                                and score >= 45 and .36*d < rows[current][1]-row < .66*d):
                            rows[current-1] = (x+round(.72*d), row+round(.07*d))
                            break
                    if current-1 in rows:
                        break
            return Panel(current, rows, auto, ((x+.72*d)/frame.width,(y-.76*d)/frame.height), left, close, ((x+r)//2,(y+b)//2))
    return None


class AutoRaid(Tower):
    """Use the game's own Auto Raid feature, separate from manual raid routes."""

    mission = 'Auto Raid'

    def __init__(self, player, holiday):
        super().__init__(player)
        self.holiday = holiday
        self.name = 'Holiday Raid' if holiday else 'Raids'

    def prompt(self, frame):
        return entrance(frame, self.holiday, approached=True)

    def reset_city_spawn(self, image):
        """Return on the current world only dismisses the map. Force a fresh spawn."""
        diag.event('travel.reset_city', via='Blue Planet')
        world = blue_planet(image)
        if not world:
            image, world = self.until('Finding Blue Planet', blue_planet)
        self.click(image, world)
        self.wait(.75)
        image, point = self.until('Travelling to Blue Planet', blue_planet_travel,
                                  retry=self.retry_click(blue_planet))
        self.click(image, point)
        self.until('Travelling to Blue Planet', lobby, retry=self.retry_click(blue_planet_travel),
                   seconds=100, interval=.45)
        self.wait(1.35)
        self.before_travel()
        self.hold(50)
        image, city = self.until('Finding Champion City', city_button, retry=self.retry_key(lobby, 50))
        self.click(image, city)
        self.wait(.65)

        def fresh_travel(frame):
            action = city_action(frame)
            return action if action and action[0] == 'travel' else None

        return self.until('Finding Holiday Raid', fresh_travel, retry=self.retry_click(city_button))

    def travel(self):
        already_open = self.before_travel(getattr(self, 'resume_map', False))
        if not already_open:
            self.hold(50)
        # Reuse an open Champion City card, including a manual map selection.
        def selected(frame):
            if already_open and self.holiday:
                action=city_action(frame)
                if action:return action
            point=city_button(frame)
            return ('city',point) if point else None

        image,(name,point)=self.until('Finding Champion City',selected,
                                      retry=self.retry_key(lobby,50))
        if name=='city':
            self.click(image,point)
            # Let the map zoom finish before locating either destination.
            self.wait(.65)
            if self.holiday:
                image,(name,point)=self.until('Finding Holiday Raid',city_action,
                                              retry=self.retry_click(city_button))
            else:
                image,point=self.until('Finding Raids',raid_portal,
                                       retry=self.retry_click(city_button))
        if self.holiday and name == 'return':
            image, (name, point) = self.reset_city_spawn(image)
        self.click(image,point)
        def retry_destination(frame):
            if not self.holiday:
                return self.retry_click(raid_portal)(frame)
            action=city_action(frame)
            if action and action[0]=='travel':
                return self.click(frame,action[1])
            return False

        self.until('Travelling to '+self.name,lobby,
                   retry=retry_destination,seconds=100,interval=.45)
        if self.holiday:
            # The lobby HUD can precede player control during the spawn animation.
            if name=='travel':
                self.wait(1.35)
            self.walk_to_holiday()
        else:
            p=self.player
            p.checkpoint()
            try:
                for key in (17,32):
                    p.button(key,True)
                self.wait(2)
            finally:
                p.release()
        # If movement started during the spawn animation, the avatar can
        # stay behind a candy cane. Try one jump only with a stable portal.
        self.approach_offset = None
        self.approach_retried = False
        self.until('Finding the raid entrance', self.prompt,
                   retry=self.retry_holiday_entrance if self.holiday else None)

    def retry_holiday_entrance(self, frame):
        if self.approach_retried or not lobby(frame):
            return False
        offset = holiday_offset(frame)
        previous, self.approach_offset = self.approach_offset, offset
        if offset is None or previous is None or abs(offset) > .14 or abs(previous-offset) > .02:
            return False
        self.approach_retried = True
        p = self.player
        p.checkpoint()
        side = 30 if offset < 0 else 32
        try:
            p.button(17, True)
            if abs(offset) > .06:
                p.button(side, True)
            self.hold(57, .32)
            self.wait(.12)
            self.hold(57, .17)
            if side in p.held:
                p.button(side, False)
            self.wait(.45)
        finally:
            p.release()
        self.wait(.35)
        image = self.capture()
        if not self.prompt(image) and lobby(image) and holiday_offset(image) is not None:
            self.hold(17, .85)
        return True

    def walk_to_holiday(self):
        self.hold(17, 3.55)
        self.wait(.35)
        # A fresh spawn can put the avatar behind either candy cane.
        # Step clear before moving sideways. Never move on a loading screen.
        corrections=0
        for step in range(6):
            image = self.capture()
            if self.prompt(image) or not lobby(image):
                return
            offset = holiday_offset(image)
            if offset is None:
                # A flash or a passing player can hide the portal for a frame.
                # Get a fresh reading before deciding to move.
                self.wait(.45)
                image=self.capture()
                if self.prompt(image) or not lobby(image):
                    return
                offset=holiday_offset(image)
                if offset is None:
                    return
            diag.image_event(image,'travel.approach',offset=round(offset,3),step=step+1)
            if abs(offset) > .06:
                if corrections>=2:
                    return
                corrections+=1
                self.hold(31, .54)
                self.hold(30 if offset < 0 else 32, min(.90, abs(offset)*3.2))
                self.hold(17, .80)
            else:
                self.hold(17, .50)
            self.wait(.35)

    def open_menu(self, detect):
        self.until('Finding the raid entrance', self.prompt)
        self.hold(18)
        return self.until('Opening ' + self.name, detect,
                          retry=self.retry_key(self.prompt, 18), seconds=25)

    def panel(self, frame):
        if isinstance(getattr(self.player,'daily_routes',None),dict):
            return tier_panel(frame,self.holiday,allow_unselected=True)
        return tier_panel(frame, self.holiday)

    def read_menu(self, frame):
        tiers = self.panel(frame)
        if tiers or self.holiday:
            return tiers
        return raid_choice(frame)

    def leave_empty(self, frame, menu, *, local_limit=False):
        if (menu.remaining != 0 and not local_limit) or not menu.close:
            raise Stop('Could not confirm the raid limit.')

        def again(image):
            current = self.read_menu(image)
            if current and (current.remaining == 0 or local_limit):
                return current.close
            return None

        self.click(frame, menu.close)
        self.until('Returning to the lobby', lobby, retry=self.retry_click(again))

    def begin(self):
        """Return False if this allowance is already exhausted."""
        from victories import Victories
        path=getattr(self.player,'victories_path',None)
        if not self.holiday and path and Victories(path,theme='desert').regular_done:
            return False
        if getattr(self, 'resume_menu', False):
            # A menu opened outside ACX has no proof of the active team.
            # Close only a recognised menu, then verify LOOT and reopen it.
            def close_menu(image):
                menu = self.read_menu(image)
                return menu and menu.close
            image, close = self.until('Reading raid tiers', close_menu)
            self.click(image, close)
            self.until('Finding the raid entrance', self.prompt, retry=self.retry_click(close_menu))
        else:
            self.travel()
        picker = TeamSelector(self.player, self.player.team_names['chest'])
        picker.open_picker(self.prompt)
        picker.verify_team()
        frame, menu = self.open_menu(self.read_menu)
        if menu.remaining == 0:
            self.leave_empty(frame, menu)
            return False
        if isinstance(menu, Choice):
            def same_choice(image):
                current = raid_choice(image)
                return current.point if current and current.remaining else None

            self.click(frame, menu.point)
            frame, menu = self.until('Reading raid tiers', self.panel,
                                     retry=self.retry_click(same_choice))
        task = 'holiday' if self.holiday else 'regular'
        settings = getattr(self.player, 'daily_options', None)
        if isinstance(settings, dict):
            from missions import exact_tier
            frame, menu = exact_tier(self, frame, menu, settings[task]['tier'])
        frame, panel = self.select_tier(frame, menu)
        if panel.remaining == 0:
            self.leave_empty(frame, panel)
            return False
        diag.event('cycle.auto', task=task, tier=panel.selected, remaining=panel.remaining)
        self.start_auto(frame, panel)
        return True

    def select_tier(self, frame, panel):
        """Descend one tier at a time. Never fall back to Select Raid."""
        self.player.show('Finding the highest available Auto Raid tier')
        deadline = self.now()+120
        scrolls = 0
        while self.now() < deadline:
            diag.image_event(frame, 'auto.tier', selected=panel.selected, remaining=panel.remaining,
                             available=bool(panel.auto), holiday=self.holiday)
            if panel.remaining == 0:
                return frame, panel
            settings = getattr(self.player, 'daily_options', None)
            if isinstance(settings, dict) and panel.selected > settings['holiday' if self.holiday else 'regular']['tier']:
                raise Stop('Raid selection changed.')
            if panel.selected < 1:
                raise Stop('Could not confirm the selected Auto Raid tier.')
            if panel.auto:
                # A tier rerender can briefly show the previous control.
                frame, fresh = self.until('Checking Auto Raid', self.panel)
                if fresh.selected == panel.selected and fresh.auto:
                    return frame, fresh
                panel = fresh
                continue
            previous = panel.selected
            lower = previous-1
            if lower < 1:
                break
            if lower not in panel.rows:
                if scrolls >= 5:
                    break
                self.player.checkpoint()
                self.player.screen.scroll_at(self.player.rect, panel.scroll, -2)
                scrolls += 1
                self.wait(.65)
                frame, panel = self.until('Reading raid tiers', self.panel)
                continue

            def changed(image):
                current = self.panel(image)
                return current if current and current.selected == lower else None

            def missed(image):
                current = self.panel(image)
                if current and current.selected == previous and not current.auto and current.remaining != 0:
                    return current.rows.get(lower)
                return None

            scrolls = 0
            self.click(frame, panel.rows[lower])
            self.wait(.4)
            frame, panel = self.until('Selecting a lower tier', changed, retry=self.retry_click(missed))
        raise Stop('No available Auto Raid tier found.')

    def start_auto(self, frame, panel):
        if not panel.auto or panel.selected < 1 or panel.remaining == 0:
            raise Stop('Auto Raid is unavailable.')

        def still_available(image):
            result = self.panel(image)
            if result and result.selected == panel.selected and result.remaining != 0:
                return result.auto
            return None

        self.click(frame, panel.auto)
        frame, state = self.until('Opening Auto Raid', auto_state,
                                  retry=self.retry_click(still_available), seconds=50)
        if state[0] == 'running':
            return
        if state[0] != 'preview':
            raise Stop('Unexpected Auto Raid screen.')

        def running(image):
            current = auto_state(image)
            return current and current[0] == 'running'

        def preview(image):
            current = auto_state(image)
            return current[1] if current and current[0] == 'preview' else None

        self.click(frame, state[1])
        self.until('Starting Auto Raid', running, retry=self.retry_click(preview),
                   seconds=80, interval=.55)


def cycle_screen(frame):
    state = auto_state(frame)
    if state:
        return state
    point = reconnect(frame)
    if point:
        return 'reconnect', point
    if lobby(frame):
        return 'lobby', None
    return None


DEFAULT_TASKS = ('holiday', 'regular', 'tower')
TOWER_TASKS = ('tower', 'tower1', 'tower2', 'tower3')


def task_queue(tasks):
    if tasks is None:
        return DEFAULT_TASKS
    if (not isinstance(tasks, list) or not 1 <= len(tasks) <= 32 or
            any(t not in ('regular', 'holiday', *TOWER_TASKS) for t in tasks)):
        raise ValueError('Invalid mission queue.')
    return tuple(tasks)


class DailyCycle(Tower):
    """Run an immutable snapshot of the same queue for manual and timed starts."""

    mission = 'Daily missions'

    def establish(self):
        def screen(image):
            result = cycle_screen(image)
            if not result and isinstance(getattr(self.player,'daily_routes',None),dict):
                from missions import resume_screen
                progress=self.player.queue_progress
                if (progress.index<len(progress.tasks) and
                        progress.tasks[progress.index] in ('holiday','regular') and travel_close(image)):
                    return 'travel_map',None
                scene=resume_screen(image,progress)
                if not scene and travel_icon(image):
                    return 'lobby',None
                return scene
            return result
        def ready(image):
            result = screen(image)
            return result if result and result[0]!='reconnect' else None
        frame,state=self.until('Identifying the current mission',screen,retry=self.close_travel,seconds=100,interval=.6)
        if state[0]=='reconnect':
            self.click(frame,state[1])
            frame,state=self.until('Reconnecting to Roblox',ready,
                                   retry=lambda im: self.retry_click(reconnect)(im) or self.close_travel(im),
                                   seconds=140,interval=1)
        return frame,state

    def wait_for_result(self):
        """A rejoin, a missing frame or an allowance reset is not a finish."""
        def result(image):
            current = auto_state(image)
            if current:
                return current if current[0] == 'return' else None
            if reconnect(image):
                return 'reconnect', None
            return None

        # Roblox owns this timer. While the app is in the background,
        # send no input and wait for the same Roblox window to return.
        while True:
            try:
                frame, state = self.until('Waiting for Auto Raid results', result,
                                          seconds=float('inf'), interval=4)
                break
            except FocusLost:
                p = self.player
                if p.held or p.stop.is_set():
                    raise
                diag.event('auto.wait_focus')
                while not p.stop.wait(.5):
                    active = p.screen.active()
                    if active:
                        if active[0] != p.rect[0]:
                            raise
                        break
                else:
                    raise Stop('Playback stopped.')
        if state[0] == 'reconnect':
            return False

        def retry_return(image):
            current = auto_state(image)
            if not current or current[0] != 'return':
                return False
            # The first click on the left of the button can be ignored.
            # Only use its centre on a newly confirmed results screen.
            x, y = current[1]
            for left, top, right, bottom in bars(image, 'blue', (.17, .66, .85, .99), .073, .36):
                if left <= x < right and top <= y < bottom:
                    x = (left + right) // 2
                    break
            return self.click(image, (x, y))

        self.click(frame, state[1])
        self.after_results(retry_return)
        return True

    def after_results(self, retry=None):
        # Back to Raids can open the two-world picker or the Holiday tier
        # list. Only close a recognised menu with an exhausted allowance.
        def destination(image):
            if lobby(image):
                return 'lobby', None
            for holiday in (False, True):
                queue = AutoRaid(self.player, holiday)
                menu = queue.read_menu(image)
                if menu and menu.remaining == 0 and menu.close:
                    return queue, menu
            return None

        frame, (target, menu) = self.until('Returning to the lobby', destination,
                                            retry=retry, seconds=140, interval=.75)
        if menu:
            target.leave_empty(frame, menu)
            if isinstance(getattr(self.player, 'daily_routes', None), dict) and self.player.victories_path:
                from victories import Victories
                Victories(self.player.victories_path, holiday=target.holiday,
                          theme='holiday' if target.holiday else 'desert').observe_remaining(0)

    def automatic_raid(self, task, screen):
        """Resume an active timer without starting a second raid or touching Stop."""
        for attempt in range(3):
            if screen not in ('running', 'return'):
                if screen not in ('lobby', 'travel_map', 'raid_menu'):
                    raise Stop('Unexpected Auto Raid screen.')
                raid = AutoRaid(self.player, holiday=task == 'holiday')
                raid.resume_menu = screen == 'raid_menu'
                raid.resume_map = screen == 'travel_map'
                if not raid.begin():
                    return
            if self.wait_for_result():
                return
            if attempt == 2:
                break
            frame, (screen, point) = self.establish()
            if screen in ('running', 'return') and active_mission(frame) != task:
                raise Stop('Could not identify the active Auto Raid.')
            if screen == 'raid_menu' and point != task:
                raise Stop('A different raid menu is already open.')
        raise Stop('Roblox disconnected while waiting for Auto Raid.')

    def recorded_raid(self,task,screen,theme):
        """A rejoin keeps the task, daily tier and counters on the same queue item."""
        from missions import play_route, resolve_route, route_player, run_raid
        from recovery import RaidDisconnected
        p=self.player
        for attempt in range(3):
            try:
                if screen=='route':
                    play_route(p,route_player(p,task,theme),resume=True)
                else:
                    raid=AutoRaid(p,holiday=task=='holiday')
                    raid.resume_menu=screen=='raid_menu'
                    raid.resume_map=screen=='travel_map'
                    run_raid(raid,task)
                return
            except RaidDisconnected:
                if attempt==2:raise
                p.checkpoint()
                diag.event('cycle.raid_reconnect',attempt=attempt+1,task=task)
                # Reacquire the dialog instead of clicking a cached coordinate.
                # establish() clicks only the verified Reconnect label.
                _,(screen,point)=self.establish()
                if screen=='route':
                    index,theme=resolve_route(p.queue_progress,point)
                    if index!=p.queue_progress.index or theme!=p.queue_progress.theme:
                        raise Stop('The active raid changed after reconnecting.')
                elif screen=='raid_menu' and point==task:
                    continue
                elif screen not in ('lobby','travel_map'):
                    raise Stop('Could not verify the raid after reconnecting.')

    def run_recorded(self, tasks):
        """Pick up the live scene first, using a local checkpoint in the lobby."""
        from missions import park, resolve_route
        from queue_progress import QueueProgress
        p=self.player
        progress=p.queue_progress=QueueProgress(p)
        index=progress.index
        frame,(screen,point)=self.establish()
        theme=None
        if screen=='route':
            if p.daily_mode == 'auto':
                # Never forfeit a live manual match on a timer.
                raise Stop('A manual raid is already in progress.')
            index,theme=resolve_route(progress,point)
        elif screen=='raid_menu':
            index=progress.locate((point,))
            if index is None:raise Stop('A different raid menu is already open.')
        elif screen in ('tower_live','tower_menu'):
            index=progress.locate(TOWER_TASKS)
            if index is None:raise Stop('Tower is already in progress.')
        elif screen in ('running','return'):
            active=active_mission(frame)
            index=progress.locate((active,))
            if index is None:raise Stop('Could not identify the active Auto Raid.')
        elif screen not in ('lobby','travel_map'):
            raise Stop('Unexpected Auto Raid screen.')
        elif progress.finished:
            p.show('Queue already completed.')
            return
        diag.event('cycle.resume',index=index,scene=screen,theme=theme,mode=p.daily_mode)
        while index<len(tasks):
            p.checkpoint()
            task=tasks[index]
            p.task_progress=dict(index=index,total=len(tasks),id=task)
            team=progress.team if index==progress.index else 0
            progress.save(index,theme=theme,team=team)
            diag.event('cycle.task',task=task,index=index,total=len(tasks),scene=screen)
            if task in TOWER_TASKS:
                tower=Tower(p,task=task)
                tower.from_raids=index>0 and tasks[index-1] in ('regular','holiday')
                tower.resume_live=screen=='tower_live'
                tower.run()
            elif p.daily_mode == 'auto' or screen in ('running','return'):
                self.automatic_raid(task, screen)
            else:
                self.recorded_raid(task,screen,theme)
            diag.event('cycle.finished',task=task,index=index)
            index+=1
            progress.save(index)
            screen,theme='lobby',None
        park(p)
        progress.save(index,finished=True)

    def run(self):
        tasks = getattr(self.player, 'tasks', None)
        if not isinstance(tasks, tuple):
            tasks = DEFAULT_TASKS
        if isinstance(getattr(self.player,'daily_routes',None),dict):
            return self.run_recorded(tasks)
        index = retries = 0
        while index < len(tasks):
            self.player.checkpoint()
            task = tasks[index]
            self.player.task_progress = dict(index=index, total=len(tasks), id=task)
            diag.event('cycle.task', task=task, index=index, total=len(tasks), retry=retries)
            if task in TOWER_TASKS:
                tower = Tower(self.player, task=task)
                # Both raid portals can say Play. Only use that prompt when
                # starting directly at Tower, never after returning from raids.
                tower.from_raids = index > 0 and tasks[index-1] in ('regular','holiday')
                tower.run()
            else:
                frame, (screen, point) = self.establish()
                if screen == 'lobby':
                    current = AutoRaid(self.player, holiday=task == 'holiday')
                    if not current.begin():
                        diag.event('cycle.empty', mission=current.name)
                        index += 1
                        retries = 0
                        continue
                elif screen in ('running', 'return'):
                    # Do not travel over an active Auto Raid. Resume its first
                    # remaining occurrence, including in reordered queues.
                    active = active_mission(frame)
                    if active not in ('regular','holiday') or active not in tasks[index:]:
                        raise Stop('Could not identify the active Auto Raid.')
                    index = tasks.index(active, index)
                    task = tasks[index]
                    self.player.task_progress = dict(index=index, total=len(tasks), id=task)
                    diag.event('cycle.resume', task=task, index=index)
                else:
                    raise Stop('Unexpected Auto Raid screen.')
                if not self.wait_for_result():
                    retries += 1
                    if retries > 2:
                        raise Stop('Roblox disconnected repeatedly.')
                    continue
            diag.event('cycle.finished', task=task, index=index)
            index += 1
            retries = 0
