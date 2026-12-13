"""Build the portable desktop program on Windows with Python 3.12 x64."""
import ast
import hashlib
from importlib import metadata
from pathlib import Path
import runpy
import subprocess
import sys
import sysconfig

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / 'app'
VERSION = runpy.run_path(str(APP / 'version.py'))['VERSION']
NAME = f'ACX-Auto-Raids-v{VERSION}-Windows-x64'


def build():
    if sys.platform != 'win32' or sys.maxsize < 2**32:
        raise RuntimeError('Build on 64-bit Windows.')
    args = [sys.executable, '-m', 'PyInstaller', '--onefile', '--windowed',
            '--clean', '--noconfirm', '--noupx', '--name', NAME,
            '--specpath', str(ROOT/'build'), '--add-data', f'{ROOT / "ACX Auto Raids.py"};.',
            '--collect-all', 'pythonnet', '--collect-all', 'clr_loader',
            '--collect-all', 'tesserocr', '--collect-all', 'webview',
            '--hidden-import', 'clr', '--hidden-import', '_cffi_backend',
            '--hidden-import', 'cryptography.hazmat.primitives.asymmetric.ed25519']
    (ROOT/'build').mkdir(exist_ok=True)
    modules = {p.stem for p in APP.glob('*.py')}
    imports = set()
    for path in APP.glob('*.py'):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.Import):
                imports.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module)
                # Pillow exposes its submodules lazily. Keeping only the parent
                # package omits ImageGrab when win_capture is loaded from disk.
                if node.module == 'PIL':
                    imports.update(f'PIL.{alias.name}' for alias in node.names)
    for name in sorted(imports):
        if name.split('.')[0] not in modules | {'gi','fcntl'}:
            args += ['--hidden-import', name]
    # The launcher loads signed app updates via runpy. Keep these files outside
    # the frozen Python module archive so the selected version always wins.
    for path in APP.rglob('*'):
        if path.is_file() and path.suffix in {'.py','.html','.svg','.json','.traineddata','.txt'}:
            args += ['--add-data', f'{path};{path.parent.relative_to(ROOT)}']
    for lib in ('tesserocr.libs','pillow.libs'):
        source = Path(sysconfig.get_path('platlib')) / lib
        if source.is_dir():
            for path in source.iterdir():
                if path.is_file():
                    flag = '--add-binary' if path.suffix.lower()=='.dll' else '--add-data'
                    args += [flag, f'{path};{lib}']
    for name in ('pywebview','pillow','cryptography','tesserocr','pythonnet','clr-loader','pyinstaller'):
        print(name, metadata.version(name), flush=True)
        args += ['--copy-metadata',name]
    args.append(str(Path(__file__).with_name('standalone.py').resolve()))
    subprocess.run(args,cwd=ROOT,check=True)
    exe=ROOT/'dist'/(NAME+'.exe')
    sha=hashlib.sha256(exe.read_bytes()).hexdigest()
    exe.with_suffix('.exe.sha256').write_bytes(f'{sha}  {exe.name}\n'.encode('ascii'))
    print(exe.name, exe.stat().st_size, sha)


if __name__=='__main__':build()
