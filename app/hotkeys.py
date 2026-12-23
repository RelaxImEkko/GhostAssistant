"""Editable shortcuts for the active window and Windows-wide voice controls."""
import ctypes
from ctypes import wintypes

from PySide6.QtCore import QEvent, QKeyCombination, Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton

from .engines import LOCAL

REGISTER = ctypes.windll.user32.RegisterHotKey
UNREGISTER = ctypes.windll.user32.UnregisterHotKey
REGISTER.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
UNREGISTER.argtypes = [wintypes.HWND, ctypes.c_int]
WM_HOTKEY = 0x0312
PREFS = LOCAL / "keys.txt"

# Keep the four global bindings first for compatibility with existing keys.txt.
GLOBAL_KEYS = {
    "global_ask": ("Спросить", "Ctrl+Alt+Enter", "Ctrl+Alt+Q", "Ctrl+Shift+F8"),
    "global_pause": ("Слушать / пауза", "Ctrl+Alt+P", "Ctrl+Alt+S", "Ctrl+Shift+F9"),
    "global_cancel": ("Отменить", "Ctrl+Alt+Backspace", "Ctrl+Alt+X", "Ctrl+Shift+F10"),
    "global_screen": ("Скриншот", "Ctrl+Alt+E", "Ctrl+Alt+R", "Ctrl+Shift+F7"),
}
LOCAL_KEYS = {
    "submit": ("Отправить запрос", "Ctrl+Enter"),
    "screen": ("Скриншот", "Ctrl+Shift+Enter"),
    "previous": ("Предыдущая подсказка", "Ctrl+Left"),
    "next": ("Следующая подсказка", "Ctrl+Right"),
    "up": ("Прокрутка вверх", "Ctrl+Up"),
    "down": ("Прокрутка вниз", "Ctrl+Down"),
    "pause": ("Слушать / пауза", "Ctrl+Shift+S"),
    "cancel": ("Отменить запрос", "Esc"),
    "menu": ("Быстрые настройки", "Ctrl+,"),
}
# These are local-only alternatives. A Windows-wide hotkey registered elsewhere
# can consume the key before Qt receives it, even in the active text editor.
ALTERNATIVES = {
    "submit": "Alt+Enter", "screen": "Alt+Shift+Enter",
    "previous": "Alt+Left", "next": "Alt+Right", "up": "Alt+Up", "down": "Alt+Down",
    "pause": "Alt+Shift+S", "menu": "Alt+,", "cancel": "Alt+Backspace",
}
DEFAULTS = {k: spec[1] for k, spec in (GLOBAL_KEYS | LOCAL_KEYS).items()}
KEY_CODES = {
    Qt.Key_Enter: 13, Qt.Key_Backspace: 8, Qt.Key_Tab: 9, Qt.Key_Space: 32, Qt.Key_Delete: 46,
    Qt.Key_Insert: 45, Qt.Key_Home: 36, Qt.Key_End: 35, Qt.Key_PageUp: 33, Qt.Key_PageDown: 34,
    Qt.Key_Left: 37, Qt.Key_Up: 38, Qt.Key_Right: 39, Qt.Key_Down: 40, Qt.Key_Escape: 27,
    Qt.Key_Comma: 188, Qt.Key_Period: 190, Qt.Key_Minus: 189, Qt.Key_Equal: 187, Qt.Key_Slash: 191,
    Qt.Key_Backslash: 220, Qt.Key_BracketLeft: 219, Qt.Key_BracketRight: 221, Qt.Key_Semicolon: 186,
    Qt.Key_Apostrophe: 222, Qt.Key_QuoteLeft: 192,
}
KEY_CODES.update({Qt.Key_F1 + i: 112 + i for i in range(24)})
KEY_CODES.update({ord(c): ord(c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"})
MODIFIERS = ((Qt.AltModifier, 1), (Qt.ControlModifier, 2), (Qt.ShiftModifier, 4), (Qt.MetaModifier, 8))
PHYSICAL_KEYS = {code: key for key, code in KEY_CODES.items() if key < 128}


def chord(event):
    key = event.key()
    if key in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr):
        return ""
    # Use the same physical key in the Russian and English layouts.
    key = PHYSICAL_KEYS.get(event.nativeVirtualKey(), key)
    if key == Qt.Key_Return:
        key = Qt.Key_Enter
    mods = event.modifiers() & ~Qt.KeypadModifier
    return QKeySequence(QKeyCombination(mods, Qt.Key(key))).toString()


def windows_keys(text):
    seq = QKeySequence(text)
    if seq.count() != 1:
        return None
    key = seq[0].key()
    mods = sum(n for flag, n in MODIFIERS if seq[0].keyboardModifiers() & flag)
    if key not in KEY_CODES or (not mods and key != Qt.Key_Escape and not Qt.Key_F1 <= key <= Qt.Key_F24):
        return None
    if mods == 4 and key < 128:
        return None
    return mods, KEY_CODES[key]


def display(text):
    for word, arrow in (("Left", "←"), ("Right", "→"), ("Up", "↑"), ("Down", "↓"), ("Meta", "Win")):
        text = text.replace(word, arrow)
    return text


class ShortcutRow(QPushButton):
    chosen = Signal(str, str)

    def __init__(self, name, title):
        super().__init__()
        self.name = name
        self.recording = False
        self.setObjectName("shortcut")
        self.setAccessibleName(title)
        self.setFixedHeight(42)
        self.setCheckable(True)
        self.setAutoDefault(False)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        self.title = QLabel(title)
        self.value = QLabel()
        self.value.setObjectName("keyValue")
        for field in (self.title, self.value):
            field.setAttribute(Qt.WA_TransparentForMouseEvents)
            layout.addWidget(field)
        layout.insertStretch(1)
        self.set_binding(DEFAULTS[name])
        self.clicked.connect(self.listen)

    def set_binding(self, text):
        self.binding = text
        self.value.setText(display(text))
        self.setAccessibleDescription(display(text))
        self.setToolTip(f"{self.title.text()}  ·  {display(text)}")

    def listen(self):
        self.setFocus(Qt.OtherFocusReason)
        self.recording = self.isChecked()
        self.value.setText("Нажмите клавиши…" if self.recording else display(self.binding))

    def stop(self):
        self.setChecked(False)
        self.recording = False
        self.value.setText(display(self.binding))

    def event(self, event):
        if event.type() == QEvent.ShortcutOverride and self.recording:
            event.accept()
            return True
        if event.type() == QEvent.KeyPress and self.recording:
            self.keyPressEvent(event)
            return True
        if event.type() in (QEvent.FocusOut, QEvent.Hide) and self.recording:
            self.stop()
        return super().event(event)

    def keyPressEvent(self, event):
        if not self.recording:
            return super().keyPressEvent(event)
        event.accept()
        if event.isAutoRepeat():
            return
        text = chord(event)
        if text:
            self.stop()
            if text != "Esc":
                self.chosen.emit(self.name, text)


class Hotkeys:
    def __init__(self, window, actions):
        self.window = window
        self.handle = int(window.winId())
        self.actions = actions
        self.bound = {}
        self.values = DEFAULTS.copy()
        try:
            saved = PREFS.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError):
            saved = []
        for name, value in zip(DEFAULTS, saved):
            if windows_keys(value) and (value != "Esc" or name == "cancel"):
                self.values[name] = value
        self.bind(self.values.copy())

    @property
    def names(self):
        return [self.values[k] for k in GLOBAL_KEYS]

    def bind(self, values):
        self.clear()
        self.values = values.copy()
        self.conflict = False
        for i, (name, spec) in enumerate(GLOBAL_KEYS.items()):
            for option in dict.fromkeys((values[name], *spec[1:])):
                if any(option == text for k, text in self.values.items() if k != name):
                    continue
                combination = windows_keys(option)
                if combination is None:
                    continue
                mods, key = combination
                if REGISTER(self.handle, 101+i, mods | 0x4000, key):
                    self.values[name] = option
                    self.bound[101+i] = self.actions[i]
                    break
                self.conflict = True
            else:
                self.values[name] = "Только кнопка"

    def available(self, text):
        if text == "Esc":
            return True
        mods, key = windows_keys(text)
        if not REGISTER(self.handle, 201, mods | 0x4000, key):
            return False
        UNREGISTER(self.handle, 201)
        return True

    def effective(self):
        """Probe and immediately release. Never reserve a local binding system-wide."""
        result = self.values.copy()
        for i, name in enumerate(LOCAL_KEYS):
            if self.available(self.values[name]):
                continue
            for fallback in (DEFAULTS[name], ALTERNATIVES[name], f"Alt+Shift+F{i+1}"):
                if fallback not in result.values() and self.available(fallback):
                    result[name] = fallback
                    break
        return result

    def update(self, name=None, text=None):
        previous = self.values.copy()
        if name is None:
            self.bind(DEFAULTS)
        else:
            if text == previous[name]:
                return ""
            if not windows_keys(text):
                return "Добавьте Ctrl или Alt либо выберите другую клавишу."
            if text in previous.values():
                return "Это сочетание уже назначено другой команде."
            if name in LOCAL_KEYS and not self.available(text):
                return "Сочетание занято в Windows. Попробуйте другое."
            if name in GLOBAL_KEYS:
                i = list(GLOBAL_KEYS).index(name)
                ident = 101 + i
                mods, key = windows_keys(text)
                # Check availability before releasing the existing shortcut.
                if not REGISTER(self.handle, 200, mods | 0x4000, key):
                    return "Сочетание занято в Windows. Попробуйте другое."
                UNREGISTER(self.handle, 200)
                if ident in self.bound:
                    UNREGISTER(self.handle, ident)
                    del self.bound[ident]
                if not REGISTER(self.handle, ident, mods | 0x4000, key):
                    self.bind(previous)
                    return "Windows не приняла сочетание."
                self.bound[ident] = self.actions[i]
            self.values[name] = text
        try:
            PREFS.parent.mkdir(exist_ok=True, parents=True)
            if name is None:
                PREFS.unlink(missing_ok=True)
            else:
                tmp = PREFS.with_suffix(".tmp")
                tmp.write_text("\n".join(self.values.values()), encoding="utf-8")
                tmp.replace(PREFS)
        except OSError:
            self.bind(previous)
            return "Не удалось сохранить сочетания. Проверьте доступ к папке .local."
        return ""

    def clear(self):
        for ident in self.bound:
            UNREGISTER(self.handle, ident)
        self.bound.clear()

    def dispatch(self, message):
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == WM_HOTKEY and msg.wParam in self.bound:
            if self.window.isEnabled():
                for row in self.window.settings.bindings.values():
                    if row.recording:
                        row.stop()
                        row.chosen.emit(row.name, self.names[msg.wParam - 101])
                        return True
                self.bound[msg.wParam]()
            return True
        return False
