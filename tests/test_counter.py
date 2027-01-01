"""Partial enemy thresholds must use the correct HUD row and a stable count."""
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

from PIL import Image,ImageDraw

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import playback
import zones


class Counter(unittest.TestCase):
    def test_room_two_does_not_release_on_initial_pair_of_ones(self):
        # The two low samples can be followed by the real active wave.
        counts=[1,1,7,6,5,4,4]
        frames=iter((2,9,n) for n in counts)
        player=SimpleNamespace(count=3,index=0,skip_zone=threading.Event(),
            paused=threading.Event(),screen=SimpleNamespace(frame=lambda _:object()),
            rect=None,delay=0,held=[],stop=Mock(),show=Mock(),checkpoint=Mock(),release=Mock())
        with patch.object(playback,'read_hud',side_effect=frames) as read, \
             patch.object(playback,'offer_header',return_value=False):
            playback.Playback.wait_clear(player,'point',[2,4])
        self.assertEqual(read.call_count,len(counts))
        self.assertEqual(read.call_args.kwargs['guard'].limit,4)

    def test_no_high_sample_needed_if_already_clear_and_stable(self):
        gate=zones.ClearGate('point',point=[2,4])
        for n in [1,1,3,3,None,4,4,4,4,4]:
            self.assertFalse(gate.observe(None if n is None else (2,9,n)))
        self.assertTrue(gate.observe((2,9,4)))

    def test_rising_and_unreadable_values_reset_confirmation(self):
        gate=zones.ClearGate('point',point=[2,4])
        for n in [7,1,4,None,4,8,4]:
            self.assertFalse(gate.observe(None if n is None else (2,9,n)))
        self.assertTrue(gate.observe((2,9,3)))

    def test_anchor_rejects_another_row_and_allows_window_resize(self):
        guard=zones.CheckpointHUD((4,9))
        size=(945,637)
        row=((358,60,421,82),(435,60,510,82),(524,60,587,82))
        self.assertTrue(guard.aligned(size,*row))
        guard.candidate=(size,row[1],row[0])
        guard.confirm()
        displaced=[(x,y+30,r,b+30) for x,y,r,b in row]
        self.assertFalse(guard.aligned(size,*displaced))
        self.assertFalse(guard.aligned(size,(305,60,368,82),*row[1:]))
        self.assertTrue(guard.aligned((1890,1274),*(tuple(2*n for n in box) for box in row)))

    def test_short_room_border_recovers_only_the_clipped_side(self):
        left=(376,81,432,98)
        full=(549,81,605,98)
        self.assertEqual(zones.restore_room_border(left,(549,85,605,98)),full)
        self.assertEqual(zones.restore_room_border(left,(549,81,605,94)),full)
        for other in (full,(549,85,605,96),(549,91,605,98),(549,85,570,98)):
            self.assertIsNone(zones.restore_room_border(left,other))

    def test_clipped_room_rechecks_pixels_instead_of_assuming_room(self):
        im=Image.new('RGB',(1292,678))
        guard=zones.CheckpointHUD((5,9))
        row=((376,81,432,98),(457,82,524,103),(549,85,605,98))
        def digit_read(mask,box,right):
            if not right:return 5
            if box==(549,81,605,98):return (7,9)
        with patch.object(zones,'bars',return_value=[row]), \
                patch.object(zones,'match_reading',return_value=None):
            with patch.object(zones,'read_box',side_effect=digit_read):
                self.assertEqual(zones.read_hud(im,guard=guard),(7,9,5))
            guard.confirm()
            with patch.object(zones,'read_box',return_value=None):
                self.assertIsNone(zones.read_hud(im,guard=guard))

    def test_two_digits_without_an_icon_are_not_a_single_digit(self):
        mask=Image.new('L',(60,22))
        draw=ImageDraw.Draw(mask)
        for x in (24,35):draw.rectangle((x,5,x+4,16),fill=255)
        box=(0,0,*mask.size)
        with patch.object(zones,'digit',return_value=1):
            self.assertIsNone(zones.read_box(mask,box,False,check_icon=True))
            draw.rectangle((7,5,16,16),fill=255)
            self.assertEqual(zones.read_box(mask,box,False,check_icon=True),11)

    def test_clipped_slash_needs_two_matching_high_contrast_reads(self):
        im=Image.new('L',(110,30))
        for votes,expected in [([(5,7),(5,7),None],(5,7)),([(5,7),(5,9),None],None),([None,None,(5,7)],None)]:
            with patch.object(zones,'read_box',side_effect=[None,None,*votes]), patch.object(zones,'match_reading',return_value=None):
                self.assertEqual(zones.room_fraction(im,im,im,(10,1,99,29)),expected)

    def test_boss_digit_requires_skull_and_consensus(self):
        im=Image.new('L',(90,32))
        for votes,expected in [([0,None,0],0),([0,1,0],None),([0,None,None],None),([10,10,10],10)]:
            with patch.object(zones,'read_box',side_effect=votes) as read:
                self.assertEqual(zones.boss_count(im,(0,0,90,32)),expected)
                self.assertTrue(all(call.kwargs['check_icon'] for call in read.call_args_list))

    def test_clipped_boss_bar_only_expands_vertically(self):
        im=Image.new('L',(160,56))
        for votes,expected in [([2,2,None],2),([None,0,0],0),([2,0,0],None),([1,None,None],None)]:
            with patch.object(zones,'read_box',side_effect=[None]*3+votes) as read:
                self.assertEqual(zones.boss_count(im,(20,15,109,35)),expected)
                self.assertEqual(read.call_args.args[0].size,(89,28))
                self.assertTrue(read.call_args.kwargs['check_icon'])

    def test_conflicting_digits_cannot_unlock_a_partial_stop(self):
        mask=Image.new('L',(60,22))
        for votes,expected in [([1,11,1],None),([4,4,None],4),([None,1,None],None)]:
            with patch.object(zones,'read_box',side_effect=votes), \
                 patch.object(zones,'match_reading',return_value=None):
                n,_=zones.checked_count(mask,(0,0,*mask.size),mask,mask)
                self.assertEqual(n,expected)


if __name__=='__main__':unittest.main()
