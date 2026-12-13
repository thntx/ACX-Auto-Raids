"""Custom keys for the foreground editor or Sober. Nothing is registered system-wide."""
import json
import time
from gi.repository import Gio, GLib
from recorder import Controls, focused, TRACKER, TRACKER_PATH
from keymap import Bindings


class Shortcuts:
    def __init__(self,window,dispatch,busy,held=lambda:()):
        self.held=held
        self.window=window
        self.dispatch=dispatch
        self.busy=busy
        self.bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
        self.controls=None
        self.timer=None
        self.bindings=Bindings("off")
        self.check_at=0
        self.in_game=False
        self.error=False
        self.target=None

    def configure(self,preset,custom=None):
        bindings=Bindings(preset,custom)
        self.close()
        self.bindings=bindings
        self.check_at=0
        self.error=False
        if self.bindings.watch:
            self.timer=GLib.timeout_add(14,self.tick)

    def release(self):
        if self.controls:
            self.controls.close()
            self.controls=None
        self.bindings.previous=None

    def close(self):
        if self.timer:GLib.source_remove(self.timer)
        self.timer=None
        self.release()

    def game_active(self):
        data=self.bus.call_sync(TRACKER,TRACKER_PATH,TRACKER,'GetActiveWindow',None,None,
                                Gio.DBusCallFlags.NO_AUTO_START,160,None).unpack()[0]
        return focused(json.loads(data),self.target)

    def tick(self):
        try:
            now=time.monotonic()
            if now<self.check_at and self.error:return True
            if not self.busy() and not self.window.is_active():
                if now>=self.check_at:
                    self.in_game=self.game_active()
                    self.check_at=now+(.10 if self.in_game else .18)
                if not self.in_game:
                    self.release()
                    return True
            if not self.controls:
                self.controls=Controls(self.bindings.watch)
            self.handle(self.controls.down())
            self.error=False
        except (OSError,ValueError,GLib.Error):
            self.release()
            if not self.error:self.dispatch('unavailable')
            self.error=True
            self.check_at=time.monotonic()+2
        return True

    def handle(self,state):
        action=self.bindings.edge(state,self.held())
        if action and (self.busy() or self.window.is_active() or self.game_active()):
            self.dispatch(action)
