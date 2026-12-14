"""Raid-only visual gates. Never send a click based on elapsed time alone."""
import diagnostics as diag
import time
from card_session import AdvanceClick, Desktop, PointerMiss, Stop, same_button
from zones import read_hud
from victories import Victories
from inventory import read_inventory, panel as inventory_panel
from labels import (team_control,team_tab,team_panel,timeout_choice,retry_button,confirm_retry,
                    dismiss_results,key_results_close,result_choice,finished_stage,advance_button,
                    reward_space,reward_prompt)

# Late rewards are eligible for Retry but not for spending a Raid Key.
KEY_REWARD_WINDOW_S=15

class TimedOut(Exception):
    """Interrupt the current route, including a combat or card wait."""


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
        self.scanning=False

    def configure(self,raid_slot,chest_slot,key_chest):
        if any(type(n)!=int or not 1<=n<=5 for n in (raid_slot,chest_slot)):
            raise ValueError('Elige dos posiciones de Teams entre 1 y 5.')
        if type(key_chest)!=bool:raise ValueError('Opción Key Chest no válida.')
        self.raid_slot=raid_slot
        self.chest_slot=chest_slot
        self.key_chest=key_chest
        self.begin_loot()

    def begin_loot(self):
        self.first_attempt_at=None
        self.key_checked=False
        self.key_attempted=False

    def wait_limit(self):
        """Only wait between raids, with all controls released."""
        p=self.player
        last=None
        while True:
            count,remaining,until=self.victories.status()
            if last is None:diag.event("limit.check",count=count,limit=self.victories.limit,holiday=self.victories.holiday)
            if count<self.victories.limit:
                if last is not None:p.show('Nueva hora · volviendo a comprobar Retry…')
                return
            if self.victories.holiday:
                raise Stop('Holiday · 25 victorias hoy. Reproducción detenida hasta mañana.')
            if p.stop.is_set():raise Stop('Reproducción detenida.')
            if p.started:p.checkpoint()
            seconds=int(remaining+.999999)
            if last!=seconds:
                last=seconds
                p.show('15 victorias · esperando a las '+until+' antes de Retry · %d:%02d'%(last//60,last%60))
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

    def poll(self):
        # The room watcher already owns the stream. Its frame
        # observer reports the same interrupt through zone_error.
        p=self.player
        if self.busy or self.scanning or not p.loop or p.watcher:return
        if time.monotonic()<self.next_scan:return
        self.scanning=True
        try:self.observe(p.screen.frame(p.rect))
        finally:self.scanning=False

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

    def find(self,read,description,seconds=12,press=False,stable=0,optional=False,repeat=None):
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
            elif time.monotonic()-since>=stable and not p.paused.is_set():
                if not press or (callable(press) and not press(current)):
                    diag.event('vision.confirmed',target=description,match=current)
                    return current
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
                    raise Stop('Al intentar pulsar '+description+' · '+str(exc)) from exc
                current=None
            previous=current
            p.stop.wait(.13)
        diag.event('vision.expired',target=description,cancelled=p.stop.is_set(),optional=optional,
                   level='info' if optional or p.stop.is_set() else 'warning')
        if optional and not p.stop.is_set():return None
        raise Stop('No se pudo verificar '+description+'. Reproducción detenida.')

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
        p.show('Teams abierto · comprobando la sala antes de reanudar Cofres…')
        # The menu hides the counters. First close it without choosing a
        # team, then require a fresh result or the cleared boss room.
        self.busy=True
        try:
            def close(im):return team_control(im,'close')
            self.find(close,'el cierre de Teams al reanudar',5,True,repeat=close)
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
            state=self.find(after_close,'la salida de Teams',6,stable=.3)
            if state[0]=='Teams':
                self.inventory()
                self.find(room,'la sala del jefe despejada o el resultado de la raid',8,stable=.4)
            return visible
        finally:
            self.busy=False
            self.next_scan=0

    def equip(self,slot):
        if not self.teams:return
        p=self.player
        started=time.monotonic()-p.delay
        label='la posición '+str(slot)+' de Teams'
        p.show('Teams · seleccionando la posición '+str(slot)+(' para abrir el cofre…' if slot==self.chest_slot else ' para continuar…'))
        def view(im):return self.team_view(im,slot)
        def menu(im):
            if team_panel(im):return ('Panel',0,0)
            return team_tab(im)
        state=self.find(view,'la pantalla de juego o el inventario para '+label,10,stable=.28)
        if state[0]=='Game':
            self.inventory()
            state=self.find(menu,'la apertura del inventario para '+label,7)
        def row(im):return team_control(im,slot)
        opened=state[0]=='Teams'
        if opened:
            self.find(team_tab,'el botón Teams para '+label,6,True)

        def inspect(im):
            found=row(im)
            if found:return found
            # A tab can show through a modal. Never toggle a visible picker.
            if team_panel(im):reason='picker'
            elif team_tab(im):reason='tab'
            else:reason='unknown'
            diag.image_event(im,'team.unreadable',slot=slot,view=reason)
        state=self.find(inspect,label,2.4,optional=True)
        if not state and opened:
            def still_closed(im):
                if team_panel(im):return None
                return team_tab(im)
            # Retry a missed opening once while the tab remains visible. find()
            # rechecks the tab on a fresh frame immediately before pressing.
            retry=self.find(still_closed,'el botón Teams para '+label,1.3,True,stable=.38,optional=True)
            diag.event('team.open_retry',slot=slot,clicked=bool(retry))
        if not state:state=self.find(inspect,label,6)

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
            p.show('Teams · comprobando el cambio a la posición '+str(slot)+'…')
            # A verified row click may return directly to the inventory.
            # A visible picker still requires its green mark. Never reopen it.
            def after_equip(im):
                return selected(im) if team_panel(im) else team_tab(im)
            state=self.find(after_equip,'el cambio a '+label,7,stable=.3)
        self.slot=slot
        diag.event("team.equipped",slot=slot,proof=state[0])
        self.restore_pending=slot==self.chest_slot
        if state[0]=='Equipped':
            def close(im):return team_control(im,'close') if selected(im) else None
            self.find(close,'el cierre del selector tras confirmar '+label,5,True,repeat=close)
            state=self.find(lambda im:None if team_panel(im) else view(im),
                            'la salida del selector de '+label,7,stable=.32)
        if state[0]=='Teams':
            self.inventory()
        def back(im):
            state=view(im)
            return state if state and state[0]=='Game' else None
        self.find(back,'la vuelta al juego después de '+label,10,stable=.45)
        if hasattr(p,'measure'):p.measure('team',time.monotonic()-p.delay-started)
        p.show('Teams · posición '+str(slot)+' equipada.')

    def tap(self,key,seconds=.09):
        """One short key hold, safe even if F9 cancels during the press."""
        p=self.player
        p.checkpoint()
        if p.held:raise Stop('Se esperaba que todos los controles estuvieran sueltos.')
        p.button(key,True)
        try:p.stop.wait(seconds)
        finally:p.button(key,False)
        p.checkpoint()

    def clear_reward(self):
        """Dismiss the reward in an empty area, keeping the results open."""
        p=self.player
        p.show('Equipo CHEST · cerrando la recompensa…')
        # Empty space on the scoreboard is not proof of an open reward.
        def still_open(im):return reward_space(im) if reward_prompt(im) else None
        self.find(reward_space,'una zona libre para cerrar la recompensa',5,True,repeat=still_open)
        p.wait_until(time.monotonic()-p.delay+.5)

    def try_key_chest(self):
        """Offer one paid interaction per clear, only after seeing the key."""
        p=self.player
        if not self.key_chest or self.first_attempt_at is None or self.key_attempted:return
        if self.slot!=self.chest_slot or p.held:raise Stop('Key Chest · equipo o controles sin verificar.')
        def outside(im):
            if inventory_panel(im) or team_panel(im) or team_tab(im) or confirm_retry(im):return None
            if result_choice(im,'completed'):return ('Results',0,0)
            if reward_prompt(im):return None
            # The boss room and first reward were already confirmed. The
            # HUD may still be covered while we check Inventory with H.
            return ('Game',0,0)
        state=self.find(outside,'el cierre de la recompensa',5,stable=.15,optional=True)
        if not state or state[0]!='Game':
            p.show('Key Chest · partida terminada o pantalla sin confirmar. Se omite la llave.')
            return
        p.show('Key Chest · buscando Raid Key en el inventario…')
        self.tap(35)  # H
        def items(im):
            found=read_inventory(im)
            diag.image_event(im,"key.inventory",readable=found is not None,found=found)
            if found is not None:return ('Key' if found else 'Empty',0,0)
        item=self.find(items,'el inventario de objetos',8,stable=.55,optional=True)
        im=p.screen.frame(p.rect)
        if not inventory_panel(im):
            p.show('No se pudo confirmar el inventario. Se omite Key Chest.')
            return
        ready=bool(item and item[0]=='Key' and read_inventory(im) is True)
        self.tap(35)
        state=self.find(outside,'la vuelta al juego tras cerrar Inventory',10,stable=.2)
        if state[0]=='Results':return
        if not ready:
            p.show('No se ha visto Raid Key. Continuando sin gastar una llave.')
            return
        p.show('Raid Key confirmada · acercándose al segundo cofre…')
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
        p.show('Key Chest · comprobando el resultado antes de volver a RAID…')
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
        state=self.find(after,'la recompensa o el resultado del segundo cofre',15,stable=.3,optional=True)
        diag.event('key.outcome',result=state[0] if state else 'pending')
        if state and state[0]=='Key results':
            # Legacy two-button popup without a recognised victory title.
            self.find(key_results_close,'la X del resultado del segundo cofre',5,True,repeat=key_results_close)
        elif state:
            self.clear_reward()

    def loot_result(self,final):
        """Never restore the combat slot on a timer, an empty room or a reward alone."""
        p=self.player
        if p.held or self.slot!=self.chest_slot:raise Stop('Cofres · revisa el equipo CHEST y los controles.')
        if final:p.show('Equipo CHEST · esperando la apertura o Retry…')
        def outcome(im):
            found=retry_button(im,'completed')
            if found:return found
            if reward_prompt(im):return ('Reward',0,0)
        result=self.find(outcome,'la recompensa o Retry',420 if final else 1.15,optional=not final)
        if not result:return False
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
                                  'la victoria',1.2,optional=True))
        return True

    def restore_combat(self,reason='completed',*,initial=False):
        # A timeout before the chest must never open the inventory.
        if not self.teams or not self.restore_pending:return
        p=self.player
        p.show('Equipo CHEST · esperando Retry para volver al equipo RAID…')
        def ready(im):
            button=retry_button(im,reason)
            if button and result_choice(im,reason):return button
            if reason=='completed' and reward_prompt(im):return ('Reward',0,0)
            return button
        state=self.find(ready,'Retry antes del cambio de equipo',420,stable=.12)
        if state[0]=='Reward':
            self.clear_reward()
            self.find(lambda im:retry_button(im,reason) if not reward_prompt(im) else None,
                      'Retry tras cerrar la recompensa',420,stable=.12)
        if reason=='completed' and not initial:self.victories.win()
        if reason=='timeout' and result_choice(p.screen.frame(p.rect),reason):
            def close(im):return dismiss_results(im,reason)
            self.find(close,'el cierre de Results',5,True,repeat=close)
        if self.chest_slot!=self.raid_slot:
            self.equip(self.raid_slot)
        else:
            self.restore_pending=False

    def resume_stage(self,stage):
        p=self.player
        p.show('Etapa '+str(stage)+' completada · comprobando el botón para continuar…')
        def action(im):
            found=finished_stage(im)
            return found[1] if found and found[0]==stage else None
        self.find(action,'la etapa completada y su botón',8,True)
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

    def wait_start(self,boss=False,holiday=False,retry=False):
        p=self.player
        p.show('Esperando dos lecturas del jefe vivo en la sala 1/1…' if boss else 'Esperando a que se cargue el recorrido…')
        streak=0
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
            streak=streak+1 if good else 0
            if streak>=2:
                if isinstance(p.screen,Desktop):p.screen.advance_hover=None
                diag.image_event(frame,'stage.loaded',hud=reading,retries=repeated,boss=boss,retry=retry)
                self.victories.new_raid()
                return
            now=time.monotonic()-p.delay
            if retry and not good and not repeated and now>=next_try:
                # The green confirmation itself may have missed the first
                # click. Only press a second time on the same verified dialog.
                current=confirm_retry(frame)
                if same_button(previous,current):
                    def verify(im):
                        return (not p.paused.is_set() and not p.stop.is_set()
                                and same_button(current,confirm_retry(im)))
                    if p.screen.click(p.rect,frame.size,current[1:],verify):
                        repeated+=1
                        p.show('Confirmación de Retry repetida · esperando la primera sala…')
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
                        p.show(target+' · esperando la carga…')
                    next_try=time.monotonic()-p.delay+2.5
                    current=None
                previous=current
            elif not retry and repeated==2 and now>=next_try and reading in finished:
                target='Fight Boss' if boss else 'Next Stage'
                if advance_button(frame,target):
                    diag.image_event(frame,'stage.unconfirmed',expected=target,attempts=3,level='warning')
                    p.show('El botón sigue visible. Pulsa '+target+' en Roblox para continuar.')
                next_try=float('inf')
            else:previous=None
            if time.monotonic()-p.delay-start>45:
                raise Stop('No se ha confirmado la carga del recorrido. No se enviaron movimientos.')
            p.stop.wait(.16)
        raise Stop('Reproducción detenida.')

    @staticmethod
    def result_at(frame):
        # Use the heading as part of the match. Two buttons with the same
        # label on different screens must not count as a stable result.
        for reason in ('timeout','completed'):
            button=retry_button(frame,reason)
            if button:return (reason,*button[1:])
        return None

    def wait_result(self):
        self.player.show('Ending · buscando Raid Completed u Out of Time y su botón Retry…')
        return self.find(self.result_at,'el resultado de la raid y Retry',420)[0]

    def confirm_or_loaded(self,choose,*,timeout=False):
        """After a verified Retry, the client can show a dialog or load directly."""
        p=self.player
        attempts=3 if timeout else 2
        for attempt in range(attempts):
            again_at=time.monotonic()-p.delay+3
            def next_button(im):
                confirm=confirm_retry(im)
                if confirm:return confirm
                retry=choose(im)
                if retry:
                    if time.monotonic()-p.delay<again_at:return None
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
                if (reading and reading[0]==1 and reading[1]>1 and reading[2]>0
                        and not timeout_choice(im) and not retry_button(im,'completed')):
                    return ('Loaded',0,0)
            p.show('Retry · esperando confirmación o la primera sala…' if not attempt else
                   'Retry · comprobando el intento %d de %d…'%(attempt+1,attempts))
            state=self.find(next_button,'Retry Raid y su confirmación o la primera sala',30,
                            press=lambda hit:hit[0] in ('Retry','Confirm'))
            diag.event('retry.response',attempt=attempt+1,detected=state[0],timeout=timeout)
            if state[0]=='Unchanged':
                raise Stop('Roblox sigue mostrando Retry tras %d intentos. Pulsa Retry y reanuda desde la confirmación.'%attempts)
            if state[0]!='Retry':return

    def resume_confirmation(self):
        """A previous run may have stopped on the explicit Retry Raid dialog."""
        self.busy=True
        try:
            self.wait_limit()
            self.player.show('Retry Raid · comprobando la confirmación pendiente…')
            self.find(confirm_retry,'la confirmación de Retry Raid',8,True)
            self.wait_start(retry=True)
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
            p.show(('Tiempo agotado' if reason=='timeout' else 'Raid completada')+' · comprobando Retry…')
            self.find(choose,'el resultado y Retry',12)
            if reason=='completed' and not initial:self.victories.win()
            if initial and reason=='completed' and self.teams:
                # F9 after a manual opening: the user may still have CHEST
                # equipped. Keep the panel, and never replay the chest E.
                self.clear_reward()
                self.restore_pending=True
            self.restore_combat(reason,initial=initial)
            if p.loop or self.victories.holiday:self.wait_limit()
            if p.loop:
                self.find(choose,'Retry en el resultado',9,True)
                self.confirm_or_loaded(choose,timeout=reason=='timeout')
            ready=time.monotonic()-p.delay+tail
            if p.loop:self.wait_start(retry=True)
            if tail:p.wait_until(ready)
            diag.event("retry.done",reason=reason,loop=p.loop)
        finally:
            self.busy=False
            self.next_scan=0
