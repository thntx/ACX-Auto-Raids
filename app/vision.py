"""Read an explicitly selected PNG with a private English OCR process."""
from pathlib import Path
import base64
import csv
import io
import os
import subprocess
from PIL import Image

ROOT=Path(__file__).resolve().parent/'ocr'

def scan(path):
    if path.stat().st_size>10000000:
        raise ValueError('El PNG debe ocupar menos de 10 MB.')
    raw=path.read_bytes()
    with Image.open(io.BytesIO(raw),formats=('PNG',)) as image:
        w,h=image.size
        if w*h>12500000:raise ValueError('La imagen supera 12,5 megapíxeles.')
        image.verify()
    from text_reader import tsv
    with Image.open(io.BytesIO(raw)) as im:
        result=tsv(im.convert('RGB'),7 if h<95 else 11)
    words=[]
    for row in csv.DictReader(io.StringIO(result),delimiter='\t',quoting=csv.QUOTE_NONE):
        if row.get('level')=='5' and row.get('text','').strip():
            words.append(dict(group=[row['block_num'],row['par_num'],row['line_num']],
                         x=int(row['left']),y=int(row['top']),w=int(row['width']),h=int(row['height']),
                         confidence=float(row['conf']),text=row['text'].strip()))
    return dict(words=words,w=w,h=h,image=base64.b64encode(raw).decode('ascii'))
