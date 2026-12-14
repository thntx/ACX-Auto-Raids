"""Raid-only visual gates. Never send a click based on elapsed time alone."""
import diagnostics as diag
import time
import threading
from card_session import AdvanceClick, Desktop, PointerMiss, Stop, same_button
from zones import read_hud
from victories import Victories
from inventory import read_inventory, panel as inventory_panel
from labels import (team_control,team_tab,team_panel,timeout_choice,retry_button,confirm_retry,
                    dismiss_results,key_results_close,result_choice,finished_stage,advance_button,
                    reward_space,reward_prompt,banner_hint,normal_chest_prompt,raid_tiers)

# Late rewards are eligible for Retry but not for spending a Raid Key.
KEY_REWARD_WINDOW_S=15
OPPOSITE={17:31,31:17,30:32,32:30}
CHEST_RETRY_S=5
MAX_CHEST_RETRIES=2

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
            raise Stop('Raid tier changed or is ambiguous. Check the tier before resuming.')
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
        self.victories=Victories(path=victories_path,holiday=getattr(player,'count',2)==3)
        self.configure(1,4,False)
        self.slot=None
        self.restore_pending=False
        self.next_scan=0
        self.busy=False
        self.scanner=None
        self.scan_error=None

    def configure(self,raid_slot,chest_slot,key_chest):
        if any(type(n)!=int or not 1<=n<=5 for n in (raid_slot,chest_slot)):
            raise ValueError('Choose two team slots from 1 to 5.')
        if type(key_chest)!=bool:raise ValueError('Invalid Key Chest option.')
        self.raid_slot=raid_slot
        self.chest_slot=chest_slot
        self.key_chest=key_chest
        self.begin_loot()

    def begin_loot(self):
        self.first_attempt_at=None
        self.key_checked=False
        self.key_attempted=False
        self.chest_anchor=None
        self.chest_retries=0
        self.retry_after=None

    def wait_limit(self):
        """Only wait between raids, with all controls released."""
        p=self.player
        last=None
        while True:
            count,remaining,until=self.victories.status()
            if last is None:diag.event("limit.check",count=count,limit=self.victories.limit,holiday=self.victories.holiday)
            if count<self.victories.limit:
                if last is not None:p.show('New hour · checking Retry again…')
                return
            if self.victories.holiday:
                raise Stop('Holiday · 25 wins today. Playback stopped until tomorrow.')
            if p.stop.is_set():raise Stop('Playback stopped.')
            if p.started:p.checkpoint()
            seconds=int(remaining+.999999)
            if last!=seconds:
                last=seconds
                p.show('15 wins · waiting until '+until+' before Retry · %d:%02d'%(last//60,last%60))
            p.stop.wait(min(.5,remaining))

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
        def unchanged(im):
            return (not p.stop.is_set() and not p.paused.is_set() and delay==p.delay
                    and im.size==size and same_button(hit,read(im)))
        while not p.stop.wait(.17):
            p.checkpoint()
            frame=p.screen.frame(p.rect)
            if not unchanged(frame):return
            if time.monotonic()<deadline:continue
            # Reacquire twice after the deadline, then recheck on hover.
            if p.stop.wait(.15):return
            p.checkpoint()
            frame=p.screen.frame(p.rect)
            if not unchanged(frame):return
            current=read(frame)
            if not same_button(hit,current):return
            sent=p.screen.click(p.rect,frame.size,current[1:],unchanged)
            diag.image_event(frame,'vision.repeat',target=description,match=current,sent=sent)
            return

    def find(self,read,description,seconds=12,press=False,stable=0,optional=False,repeat=None,ready=None,with_size=False):
        p=self.player
        diag.event('vision.wait',target=description,limit_s=seconds,press=bool(press),stable_s=stable,optional=optional)
        until=time.monotonic()-p.delay+seconds
        previous=None
        since=delay=None
        advance=AdvanceClick()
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
            if not same_button(previous,current):
                since=time.monotonic()
            elif (time.monotonic()-since>=stable and not p.paused.is_set()
                  and (ready is None or ready(current))):
                if not press or (callable(press) and not press(current)):
                    diag.event('vision.confirmed',target=description,match=current)
                    return (current,frame.size) if with_size else current
                def verify(new):
                    return (not p.paused.is_set() and not p.stop.is_set() and
                            same_button(current,read(new)))
                try:
                    if current[0] in ('Fight Boss','Next Stage'):
                        clock=lambda:time.monotonic()-p.delay
                        sent=advance.ready(clock()) and advance.press(p.screen,p.rect,frame,current,verify,clock)
                    else:
                        sent=p.screen.click(p.rect,frame.size,current[1:],verify)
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
            if retry_button(frame,'completed') or timeout_choice(frame):return ('Game',0,0)
        if read_hud(frame,allow_partial=True)==(1,1,0):return ('Game',0,0)
        return None

    def reveal_chest_room(self):
        """F9 on a picker left open after an interrupted chest attempt."""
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
        # find() records the dimensions of the matched frame. Desktop.click
        # also checks the window position, focus and pointer after hovering.
        def verify(im):
            return (not p.stop.is_set() and not p.paused.is_set() and p.delay==delay
                    and not team_panel(im) and same_button(hit,team_tab(im,retry=retry)))
        sent=p.screen.click(p.rect,size,hit[1:],verify)
        diag.event('team.open',slot=slot,point=hit[1:],retry=retry,sent=sent)
        return sent

    def equip(self,slot):
        if not self.teams:return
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
            # The menu was already identified on two fresh frames. Recheck
            # after pointer motion, without a second full search for the tab.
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
        def ready(hit):
            return hit[0]!='Teams' or time.monotonic()-p.delay-sent_at>=2.4
        # Keep collecting evidence for the entire wait. An unreadable frame
        # breaks the streak, but does not exhaust a separate retry deadline.
        state,size=self.find(inspect,label,8.4,ready=ready,with_size=True)
        if state[0]=='Teams':
            sent=self.press_team_tab(state,size,slot,retry=True)
            diag.event('team.open_retry',slot=slot,clicked=sent,point=state[1:])
            state=self.find(row,label,6)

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
        """One short key hold, safe even if F9 cancels during the press."""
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
        self.find(reward_space,'an empty area to dismiss the reward',5,True,repeat=still_open)
        p.wait_until(time.monotonic()-p.delay+.5)

    def resolve_banner(self,frame,reading):
        """Uncertain results can veto a chest route, never trigger a click."""
        if banner_hint(frame) or (self.victories.pending and reading==(1,1,0)):
            diag.image_event(frame,'loot.blocked',reason='possible_result')
            return self.find(self.result_at,'the result and Retry',8)
        return None

    def prepare_chest(self,direction):
        """Check both sides of the team switch. True skips the recorded E."""
        p=self.player
        pauses=p.pause_count
        for equipped in (False,True):
            if equipped:
                self.equip(self.chest_slot)
                if self.slot!=self.chest_slot:raise Stop('CHEST team not confirmed. Chest locked.')
            p.checkpoint()
            frame=p.screen.frame(p.rect)
            if confirm_retry(frame):raise Stop('Raid already finished. Enable looping to retry.')
            result=self.result_at(frame)
            if result and result[0]=='timeout':raise TimedOut()
            if result or reward_prompt(frame) or banner_hint(frame):
                diag.image_event(frame,'loot.blocked',reason='reward_or_result',equipped=equipped)
                self.restore_pending=True
                return True
        # The first recorded E is allowed even if effects obscure the text.
        # Only a recognised free prompt can arm any additional interaction.
        if direction in OPPOSITE and read_hud(frame,allow_partial=True)==(1,1,0):
            marker=normal_chest_prompt(frame)
            if marker:
                self.chest_anchor=(direction,tuple(p.rect),marker,pauses)
            diag.image_event(frame,'loot.anchor',armed=bool(marker))
        return False

    def try_key_chest(self):
        """Offer one paid interaction per clear, only after seeing the key."""
        p=self.player
        if not self.key_chest or self.first_attempt_at is None or self.key_attempted or self.chest_retries:return
        if self.slot!=self.chest_slot or p.held:raise Stop('Key Chest · team or controls unverified.')
        def outside(im):
            if inventory_panel(im) or team_panel(im) or team_tab(im) or confirm_retry(im):return None
            if result_choice(im,'completed'):return ('Results',0,0)
            if reward_prompt(im):return None
            # The boss room and first reward were already confirmed. The
            # HUD may still be covered while we check Inventory with H.
            return ('Game',0,0)
        state=self.find(outside,'reward dismissal',5,stable=.15,optional=True)
        if not state or state[0]!='Game':
            p.show('Key Chest · game finished or screen unconfirmed. Skipping key.')
            return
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
        self.tap(30,.25)  # A
        p.wait_until(time.monotonic()-p.delay+.12)
        # A terminal panel may have appeared while moving. Never issue
        # another paid interaction over it or a freshly opened inventory.
        im=p.screen.frame(p.rect)
        if (result_choice(im,'completed') or inventory_panel(im) or team_panel(im)
                or team_tab(im) or confirm_retry(im) or reward_prompt(im)):
            diag.event('key.skip',reason='overlay')
            return
        self.key_attempted=True
        diag.event("key.open_attempt",team=self.slot,confirmed=ready)
        self.tap(18)  # E, never repeat a paid action
        p.show('Key Chest · checking the result before returning to RAID…')
        # The first chest's small Retry banner can persist during the
        # second opening animation. Prefer a new reward or the final panel.
        banner_after=time.monotonic()-p.delay+5
        p.wait_until(time.monotonic()-p.delay+.85)
        def after(im):
            if result_choice(im,'completed'):return ('Results',0,0)
            if reward_prompt(im):return ('Reward',0,0)
            if key_results_close(im):return ('Key results',0,0)
            if time.monotonic()-p.delay>=banner_after and retry_button(im,'completed'):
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
                and self.chest_retries<MAX_CHEST_RETRIES and not self.key_attempted
                and self.slot==self.chest_slot and p.delay==delay
                and not (p.stop.is_set() or p.paused.is_set() or p.skip_zone.is_set())
                and tuple(p.rect)==self.chest_anchor[1] and p.pause_count==self.chest_anchor[3]
                and time.monotonic()-self.first_attempt_at<KEY_REWARD_WINDOW_S)

    def same_chest(self,im):
        if (banner_hint(im) or timeout_choice(im) or confirm_retry(im) or inventory_panel(im)
                or team_panel(im) or team_tab(im) or read_hud(im,allow_partial=True)!=(1,1,0)):
            return False
        marker=normal_chest_prompt(im)
        if not marker or not self.chest_anchor:return False
        size,x,y=self.chest_anchor[2]
        return marker[0]==size and max(abs(x-marker[1]),abs(y-marker[2]))<=.045*min(size)

    def retry_hold(self,key,duration,delay):
        """Keep slow capture/OCR out of a timed hold. Never re-press on resume."""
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

    def retry_chest(self,delay):
        """One short walk without jumps, then two new checks before another E."""
        p=self.player
        if not self.retry_enabled(delay):return False
        direction=self.chest_anchor[0]
        attempt=self.chest_retries+1
        key=direction if attempt%2 else OPPOSITE[direction]
        diag.event('loot.reposition',attempt=attempt,direction=key,duration_s=.5*attempt)
        # No paid interaction is allowed once recovery movement has begun.
        self.key_checked=True
        if not self.retry_hold(key,.5*attempt,delay):return False
        for _ in range(2):
            p.stop.wait(.13)
            if not self.retry_enabled(delay):return False
            p.screen.check_focus(p.rect)
            im=p.screen.frame(p.rect)
            if retry_button(im,'completed') or reward_prompt(im) or not self.same_chest(im):
                return False
        if not self.retry_hold(18,.10,delay):return False
        self.chest_retries=attempt
        self.retry_after=time.monotonic()+CHEST_RETRY_S
        diag.event('loot.open_retry',attempt=attempt)
        return attempt<MAX_CHEST_RETRIES

    def loot_result(self,final):
        """Never restore the combat slot on a timer, an empty room or a reward alone."""
        p=self.player
        if p.held or self.slot!=self.chest_slot:raise Stop('Chests · check CHEST team and controls.')
        if final:p.show('CHEST team · waiting for opening or Retry…')
        delay=p.delay
        deadline=time.monotonic()-delay+(420 if final else 1.15)
        def outcome(im):
            captured=time.monotonic()
            found=retry_button(im,'completed')
            if not found and reward_prompt(im):found=('Reward',0,0)
            if found:
                self.chest_anchor=None
                return found
            if not self.chest_anchor:return None
            # Losing the prompt even once may indicate an opening animation.
            # Do not re-arm from a later prompt on another nearby chest.
            if not self.retry_enabled(delay) or not self.same_chest(im):
                diag.event('loot.retry_cancelled',reason='uncertain_or_interrupted')
                self.chest_anchor=None
            elif final and captured>=(self.retry_after or self.first_attempt_at+CHEST_RETRY_S):
                return ('Closed',0,0)
        while True:
            result=self.find(outcome,'the reward or Retry',deadline+p.delay-time.monotonic(),optional=not final)
            if not result:return False
            if result[0]!='Closed':break
            if not self.retry_chest(delay):self.chest_anchor=None
        elapsed=None if self.first_attempt_at is None else time.monotonic()-self.first_attempt_at
        diag.event('loot.outcome',result=result[0],slot=self.slot,key_enabled=self.key_chest,elapsed_s=elapsed)
        if result[0]=='Retry':self.victories.win()
        p.wait_until(time.monotonic()-p.delay+.85)
        p.checkpoint()
        frame=p.screen.frame(p.rect)
        finished=bool(result_choice(frame,'completed'))
        if not (team_panel(frame) or team_tab(frame)):
            self.clear_reward()
        if self.key_chest and elapsed is not None and not self.key_checked:
            self.key_checked=True
            # A late reward can be the game's automatic timeout opening.
            # Do not spend a key for it or after manual completion.
            if finished or elapsed>KEY_REWARD_WINDOW_S:
                diag.event('key.skip',reason='results' if finished else 'late_reward')
            else:
                self.try_key_chest()
            return True
        if not final and result[0]!='Retry':
            return bool(self.find(lambda im:retry_button(im,'completed'),
                                  'victory',1.2,optional=True))
        return True

    def restore_combat(self,reason='completed'):
        # A timeout before the chest must never open the inventory.
        if not self.teams or not self.restore_pending:return
        p=self.player
        p.show('CHEST team · waiting for Retry before switching back to RAID…')
        def ready(im):
            button=retry_button(im,reason)
            if button and result_choice(im,reason):return button
            if reason=='completed' and reward_prompt(im):return ('Reward',0,0)
            return button
        state=self.find(ready,'Retry before switching teams',420,stable=.12)
        if state[0]=='Reward':
            self.clear_reward()
            self.find(lambda im:retry_button(im,reason) if not reward_prompt(im) else None,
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
            found=finished_stage(im)
            return found[1] if found and found[0]==stage else None
        self.find(action,'the completed stage and its button',8,True)
        self.wait_start(boss=stage==3)

    @staticmethod
    def live_boss(frame):
        return (read_hud(frame)==(1,1,1) and not timeout_choice(frame)
                and not retry_button(frame,'completed') and not confirm_retry(frame))

    @staticmethod
    def loaded_room(reading,boss,holiday,retry=False):
        if not reading or reading[2] is None or reading[2]<=0:return False
        room,total,_=reading
        if boss:return (room,total)==(1,1)
        if holiday and not retry:return (room,total) in ((5,9),(1,5))
        return room==1 and total>1

    def wait_start(self,boss=False,holiday=False,retry=False,destination=None):
        p=self.player
        p.show('Waiting for two readings of the live boss in room 1/1…' if boss else 'Waiting for the route to load…')
        streak=0
        live_since=None
        start=time.monotonic()-p.delay
        finished=((9,9,0),(5,5,0)) if holiday and boss else (() if holiday else ((3,3,0),))
        next_try=start+2.5
        repeated=0
        advance=AdvanceClick()
        previous=None
        while not p.stop.is_set():
            p.checkpoint()
            frame=p.screen.frame(p.rect)
            reading=read_hud(frame)
            good=self.loaded_room(reading,boss,holiday,retry)
            if good and retry:
                good=not (timeout_choice(frame) or confirm_retry(frame) or retry_button(frame,'completed'))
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
                    raise Stop('Retry was not confirmed. Check the raid tier before resuming.')
            elif streak>=2:
                if destination:
                    diag.event('retry.verified',confirmation=destination.confirmed,
                               expected=destination.expected,observed=destination.observed)
                if isinstance(p.screen,Desktop):p.screen.advance_hover=None
                diag.image_event(frame,'stage.loaded',hud=reading,retries=repeated,boss=boss,retry=retry)
                self.victories.new_raid()
                return
            now=time.monotonic()-p.delay
            if retry and live_since is None and not good and not repeated and now>=next_try:
                # The green confirmation itself may have missed the first
                # click. Only press a second time on the same verified dialog.
                current=confirm_retry(frame)
                if same_button(previous,current):
                    def verify(im):
                        return (not p.paused.is_set() and not p.stop.is_set()
                                and same_button(current,confirm_retry(im)))
                    if p.screen.click(p.rect,frame.size,current[1:],verify):
                        repeated+=1
                        p.show('Retry confirmed again · waiting for first room…')
                    next_try=time.monotonic()-p.delay+2.5
                    current=None
                previous=current
            elif (not retry and finished and (reading in finished or reading is None)
                  and repeated<2 and now>=next_try and advance.ready(now)):
                # When a sent click is ignored, the cursor may be hiding the
                # label. Clear it once, before taking two new measurements.
                if isinstance(p.screen,Desktop) and getattr(p.screen,'advance_hover',None):
                    p.screen.leave_advance(p.rect)
                    previous=None
                    p.stop.wait(.16)
                    continue
                # The game can also miss the click after the card closes.
                target='Fight Boss' if boss else 'Next Stage'
                def locate(im):
                    return advance_button(im,target,attempt=repeated+1)
                current=locate(frame)
                diag.image_event(frame,'stage.retry',target=current,expected=target,
                                 attempt=repeated+2,hud=reading)
                if same_button(previous,current):
                    def verify(im):
                        return (not p.paused.is_set() and not p.stop.is_set()
                                and read_hud(im)==reading
                                and same_button(current,locate(im)))
                    if advance.press(p.screen,p.rect,frame,current,verify,lambda:time.monotonic()-p.delay):
                        repeated+=1
                        p.show(target+' · waiting for loading…')
                    next_try=time.monotonic()-p.delay+2.5
                    current=None
                previous=current
            elif not retry and repeated==2 and now>=next_try and reading in finished:
                target='Fight Boss' if boss else 'Next Stage'
                if advance_button(frame,target):
                    diag.image_event(frame,'stage.unconfirmed',expected=target,attempts=3,level='warning')
                    p.show('The button is still visible. Press '+target+' in Roblox to continue.')
                next_try=float('inf')
            else:previous=None
            if time.monotonic()-p.delay-start>45:
                raise Stop('Route loading not confirmed. No movement sent.')
            p.stop.wait(.16)
        raise Stop('Playback stopped.')

    @staticmethod
    def result_at(frame):
        # Use the heading as part of the match. Two buttons with the same
        # label on different screens must not count as a stable result.
        for reason in ('timeout','completed'):
            button=retry_button(frame,reason)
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
        for attempt in range(attempts):
            again_at=time.monotonic()-p.delay+3
            def next_button(im):
                nonlocal transitioned
                confirm=confirm_retry(im)
                if confirm:
                    transitioned=True
                    return confirm
                retry=choose(im)
                if retry:
                    if transitioned or time.monotonic()-p.delay<again_at:return None
                    if attempt==attempts-1:return ('Unchanged',0,0) if timeout else None
                    if not timeout:return retry
                    # The verified yellow button is to the right of centre.
                    # Use its label, then the opposite side. find() recomputes
                    # this point after moving and never presses on a stale frame.
                    name,x,y=retry
                    dx=round((x-im.size[0]/2)*.22)
                    return (name,x-dx if attempt==0 else x+dx,y)
                # Never turn the HUD into a click. A live first room must
                # replace the result. wait_start checks it again before play.
                reading=read_hud(im)
                if (self.loaded_room(reading,False,False,retry=True)
                        and not timeout_choice(im) and not retry_button(im,'completed')):
                    transitioned=True
                    destination.observe(im)
                    return ('Loaded',0,0)
            p.show('Retry · waiting for confirmation or first room…' if not attempt else
                   'Retry · checking attempt %d of %d…'%(attempt+1,attempts))
            state=self.find(next_button,'Retry Raid and confirmation or the first room',30,
                            press=lambda hit:hit[0] in ('Retry','Confirm'))
            diag.event('retry.response',attempt=attempt+1,detected=state[0],timeout=timeout)
            if state[0]=='Unchanged':
                raise Stop('Roblox still shows Retry after %d attempts. Press Retry and resume from confirmation.'%attempts)
            if state[0]!='Retry':
                destination.confirmed=state[0]=='Confirm'
                return

    def resume_confirmation(self):
        """A previous run may have stopped on the explicit Retry Raid dialog."""
        self.busy=True
        try:
            self.wait_limit()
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
        choose=lambda im:retry_button(im,reason)
        try:
            p.show(('Time expired' if reason=='timeout' else 'Raid completed')+' · checking Retry…')
            destination=RetryDestination()
            def source(im):
                button=choose(im)
                if button and p.loop:destination.observe(im,source=True)
                return button
            self.find(source,'the result and Retry',12)
            if reason=='completed':self.victories.win()
            if initial and reason=='completed' and self.teams:
                # F9 after a manual opening: the user may still have CHEST
                # equipped. Keep the panel, and never replay the chest E.
                # A bare top banner has no overlay left to dismiss.
                frame=p.screen.frame(p.rect)
                if result_choice(frame,reason) or reward_prompt(frame):self.clear_reward()
                self.restore_pending=True
            self.restore_combat(reason)
            if p.loop or self.victories.holiday:self.wait_limit()
            if p.loop:
                self.find(choose,'Retry on the results screen',9,True)
                self.confirm_or_loaded(choose,destination,timeout=reason=='timeout')
            ready=time.monotonic()-p.delay+tail
            if p.loop:self.wait_start(retry=True,destination=destination)
            if tail:p.wait_until(ready)
            diag.event("retry.done",reason=reason,loop=p.loop)
        finally:
            self.busy=False
            self.next_scan=0
