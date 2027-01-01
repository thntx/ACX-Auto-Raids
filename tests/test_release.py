"""Offline checks. No desktop, network request, game or real account necessary."""
import hashlib
import base64
import json
from pathlib import Path
import re
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1] / 'app'
sys.path.insert(0,str(APP))
import updates
from victories import Victories


class Distribution(unittest.TestCase):
    def test_release_route(self):
        html=(APP/'Curse.html').read_text(encoding='utf-8')
        script=html.split('<script>')[1].split('</script>')[0]
        digest=base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-"+digest+"'",html)
        project=json.loads(re.search(r'^const holidayProject=(.*);$',script,re.M)[1])
        self.assertEqual(project['name'],'Holiday')
        self.assertEqual(len(project['parts']),5)
        self.assertEqual(len(project['parts'][0]['zonePoints']),6)
        self.assertEqual([e[2] for e in project['parts'][-2]['moves'] if e[1]=='KP'],[18])
        self.assertTrue(project['loop'])
        desert=json.loads(re.search(r'^const desertProject=(.*);$',script,re.M)[1])
        self.assertEqual(desert['name'],'Desert')
        self.assertEqual(len(desert['parts']),5)
        self.assertFalse(any(s['moves'] for s in desert['parts']))
        self.assertNotRegex(script,r'const (curse|marine)Project=')
        self.assertFalse(any(APP.rglob('projects.json')))
        self.assertFalse(any(APP.rglob('victorias.json')))

    def test_desert_has_no_hourly_limit(self):
        clock=[time.mktime((2026,1,1,10,59,59,0,0,-1))]
        with tempfile.TemporaryDirectory() as home:
            def counter():
                return Victories(path=Path(home)/'wins.json',clock=lambda:clock[0],theme='desert',holiday=True)
            c=counter()
            for n in range(15):
                c.new_raid()
                self.assertTrue(c.win())
                self.assertFalse(c.win())
            self.assertEqual(counter().status()[0],15)
            clock[0]+=1
            self.assertEqual(counter().status()[0],15)
            self.assertFalse(counter().win())
            c.new_raid()
            self.assertTrue(c.win())
            self.assertEqual(counter().status()[0],16)
            self.assertEqual(counter().snapshot()['remaining'],44)
            clock[0]+=86400
            self.assertEqual(counter().snapshot()['remaining'],60)

    def test_stable_releases(self):
        archive='ACX-Auto-Raids-v1.10.0.zip'
        data=dict(tag_name='v1.10.0',draft=False,prerelease=False,
                  assets=[dict(name=archive+s,state='uploaded') for s in ('','.sig')])
        with patch.object(updates,'fetch',lambda *_:json.dumps(data).encode()),patch.object(updates,'VERSION','1.9.9'):
            self.assertEqual(updates.latest(),'1.10.0')
            data['draft']=True
            self.assertIsNone(updates.latest())
            data['draft']=False
            data['prerelease']=True
            self.assertIsNone(updates.latest())

    def test_modified_download(self):
        from cryptography.exceptions import InvalidSignature
        with tempfile.TemporaryDirectory() as d,patch.object(updates,'STORE',Path(d)),patch.object(updates,'fetch',lambda *_:b'incorrect'):
            with self.assertRaises(InvalidSignature):updates.install('99.0.0')
            self.assertEqual(list(Path(d).iterdir()),[])

if __name__=='__main__':unittest.main()
