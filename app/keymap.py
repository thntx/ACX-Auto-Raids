"""Physical keyboard bindings shared by the recorder and both desktop hosts."""
ACTIONS=('record','play','pause','skip')
PRESETS={'classic':dict(zip(ACTIONS,('F8','F9','F12','F3'))),
         'other':dict(zip(ACTIONS,('F5','F6','F4','F3'))),'off':{}}
MODIFIERS={'Ctrl':(29,97),'Alt':(56,100),'Shift':(42,54),'Meta':(125,126)}
MOD_CODES={k for group in MODIFIERS.values() for k in group}
CODES={'Escape':1,'Minus':12,'Equal':13,'Backspace':14,'Tab':15,'BracketLeft':26,
       'BracketRight':27,'Enter':28,'Semicolon':39,'Quote':40,'Backquote':41,
       'Backslash':43,'Comma':51,'Period':52,'Slash':53,'Space':57,'CapsLock':58,
       'NumLock':69,'ScrollLock':70,'IntlBackslash':86,'Home':102,'ArrowUp':103,
       'PageUp':104,'ArrowLeft':105,'ArrowRight':106,'End':107,'ArrowDown':108,
       'PageDown':109,'Insert':110,'Delete':111,'Pause':119,'ContextMenu':127,
       'NumpadAdd':78,'NumpadSubtract':74,'NumpadMultiply':55,'NumpadDivide':98,
       'NumpadDecimal':83,'NumpadEnter':96}
for start,letters in [(16,'QWERTYUIOP'),(30,'ASDFGHJKL'),(44,'ZXCVBNM')]:
    CODES.update({'Key'+c:start+i for i,c in enumerate(letters)})
CODES.update({'Digit'+n:i+2 for i,n in enumerate('1234567890')})
CODES.update({'Numpad'+str(i):k for i,k in enumerate((82,79,80,81,75,76,77,71,72,73))})
CODES.update({'F'+str(i):k for i,k in enumerate((*range(59,69),87,88,*range(183,195)),1)})

# The Windows host uses the same physical codes, including left and right modifiers.
VK={1:27,14:8,15:9,28:13,29:162,97:163,42:160,54:161,56:164,100:165,57:32,
    58:20,69:144,70:145,125:91,126:92,127:93,119:19,55:106,78:107,74:109,83:110,
    98:111,96:13,102:36,103:38,104:33,105:37,106:39,107:35,108:40,109:34,110:45,111:46}
VK.update({CODES['F'+str(i)]:111+i for i in range(1,25)})
VK.update({CODES['Numpad'+str(i)]:96+i for i in range(10)})

def vkey(key,user32):
    return VK[key] if key in VK else user32.MapVirtualKeyW(key,3)

class Bindings:
    def __init__(self,preset='classic',custom=None):
        data=custom if preset=='custom' else PRESETS.get(preset)
        if not isinstance(data,dict):raise ValueError('Invalid shortcut profile.')
        self.lookup={}
        self.previous=None
        self.suppressed=set()
        for action in ACTIONS:
            value=data.get(action)
            if value in ('',None):continue
            if not isinstance(value,str) or len(value)>60:raise ValueError('Invalid shortcut.')
            *mods,name=value.split('+')
            if name not in CODES or len(set(mods))!=len(mods) or not set(mods)<=MODIFIERS.keys():
                raise ValueError('Unsupported key.')
            pair=(CODES[name],frozenset(mods))
            if pair in self.lookup:raise ValueError('Duplicate shortcut.')
            self.lookup[pair]=action
        self.keys={k for k,_ in self.lookup}
        self.watch=tuple(sorted(self.keys|MOD_CODES)) if self.keys else ()

    @staticmethod
    def modifiers(state):
        return frozenset(name for name,group in MODIFIERS.items() if not state.isdisjoint(group))

    def edge(self,state,held=()):
        # Only a new physical key-down counts. Releasing Ctrl on Ctrl+K
        # never starts K, and keys played by the macro do not control it.
        down=state & self.keys
        prev,self.previous=self.previous,down
        if prev is None:return
        edges=down-prev-set(held)
        if len(edges)!=1:return
        return self.lookup.get((edges.pop(),self.modifiers(state.difference(held))))

    def recorded(self,state):
        """Suppress the marker/stop chord until release, even between host polls."""
        self.suppressed.intersection_update(state)
        mods=self.modifiers(state)
        for key in self.keys & state:
            if self.lookup.get((key,mods)) in ('skip','record'):
                self.suppressed.add(key)
                self.suppressed.update(state & MOD_CODES)
        return state-self.suppressed
