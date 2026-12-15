import base64
import struct
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from launcher_ui import GlassButton, STARTUP_SWITCH, Window


class LauncherDesignTest(unittest.TestCase):
    def test_primary_has_no_rectangular_outline_and_keeps_keyboard_focus(self):
        canvas=Mock()
        owner=SimpleNamespace(canvas=canvas,controls=[],images={f'glass-hero-{mode}':mode for mode in ('normal','hover','disabled')},focus_control=Mock())
        button=GlassButton(owner,36,168,478,114,'hero','Запустити Strider',Mock(),icon='▶',primary=True)
        self.assertIsNone(button.outline)
        canvas.create_rectangle.assert_not_called()
        button.click()
        owner.focus_control.assert_called_with(button,visible=False)
        button.click(keyboard=True)
        owner.focus_control.assert_called_with(button,visible=True)
        button.focused=True
        button.paint()
        canvas.itemconfigure.assert_any_call(button.caption,fill='#ffecbc')

    def test_fixed_size_switch_uses_one_aligned_image_at_both_states(self):
        for data in STARTUP_SWITCH:
            png=base64.b64decode(data,validate=True)
            self.assertEqual(png[:8],b'\x89PNG\r\n\x1a\n')
            self.assertEqual(struct.unpack('!II',png[16:24]),(76,28))
        w=Window.__new__(Window);w.canvas=Mock();w.switch_body=31
        w.switch_images=('off','on')
        w.auto_check=Mock()
        for state,img in ((False,'off'),(True,'on')):
            w.auto_check.get.return_value=state
            w.paint_switch()
            w.canvas.itemconfigure.assert_called_with(31,image=img)
        w.canvas.coords.assert_not_called()
