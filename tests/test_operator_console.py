import math
import os
from pathlib import Path
import sys
import unittest
os.environ.setdefault('SDL_VIDEODRIVER','dummy')
os.environ.setdefault('SDL_AUDIODRIVER','dummy')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/mnemos_intervention'))
from mnemos_intervention.operator_console import Controls, columns, render

class ConsoleTests(unittest.TestCase):
    def test_open_and_invalid_scans(self):
        for value in (8.,float('inf'),float('nan')):
            self.assertEqual(columns([value]*720,-math.pi,math.pi/360,8.),[0.]*200)
    def test_wall_and_gap(self):
        scan=[1.]*720
        wall=columns(scan,-math.pi,math.pi/360,8.)
        self.assertGreater(wall[100],.2)
        scan[330:390]=[float('inf')]*60
        gap=columns(scan,-math.pi,math.pi/360,8.)
        self.assertEqual(gap[100],0.)
        self.assertGreater(gap[30],.2)
    def test_ramp_and_caps(self):
        c=Controls()
        for i in range(100):
            c.event('w',True,i*.05); c.event('a',True,i*.05); c.event('shift',True,i*.05)
            v,w=c.step(i*.05,.05)
            self.assertLessEqual(v,.45); self.assertLessEqual(w,1.5)
        self.assertAlmostEqual(v,.45); self.assertAlmostEqual(w,1.5)
    def test_watchdog_focus_release(self):
        c=Controls(); c.event('w',True,0); self.assertGreater(c.step(0,.05)[0],0)
        self.assertEqual(c.step(.31,.05),(0,0))
        c.event('w',True,.4); c.focus(False)
        self.assertEqual(c.step(.4,.05),(0,0))
        c.focus(True); c.event('r',True,.5); self.assertFalse(c.active)
    def test_pygame_keyup_and_render(self):
        import pygame
        from types import SimpleNamespace
        pygame.init(); screen=pygame.display.set_mode((500,300)); c=Controls()
        try:
            for kind in (pygame.KEYDOWN,pygame.KEYUP):
                pygame.event.post(pygame.event.Event(kind,key=pygame.K_w))
                for event in pygame.event.get():
                    if event.type in (pygame.KEYDOWN,pygame.KEYUP):
                        c.event(pygame.key.name(event.key),event.type==pygame.KEYDOWN,0)
                v,_=c.step(0,.05)
                self.assertEqual(v==0,kind==pygame.KEYUP)
            for val in (1.,float('inf'),float('nan')):
                scan=SimpleNamespace(ranges=[val]*720,angle_min=-math.pi,angle_increment=math.pi/360,range_max=8.)
                render(screen,scan,c)
        finally: pygame.quit()
