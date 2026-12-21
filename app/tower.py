"""Read the English Tower menus and run the first daily mission from the lobby."""
import time

from PIL import Image, ImageChops, ImageOps

import diagnostics as diag
from buffs import code, read_words
from card_session import Stop, click_allowed
from labels import bars, masks, matches, team_control, team_panel, team_tab, title_height, _panel_edges


def region(frame, area):
    """Use client fractions, excluding the Linux title bar."""
    w, h = frame.size
    top = title_height(frame)
    left, y, right, bottom = area
    return round(left*w), round(top+y*(h-top)), round(right*w), round(top+bottom*(h-top))


def lines(frame, box, level):
    left, top, right, bottom = map(round, box)
    rgb = frame.crop((left, top, right, bottom))
    scale = min(4, max(1, 1840 / min(frame.width, frame.height*1.78)))
    if scale > 1:
        rgb = rgb.resize((round(rgb.width*scale), round(rgb.height*scale)), Image.Resampling.BICUBIC)
    r, g, b = rgb.split()
    ink = ImageChops.darker(r, ImageChops.darker(g, b)).point(
        [0 if i >= level else 255 for i in range(256)])
    for text, confidence, (x, y) in read_words(ink, 11):
        yield code(text), confidence, (left+round(x/scale), top+round(y/scale))


def locate(frame, name, area, levels=(165, 135)):
    box = region(frame, area)
    for level in levels:
        for label, score, point in lines(frame, box, level):
            if (label == name or (name == 'championcity' and label in ('championcitv', 'chamgioncity'))) and score >= 35:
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


def city_button(frame):
    return locate(frame, 'championcity', (0, .045, .29, .45), (155, 185, 130))


def tower_button(frame):
    return locate(frame, 'tower', (.5, .24, .93, .8), (185, 149))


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
        for text, score, (_, y) in lines(frame, name_area, level):
            if text == code(name) and score >= 40:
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
    return tab[1:] if tab else None


def picker_close(frame):
    close = team_control(frame, 'close')
    return close[1:] if close else None


class Tower:
    """One pass through the lobby, Teams, and the entrance to Elemental Tower."""

    def __init__(self, player):
        self.player = player
        self.team = player.tower_team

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
            frame = self.capture()
            match = detect(frame)
            diag.image_event(frame, 'tower.check', step=message, found=bool(match))
            if match:
                return frame, match
            if retry and self.now() >= next_attempt and attempts < 4:
                if retry(frame):
                    attempts += 1
                    diag.event('tower.retry', step=message, attempt=attempts)
                next_attempt = self.now()+1.6
            self.wait(interval)
        raise Stop(message+' · Tower stopped.')

    def retry_click(self, find):
        def retry(frame):
            point = find(frame)
            return bool(point and self.click(frame, point))
        return retry

    def retry_key(self, visible, key):
        def retry(frame):
            if not visible(frame):
                return False
            self.hold(key)
            return True
        return retry

    def open_teams(self, frame, point):
        self.click(frame, point)
        self.until('Opening Teams', picker_close, retry=self.retry_click(team_tab_point))

    def verify_team(self):
        frame, point = self.until('Opening Champions', team_tab_point,
                                  retry=self.retry_key(tower_prompt, 46))
        self.open_teams(frame, point)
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

    def finish(self):
        # Each floor starts a new timer. Only the result panel ends this wait.
        def result_panel(image):
            action = tower_result(image)
            return action if action and action[0] in ('Claim', 'Return') else None

        frame, action = self.until('Waiting for Tower results', result_panel,
                                   seconds=float('inf'), interval=1.5)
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

    def run(self):
        self.until('Waiting for the lobby', lobby)
        self.hold(50)  # M
        image, city = self.until('Finding Champion City', city_button,
                                 retry=self.retry_key(lobby, 50))
        self.click(image, city)
        image, tower = self.until('Finding Tower', tower_button,
                                  retry=self.retry_click(city_button))
        self.click(image, tower)
        self.until('Travelling to Tower', lobby, retry=self.retry_click(tower_button), seconds=75)
        self.hold(32, 3)  # D
        self.until('Finding the Tower entrance', tower_prompt)
        self.hold(46)  # C
        self.verify_team()
        self.until('Finding the Tower entrance', tower_prompt,
                   retry=self.retry_key(team_tab_point, 46))
        self.hold(18)  # E
        image, start = self.until('Finding Start', start_button,
                                  retry=self.retry_key(tower_prompt, 18))
        self.click(image, start)
        self.until('Waiting for the first floor', in_arena,
                   retry=self.retry_click(start_button), seconds=100)
        self.player.show('Activating Auto and moving forward')
        self.hold(20)  # T
        self.wait(.15)
        self.hold(17, 2)  # W
        self.finish()
