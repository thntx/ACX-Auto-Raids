"""Bindings are matched on a key-down edge with exact modifiers."""
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from keymap import Bindings, CODES, vkey


class KeyTests(unittest.TestCase):
    def test_existing_presets(self):
        for preset,codes in [('classic',[66,65,88,61]),('other',[63,64,62,61])]:
            b=Bindings(preset)
            for code,action in zip(codes,['record','play','pause','skip']):
                b.edge(set())
                self.assertEqual(b.edge({code}),action)
        self.assertFalse(Bindings('off').watch)

    def test_playback_default_and_custom_f9(self):
        for bindings,active,inactive in [(Bindings(),'F7','F9'),(Bindings('custom',{'play':'F9'}),'F9','F7')]:
            bindings.edge(set())
            self.assertIsNone(bindings.edge({CODES[inactive]}))
            bindings.edge(set())
            for _ in range(2):
                self.assertEqual(bindings.edge({CODES[active]}),'play')
                self.assertIsNone(bindings.edge({CODES[active]}))
                bindings.edge(set())

    def test_same_key_with_modifiers_and_no_repeat(self):
        b=Bindings('custom',dict(record='KeyR',play='Ctrl+Shift+KeyR',pause='',skip='Alt+F2'))
        self.assertIsNone(b.edge({19}))
        b.edge(set())
        self.assertEqual(b.edge({19,97,54}),'play')
        self.assertIsNone(b.edge({19,97,54}))
        self.assertIsNone(b.edge({19}))
        b.edge(set())
        self.assertEqual(b.edge({19}),'record')
        self.assertEqual(b.edge({100,60}),'skip')
        b.edge(set())
        self.assertIsNone(b.edge({19,56}))
        self.assertNotIn(88,b.watch)

    def test_playback_does_not_trigger_shortcuts(self):
        b=Bindings('custom',{'play':'KeyW','pause':'KeyE'})
        b.edge(set())
        self.assertIsNone(b.edge({17},[17]))
        self.assertEqual(b.edge({17,18},[17]),'pause')

    def test_marker_and_stop_are_not_recorded(self):
        b=Bindings('custom',{'skip':'Ctrl+KeyR','record':'KeyX'})
        self.assertEqual(b.recorded({17,29,19}),{17})
        self.assertEqual(b.recorded({17,19}),{17})
        self.assertEqual(b.recorded({17,45}),{17})
        self.assertEqual(b.recorded({19}),{19})

    def test_bad_values_and_duplicates(self):
        for custom in [None,dict(record='KeyX',skip='KeyX'),dict(play='Alt+Alt+F1'),
                       dict(pause='Ctrl'),dict(play='Ctrl+Invalid'),dict(play=['F8'])]:
            with self.assertRaises(ValueError):Bindings('custom',custom)

    def test_key_numbers(self):
        self.assertEqual(len(set(CODES.values())),len(CODES))
        u=Mock()
        for name,expected in [('F7',118),('F8',119),('F9',120),('F12',123),('ArrowUp',38),('F24',135),('Numpad2',98)]:
            self.assertEqual(vkey(CODES[name],u),expected)
        u.MapVirtualKeyW.assert_not_called()
