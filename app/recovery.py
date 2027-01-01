"""Raid-only visual gates. Never send a click based on elapsed time alone."""
import diagnostics as diag
import time
import threading
from card_session import Desktop, PointerMiss, ReleaseDrift, Stop, same_button, click_allowed, press_advance
from zones import read_hud, raid_rooms
from victories import DailyChest, Victories
from tower import TEAM_DEFAULTS, TeamSelector, team_tab_point
from inventory import read_inventory, panel as inventory_panel
from labels import (team_control,team_tab,team_panel,timeout_choice,retry_button,cooldown_return,confirm_retry,
                    dismiss_results,key_results_close,result_choice,finished_stage,advance_button,
                    reward_space,reward_prompt,banner_hint,normal_chest_prompt,raid_tiers)

# Late rewards are eligible for Retry but not for spending a Raid Key.
KEY_REWARD_WINDOW_S=15
OPPOSITE={17:31,31:17,30:32,32:30}
CHEST_RETRY_S=5
CHEST_SEARCH_S=95  # leave time for the automatic reward
CHEST_SETTLE_S=1.0  # after subsequent E presses, before checking for another leg

def result_control(frame,reason):
    return retry_button(frame,reason) or cooldown_return(frame,reason)


class Returned(Exception):
    """The raid ended in the lobby. Do not start another lap."""


class RaidDisconnected(Stop):
    """A positive Roblox disconnect, not a missing boss counter."""


class TimedOut(Exception):
    """Interrupt the current route, including a combat or card wait."""


class RetryDestination:
    """Compare explicit tier labels across one Retry transition only."""
    def __init__(self):
        self.expected=None
        self.source_reads=0
        self.destination_reads=0
        self.confirmed=False
        self.observed=None

    def observe(self,frame,*,source=False):
        tiers=raid_tiers(frame)
        diag.image_event(frame,'retry.tier',source=source,tiers=sorted(tiers),
                         expected=self.expected,confirmed=self.confirmed)
        if not tiers:return
        value=min(tiers)
        if (len(tiers)!=1 or self.expected not in (None,value)
                or self.observed not in (None,value)):
            diag.event('retry.blocked',level='warning',reason='tier_conflict',
                       expected=self.expected,observed=sorted(tiers))
            raise Stop('Raid tier changed or is ambiguous. Playback stopped.')
        if source:
            self.expected=value
            self.source_reads+=1
        else:
            self.observed=value
            self.destination_reads+=1

    def verified(self):
        return self.confirmed or (self.source_reads>=2 and self.destination_reads>=2
                                   and self.expected==self.observed)


class RaidRecovery:
    def __init__(self,player,teams,victories_path=None):
        self.player=player
        self.teams=teams
        theme=getattr(player,'theme',None)
        self.victories=Victories(path=victories_path,holiday=getattr(player,'count',2)==3,theme=theme)
        self.named_teams=theme in ('desert','holiday') or getattr(player,'named_teams',False) is True
        self.daily=DailyChest(victories_path,theme) if (victories_path and teams
            and (not self.named_teams or getattr(player,'count',2)==3 or theme in ('desert','holiday'))
            and theme in DailyChest.THEMES) else None
        if self.named_teams:
            self.configure(None,None,False)
        else:
            self.configure(1,4,False)
        self.slot=None
        self.restore_pending=False
        self.next_scan=0
        self.busy=False
        self.scanner=None
        self.scan_error=None

    def configure(self,raid_slot,chest_slot,key_chest,check_raid_key=False):
        if self.named_teams:
            # Ignore obsolete position preferences even in imported libraries.
            names=getattr(self.player,'team_names',None)
            if not isinstance(names,dict):names=TEAM_DEFAULTS
            raid_slot,chest_slot=names['raid'],names['chest']
        elif any(type(n)!=int or not 1<=n<=5 for n in (raid_slot,chest_slot)):
            raise ValueError('Choose two team slots from 1 to 5.')
        if type(key_chest)!=bool or type(check_raid_key)!=bool:raise ValueError('Invalid Key Chest option.')
        self.raid_slot=raid_slot
        self.chest_slot=chest_slot
        self.key_chest=key_chest
        self.check_raid_key=check_raid_key
        self.begin_loot()

    def begin_loot(self):
        self.first_attempt_at=None
        self.key_checked=False
        self.key_attempted=False
        self.chest_anchor=None
        self.chest_retries=0
        self.chest_steps=0
        self.retry_after=None

    def observe(self,frame):
        p=self.player
        if self.busy or not p.loop or p.paused.is_set():return
        now=time.monotonic()
        if now<self.next_scan:return
        self.next_scan=now+.52
        loss=timeout_choice(frame)
        diag.image_event(frame,'timeout.check',detected=bool(loss))
        if loss:raise TimedOut()

    def finish_scan(self,*,wait=False,discard=False):
        """Hand an interrupt back to the input thread. Only join at a safe boundary."""
        if self.scanner is None:return
        if not wait and self.scanner.is_alive():return
        self.scanner.join()
        self.scanner=None
        error,self.scan_error=self.scan_error,None
        if error is not None and not discard:raise error

    def poll(self):
        # Only timed movement uses this worker. In visual waits the ordinary
        # frame observer already checks for defeat on the very same capture.
        self.finish_scan()
        p=self.player
        if (self.busy or self.scanner or not p.loop or p.watcher or
                p.paused.is_set() or p.stop.is_set() or time.monotonic()<self.next_scan):
            return
        rect=list(p.rect)
        def sample():
            try:
                capture=getattr(p.screen,'motion_frame',p.screen.frame)
                image=capture(rect)
                if not getattr(p.screen,'observer',None):self.observe(image)
            except Exception as exc:
                self.scan_error=exc
        self.scanner=threading.Thread(target=sample,name='ACX timeout check',daemon=True)
        self.scanner.start()

    def repeat_unchanged(self,read,hit,description,size):
        """One retry for a reversible UI action that still has the same effect.

        A positive read must identify the original, still-actionable control.
        Its disappearance, a changed window or a pause cancels this retry.
        The caller separately confirms the destination before continuing.
        """
        p=self.player
        delay=p.delay
        deadline=time.monotonic()+2.5
        while not p.stop.wait(.17):
            p.checkpoint()
            if delay!=p.delay or p.paused.is_set():return
            frame=p.screen.frame(p.rect)
            if frame.size!=size:return
            current=read(frame)
            if not same_button(hit,current):return
            if time.monotonic()<deadline:continue
            sent=p.screen.click(p.rect,frame.size,current[1:],click_allowed(p))
            diag.image_event(frame,'vision.repeat',target=description,match=current,sent=sent)
            return

    def find(self,read,description,seconds=12,press=False,stable=0,optional=False,repeat=None,ready=None,with_size=False,immediate=None):
        p=self.player
        diag.event('vision.wait',target=description,limit_s=seconds,press=bool(press),stable_s=stable,optional=optional)
        until=time.monotonic()-p.delay+seconds
        previous=None
        since=delay=None
        while not p.stop.is_set():
            p.checkpoint()
            if delay!=p.delay:
                previous=None
                delay=p.delay
            if time.monotonic()>until+p.delay:
                break
            frame=p.screen.frame(p.rect)
            current=read(frame)
            diag.image_event(frame,'vision.match',target=description,match=current,stable=same_button(previous,current),
                             elapsed_ms=round((time.monotonic()-p.delay+seconds-until)*1000))
            matched=same_button(previous,current)
            if not matched:since=time.monotonic()
            # A positive action target is ready immediately. Passive states
            # (e.g. a loaded room) still need independent observations.
            action=bool(current and (press(current) if callable(press) else press))
            # A possible card offer starts recognition immediately, without a click.
            if (current and (action or (immediate and immediate(current)) or
                             (matched and time.monotonic()-since>=stable))
                    and not p.paused.is_set()
                    and (ready is None or ready(current))):
                if not action:
                    diag.event('vision.confirmed',target=description,match=current)
                    return (current,frame.size) if with_size else current
                try:
                    if current[0] in ('Fight Boss','Next Stage'):
                        sent=press_advance(p.screen,p.rect,frame,current,click_allowed(p))
                    else:
                        sent=p.screen.click(p.rect,frame.size,current[1:],click_allowed(p))
                    if sent:
                        if hasattr(p,'measure'):p.measure('button',time.monotonic()-p.delay+seconds-until)
                        diag.event('vision.clicked',target=description,match=current)
                        if repeat:self.repeat_unchanged(repeat,current,description,frame.size)
                        return current
                except PointerMiss as exc:
                    raise Stop('When trying to press '+description+' · '+str(exc)) from exc
                current=None
            previous=current
            p.stop.wait(.13)
        diag.event('vision.expired',target=description,cancelled=p.stop.is_set(),optional=optional,
                   level='info' if optional or p.stop.is_set() else 'warning')
        if optional and not p.stop.is_set():return None
        raise Stop('Could not verify '+description+'. Playback stopped.')

    def inventory(self):
        p=self.player
        p.checkpoint()
        p.button(46,True)
        try:p.stop.wait(.09)
        finally:p.button(46,False)
        p.stop.wait(.32)

    def team_view(self,frame,slot):
        # The HUD and the inventory can both show through the picker.
        # Always inspect the frontmost menu first.
        if team_panel(frame):return ('Panel',0,0)
        tab=team_tab(frame)
        if tab:return tab
        if slot==self.raid_slot:
            # C opens Champions over a victory panel. Closing Champions
            # returns to that same panel, which is ready for Retry.
            if result_choice(frame,'timeout'):return None
            if result_control(frame,'completed') or timeout_choice(frame):return ('Game',0,0)
        if read_hud(frame,allow_partial=True)==(1,1,0):return ('Game',0,0)
        return None

    def reveal_chest_room(self):
        """Resume on a picker left open after an interrupted chest attempt."""
        p=self.player
        p.show('Teams open · checking room before resuming chests…')
        # The menu hides the counters. First close it without choosing a
        # team, then require a fresh result or the cleared boss room.
        self.busy=True
        try:
            def close(im):return team_control(im,'close')
            self.find(close,'closing Teams on resume',5,True,repeat=close)
            visible=None
            def room(im):
                nonlocal visible
                if team_panel(im) or team_tab(im):return None
                result=self.result_at(im)
                if result or read_hud(im,allow_partial=True)==(1,1,0):
                    visible=im
                    return result or ('Clear',0,0)
            def after_close(im):
                if team_panel(im):return None
                return team_tab(im) or room(im)
            state=self.find(after_close,'exit from Teams',6,stable=.3)
            if state[0]=='Teams':
                self.inventory()
                self.find(room,'the cleared boss room or raid result',8,stable=.4)
            return visible
        finally:
            self.busy=False
            self.next_scan=0

    def press_team_tab(self,hit,size,slot,*,retry=False):
        p=self.player
        delay=p.delay
        p.checkpoint()
        if delay!=p.delay or p.stop.is_set() or p.paused.is_set():return False
        try:
            sent=p.screen.click(p.rect,size,hit[1:],click_allowed(p))
        except ReleaseDrift:
            # The down event may already have opened the selector. Inspect
            # the next frame before considering another tab click.
            diag.event('team.open_uncertain',slot=slot,point=hit[1:],reason='release_drift')
            return False
        diag.event('team.open',slot=slot,point=hit[1:],retry=retry,sent=sent)
        return sent

    def equip_named(self,name):
        p=self.player
        picker=TeamSelector(p,name)
        started=picker.now()
        frame=picker.capture()
        self.slot=None
        if name==self.chest_slot:self.restore_pending=True
        if not team_panel(frame):
            tab=team_tab_point(frame)
            if tab:
                picker.open_teams(frame,tab)
            else:
                def in_game(im):
                    return not team_panel(im) and not team_tab(im) and (
                        read_hud(im,allow_partial=True) or result_control(im,'completed') or timeout_choice(im))
                picker.open_picker(in_game)
        picker.verify_team()
        # Verify that C dismissed Champions before sending movement, E or Retry.
        def back(im):
            if team_panel(im) or team_tab(im):return None
            if (read_hud(im,allow_partial=True) or result_control(im,'completed')
                    or timeout_choice(im) or reward_prompt(im)):
                return ('Game',0,0)
        self.find(back,'leaving Champions',10)
        self.slot=name
        self.restore_pending=name==self.chest_slot
        diag.event('team.equipped',team=name,proof='Equipped')
        p.measure('team',picker.now()-started)

    def equip(self,slot):
        if not self.teams:return
        if isinstance(slot,str):return self.equip_named(slot)
        # Archived, position-based recordings used the old team picker.
        p=self.player
        started=time.monotonic()-p.delay
        label='slot '+str(slot)+' in Teams'
        p.show('Teams · selecting slot '+str(slot)+(' to open the chest…' if slot==self.chest_slot else ' to continue…'))
        def view(im):return self.team_view(im,slot)
        def menu(im):
            if team_panel(im):return ('Panel',0,0)
            return team_tab(im)
        state,size=self.find(view,'gameplay or inventory for '+label,10,stable=.28,with_size=True)
        if state[0]=='Game':
            self.inventory()
            state,size=self.find(menu,'opening the inventory for '+label,7,with_size=True)
        def row(im):return team_control(im,slot)
        opened=state[0]=='Teams'
        if opened:
            # Use the detected tab directly, even if its hover style changes.
            self.press_team_tab(state,size,slot)
        sent_at=time.monotonic()-p.delay
        initial_delay=p.delay
        retry_allowed=opened
        def inspect(im):
            nonlocal retry_allowed
            found=row(im)
            if found:
                retry_allowed=False
                return found
            # A tab can show through an unreadable picker. Once a picker has
            # been seen, the opening action must never toggle it closed.
            if team_panel(im):
                retry_allowed=False
                view_name='picker'
            elif retry_allowed and initial_delay==p.delay:
                tab=team_tab(im,retry=True)
                if tab:return tab
                view_name='unknown'
            else:view_name='unknown'
            diag.image_event(im,'team.unreadable',slot=slot,view=view_name)
        retries=0
        def ready(hit):
            # A label persisting behind a popup must not drive an endless
            # open/close loop. Keep checking for the row after the last try.
            return hit[0]!='Teams' or (retries<3 and time.monotonic()-p.delay-sent_at>=2.4)
        # Keep collecting evidence for the entire wait. An unreadable frame
        # breaks the streak, but does not exhaust a separate retry deadline.
        state,size=self.find(inspect,label,8.4,ready=ready,with_size=True)
        while state[0]=='Teams':
            sent=self.press_team_tab(state,size,slot,retry=True)
            retries+=1
            diag.event('team.open_retry',slot=slot,clicked=sent,point=state[1:],attempt=retries)
            sent_at=time.monotonic()-p.delay
            state,size=self.find(inspect,label,10,ready=ready,with_size=True)

        def selected(im):
            found=row(im)
            return found if found and found[0]=='Equipped' else None
        if state[0]!='Equipped':
            def available(im):
                found=row(im)
                return found if found and found[0]=='Equip' else None
            self.slot=None
            if slot==self.chest_slot:self.restore_pending=True
            self.find(available,label,5,True,repeat=available)
            p.show('Teams · verifying switch to slot '+str(slot)+'…')
            # A verified row click may return directly to the inventory.
            # A visible picker still requires its green mark. Never reopen it.
            def after_equip(im):
                return selected(im) if team_panel(im) else team_tab(im)
            state=self.find(after_equip,'switching to '+label,7,stable=.3)
        self.slot=slot
        diag.event("team.equipped",slot=slot,proof=state[0])
        self.restore_pending=slot==self.chest_slot
        if state[0]=='Equipped':
            def close(im):return team_control(im,'close') if selected(im) else None
            self.find(close,'closing the picker after confirming '+label,5,True,repeat=close)
            state=self.find(lambda im:None if team_panel(im) else view(im),
                            'leaving the picker for '+label,7,stable=.32)
        if state[0]=='Teams':
            self.inventory()
        def back(im):
            state=view(im)
            return state if state and state[0]=='Game' else None
        self.find(back,'the return to gameplay after '+label,10,stable=.45)
        if hasattr(p,'measure'):p.measure('team',time.monotonic()-p.delay-started)
        p.show('Teams · slot '+str(slot)+' equipped.')

    def tap(self,key,seconds=.09):
        """One short key hold, safe even if playback stops during the press."""
        p=self.player
        p.checkpoint()
        if p.held:raise Stop('All controls must be released.')
        p.button(key,True)
        try:p.stop.wait(seconds)
        finally:p.button(key,False)
        p.checkpoint()

    def clear_reward(self):
        """Dismiss the reward in an empty area, keeping the results open."""
        p=self.player
        p.show('CHEST team · dismissing reward…')
        # Empty space on the scoreboard is not proof of an open reward.
        def still_open(im):return reward_space(im) if reward_prompt(im) else None
        def target(im):
            point=reward_space(im)
            if point:return point
            # The popup may disappear between the outcome and the click.
            # Accept a stable result without clicking its Retry button here.
            if (not team_panel(im) and not team_tab(im) and not inventory_panel(im)
                    and not confirm_retry(im) and result_control(im,'completed') and not reward_prompt(im)):
                return ('Dismissed',0,0)
        state=self.find(target,'an empty area to dismiss the reward',5,
                        press=lambda hit:hit[0]=='Reward',repeat=still_open)
        if state[0]=='Dismissed':
            diag.event('loot.dismissed',reason='result_visible')
            return
        p.wait_until(time.monotonic()-p.delay+.5)

    def resolve_banner(self,frame,reading):
        """Uncertain results can veto a chest route, never trigger a click."""
        # A live combat room cannot be a pending boss chest. Full results
        # have already been checked before this weak colour-only hint.
        if reading and reading[1]>1 and reading[2] is not None and reading[2]>0:return None
        if banner_hint(frame) or (self.victories.pending and reading==(1,1,0)):
            diag.image_event(frame,'loot.blocked',reason='possible_result')
            return self.find(self.result_at,'the result and Retry',8)
        return None

    def prepare_chest(self,*,allow_retry):
        """Check both sides of the team switch. True skips the recorded E."""
        p=self.player
        pauses=p.pause_count
        for equipped in (False,True):
            if equipped:
                self.equip(self.chest_slot)
                if self.slot!=self.chest_slot:raise Stop('CHEST team not confirmed. Chest locked.')
            p.checkpoint()
            frame=p.screen.frame(p.rect)
            if confirm_retry(frame):raise Stop('Raid already finished.')
            result=self.result_at(frame)
            if result and result[0]=='timeout':raise TimedOut()
            if result or reward_prompt(frame) or banner_hint(frame):
                diag.image_event(frame,'loot.blocked',reason='reward_or_result',equipped=equipped)
                self.restore_pending=True
                return True
        # The first recorded E is allowed even if effects obscure the text.
        # Save context independently of prompt visibility. A resume at the
        # chest without a recorded approach must not start a search.
        if allow_retry and read_hud(frame,allow_partial=True) in (None,(1,1,0)):
            marker=normal_chest_prompt(frame)
            self.chest_anchor=(tuple(p.rect),marker,pauses,frame.size)
            diag.image_event(frame,'loot.anchor',armed=True,in_range=bool(marker))
        return False

    def daily_period(self):
        if not self.daily:return None
        try:
            state=self.daily.snapshot()
            if state['status']=='available':return state['period']
        except OSError:
            diag.fault('daily.chest')
        return None

    def try_key_chest(self,free_day=None):
        """Free attempts skip Inventory. Paid attempts check only when opted in."""
        p=self.player
        if self.first_attempt_at is None or self.key_attempted:return
        if free_day is None and (not self.key_chest or self.chest_retries):return
        if self.slot!=self.chest_slot or p.held:raise Stop('Key Chest · team or controls unverified.')
        def outside(im):
            if inventory_panel(im) or team_panel(im) or team_tab(im) or confirm_retry(im):return None
            if result_choice(im,'completed'):return ('Results',0,0)
            if reward_prompt(im):return None
            # The boss room and first reward were already confirmed. The
            # HUD may still be covered when the reward disappears.
            return ('Game',0,0)
        state=self.find(outside,'reward dismissal',5,stable=.15,optional=True)
        if not state or state[0]!='Game':
            p.show('Key Chest · game finished or screen unconfirmed. Skipping key.')
            return
        if free_day is not None:
            if self.daily_period()!=free_day:return
            p.show('Free chest · approaching second chest…')
        elif self.check_raid_key:
            p.show('Key Chest · looking for Raid Key in inventory…')
            self.tap(35)  # H
            def items(im):
                found=read_inventory(im)
                diag.image_event(im,"key.inventory",readable=found is not None,found=found)
                if found is not None:return ('Key' if found else 'Empty',0,0)
            item=self.find(items,'the inventory',8,stable=.55,optional=True)
            im=p.screen.frame(p.rect)
            if not inventory_panel(im):
                p.show('Inventory not confirmed. Skipping Key Chest.')
                return
            ready=bool(item and item[0]=='Key' and read_inventory(im) is True)
            self.tap(35)
            state=self.find(outside,'the return to gameplay after closing Inventory',10,stable=.2)
            if state[0]=='Results':return
            if not ready:
                p.show('Raid Key not detected. Continuing without spending a key.')
                return
            p.show('Raid Key confirmed · approaching second chest…')
        else:
            p.show('Key Chest · approaching second chest without checking inventory…')
        self.tap(30,.25)  # A
        p.wait_until(time.monotonic()-p.delay+.12)
        # A terminal panel may have appeared while moving. Never issue
        # another paid interaction over it or a freshly opened inventory.
        im=p.screen.frame(p.rect)
        if (result_choice(im,'completed') or inventory_panel(im) or team_panel(im)
                or team_tab(im) or confirm_retry(im) or reward_prompt(im)):
            diag.event('key.skip',reason='overlay')
            return
        p.checkpoint()
        if free_day is not None:
            # Persist before E, even if the second reward is never observed.
            try:
                if not self.daily.reserve(free_day):return
            except OSError:
                diag.fault('daily.chest')
                return
        self.key_attempted=True
        diag.event("key.open_attempt",team=self.slot,confirmed=free_day is None and self.check_raid_key,free=free_day is not None)
        self.tap(18)  # Never repeat a second-chest interaction.
        p.show('Key Chest · checking the result before returning to RAID…')
        # The first chest's small Retry banner can persist during the
        # second opening animation. Prefer a new reward or the final panel.
        banner_after=time.monotonic()-p.delay+5
        p.wait_until(time.monotonic()-p.delay+.85)
        def after(im):
            if result_choice(im,'completed'):return ('Results',0,0)
            if reward_prompt(im):return ('Reward',0,0)
            if key_results_close(im):return ('Key results',0,0)
            if time.monotonic()-p.delay>=banner_after and result_control(im,'completed'):
                return ('Retry',0,0)
        state=self.find(after,'the reward or result of the second chest',15,stable=.3,optional=True)
        diag.event('key.outcome',result=state[0] if state else 'pending')
        if state and state[0]=='Key results':
            # Legacy two-button popup without a recognised victory title.
            self.find(key_results_close,'close button on the second chest result',5,True,repeat=key_results_close)
        elif state:
            self.clear_reward()

    def retry_enabled(self,delay):
        p=self.player
        return (self.chest_anchor and self.first_attempt_at is not None
                and not self.key_attempted and not self.key_checked
                and self.slot==self.chest_slot and p.delay==delay
                and not (p.stop.is_set() or p.paused.is_set() or p.skip_zone.is_set())
                and tuple(p.rect)==self.chest_anchor[0] and p.pause_count==self.chest_anchor[2]
                and time.monotonic()-self.first_attempt_at<CHEST_SEARCH_S)

    def chest_target(self,im):
        _,marker,_,size=self.chest_anchor
        if (im.size!=size or banner_hint(im) or timeout_choice(im) or confirm_retry(im)
                or inventory_panel(im) or team_panel(im) or team_tab(im)):
            return None
        hud=read_hud(im,allow_partial=True)
        if hud is None and not marker:return ('Unclear',0,0)
        if hud!=(1,1,0):return None
        target=normal_chest_prompt(im,search=True)
        if marker and not same_button(marker,target):
            # A free prompt disappearing after E may mean it is opening.
            # Do not walk towards an adjacent paid chest in that case.
            return None
        return target

    def chest_hold(self,key,duration,delay):
        """Keep capture out of a timed hold. Never re-press on resume."""
        p=self.player
        p.screen.check_focus(p.rect)
        if p.held or not self.retry_enabled(delay):return False
        try:
            p.button(key,True)
            end=time.monotonic()+duration
            while self.retry_enabled(delay):
                left=end-time.monotonic()
                if left<=0:return True
                p.stop.wait(min(left,.04))
                p.screen.check_focus(p.rect)
            return False
        finally:
            if key in p.held:p.button(key,False)

    def retry_chest(self,target,delay):
        """Alternate complete W/S legs with a fresh observation and one E."""
        if self.chest_steps==self.chest_retries:
            step=self.chest_steps+1
            key=17 if step%2 else 31
            # Never start a partial leg at the end of the search window.
            if time.monotonic()-self.first_attempt_at+step+1>=CHEST_SEARCH_S:return False
            if not self.chest_hold(key,step,delay):return False
            self.chest_steps=step
            # The prompt can move on screen when the character moves.
            rect,_,pauses,size=self.chest_anchor
            self.chest_anchor=(rect,None,pauses,size)
            self.retry_after=time.monotonic()+.10
            diag.event('loot.search_step',step=step,direction='W' if key==17 else 'S',duration_s=step)
        else:
            # A fresh boss-room field or explicit normal prompt is required.
            # A reward, key prompt or result cancels the pending E in outcome.
            if not self.chest_hold(18,.10,delay):return False
            self.chest_retries+=1
            if target[0]=='Closed':
                rect,_,pauses,size=self.chest_anchor
                self.chest_anchor=(rect,target,pauses,size)
            self.retry_after=time.monotonic()+CHEST_SETTLE_S
            diag.event('loot.open_retry',attempt=self.chest_retries,steps=self.chest_steps,
                       evidence=target[0])
        return True

    def loot_result(self,final):
        """Never restore the combat slot on a timer, an empty room or a reward alone."""
        p=self.player
        if p.held or self.slot!=self.chest_slot:raise Stop('Chests · CHEST team or controls unverified.')
        if final:p.show('CHEST team · waiting for opening or Retry…')
        delay=p.delay
        deadline=time.monotonic()-delay+(420 if final else 1.15)
        def outcome(im):
            captured=time.monotonic()
            found=result_control(im,'completed')
            if not found and reward_prompt(im):found=('Reward',0,0)
            if found:
                self.chest_anchor=None
                return found
            if not self.chest_anchor or not final:return None
            if self.retry_enabled(delay):
                due=self.retry_after or self.first_attempt_at+CHEST_RETRY_S
                # If we started out of reach, wait for the first E to settle.
                if captured<due and not self.chest_anchor[1]:return None
                target=self.chest_target(im)
                if target:
                    if target[0]=='Unclear':return None
                    return target if captured>=due else None
            diag.event('loot.retry_cancelled',reason='uncertain_or_interrupted')
            self.chest_anchor=None
        while True:
            result=self.find(outcome,'the reward or Retry',deadline+p.delay-time.monotonic(),optional=not final,
                             immediate=lambda hit:hit[0] in ('Closed','Search'))
            if not result:return False
            if result[0] not in ('Closed','Search'):break
            if not self.retry_chest(result,delay):self.chest_anchor=None
        elapsed=None if self.first_attempt_at is None else time.monotonic()-self.first_attempt_at
        diag.event('loot.outcome',result=result[0],slot=self.slot,key_enabled=self.key_chest,elapsed_s=elapsed)
        if result[0] in ('Retry','Cooldown'):self.victories.win()
        p.wait_until(time.monotonic()-p.delay+.85)
        p.checkpoint()
        frame=p.screen.frame(p.rect)
        finished=result[0]=='Cooldown' or bool(result_choice(frame,'completed'))
        if not (team_panel(frame) or team_tab(frame)):
            self.clear_reward()
        if elapsed is not None and not self.key_checked:
            self.key_checked=True
            free_day=self.daily_period()
            if finished:
                diag.event('key.skip',reason='results')
            elif free_day is not None:
                self.try_key_chest(free_day)
            elif self.key_chest and not (self.chest_retries or self.chest_steps):
                if elapsed>KEY_REWARD_WINDOW_S:
                    diag.event('key.skip',reason='late_reward')
                else:
                    self.try_key_chest()

        if not final and result[0] not in ('Retry','Cooldown'):
            return bool(self.find(lambda im:result_control(im,'completed'),
                                  'victory',1.2,optional=True))
        return True

    def restore_combat(self,reason='completed'):
        # A timeout before the chest must never open the inventory.
        if not self.teams or not self.restore_pending:return
        p=self.player
        p.show('CHEST team · waiting for Retry before switching back to RAID…')
        def ready(im):
            button=result_control(im,reason)
            if button and result_choice(im,reason):return button
            if reason=='completed' and reward_prompt(im):return ('Reward',0,0)
            return button
        state=self.find(ready,'Retry before switching teams',420,stable=.12)
        if state[0]=='Reward':
            self.clear_reward()
            self.find(lambda im:result_control(im,reason) if not reward_prompt(im) else None,
                      'Retry after dismissing the reward',420,stable=.12)
        if reason=='completed':self.victories.win()
        if reason=='timeout' and result_choice(p.screen.frame(p.rect),reason):
            def close(im):return dismiss_results(im,reason)
            self.find(close,'Results closing',5,True,repeat=close)
        if self.slot!=self.raid_slot:
            self.equip(self.raid_slot)
        self.restore_pending=False

    def resume_stage(self,stage):
        p=self.player
        p.show('Stage '+str(stage)+' complete · checking the button to continue…')
        def action(im):
            found=finished_stage(im,getattr(p,'stage_rooms',3))
            return found[1] if found and found[0]==stage else None
        self.find(action,'the completed stage and its button',8,True)
        self.wait_start(boss=stage==3)

    @staticmethod
    def live_boss(frame):
        return (read_hud(frame)==(1,1,1) and not timeout_choice(frame)
                and not result_control(frame,'completed') and not confirm_retry(frame))

    @staticmethod
    def loaded_room(reading,boss,holiday,retry=False,rooms=9):
        if not reading or reading[2] is None or reading[2]<=0:return False
        room,total,_=reading
        if boss:return (room,total)==(1,1)
        if holiday and not retry:return (room,total) in ((5,rooms),(1,rooms-4))
        return room==1 and total>1

    def wait_start(self,boss=False,holiday=False,retry=False,destination=None):
        p=self.player
        p.show('Waiting for two readings of the live boss in room 1/1…' if boss else 'Waiting for the route to load…')
        streak=0
        live_since=None
        start=time.monotonic()-p.delay
        rooms=getattr(p,'stage_rooms',3)
        total=raid_rooms(getattr(p,"theme",None))
        finished=((total,total,0),(total-4,total-4,0)) if holiday and boss else (() if holiday else ((rooms,rooms,0),))
        next_try=start+2.5
        repeated=0
        while not p.stop.is_set():
            p.checkpoint()
            frame=p.screen.frame(p.rect)
            reading=read_hud(frame)
            good=self.loaded_room(reading,boss,holiday,retry,total)
            if good and retry:
                good=not (timeout_choice(frame) or confirm_retry(frame) or result_control(frame,'completed'))
            if good and destination:
                if live_since is None:live_since=time.monotonic()-p.delay
                destination.observe(frame)
            streak=streak+1 if good else 0
            if streak>=2 and destination and not destination.verified():
                # Never advance solely because the room counter returned to 1.
                # Allow the in-game title to appear after a direct load.
                if (destination.source_reads<2 or time.monotonic()-p.delay-live_since>=4):
                    diag.event('retry.blocked',level='warning',reason='unverified_direct_load',
                               expected=destination.expected,observed=destination.observed)
                    raise Stop('Retry was not confirmed. The destination tier is unknown.')
            elif streak>=2:
                if destination:
                    diag.event('retry.verified',confirmation=destination.confirmed,
                               expected=destination.expected,observed=destination.observed)
                if isinstance(p.screen,Desktop):p.screen.advance_hover=None
                diag.image_event(frame,'stage.loaded',hud=reading,retries=repeated,boss=boss,retry=retry)
                self.victories.new_raid()
                return
            now=time.monotonic()-p.delay
            if retry and live_since is None and not good and now>=next_try:
                # The green confirmation itself may have missed the first
                # click. Only press a second time on the same verified dialog.
                current=confirm_retry(frame)
                if current:
                    if p.screen.click(p.rect,frame.size,current[1:],click_allowed(p)):
                        repeated+=1
                        start=time.monotonic()-p.delay
                        p.show('Retry confirmed again · waiting for first room…')
                    next_try=time.monotonic()-p.delay+(2.5 if repeated<3 else 6)
            elif not retry and finished and (reading in finished or reading is None) and now>=next_try:
                target='Fight Boss' if boss else 'Next Stage'
                current=advance_button(frame,target,attempt=1+repeated%2)
                if current:
                    diag.image_event(frame,'stage.retry',target=current,expected=target,
                                     attempt=repeated+2,hud=reading)
                    if press_advance(p.screen,p.rect,frame,current,click_allowed(p),repeated+2):
                        repeated+=1
                        start=time.monotonic()-p.delay
                        p.show(target+' · waiting for loading…')
                    next_try=time.monotonic()-p.delay+(2.5 if repeated<3 else 6)
                elif isinstance(p.screen,Desktop) and getattr(p.screen,'advance_hover',None):
                    # Only clear a hover left by a sent click if we cannot
                    # read the next target. Never interrupt a detected press.
                    p.screen.leave_advance(p.rect)
            if time.monotonic()-p.delay-start>45:
                raise Stop('Route loading not confirmed. No movement sent.')
            p.stop.wait(.16)
        raise Stop('Playback stopped.')

    @staticmethod
    def result_at(frame):
        # Use the heading as part of the match. Two buttons with the same
        # label on different screens must not count as a stable result.
        for reason in ('timeout','completed'):
            button=result_control(frame,reason)
            if button:return (reason,*button[1:])
        return None

    def wait_result(self):
        self.player.show('Ending · looking for Raid Completed or Out of Time and Retry…')
        return self.find(self.result_at,'the raid result and Retry',420)[0]

    def confirm_or_loaded(self,choose,destination,*,timeout=False):
        """After a verified Retry, the client can show a dialog or load directly."""
        p=self.player
        attempts=3 if timeout else 2
        transitioned=False
        attempt=0
        while not p.stop.is_set():
            again_at=time.monotonic()-p.delay+(3 if attempt<attempts-1 else 8)
            def next_button(im):
                nonlocal transitioned
                confirm=confirm_retry(im)
                if confirm:
                    transitioned=True
                    return confirm
                retry=choose(im)
                if retry:
                    if transitioned or time.monotonic()-p.delay<again_at:return None
                    if not timeout or attempt%3==2:return retry
                    # Only the timeout layout permits offsets. Keep victory
                    # clicks centred and never reuse a previous coordinate.
                    name,x,y=retry
                    dx=round((x-im.size[0]/2)*.22)
                    return (name,x-dx if attempt%3==0 else x+dx,y)
                # Never turn the HUD into a click. A live first room must
                # replace the result. wait_start checks it again before play.
                reading=read_hud(im)
                if (self.loaded_room(reading,False,False,retry=True)
                        and not timeout_choice(im) and not result_control(im,'completed')):
                    transitioned=True
                    destination.observe(im)
                    return ('Loaded',0,0)
            p.show('Retry · waiting for confirmation or first room…')
            state=self.find(next_button,'Retry Raid and confirmation or the first room',30,
                            press=lambda hit:hit[0] in ('Retry','Confirm'))
            diag.event('retry.response',attempt=attempt+1,detected=state[0],timeout=timeout)
            if state[0]!='Retry':
                destination.confirmed=state[0]=='Confirm'
                return
            attempt+=1
        raise Stop('Playback stopped.')

    def resume_confirmation(self):
        """A previous run may have stopped on the explicit Retry Raid dialog."""
        self.busy=True
        try:
            if self.victories.regular_done:
                from labels import cancel_retry
                self.find(cancel_retry,'Cancel on Retry Raid',8,True)
                reason=self.wait_result()
                self.restart(reason,initial=True)
                return
            self.player.show('Retry Raid · checking pending confirmation…')
            self.find(confirm_retry,'Retry Raid confirmation',8,True)
            destination=RetryDestination()
            destination.confirmed=True
            self.wait_start(retry=True,destination=destination)
        finally:
            self.busy=False
            self.next_scan=0

    def restart(self,reason,tail=0,*,initial=False):
        """Restore RAID over a completed panel, then verify Retry again."""
        p=self.player
        self.busy=True
        diag.event('retry.begin',reason=reason,initial=initial,loop=p.loop,tail_s=tail)
        choose=lambda im:result_control(im,reason)
        try:
            p.show(('Time expired' if reason=='timeout' else 'Raid completed')+' · checking Retry…')
            destination=RetryDestination()
            def source(im):
                button=choose(im)
                if button and p.loop:destination.observe(im,source=True)
                return button
            control=self.find(source,'the result and Retry',12)
            if reason=='completed':self.victories.win()
            if initial and reason=='completed' and self.teams:
                # Resuming after a manual opening. The user may still have CHEST
                # equipped. Keep the panel, and never replay the chest E.
                # A bare top banner has no overlay left to dismiss.
                frame=p.screen.frame(p.rect)
                if result_choice(frame,reason) or reward_prompt(frame):self.clear_reward()
                self.restore_pending=True
            self.restore_combat(reason)
            from missions import result_remaining, return_lobby
            if reason=='completed' and self.victories.path and not self.victories.regular_done:
                frame=p.screen.frame(p.rect)
                left=result_remaining(frame,self.victories.limit)
                self.victories.observe_remaining(left,result=True)
            # Restore the combat team before leaving. A regular raid still
            # offers a gold Retry when the free small chests have run out.
            if self.victories.regular_done:
                p.show('Regular raids · daily limit reached.')
                diag.event('cycle.limit',task='regular',count=self.victories.status()[0])
                return_lobby(p,reason)
                raise Returned()
            if p.loop and (getattr(p,'return_after_raid',False) is True
                    or isinstance(control,tuple) and control[0]=='Cooldown'):
                return_lobby(p,reason)
                raise Returned()
            if p.loop:
                action=self.find(choose,'Retry on the results screen',9,press=lambda hit:hit[0]=='Retry')
                if isinstance(action,tuple) and action[0]=='Cooldown':
                    return_lobby(p,reason)
                    raise Returned()
                self.confirm_or_loaded(lambda im:retry_button(im,reason),destination,timeout=reason=='timeout')
            ready=time.monotonic()-p.delay+tail
            if p.loop:self.wait_start(retry=True,destination=destination)
            if tail:p.wait_until(ready)
            diag.event("retry.done",reason=reason,loop=p.loop)
        finally:
            self.busy=False
            self.next_scan=0
