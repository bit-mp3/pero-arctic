import _app_paths  # Make source modules available to standalone runs.
from unittest import TestCase
from unittest.mock import Mock, patch
from types import SimpleNamespace
import json
from studio_settings import normalized, subject, install_taskbar


def preset(name='Physics'):
    return dict(name=name,paper=dict(gridType='squared',gridSettings=dict(rowStride=2,zeroOnBaseline=True)),
                fontId='font_01',fontSize=6,humanize={'slant_degrees':-9},
                realism={'paragraph_styles':['private'],'paragraph_indent':10,'error_rate':.01})


class Settings(TestCase):
    def test_portable(self):
        old=preset()
        old.update(machine={'Z':5},text='private',gcode=['G90'],port='COM4')
        saved=normalized(dict(subjects=[old],sound=False,flash=True))
        self.assertNotIn('private',json.dumps(saved))
        self.assertNotIn('zeroOnBaseline',json.dumps(saved))
        self.assertNotIn('COM4',json.dumps(saved))
        self.assertTrue(saved['flash'])
        self.assertFalse(saved['sound'])
        self.assertEqual(normalized(saved),saved)
        self.assertEqual(saved['subjects'][0]['humanize']['slant_degrees'],-9)
        self.assertEqual(saved['subjects'][0]['paper']['gridSettings']['rowStride'],2)

    def test_boundary(self):
        p=preset()
        for v in [None,dict(subjects=[p]*81),dict(subjects=[p,preset('physics')]),dict(subjects=[{'name':'fake'}]),
                  dict(subjects=[dict(p,fontSize=float('nan'))]),dict(subjects=[dict(p,fontId='\x00')]),
                  dict(subjects=[dict(p,paper={'pageWidth':8000})])]:
            with self.assertRaises(ValueError):normalized(v)

    def test_flash_follows_own_window_only(self):
        window=Mock()
        window.native.Handle.ToInt64.return_value=777
        dll=Mock()
        import ctypes
        with patch.object(ctypes,'WinDLL',return_value=dll,create=True):
            dll.GetForegroundWindow.return_value=777
            install_taskbar(window)
            self.assertFalse(window.expose.call_args.args[0]())
            dll.FlashWindowEx.assert_not_called()
            dll.GetForegroundWindow.return_value=778
            install_taskbar(window)
            callback=window.expose.call_args.args[0]
            self.assertTrue(callback())
            params=dll.FlashWindowEx.call_args.args[0]._obj
            self.assertEqual((params.hwnd,params.dwFlags,params.uCount),(777,2,4))
            self.assertFalse(callback())
            self.assertEqual(dll.FlashWindowEx.call_count,1)
            install_taskbar(window,self_test=True)
            self.assertFalse(window.expose.call_args.args[0]())
