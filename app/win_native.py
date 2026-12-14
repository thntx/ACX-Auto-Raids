"""Windows input for the focused Roblox client. No background recording."""
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import os

u=C.WinDLL('user32',use_last_error=True)
kernel=C.WinDLL('kernel32',use_last_error=True)
u.GetForegroundWindow.restype=W.HWND
u.GetWindowTextW.argtypes=[W.HWND,W.LPWSTR,C.c_int]
u.GetWindowThreadProcessId.argtypes=[W.HWND,C.POINTER(W.DWORD)]
u.GetClientRect.argtypes=[W.HWND,C.POINTER(W.RECT)]
u.ClientToScreen.argtypes=[W.HWND,C.POINTER(W.POINT)]
kernel.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD]
kernel.OpenProcess.restype=W.HANDLE
kernel.QueryFullProcessImageNameW.argtypes=[W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD)]
kernel.CloseHandle.argtypes=[W.HANDLE]
try:u.SetProcessDpiAwarenessContext(C.c_void_p(-4))
except AttributeError:u.SetProcessDPIAware()

def physical_pixels():
    """Scope physical coordinates to a background game capture thread."""
    setter=getattr(u,'SetThreadDpiAwarenessContext',None)
    if setter:
        setter.argtypes=[C.c_void_p]
        setter.restype=C.c_void_p
        return setter(-4) or setter(-3)
    return None

def restore_pixels(previous):
    if previous:u.SetThreadDpiAwarenessContext(previous)

class GLib:
    class Error(Exception):pass
    @staticmethod
    def Variant(sig,value):return value
    @staticmethod
    def idle_add(fn):return fn()

def foreground_pid():
    hwnd=u.GetForegroundWindow()
    pid=W.DWORD()
    if hwnd:u.GetWindowThreadProcessId(hwnd,C.byref(pid))
    return hwnd,pid.value

def active_window():
    hwnd,pid=foreground_pid()
    if not hwnd or not pid:return {}
    handle=kernel.OpenProcess(0x1000,False,pid)
    if not handle:return {}
    try:
        n=W.DWORD(1024)
        buf=C.create_unicode_buffer(n.value)
        if not kernel.QueryFullProcessImageNameW(handle,0,buf,C.byref(n)):return {}
        if Path(buf.value).name.lower()!='robloxplayerbeta.exe':return {}
    finally:kernel.CloseHandle(handle)
    rc=W.RECT()
    origin=W.POINT(0,0)
    if not (u.GetClientRect(hwnd,C.byref(rc)) and u.ClientToScreen(hwnd,C.byref(origin))):return {}
    if min(rc.right,rc.bottom)<100 or u.GetForegroundWindow()!=hwnd:return {}
    return dict(Address=hwnd,Pid=pid,Class='Roblox',IsFocused=True,IsHidden=False,
                X=origin.x,Y=origin.y,Width=rc.right,Height=rc.bottom)

def cursor():
    pt=W.POINT()
    if not u.GetCursorPos(C.byref(pt)):raise C.WinError(C.get_last_error())
    return pt.x,pt.y

class Keyboard(C.Structure):
    _fields_=[('vk',W.WORD),('scan',W.WORD),('flags',W.DWORD),('time',W.DWORD),('extra',C.c_size_t)]

class Mouse(C.Structure):
    _fields_=[('x',W.LONG),('y',W.LONG),('data',W.DWORD),('flags',W.DWORD),('time',W.DWORD),('extra',C.c_size_t)]

class Payload(C.Union):
    _fields_=[('keyboard',Keyboard),('mouse',Mouse)]

class Input(C.Structure):
    _fields_=[('kind',W.DWORD),('payload',Payload)]

u.WindowFromPoint.argtypes=[W.POINT]
u.WindowFromPoint.restype=W.HWND
u.IsChild.argtypes=[W.HWND,W.HWND]

def game_under_pointer(hwnd,point):
    target=u.WindowFromPoint(W.POINT(*point))
    return bool(target and (target==hwnd or u.IsChild(hwnd,target)))

def move_pointer(dx,dy):
    """Normalised absolute mouse motion over the entire Windows desktop."""
    data=Input(0,Payload(mouse=Mouse(x=dx,y=dy,flags=0x8000|0x4000|0x0001)))
    if u.SendInput(1,C.byref(data),C.sizeof(data))!=1:
        raise OSError('Windows did not accept pointer movement.')

arrows={103:72,105:75,106:77,108:80}
buttons={272:2,273:8,274:32}
def send(code,down):
    if code in buttons:
        data=Input(0,Payload(mouse=Mouse(flags=buttons[code]*(1 if down else 2))))
    else:
        flags=8 | int(code in arrows) | (0 if down else 2)
        data=Input(1,Payload(keyboard=Keyboard(scan=arrows.get(code,code),flags=flags)))
    if u.SendInput(1,C.byref(data),C.sizeof(data))!=1:raise OSError('Windows did not accept the control.')

class Controls:
    def __init__(self,keys=None):
        from recorder import GAME_KEYS
        from keymap import vkey
        self.vkeys={key:vkey(key,u) for key in (keys or GAME_KEYS)}
        self.vkeys.update({272:1,273:2,274:4,103:38,105:37,106:39,108:40})
    def down(self):
        if not active_window():return set()
        return {key for key,vk in self.vkeys.items() if vk and u.GetAsyncKeyState(vk)&0x8000}
    def close(self):self.vkeys.clear()

def press_at(dx,dy):
    """Send a single left-down at the verified absolute desktop position."""
    flags=0x8000|0x4000|0x0001|0x0002  # absolute, virtual desktop, move, left down
    data=Input(0,Payload(mouse=Mouse(x=dx,y=dy,flags=flags)))
    if u.SendInput(1,C.byref(data),C.sizeof(data))!=1:
        raise OSError('Windows did not accept the button click.')

def left_down():
    return bool(u.GetAsyncKeyState(1)&0x8000)
