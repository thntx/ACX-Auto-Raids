#!/usr/bin/python3
"""Local GTK desktop host for Raid Studio. No HTTP server or external UI resources."""
import diagnostics as diag
import json
import os
import tempfile
from threading import Thread
from gi.repository import GLib
from pathlib import Path
import gi
gi.require_version('Gdk','3.0')
gi.require_version('Gtk','3.0')
gi.require_version('WebKit2','4.1')
from gi.repository import Gdk, Gio, Gtk, WebKit2
from recorder import Take, TRACKER, TRACKER_PATH, SOBER, focused
from shortcuts import Shortcuts
from portal_access import PortalAccess
from updates import Updater
from victories import daily_chest_command, holiday_command
from daily_schedule import DailySchedule

HERE=Path(__file__).resolve().parent
PAGE=(HERE/'Curse.html').as_uri()
STATE=Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local/share'))/'acx-auto-raids'/'projects.json'

def atomic(path,text):
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd,name=tempfile.mkstemp(prefix='.raid-',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name,path)
    finally:
        Path(name).unlink(missing_ok=True)

class Studio(Gtk.Application):
    def __init__(self):
        super().__init__(application_id='io.local.RaidStudioCurse',flags=Gio.ApplicationFlags.FLAGS_NONE)
        diag.start(STATE.parent)
        self.language='en'
        self.schedule=DailySchedule(STATE.with_name('daily-schedule.json'),atomic)
        self.desktop=None
        schema=Gio.SettingsSchemaSource.get_default()
        schema=schema.lookup('org.gnome.desktop.interface',True) if schema else None
        if schema and schema.has_key('color-scheme'):
            self.desktop=Gio.Settings.new_full(schema,None,None)
            self.desktop.connect('changed::color-scheme',lambda *_:self.send(kind='system',dark=self.dark()))
        self.window=None
        self.take=None
        self.card_session=None
        self.player=None
        self.shortcuts=None
        self.target=None
        self.access=PortalAccess()
        self.updater=Updater(lambda **msg:GLib.idle_add(lambda:self.send(**msg)))

    def do_activate(self):
        if self.window:
            self.window.present()
            return
        self.window=Gtk.ApplicationWindow(application=self,title='ACX Auto Raids')
        self.shortcuts=Shortcuts(self.window,self.shortcut,self.busy,
                                 lambda:self.player.held.copy() if self.player else ())
        if os.getenv('RAID_STUDIO_BACKGROUND')=='1':
            self.window.set_focus_on_map(False)
            self.window.iconify()
        screen=Gdk.Display.get_default()
        monitor=screen.get_primary_monitor() or screen.get_monitor(0)
        area=monitor.get_workarea()
        self.window.set_default_size(min(1200,area.width-48),min(820,area.height-70))
        self.window.set_size_request(670,510)
        self.window.set_icon_from_file(str(HERE/'logo.svg'))
        self.window.connect('destroy',self.shutdown_view)
        manager=WebKit2.UserContentManager()
        manager.register_script_message_handler('studio')
        manager.connect('script-message-received::studio',self.message)
        self.view=WebKit2.WebView.new_with_user_content_manager(manager)
        settings=self.view.get_settings()
        settings.set_enable_write_console_messages_to_stdout(True)
        settings.set_enable_developer_extras(False)
        self.view.connect('context-menu',lambda *args:True)
        self.view.connect('decide-policy',self.policy)
        self.window.add(self.view)
        self.view.load_uri(PAGE)
        self.window.show_all()
        GLib.timeout_add_seconds(2,self.mission_tick)

    def mission_tick(self):
        if not self.window:
            return False
        self.schedule.tick(self,self.focus_game)
        return True

    def focus_game(self):
        bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
        def tracker(method,params=None):
            return bus.call_sync(TRACKER,TRACKER_PATH,TRACKER,method,params,None,
                                 Gio.DBusCallFlags.NO_AUTO_START,500,None).unpack()[0]
        if focused(json.loads(tracker('GetActiveWindow'))):
            return True
        games=[w for w in json.loads(tracker('GetWindows'))
               if str(w.get('Class','')).casefold() in SOBER and w.get('Address')]
        if len(games)==1:
            tracker('FocusWindow',GLib.Variant('(s)',(games[0]['Address'],)))
        # Require a fresh foreground check on the next timer tick.
        return False

    def policy(self,view,decision,kind):
        if kind in (WebKit2.PolicyDecisionType.NAVIGATION_ACTION,WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION):
            uri=decision.get_navigation_action().get_request().get_uri()
            if uri!=PAGE:
                decision.ignore()
                return True
        return False

    def shutdown_view(self,*args):
        diag.event("window.close")
        self.updater.close()
        if self.shortcuts:self.shortcuts.close()
        if self.player:self.player.stop.set()
        if self.card_session:self.card_session.stop.set()
        self.access.clear(shutdown=True)
        if self.take:
            self.take.finish('Closed',False)
        self.window=None

    def busy(self):
        return bool((self.take and not self.take.done) or
                    (self.player and self.player.thread.is_alive()))

    def report(self,**msg):
        GLib.idle_add(lambda:self.send(**msg))

    def shortcut(self,action):
        diag.event('shortcut',action=action)
        if action=='unavailable':
            self.send(kind='message',text='Shortcuts in Sober unavailable. Check the extension and keyboard.')
            return
        if getattr(self,'choosing',False):return
        if self.take and not self.take.done:
            if action=='record':self.take.finish('Recording stopped using the recording shortcut.')
            elif action=='skip':self.take.mark()
            return
        if self.player and self.player.thread.is_alive():
            if action=='play':self.player.stop.set()
            elif action=='pause':self.player.toggle_pause()
            elif action=='skip':self.player.skip_zone.set()
            return
        if self.card_session and self.card_session.thread.is_alive():
            if action=='play':self.card_session.stop.set()
            return
        self.send(kind='shortcut',action=action)

    def send(self,**kwargs):
        if self.window:
            code='receive('+json.dumps(kwargs,ensure_ascii=True)+');'
            self.view.evaluate_javascript(code,-1,None,None,None,None,None)

    def dark(self):
        if not self.desktop:return None
        scheme=self.desktop.get_string('color-scheme')
        return {'prefer-dark':True,'prefer-light':False,'default':False}.get(scheme)

    def label(self,english):
        translations = {
            'Cancel': ['Cancelar', 'Cancel·la', 'Cancelar', 'Annuler'],
            'Choose': ['Elegir', 'Tria', 'Escolher', 'Choisir'],
            'Sober · default': ['Sober · predeterminado', 'Sober · per defecte', 'Sober · padrão', 'Sober · par défaut'],
            'Macro window': ['Ventana de la macro', 'Finestra de la macro', 'Janela da macro', 'Fenêtre de la macro'],
            'Export a copy': ['Exportar una copia', 'Exporta una còpia', 'Exportar uma cópia', 'Exporter une copie'],
            'Import a copy': ['Importar una copia', 'Importa una còpia', 'Importar uma cópia', 'Importer une copie'],
            'Export': ['Exportar', 'Exporta', 'Exportar', 'Exporter'],
            'Import': ['Importar', 'Importa', 'Importar', 'Importer'],
            'Recording and playback only work while this window is in the foreground.': ['Solo se grabará o reproducirá con esta ventana en primer plano.', 'Només es gravarà o reproduirà amb aquesta finestra en primer pla.', 'A gravação e a reprodução só funcionam com esta janela em primeiro plano.', 'L’enregistrement et la lecture nécessitent que cette fenêtre soit au premier plan.'],
            'Selection resets when switching macros or closing the app.': ['La selección se restablece al cambiar de macro o cerrar la aplicación.', "La selecció es restableix en canviar de macro o tancar l'aplicació.", 'A seleção é redefinida ao mudar de macro ou fechar o aplicativo.', 'La sélection est réinitialisée si vous changez de macro ou fermez l’application.'],
            'PNG screenshot': ['Captura PNG', 'Captura PNG', 'Captura de tela PNG', 'Capture d’écran PNG'],
            'Projects and recordings': ['Proyectos y grabaciones', 'Projectes i gravacions', 'Projetos e gravações', 'Projets et enregistrements'],
        }
        index = {'es': 0, 'ca': 1, 'pt': 2, 'fr': 3}.get(self.language)
        return english if index is None else translations[english][index]

    def pick_window(self,project):
        bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
        windows=json.loads(bus.call_sync(TRACKER,TRACKER_PATH,TRACKER,'GetWindows',None,None,
            Gio.DBusCallFlags.NO_AUTO_START,500,None).unpack()[0])
        choices=[None]+[w for w in windows if w.get('Class') and w.get('Pid')!=os.getpid()
                         and w.get('Address') and not w.get('IsHidden')]
        dialog=Gtk.Dialog(title=self.label('Macro window'),transient_for=self.window,modal=True)
        dialog.add_button(self.label('Cancel'),Gtk.ResponseType.CANCEL)
        dialog.add_button(self.label('Choose'),Gtk.ResponseType.OK)
        area=dialog.get_content_area()
        area.set_border_width(18)
        area.set_spacing(12)
        area.add(Gtk.Label(label=self.label('Recording and playback only work while this window is in the foreground.')))
        combo=Gtk.ComboBoxText()
        combo.append_text(self.label('Sober · default'))
        for w in choices[1:]:
            combo.append_text(w['Class']+' · '+str(w.get('Title',''))[:46])
        combo.set_active(0)
        area.add(combo)
        area.add(Gtk.Label(label=self.label('Selection resets when switching macros or closing the app.')))
        self.choosing=True
        try:
            dialog.show_all()
            if dialog.run()==Gtk.ResponseType.OK and combo.get_active()>=0:
                self.target=choices[combo.get_active()]
                self.shortcuts.target=self.target
                self.send(kind='window',id=project,name=self.target['Class'] if self.target else 'Sober')
        finally:
            dialog.destroy()
            self.choosing=False

    def choose(self,save,name=None,png=False):
        d=Gtk.FileChooserNative.new(self.label('Export a copy') if save else self.label('Import a copy'),self.window,
            Gtk.FileChooserAction.SAVE if save else Gtk.FileChooserAction.OPEN,
            self.label('Export') if save else self.label('Import'),self.label('Cancel'))
        if save:
            d.set_do_overwrite_confirmation(True)
            d.set_current_name(Path(name).name)
        else:
            filt=Gtk.FileFilter()
            filt.set_name(self.label('PNG screenshot') if png else self.label('Projects and recordings'))
            for pattern in (('*.png','*.PNG') if png else ('*.json','*.macro','*.acxmacro')):
                filt.add_pattern(pattern)
            d.add_filter(filt)
        try:
            if d.run()==Gtk.ResponseType.ACCEPT and d.get_filename():
                return Path(d.get_filename())
        finally:
            d.destroy()

    def message(self,manager,result):
        if self.view.get_uri()!=PAGE:return
        msg=json.loads(result.get_js_value().to_string())
        op=msg.get('op')
        try:
            if diag.command(self,msg):return
            if op=='load':
                diag.event('library.load',existing=STATE.exists())
                library=json.loads(STATE.read_text(encoding='utf-8')) if STATE.exists() else None
                self.send(kind='load',value=library,locale=GLib.get_language_names()[0],dark=self.dark())
                self.updater.start((library or {}).get('updateMinutes',15))
            elif op=='appearance':
                self.language=msg.get('language')
                Gtk.Settings.get_default().set_property('gtk-application-prefer-dark-theme',msg.get('dark') is True)
            elif op=='dailySchedule':
                self.schedule.message(self,msg)
            elif op=='dailyChest':
                daily_chest_command(self,msg,STATE.with_name('victorias.json'))
            elif op=='holidayCounter':
                holiday_command(self,msg,STATE.with_name('victorias.json'))
            elif op=='updates':
                if msg.get('action')=='interval':self.updater.schedule(msg.get('minutes'))
                else:self.updater.request(msg.get('action'))
            elif op=='save':
                text=json.dumps(msg['db'],ensure_ascii=False,separators=(',',':'))
                if len(text)>35000000:raise ValueError()
                if STATE.exists():atomic(STATE.with_suffix('.previous.json'),STATE.read_text(encoding='utf-8'))
                atomic(STATE,text)
                diag.library(msg['db'])
                self.send(kind='saved',good=True)
                if msg.get('restart') is True and self.updater.prepare_restart(self):
                    self.window.destroy()
            elif op=='resetWindow':
                self.target=self.shortcuts.target=None
            elif op=='pickWindow' and not self.busy():
                self.pick_window(msg['id'])
            elif op=='shortcuts':
                self.schedule.ready=True
                diag.event("shortcut.configure",preset=msg.get("preset") if msg.get("preset") in ("classic","other","off","custom") else "none")
                if os.getenv('RAID_TEST_ISOLATED')!='1':self.shortcuts.configure(msg.get('preset','classic'),msg.get('bindings'))
            elif op=='forgetAccess':
                if self.busy() or (self.card_session and self.card_session.thread.is_alive()):
                    self.send(kind='message',text='Stop playback before disconnecting GNOME.')
                    return
                self.access.clear()
                self.send(kind='message',text='Permission forgotten. GNOME will ask again next time.')
            elif op=='play':
                from playback import Playback
                if self.busy() or (self.card_session and self.card_session.thread.is_alive()):
                    self.send(kind='player',token=msg['token'],done=True,text='Finish the other session first.')
                    return
                self.player=Playback(msg,self.send,self.target if msg.get("mode")=="macro" else None,
                                     victories_path=STATE.with_name('victorias.json'))
                self.player.access=self.access
                self.player.thread.start()
            elif op in ('stopPlay','pausePlay'):
                if self.player and self.player.token==msg['token']:
                    if op=='stopPlay':self.player.stop.set()
                    else:self.player.toggle_pause()
            elif op=='record':
                if self.busy() or (self.card_session and self.card_session.thread.is_alive()):
                    self.send(kind='record',token=msg['token'],done=True,events=[],reason='Finish the other session first.')
                    return
                self.take=Take(msg['token'],self.send,self.target)
                self.take.bindings=self.shortcuts.bindings
                self.take.stage=msg.get('stage') is True
                self.take.shared=msg.get('shared') is True
            elif op=='stop' and self.take and self.take.token==msg['token']:
                self.take.finish('Recording stopped.')
            elif op=='zonePng':
                path=self.choose(False,png=True)
                if path:
                    from PIL import Image
                    from zones import read_hud
                    text='Cannot read the three top counters. Try showing the entire game window.'
                    try:
                        if path.stat().st_size>10000000:raise ValueError()
                        with Image.open(path,formats=('PNG',)) as frame:
                            if frame.width*frame.height>12500000:raise ValueError()
                            value=read_hud(frame.convert('RGB'))
                        if value:text='Room %d/%d · Remaining enemies · %d'%value
                    except Exception:text='Use a PNG up to 10 MB and 12.5 megapixels.'
                    self.send(kind='zoneRead',text=text)
            elif op=='buffPng':
                path=self.choose(False,png=True)
                if path:
                    token=msg['token']
                    self.send(kind='buffPng',token=token,text='Looking for cards…')
                    def read_cards():
                        from buffs import inspect_png
                        try:
                            result=inspect_png(path,msg['count'],msg['order'])
                            text='Screenshot analysed. No clicks sent.' if result else 'Cannot see the full row. Use a PNG of the entire game with English titles.'
                        except Exception:
                            diag.fault("vision.file")
                            text='Could not analyse screenshot.';result=None
                        GLib.idle_add(lambda:self.send(kind='buffPng',token=token,text=text,result=result))
                    Thread(target=read_cards,daemon=True).start()
            elif op=='buffStart':
                from card_session import CardSession
                if self.card_session and self.card_session.thread.is_alive():
                    self.send(kind='buffLive',token=msg['token'],done=True,text='Previous session is still closing.')
                    return
                if self.busy():
                    self.send(kind='buffLive',token=msg['token'],done=True,text='Finish recording or playback first.')
                    return
                self.card_session=CardSession(msg['token'],msg['mode'],msg['order'],self.send)
                self.card_session.access=self.access
                self.card_session.thread.start()
            elif op=='buffStop':
                if self.card_session and self.card_session.token==msg['token']:
                    self.card_session.stop.set()
            elif op=='vision':
                path=self.choose(False,png=True)
                if path:
                    token=msg['token']
                    self.send(kind='vision',token=token,status='Reading English text…')
                    def read_image():
                        try:
                            from vision import scan
                            result=dict(data=scan(path))
                        except Exception:
                            diag.fault("vision.file")
                            result=dict(status='Cannot analyse PNG. Use an image up to 10 MB and 12.5 megapixels.')
                        GLib.idle_add(lambda:self.send(kind='vision',token=token,**result))
                    Thread(target=read_image,daemon=True).start()
            elif op=='import':
                path=self.choose(False)
                if path:
                    if path.stat().st_size>6000000:raise ValueError()
                    self.send(kind='import',text=path.read_text(encoding='utf-8-sig'))
            elif op=='export':
                path=self.choose(True,msg['name'])
                if path:
                    if path.suffix not in ('.json','.macro') or path.resolve()==STATE.resolve():
                        self.send(kind='message',text='Use a new .json or .macro file.')
                        return
                    atomic(path,msg['text'])
                    self.send(kind='message',text='Copy exported · '+path.name)
        except Exception as exc:
            diag.fault('host.command',exc)
            if op=='play':
                error=str(exc) if isinstance(exc,ValueError) else 'Check raid actions and GNOME permissions.'
                self.send(kind='player',token=msg.get('token'),done=True,text=error)
            elif op=='buffStart':self.send(kind='buffLive',token=msg.get('token'),done=True,text='Could not start card assistant.')
            elif op=='record':self.send(kind='record',token=msg.get('token'),done=True,events=[],reason='Could not start recording.')
            elif op=='save':self.send(kind='saved',good=False)
            elif op=='load':
                self.view.load_plain_text('Could not read the saved project. Original preserved at '+str(STATE))
            else:self.send(kind='message',text='Operation failed. Check file format, size and permissions.')

if __name__=='__main__':
    os.umask(0o077)
    studio=Studio()
    status=studio.run(None)
    studio.updater.relaunch()
    raise SystemExit(status)
