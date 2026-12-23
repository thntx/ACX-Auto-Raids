"""English in-game Auto Raid menus. All points belong to the current game frame."""
from dataclasses import dataclass
import re

from PIL import Image, ImageChops

import diagnostics as diag
from buffs import code, read_words, spans
from card_session import Stop
from labels import bars, matches, red_cross, title_height
from tower import Tower, city_button, lines, lobby, locate, region, team_tab_point


def destination(frame, holiday):
    """The city detail card offers Travel from other worlds and Return locally."""
    raids = locate(frame, 'raids', (.51, .20, .92, .74))
    if not raids:
        raids = locate(frame, 'raids', (.71, .34, .82, .473), (155, 165, 135))
    if not raids:
        return None
    if not holiday:
        return raids
    for area in ((.40, .65, .76, .9), (.29, .60, .85, .92)):
        for level in (155, 185, 130):
            for text, confidence, (x, y) in lines(frame, region(frame, area), level):
                if text in ('return', 'travel') and confidence >= 35 and y > raids[1]:
                    return x, y
    return None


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


def active_mission(frame):
    """Only needed when picking up a session already started in the game."""
    for level in (155, 175, 140):
        for label, score, _ in lines(frame, region(frame, (.26,.126,.74,.234)), level):
            if score < 40:
                continue
            if label == 'holidayraid':
                return 'holiday'
            if label in ('anthive','marines','fireclan','ninja','cursecity','curse','ninjas'):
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
    if unit <= .18 or abs(x-cx) > 10*unit:
        return None
    box = tuple(round(v+k*unit) for v,k in zip((x,y,x,y), (16,175,170,201)))
    tile = frame.crop(box).convert('L').resize((490,84), Image.Resampling.LANCZOS)
    for name, confidence, _ in read_words(tile,7):
        if code(name) == 'reconnect' and confidence >= 55:
            # Keep the mouse away from the caption in case of a missed click.
            return round(x+141*unit), round(y+188*unit)
    return None


def remaining(frame, cx, cy, d, holiday):
    """Read the displayed allowance. The hourly manual raid cap does not apply."""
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


def tier_panel(frame, holiday):
    """Use Select Raid only as a visual anchor, never as a click target."""
    for x, y, r, b in bars(frame, 'bright_green', (.26, .63, .82, .94), .07, .32):
        d = r - x
        if not (3.4 < d/(b-y) < 7 and -.05*d < x-frame.width/2 < .24*d):
            continue
        if not matches(frame, (x+.11*d, y, r-.11*d, b+.04*d), {'selectraid'}):
            continue
        def read(area, level=163):
            return read_block(frame, x, y, d, area, level)
        titles = {code(s) for s, score, _ in read((-2.77,-2.16,-1.30,-1.86)) if score>32}
        if not titles.intersection({'holidayraid'} if holiday else {'raids','raid','cursecity','marineford'}):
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
            return Panel(current, rows, auto, ((x+.72*d)/frame.width,(y-.76*d)/frame.height), left, close)
    return None


class AutoRaid(Tower):
    """Use the game's own Auto Raid feature, separate from manual raid routes."""

    mission = 'Auto Raid'

    def __init__(self, player, holiday):
        super().__init__(player)
        self.holiday = holiday
        self.team = 'LOOT'
        self.name = 'Holiday Raid' if holiday else 'Raids'

    def prompt(self, frame):
        return entrance(frame, self.holiday, approached=True)

    def travel(self):
        self.hold(50)
        image, city = self.until('Finding Champion City', city_button,
                                 retry=self.retry_key(lobby, 50))
        self.click(image, city)

        def target(frame):
            return destination(frame, self.holiday)

        image, point = self.until('Finding ' + self.name, target,
                                  retry=self.retry_click(city_button))
        self.click(image, point)
        self.until('Travelling to ' + self.name, lobby,
                   retry=self.retry_click(target), seconds=100, interval=.45)
        if self.holiday:
            self.walk_to_holiday()
        else:
            p = self.player
            p.checkpoint()
            try:
                for key in (17, 32):
                    p.button(key, True)
                self.wait(2)
            finally:
                p.release()
        self.until('Finding the raid entrance', self.prompt)

    def walk_to_holiday(self):
        self.hold(17, 3.55)
        self.wait(.35)
        # A fresh spawn can put the avatar behind either candy cane.
        # Step clear before moving sideways. Never move on a loading screen.
        for _ in range(2):
            image = self.capture()
            if self.prompt(image) or not lobby(image):
                return
            offset = holiday_offset(image)
            if offset is None:
                return
            if abs(offset) > .06:
                self.hold(31, .54)
                self.hold(30 if offset < 0 else 32, min(.90, abs(offset)*3.2))
                self.hold(17, .80)
            else:
                self.hold(17, .36)
            self.wait(.35)

    def open_menu(self, detect):
        self.open_picker(self.prompt)
        self.verify_team()
        self.until('Finding the raid entrance', self.prompt, retry=self.retry_key(team_tab_point, 46))
        self.hold(18)
        return self.until('Opening ' + self.name, detect,
                          retry=self.retry_key(self.prompt, 18), seconds=25)

    def panel(self, frame):
        return tier_panel(frame, self.holiday)

    def read_menu(self, frame):
        tiers = self.panel(frame)
        if tiers or self.holiday:
            return tiers
        return raid_choice(frame)

    def leave_empty(self, frame, menu):
        if menu.remaining != 0 or not menu.close:
            raise Stop('Could not confirm the raid limit.')

        def again(image):
            current = self.read_menu(image)
            if current and current.remaining == 0:
                return current.close
            return None

        self.click(frame, menu.close)
        self.until('Returning to the lobby', lobby, retry=self.retry_click(again))

    def begin(self):
        """Return False if this allowance is already exhausted."""
        self.travel()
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
        frame, panel = self.select_tier(frame, menu)
        if panel.remaining == 0:
            self.leave_empty(frame, panel)
            return False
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
        if not panel.auto or panel.remaining == 0:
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


class DailyCycle(Tower):
    """Run the in-game queues in order, then rotate the three Tower teams."""

    mission = 'Daily missions'

    def establish(self):
        def ready(image):
            result = cycle_screen(image)
            return result if result and result[0] != 'reconnect' else None

        frame, state = self.until('Waiting for the lobby', cycle_screen, seconds=100, interval=.6)
        if state[0] == 'reconnect':
            self.click(frame, state[1])
            frame, state = self.until('Reconnecting to Roblox', ready,
                                      retry=self.retry_click(reconnect), seconds=140, interval=1)
        return frame, state

    def wait_for_result(self):
        """A rejoin, a missing frame or an allowance reset is not a finish."""
        def result(image):
            current = auto_state(image)
            if current:
                return current if current[0] == 'return' else None
            if reconnect(image):
                return 'reconnect', None
            return None

        frame, state = self.until('Waiting for Auto Raid results', result,
                                  seconds=float('inf'), interval=4)
        if state[0] == 'reconnect':
            return False

        def still_finished(image):
            current = auto_state(image)
            return current[1] if current and current[0] == 'return' else None

        self.click(frame, state[1])
        self.after_results(still_finished)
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

    def run(self):
        index = 0
        retries = 0
        while index < 2:
            frame, (screen, point) = self.establish()
            if screen == 'lobby':
                current = AutoRaid(self.player, holiday=index == 0)
                if not current.begin():
                    diag.event('cycle.empty', mission=current.name)
                    index += 1
                    continue
            elif screen in ('running', 'return'):
                # Resume in place. Never use a fresh travel shortcut or start
                # button on top of a game-managed queue.
                active = active_mission(frame)
                if active == 'regular':
                    index = 1
                elif active != 'holiday' or index != 0:
                    raise Stop('Could not identify the active Auto Raid.')
            else:
                raise Stop('Unexpected Auto Raid screen.')

            if self.wait_for_result():
                diag.event('cycle.finished', holiday=index == 0)
                retries = 0
                index += 1
            else:
                # A disconnect after the last reward can hide Return. Reopen
                # the same menu after reconnecting to read the live allowance.
                retries += 1
                if retries > 2:
                    raise Stop('Roblox disconnected repeatedly.')
        Tower(self.player).run()
