"""Portable Windows entry point. Keep app/ on disk for signed version updates."""
import ctypes
import os
from pathlib import Path
import runpy
import sys
import threading
import time
import traceback

ROOT = Path(sys._MEIPASS) if hasattr(sys, "_MEIPASS") else Path(__file__).resolve().parents[2]
APP = ROOT / 'app'


def self_test():
    """Exercise the packaged OCR and the actual WebView UI, with no Roblox input."""
    from PIL import Image, ImageDraw, ImageFont
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    import webview
    sys.path.insert(0, str(APP))
    import playback, win_capture, win_host, labels, updates, text_reader
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(updates.KEY))
    test_image = Image.new('RGB', (930, 720), '#253248')
    font = ImageFont.truetype(str(Path(os.environ['WINDIR']) / 'Fonts' / 'arialbd.ttf'), 36)
    ImageDraw.Draw(test_image).text((465, 350), 'Raid Completed', anchor='mm', fill='white', font=font)
    if not labels.matches(test_image, (255, 305, 675, 395), {"raidcompleted"}):
        raise RuntimeError('Packaged OCR did not read the victory heading.')
    win_host.Keys.poll = lambda self: None
    win_host.STATE = Path.cwd() / 'test-projects.json'
    updates.latest = lambda: None
    result = []
    def verify():
        deadline = time.monotonic() + 55
        window = None
        try:
            while time.monotonic() < deadline:
                if webview.windows:
                    window = webview.windows[0]
                    if window.events.loaded.is_set():
                        response = window.evaluate_js("""(function() {
                            const heading = document.querySelector('#hero h1');
                            const ready = !!document.querySelector('[data-act="play"]') &&
                                          !!document.querySelector('[data-act="updates"]');
                            const holiday = typeof db === 'object' && db?.projects?.find(q => q.theme === 'holiday');
                            const recorded = holiday && holiday.parts.length === 5 &&
                                holiday.parts.slice(0, 3).every(s => s.moves.length > 0) &&
                                !!document.querySelector('[data-act="select:holiday"]');
                            const marine = typeof db === 'object' && db?.projects?.find(q => q.theme === 'marine');
                            const shared = marine && marine.parts.length === 6 &&
                                marine.parts[0].waitRules?.length === 4 && marine.parts[3].moves.length > 0 &&
                                !!document.querySelector('[data-act="select:marine"]');
                            return ready && heading && recorded && shared ? heading.textContent.trim() : '';
                        })()""")
                        if response == 'Curse':
                            result.append('ok')
                            break
                time.sleep(.25)
            if not result:raise RuntimeError('Could not load the Curse, Holiday and Marine routes.')
        except Exception:
            result.append(traceback.format_exc())
        finally:
            if window:window.destroy()
    worker = threading.Thread(target=verify, daemon=True)
    worker.start()
    win_host.main()
    worker.join(4)
    if result != ['ok']:raise RuntimeError(str(result))
    return dict(status='ok',version=updates.VERSION,project='Curse',ocr=True,ui=True)


def main():
    if '--self-test' in sys.argv:
        import json
        report = Path.cwd() / 'acx-test-report.json'
        try:
            report.write_text(json.dumps(self_test()), encoding='utf-8')
        except BaseException:
            report.write_text(json.dumps(dict(error=traceback.format_exc())), encoding='utf-8')
            return 1
        return 0
    try:
        runpy.run_path(str(ROOT / 'ACX Auto Raids.py'), run_name='__main__')
    except Exception:
        folder = Path(os.environ['LOCALAPPDATA']) / 'acx-auto-raids'
        folder.mkdir(parents=True, exist_ok=True)
        log = folder / 'startup.log'
        log.write_text(traceback.format_exc(), encoding='utf-8')
        ctypes.windll.user32.MessageBoxW(None,
            'ACX Auto Raids could not start. Check that Microsoft Edge WebView2 Runtime is installed.\n\nLocal log at ' + str(log),
            'ACX Auto Raids', 16)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
