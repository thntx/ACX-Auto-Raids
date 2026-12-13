"""Positions in logical window pixels, independent of desktop origin and scale."""
from recorder import SOBER

def is_game(target):
    return not target or target.get('Class','').casefold() in SOBER

def valid_rect(box):
    return (isinstance(box,(tuple,list)) and len(box)==4 and
            all(type(n)==int and abs(n)<=65535 for n in box) and min(box[2:])>=2)

def project(point,source,destination):
    if not valid_rect(source) or not valid_rect(destination):
        raise ValueError('Tamaño de ventana no válido.')
    def axis(p,start,n,left,m):
        if not start<=p<start+n:
            raise ValueError('El punto queda fuera de su ventana de referencia.')
        return left+((p-start)*(m-1)+(n-1)//2)//(n-1)
    return tuple(axis(point[i],source[i],source[i+2],destination[i],destination[i+2]) for i in (0,1))
