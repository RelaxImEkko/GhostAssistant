import ctypes
from ctypes import wintypes

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLabel

from .engines import LOCAL

from .ui import DeviceList

REGISTER = ctypes.windll.user32.RegisterHotKey
UNREGISTER = ctypes.windll.user32.UnregisterHotKey
REGISTER.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
UNREGISTER.argtypes = [wintypes.HWND, ctypes.c_int]
WM_HOTKEY = 0x0312
OPTIONS = {
    "Ответить по звуку": (("Ctrl+Alt+Enter", 3, 13), ("Ctrl+Alt+Q", 3, 81), ("Ctrl+Shift+F8", 6, 119)),
    "Слушать / пауза": (("Ctrl+Alt+P", 3, 80), ("Ctrl+Alt+S", 3, 83), ("Ctrl+Shift+F9", 6, 120)),
    "Отмена": (("Ctrl+Alt+Backspace", 3, 8), ("Ctrl+Alt+X", 3, 88), ("Ctrl+Shift+F10", 6, 121)),
    "Задача с экрана": (("Ctrl+Alt+E", 3, 69), ("Ctrl+Alt+R", 3, 82), ("Ctrl+Shift+F7", 6, 118)),
}
PREFS = LOCAL / "keys.txt"


class Hotkeys:
    def __init__(self, window, actions):
        self.window = window
        self.handle = int(window.winId())
        self.actions = actions
        self.bound = {}
        self.names = []
        preferences = PREFS.read_text(encoding="utf-8").splitlines() if PREFS.exists() else []
        self.bind(preferences)

    def bind(self, preferences):
        self.clear()
        self.names.clear()
        self.conflict = False
        for i, choices in enumerate(OPTIONS.values()):
            preferred = preferences[i] if i < len(preferences) else choices[0][0]
            for name, modifiers, key in sorted(choices, key=lambda x: x[0] != preferred):
                if REGISTER(self.handle, 101+i, modifiers | 0x4000, key):
                    self.names.append(name)
                    self.bound[101+i] = self.actions[i]
                    break
                self.conflict = True
            else:
                self.names.append("Только кнопка")

    def clear(self):
        for ident in self.bound:
            UNREGISTER(self.handle, ident)
        self.bound.clear()

    def dispatch(self, message):
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == WM_HOTKEY and msg.wParam in self.bound:
            if self.window.isEnabled():
                self.bound[msg.wParam]()
            return True
        return False

    def configure(self):
        dialog = QDialog(self.window)
        dialog.setWindowTitle("Горячие клавиши")
        form = QFormLayout(dialog)
        form.setSpacing(14)
        form.setContentsMargins(22, 20, 22, 20)
        combos = []
        for i, (name, choices) in enumerate(OPTIONS.items()):
            combo = DeviceList()
            combo.setFixedSize(225, 37)
            combo.addItems([c[0] for c in choices])
            combo.setCurrentText(self.names[i])
            form.addRow(name, combo)
            combos.append(combo)
        form.addRow(QLabel("Ctrl+Enter отправляет текст в окне приложения."))
        buttons = QDialogButtonBox()
        buttons.addButton("Закрыть", QDialogButtonBox.RejectRole)
        buttons.addButton("Применить", QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec():
            self.bind([c.currentText() for c in combos])
            LOCAL.mkdir(exist_ok=True)
            PREFS.write_text("\n".join(self.names), encoding="utf-8")
        dialog.deleteLater()
