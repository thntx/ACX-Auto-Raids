"""Log rotation, failure context, privacy and shutdown without a real desktop."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import sys
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import diagnostics as diag


class JournalTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.dest=self.root/'report.zip'

    def journal(self,**kw):
        journal=diag.Journal(self.root,**kw)
        self.addCleanup(journal.close)
        return journal

    def test_error_survives_restart_and_rotation(self):
        log=self.journal(limit=1200,keep=3)
        log.put('cards.scan',state='waiting')
        log.put('exception',level='error',where='cards')
        for n in range(150):log.put('capture.frame',frame=n)
        log.close()
        fresh=self.journal(limit=1200,keep=3)
        self.assertTrue(fresh.info()['lastFailure'])
        self.assertLessEqual(len(list(fresh.home.glob('acx-*.jsonl'))),3)
        fresh.export(self.dest)
        with zipfile.ZipFile(self.dest) as z:
            failure=[json.loads(line) for line in z.read('ultimo-error.jsonl').splitlines()]
            self.assertEqual(failure[-2]['event'],'cards.scan')
            self.assertEqual(failure[-1]['session'],log.session)
            self.assertIn(fresh.session,z.read('resumen.txt').decode())
            self.assertIsNone(z.testzip())

    def test_no_project_files_raw_inputs_or_exception_strings(self):
        log=self.journal()
        log.flush()
        sample='private-data-not-for-logs'
        for name in ('projects.json','unrelated.jsonl','profile.png','notes.txt'):
            (log.home/name).write_text(sample)
        with patch.object(diag,'_current',log):
            diag.command(None,dict(op='save',db={'name':sample},token=sample))
            diag.command(None,dict(op='record',events=[sample],name=sample))
            diag.command(None,dict(op='uiTrace',action='record',theme=sample))
            diag.library(dict(projects=[{'name':sample,'moves':[sample]}]))
            try:raise RuntimeError(sample)
            except RuntimeError:diag.fault('test')
        log.export(self.dest)
        with zipfile.ZipFile(self.dest) as z:
            for name in z.namelist():
                self.assertNotIn(sample,z.read(name).decode())
                self.assertTrue(name.endswith('.jsonl') or name=='resumen.txt')
            self.assertIn('RuntimeError',z.read('ultimo-error.jsonl').decode())
        self.assertNotIn('private.example',diag.clean('user@private.example'))
        self.assertNotIn('private.example',diag.clean('https://private.example/abc'))

    def test_parallel_streams_and_watchdog(self):
        log=self.journal()
        with patch.object(diag,'_current',log):
            diag.begin('test')
            diag.stage(3,2)
            def capture():
                for n in range(1000):diag.event('sample',n=n)
            threads=[threading.Thread(target=capture) for _ in range(4)]
            for t in threads:t.start()
            for t in threads:t.join()
            log._heartbeat()
            diag.end()
        log.flush()
        rows=[json.loads(line) for p in log.files() for line in p.read_bytes().splitlines()]
        self.assertEqual(len([r for r in rows if r['event']=='sample']),4000)
        self.assertEqual([r['seq'] for r in rows],list(range(1,len(rows)+1)))
        self.assertEqual(rows[-2]['event'],'worker.heartbeat')
        self.assertEqual(rows[-2]['lap'],3)
        self.assertEqual(log.dropped,0)

    def test_io_failure_does_not_stop_application(self):
        (self.root/'logs').write_bytes(b'not a folder')
        log=self.journal()
        log.put('sample')
        info=log.info()
        self.assertGreater(info['dropped'],0)
        self.assertTrue(info['ioError'])
        self.assertTrue(log.worker.is_alive())

    def test_refuse_wrong_target_and_recover_partial_tail(self):
        log=self.journal()
        log.put('test')
        log.close()
        with log.files()[0].open('ab') as stream:stream.write(b'{"broken":')
        resumed=self.journal()
        with self.assertRaises(ValueError):resumed.export(self.root/'projects.json')
        with self.assertRaises(ValueError):resumed.export(resumed.home/'export.zip')
        resumed.export(self.dest)
        with zipfile.ZipFile(self.dest) as z:
            for name in z.namelist():
                if name.endswith('.jsonl'):
                    for line in z.read(name).splitlines():self.assertIsInstance(json.loads(line),dict)


if __name__=='__main__':unittest.main()
