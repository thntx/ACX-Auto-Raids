"""Raid-only visual gates. Never send a click based on elapsed time alone."""
import time
from card_session import PointerMiss, Stop, same_button
from zones import read_hud
from victories import Victories
from labels import (team_control,team_tab,team_panel,timeout_choice,retry_button,confirm_retry,
                    dismiss_results,result_choice,finished_stage,advance_button,
                    reward_space,reward_prompt,open_chest)

class TimedOut(Exception):
    """Interrupt the current route, including a combat or card wait."""


class RaidRecovery:
    def __init__(self,player,teams,victories_path=None):
        self.player=player
        self.teams=teams
        self.victories=Victories(path=victories_path)
        self.slot=None
        self.restore_pending=False
        self.next_scan=0
        self.busy=False
        self.scanning=False

    def wait_limit(self):
        """Only wait between raids, with all controls released."""
        p=self.player
        last=None
        while True:
            count,remaining,until=self.victories.status()
            if count<self.victories.limit:
                if last is not None:p.show('Nueva hora · volviendo a comprobar Retry…')
                return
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
        if timeout_choice(frame):raise TimedOut()

    def poll(self):
        # The room watcher already owns the stream. Its frame
        # observer reports the same interrupt through zone_error.
        p=self.player
        if self.busy or self.scanning or not p.loop or p.watcher:return
        if time.monotonic()<self.next_scan:return
        self.scanning=True
        try:self.observe(p.screen.frame(p.rect))
        finally:self.scanning=False

    def find(self,read,description,seconds=12,press=False,stable=0,optional=False):
        p=self.player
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
            if not same_button(previous,current):
                since=time.monotonic()
            elif time.monotonic()-since>=stable and not p.paused.is_set():
                if not press or (callable(press) and not press(current)):return current
                def verify(new):
                    return (not p.paused.is_set() and not p.stop.is_set() and
                            same_button(current,read(new)))
                try:
                    if p.screen.click(p.rect,frame.size,current[1:],verify):return current
                except PointerMiss as exc:
                    raise Stop('Al intentar pulsar '+description+' · '+str(exc)) from exc
                current=None
            previous=current
            p.stop.wait(.13)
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
        if slot==1:
            if result_choice(frame,'completed') or result_choice(frame,'timeout'):return None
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
            self.find(lambda im:team_control(im,'close'),'el cierre de Teams al reanudar',5,True)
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
        label='la posición '+str(slot)+' de Teams'
        p.show('Teams · seleccionando la posición '+str(slot)+(' para abrir el cofre…' if slot==4 else ' para continuar…'))
        def view(im):return self.team_view(im,slot)
        def menu(im):
            if team_panel(im):return ('Panel',0,0)
            return team_tab(im)
        state=self.find(view,'la pantalla de juego o el inventario para '+label,10,stable=.28)
        if state[0]=='Game':
            self.inventory()
            state=self.find(menu,'la apertura del inventario para '+label,7)
        if state[0]=='Teams':
            self.find(team_tab,'el botón Teams para '+label,6,True)

        def row(im):return team_control(im,slot)
        def selected(im):
            found=row(im)
            return found if found and found[0]=='Equipped' else None
        state=self.find(row,label,6)
        if state[0]!='Equipped':
            def available(im):
                found=row(im)
                return found if found and found[0]=='Equip' else None
            self.slot=None
            if slot==4:self.restore_pending=True
            self.find(available,label,5,True)
            p.show('Teams · comprobando el cambio a la posición '+str(slot)+'…')
            # A verified row click may return directly to the inventory.
            # A visible picker still requires its green mark. Never reopen it.
            def after_equip(im):
                return selected(im) if team_panel(im) else team_tab(im)
            state=self.find(after_equip,'el cambio a '+label,7,stable=.3)
        self.slot=slot
        self.restore_pending=slot==4
        if state[0]=='Equipped':
            self.find(lambda im:team_control(im,'close') if selected(im) else None,
                      'el cierre del selector tras confirmar '+label,5,True)
            state=self.find(lambda im:None if team_panel(im) else view(im),
                            'la salida del selector de '+label,7,stable=.32)
        if state[0]=='Teams':
            self.inventory()
        def back(im):
            state=view(im)
            return state if state and state[0]=='Game' else None
        self.find(back,'la vuelta al juego después de '+label,10,stable=.45)
        p.show('Teams · posición '+str(slot)+' equipada.')

    def chest_ready(self):
        """Freeze only the recording clock, and leave the chest to auto-open if out of reach."""
        p=self.player
        if self.slot!=4 or p.held:return False
        p.show('Equipo 4 · buscando Open Chest antes de pulsar E…')
        def read(im):
            if retry_button(im,'completed'):return ('Done',0,0)
            if open_chest(im):return ('Open Chest',0,0)
        state=self.find(read,'Open Chest',5,optional=True)
        if state and state[0]=='Open Chest':
            p.checkpoint()
            return True
        p.show('No se confirmó Open Chest · se omite E y se mantiene el equipo 4.')
        return False

    def loot_result(self,final):
        """Never restore the combat slot on a timer, an empty room or a reward alone."""
        p=self.player
        if p.held or self.slot!=4:raise Stop('Cofres · revisa la posición 4 y los controles.')
        if final:p.show('Equipo 4 · esperando la apertura o Retry…')
        def outcome(im):
            found=retry_button(im,'completed')
            if found:return found
            if reward_prompt(im):return ('Reward',0,0)
        result=self.find(outcome,'la recompensa o Retry',420 if final else 1.15,optional=not final)
        if not result:return False
        if result[0]=='Retry':self.victories.win()
        p.wait_until(time.monotonic()-p.delay+.85)
        p.checkpoint()
        frame=p.screen.frame(p.rect)
        # Some rewards have no caption. Only dismiss a verified reward
        # or a completed raid, never click away an unrecognised screen.
        if not (result_choice(frame,'completed') or team_panel(frame) or team_tab(frame)):
            p.show('Equipo 4 · cerrando la recompensa…')
            self.find(reward_space,'una zona libre para cerrar la recompensa',5,True)
            p.wait_until(time.monotonic()-p.delay+.5)
        if not final and result[0]!='Retry':
            return bool(self.find(lambda im:retry_button(im,'completed'),
                                  'la victoria',1.2,optional=True))
        return True

    def restore_combat(self,reason='completed'):
        # A timeout before the chest must never open the inventory.
        if not self.teams or not self.restore_pending:return
        p=self.player
        p.show('Equipo 4 · esperando Retry para volver al equipo 1…')
        def ready(im):
            button=retry_button(im,reason)
            if button and (result_choice(im,reason) or not reward_prompt(im)):return button
        self.find(ready,'Retry antes del cambio de equipo',420,stable=.12)
        if reason=='completed':self.victories.win()
        if result_choice(p.screen.frame(p.rect),reason):
            self.find(lambda im:dismiss_results(im,reason),'el cierre de Results',5,True)
        self.equip(1)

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

    def wait_start(self,boss=False,retry=False):
        p=self.player
        p.show('Esperando dos lecturas del jefe vivo en la sala 1/1…' if boss else 'Esperando a que se cargue el recorrido…')
        streak=0
        start=time.monotonic()-p.delay
        next_try=start+2.5
        repeated=0
        previous=None
        while not p.stop.is_set():
            p.checkpoint()
            frame=p.screen.frame(p.rect)
            reading=read_hud(frame)
            good=False
            if reading and reading[2]>0:
                room,total,_=reading
                if boss:good=(room,total)==(1,1)
                else:good=room==1 and total>1
            if good and retry:
                good=not (timeout_choice(frame) or confirm_retry(frame) or retry_button(frame,'completed'))
            streak=streak+1 if good else 0
            if streak>=2:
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
            elif not retry and reading==(3,3,0) and repeated<2 and now>=next_try:
                # The game can also miss the click after the card closes.
                target='Fight Boss' if boss else 'Next Stage'
                current=advance_button(frame,target)
                if same_button(previous,current):
                    def verify(im):
                        return (not p.paused.is_set() and not p.stop.is_set()
                                and read_hud(im)==(3,3,0)
                                and same_button(current,advance_button(im,target)))
                    if p.screen.click(p.rect,frame.size,current[1:],verify):
                        repeated+=1
                        p.show(target+' · esperando la carga…')
                    next_try=time.monotonic()-p.delay+2.5
                    current=None
                previous=current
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

    def confirm_or_loaded(self,choose):
        """After a verified Retry, the client can show a dialog or load directly."""
        p=self.player
        for attempt in range(2):
            again_at=time.monotonic()-p.delay+3
            def next_button(im):
                confirm=confirm_retry(im)
                if confirm:return confirm
                retry=choose(im)
                if retry:
                    if not attempt and time.monotonic()-p.delay>=again_at:return retry
                    return None
                # Never turn the HUD into a click. A live first room must
                # replace the result. wait_start checks it again before play.
                reading=read_hud(im)
                if (reading and reading[0]==1 and reading[1]>1 and reading[2]>0
                        and not timeout_choice(im) and not retry_button(im,'completed')):
                    return ('Loaded',0,0)
            p.show('Retry · esperando confirmación o la primera sala…' if not attempt else
                   'Retry sigue visible · segundo intento verificado…')
            state=self.find(next_button,'Retry Raid y su confirmación o la primera sala',30,
                            press=lambda hit:hit[0] in ('Retry','Confirm'))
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
        """Dismiss a modal only to restore the team. Never use a Next Tier button."""
        p=self.player
        self.busy=True
        choose=lambda im:retry_button(im,reason)
        try:
            p.show(('Tiempo agotado' if reason=='timeout' else 'Raid completada')+' · comprobando Retry…')
            self.find(choose,'el resultado y Retry',12)
            if reason=='completed' and not initial:self.victories.win()
            self.restore_combat(reason)
            if p.loop:self.wait_limit()
            if p.loop:
                self.find(choose,'Retry en el resultado',9,True)
                self.confirm_or_loaded(choose)
            ready=time.monotonic()-p.delay+tail
            if p.loop:self.wait_start(retry=True)
            if tail:p.wait_until(ready)
        finally:
            self.busy=False
            self.next_scan=0
