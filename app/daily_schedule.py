"""One local daily mission start per calendar day, independent of recordings."""
from datetime import date, datetime
import json
from pathlib import Path
import time

import diagnostics as diag


class DailySchedule:
    """The single-instance desktop host calls tick on its message thread."""

    def __init__(self, path, atomic):
        self.path = Path(path)
        self.atomic = atomic
        self.next_poll = 0
        self.enabled = False
        self.minute = 9*60+5
        self.handoff = None
        self.first = self.last = None
        self.ready = False
        self.invalid = False
        if self.path.exists():
            try:
                row = json.loads(self.path.read_text(encoding='utf-8'))
                self.validate(row['enabled'], row['minute'])
                self.first = date.fromisoformat(row['first'])
                self.last = date.fromisoformat(row['last']) if row.get('last') is not None else None
                self.minute = row['minute']
                self.enabled = row['enabled']
            except (OSError, KeyError, TypeError, ValueError):
                self.invalid = True
                diag.fault('schedule.read')

    @staticmethod
    def validate(enabled, minute):
        if type(enabled) is not bool or type(minute) is not int or not 0 <= minute < 1440:
            raise ValueError('Invalid daily mission schedule.')

    def snapshot(self):
        return dict(enabled=self.enabled, minute=self.minute,
                    first=self.first.isoformat() if self.first else None,
                    last=self.last.isoformat() if self.last else None)

    def save(self, enabled, minute, first, last):
        self.validate(enabled, minute)
        row = dict(enabled=enabled, minute=minute, first=first.isoformat(),
                   last=last.isoformat() if last else None)
        self.atomic(self.path, json.dumps(row))
        self.enabled, self.minute, self.first, self.last = enabled, minute, first, last
        self.invalid = False

    def configure(self, enabled, minute, first=None):
        self.save(enabled, minute, first or date.today(), self.last)
        if self.handoff:
            self.handoff[1].return_after_raid = False
            self.handoff = None
        diag.event('schedule.configured', enabled=enabled, minute=minute)

    def due(self, now):
        today = now.date()
        if not self.enabled or today < self.first or (self.last and today <= self.last):
            return False
        # A short grace period for startup, game focus and an occupied player.
        # Never launch a missed morning job when opening ACX in the evening.
        return 0 <= now.hour*60 + now.minute - self.minute < 5

    def tick(self, host, focus, *, now=None, clock=time.monotonic):
        # GTK calls this on a timer. The Windows input loop polls much faster.
        stamp = clock()
        if not self.ready or not self.enabled or stamp < self.next_poll:
            return False
        self.next_poll = stamp+2
        now = now or datetime.now()
        # If today's queue overlaps a manual raid, let the current round
        # finish and keep its place even beyond the normal startup grace.
        if self.handoff:
            day, owner = self.handoff
            if day != now.date() or owner.stop.is_set() or host.player is not owner:
                owner.return_after_raid = False
                self.handoff = None
        if not self.due(now) and not self.handoff:
            return False
        if host.busy():
            player = getattr(host, 'player', None)
            if (not self.handoff and getattr(player, 'structured', False) is True
                    and player.started and player.loop and not player.paused.is_set()
                    and not player.stop.is_set()):
                self.handoff = now.date(), player
                player.return_after_raid = True
                diag.event('schedule.handoff')
            return False
        if getattr(host, 'choosing', False):
            return False
        if host.card_session and host.card_session.thread.is_alive():
            return False
        try:
            if not focus():
                return False
            # Reserve the date on disk before dispatch. A restart, a repeated
            # local hour or toggling the setting must not cause another start.
            self.save(True, self.minute, self.first, now.date())
            self.handoff = None
            diag.event('schedule.start', minute=self.minute)
            host.send(kind='dailyStart')
            return True
        except Exception as exc:
            self.next_poll = stamp+10
            diag.fault('schedule.start', exc)
            return False

    def message(self, host, msg):
        try:
            if msg.get('action') == 'set':
                self.configure(msg['enabled'], msg['minute'])
            host.send(kind='dailySchedule', value=self.snapshot(), error=self.invalid)
        except (OSError, KeyError, TypeError, ValueError) as exc:
            diag.fault('schedule.settings', exc)
            host.send(kind='dailySchedule', value=self.snapshot(), error=True)
