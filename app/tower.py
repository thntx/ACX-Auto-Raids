"""Read the English Tower menus and run the first daily mission from the lobby."""
import time

from PIL import Image, ImageChops

import diagnostics as diag
from buffs import code, read_words
from card_session import Stop, click_allowed
from labels import bars, matches, team_control, team_panel, team_tab, title_height, _panel_edges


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


def named_team(frame):
    rails = _panel_edges(frame)
    if not rails or not team_panel(frame):
        return None
    cx, cy, radius = rails
    name_area = (cx-.90*radius, cy-1.16*radius, cx+.19*radius, cy+.99*radius)
    for level in (165, 135, 192):
        for text, score, (_, y) in lines(frame, name_area, level):
            if text == 'maindps' and score >= 40:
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
        return 'Load', round(cx+.61*radius), round(y)
    if sum(min(rgb) > 98 and max(rgb)-min(rgb) < 20 for rgb in edges) >= 5:
        text_box = (cx+.50*radius, y-.058*radius, cx+.823*radius, y+.058*radius)
        if matches(frame, text_box, {'equipped'}, levels=(125, 165, 208, 215, 196, 232)):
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

    def until(self, message, detect, *, retry=None, seconds=15):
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
            self.wait(.15)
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
        self.player.show('Checking Main DPS')
        deadline = self.now()+30
        next_action = self.now()
        scrolls = loads = 0
        while self.now() < deadline:
            frame = self.capture()
            action = named_team(frame)
            if action and action[0] == 'Equipped':
                diag.image_event(frame, 'tower.team', state='equipped')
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
                    diag.image_event(frame, 'tower.team', state='load', attempt=loads)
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
        raise Stop('Could not verify Main DPS in Teams.')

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
