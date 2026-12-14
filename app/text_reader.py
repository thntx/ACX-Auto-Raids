"""One local English Tesseract reader per worker. No outbound traffic."""
from pathlib import Path
import diagnostics as diag
import io,os,subprocess,threading,shutil

_local=threading.local()
_model=Path(__file__).resolve().parent/'ocr'
_HEADER='level page_num block_num par_num line_num word_num left top width height conf text'.replace(' ','\t')+'\n'
def tsv(image,psm):
    from time import perf_counter
    started=perf_counter()
    data=_tsv(image,psm)
    diag.event('ocr.scan',mode=psm,size=image.size,engine='library' if hasattr(_local,'reader') else 'cli',
               rows=max(0,data.count('\n')-1),elapsed_ms=round((perf_counter()-started)*1000,1))
    return data

def _tsv(image,psm):
    try:
        from tesserocr import PyTessBaseAPI
    except ImportError:
        exe=shutil.which('tesseract')
        if not exe:raise RuntimeError('Install Tesseract or the dependencies in requirements-windows.txt.')
        stream=io.BytesIO()
        image.save(stream,'PNG',compress_level=1)
        return subprocess.run([exe,'stdin','stdout','-l','eng','--psm',str(psm),'-c','tessedit_create_tsv=1'],
            input=stream.getvalue(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10,check=True,
            env=dict(os.environ,TESSDATA_PREFIX=str(_model),OMP_THREAD_LIMIT='2')).stdout.decode('utf-8','replace')
    if not hasattr(_local,'reader'):
        _local.reader=PyTessBaseAPI(path=str(_model),lang='eng')
    api=_local.reader
    api.SetPageSegMode(psm)
    api.SetImage(image)
    try:return _HEADER+(api.GetTSVText(0) or '')
    finally:api.Clear()
