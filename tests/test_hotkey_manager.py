"""速记快捷键按平台区分"""

from src.ui.hotkey_manager import capture_note_hotkey, capture_note_hotkey_label


def test_capture_note_hotkey_is_command_option_on_mac():
    assert capture_note_hotkey("darwin") == "<cmd>+<alt>+i"
    assert capture_note_hotkey_label("darwin") == "⌘⌥I"


def test_capture_note_hotkey_stays_ctrl_alt_on_windows():
    assert capture_note_hotkey("win32") == "<ctrl>+<alt>+i"
    assert capture_note_hotkey_label("win32") == "Ctrl+Alt+I"
