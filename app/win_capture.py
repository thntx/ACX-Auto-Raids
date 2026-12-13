"""Use Windows client coordinates. Never activate or resize a window."""
from PIL import ImageGrab
from card_session import Desktop,Stop
from win_native import u,active_window,cursor,send

class WindowsDesktop(Desktop):
    def __init__(self,stop):
        self.stop=stop
        self.cancelled=False
        self.node=0
        self.session=None
        self.bound=None
        self.pressed=set()
    def open(self,**kwargs):
        self.origin=tuple(u.GetSystemMetrics(k) for k in (76,77))
        self.size=tuple(u.GetSystemMetrics(k) for k in (78,79))
    def active(self):
        w=active_window()
        if not w:return None
        rect=tuple(w[k] for k in ('Address','X','Y','Width','Height'))
        if self.bound is None:self.bound=rect[0]
        if self.bound==rect[0]:return rect
    def frame(self,rect):
        self.check_focus(rect)
        snapshot=tuple(rect)
        _,x,y,w,h=snapshot
        im=ImageGrab.grab(bbox=(x,y,x+w,y+h),all_screens=True).convert('RGB')
        self.check_focus(rect)
        if snapshot!=tuple(rect) or im.size!=(w,h):raise Stop('La ventana cambió durante la captura.')
        self.frame_rect=snapshot
        if getattr(self,'observer',None):self.observer(im)
        return im
    def track(self,method):
        if method=='GetPosition':return cursor()
        raise ValueError(method)
    def call(self,api,method,params,**kwargs):
        if method=='NotifyPointerMotionAbsolute':
            self.check()
            current=self.active()
            x,y=[round(n+a) for n,a in zip(params[-2:],self.origin)]
            if not current:raise Stop('Roblox perdió el foco.')
            _,l,t,w,h=current
            if not (l<=x<l+w and t<=y<t+h):raise Stop('Punto fuera de Roblox.')
            if not u.SetCursorPos(x,y):raise Stop('No se pudo mover el puntero.')
            return
        if method not in ('NotifyKeyboardKeycode','NotifyPointerButton'):raise ValueError(method)
        code,down=params[-2:]
        if down:
            self.check()
            if not self.active():raise Stop('Roblox perdió el foco.')
            send(code,True)
            self.pressed.add(code)
        elif code in self.pressed:
            send(code,False)
            self.pressed.remove(code)
    def close(self):
        for code in self.pressed.copy():
            try:send(code,False)
            except OSError:pass
        self.pressed.clear()
