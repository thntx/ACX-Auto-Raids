"""Desktop bridge for Windows 10/11 with WebView2."""
import diagnostics as diag
import json,os,queue,sys,tempfile,threading,time
from pathlib import Path
from threading import Thread
from win_native import GLib,active_window,foreground_pid,u,kernel,C,W
from recorder import Take
from keymap import Bindings,vkey
from updates import Updater
from victories import daily_chest_command, holiday_command
from daily_schedule import DailySchedule
import webview

HERE=Path(__file__).resolve().parent
STATE=Path(os.environ['LOCALAPPDATA'])/'acx-auto-raids'/'projects.json'
inbox=queue.Queue()
closing=threading.Event()

class Bridge:
    def post(self,message):
        if isinstance(message,str) and len(message)<=36_000_000:
            inbox.put(message)

class Keys:
    target=None
    def __init__(self,held=lambda:()):
        self.held=held
    def configure(self,name,custom=None):
        self.bindings=Bindings(name,custom)
        self.watched={k:vkey(k,u) for k in self.bindings.watch}
    def poll(self):
        if not self.watched:return
        down={k for k,vk in self.watched.items() if vk and u.GetAsyncKeyState(vk)&0x8000}
        action=self.bindings.edge(down,self.held())
        if action and (foreground_pid()[1]==os.getpid() or active_window()):return action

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



class PlayerWindow:
    def __init__(self,window):
        self.window=window
        self.take=self.card_session=self.target=self.player=self.access=None
        self.shortcuts=Keys(lambda:self.player.held.copy() if self.player else ())
        self.shortcuts.configure('off')
        self.language='en'
        self.schedule=DailySchedule(STATE.with_name('daily-schedule.json'),atomic)
        self.updater=Updater(self.send)
    def send(self,**msg):
        if not closing.is_set():self.window.run_js('receive('+json.dumps(msg,ensure_ascii=True)+');')
    def choose(self,save,name=None,png=False):
        if self.busy():return
        if save:paths=self.window.create_file_dialog(webview.FileDialog.SAVE,save_filename=Path(name).name)
        else:
            title={'es':'Proyecto','ca':'Projecte','pt':'Projeto','fr':'Projet'}.get(self.language,'Project')
            kinds=('PNG (*.png)',) if png else (title+' (*.json;*.macro;*.acxmacro)',)
            paths=self.window.create_file_dialog(webview.FileDialog.OPEN,file_types=kinds)
        if paths:return Path(paths if isinstance(paths,str) else paths[0])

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

    def message(self,msg):
        op=msg.get('op')
        try:
            if diag.command(self,msg):return
            if op=='load':
                diag.event('library.load',existing=STATE.exists())
                library=json.loads(STATE.read_text(encoding='utf-8')) if STATE.exists() else None
                import locale
                code=locale.windows_locale.get(kernel.GetUserDefaultUILanguage(),'en')
                self.send(kind='load',value=library,locale=code)
                self.updater.start((library or {}).get('updateMinutes',15))
            elif op=='appearance':
                self.language=msg.get('language')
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
                self.send(kind='message',text='This edition uses Roblox.')
            elif op=='shortcuts':
                self.schedule.ready=True
                diag.event("shortcut.configure",preset=msg.get("preset") if msg.get("preset") in ("classic","other","off","custom") else "none")
                if os.getenv('RAID_TEST_ISOLATED')!='1':self.shortcuts.configure(msg.get('preset','classic'),msg.get('bindings'))
            elif op=='forgetAccess':
                if self.busy() or (self.card_session and self.card_session.thread.is_alive()):
                    self.send(kind='message',text='Stop playback before disconnecting GNOME.')
                    return
                return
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
            elif op in ('buffStart','screenProbe'):
                from card_session import CardSession
                if self.card_session and self.card_session.thread.is_alive():
                    self.send(kind='buffLive',token=msg['token'],done=True,text='Previous session is still closing.')
                    return
                if self.busy():
                    self.send(kind='buffLive',token=msg['token'],done=True,text='Finish recording or playback first.')
                    return
                if op=='screenProbe':
                    from win_capture import ScreenProbe as Session
                else:Session=CardSession
                self.card_session=Session(msg['token'],msg['mode'],msg['order'],self.send)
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
                error=str(exc) if isinstance(exc,ValueError) else 'Check raid actions and Roblox focus.'
                self.send(kind='player',token=msg.get('token'),done=True,text=error)
            elif op in ('buffStart','screenProbe'):self.send(kind='buffLive',token=msg.get('token'),done=True,text='Could not start card assistant.')
            elif op=='record':self.send(kind='record',token=msg.get('token'),done=True,events=[],reason='Could not start recording.')
            elif op=='save':self.send(kind='saved',good=False)
            elif op=='load':
                self.send(kind='message',text='Could not read the saved project. Original preserved at '+str(STATE))
            else:self.send(kind='message',text='Operation failed. Check file format, size and permissions.')



    def serve(self):
        try:
            while not closing.is_set():
                try:raw=inbox.get(timeout=.009)
                except queue.Empty:raw=None
                if raw:
                    msg=json.loads(raw)
                    self.message(msg)
                action=self.shortcuts.poll()
                if action:self.shortcut(action)
                if self.take and not self.take.done:self.take.tick()
                self.schedule.tick(self,active_window)
        finally:
            self.updater.close()
            diag.event("window.close")
            if self.take:self.take.finish('Close',False)
            for worker in (self.card_session,self.player):
                if worker and worker.thread.is_alive():
                    worker.stop.set()
                    worker.thread.join(3)

def main():
    diag.start(STATE.parent)
    kernel.CreateMutexW.restype=W.HANDLE
    mutex=kernel.CreateMutexW(None,False,'Local\\ACXAutoRaidsCurse')
    if not mutex or C.get_last_error()==183:return
    html=(HERE/'Curse.html').read_text(encoding='utf-8').replace('<html lang="en">','<html lang="en" data-host="windows">',1)
    window=webview.create_window('ACX Auto Raids',html=html,js_api=Bridge(),width=1160,height=800,min_size=(670,510))
    bridge=PlayerWindow(window)
    window.events.closed+=closing.set
    try:webview.start(bridge.serve,gui='edgechromium',private_mode=True)
    finally:
        closing.set()
        kernel.CloseHandle(mutex)
    bridge.updater.relaunch()

if __name__=='__main__':main()
