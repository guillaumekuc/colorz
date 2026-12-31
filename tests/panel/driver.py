"""Uses the docker as a person does and writes down what it shows after each step.

Only what is seen from outside is used (positions, painted pixels, texts, menus, Krita's
colors, saved settings), so the plugin's classes can change without changing a recording.
"""
import hashlib
import json

from PyQt5 import QtCore, QtGui, QtWidgets

NO_KEY = QtCore.Qt.NoModifier
SHIFT = QtCore.Qt.ShiftModifier
CTRL = QtCore.Qt.ControlModifier
LEFT = QtCore.Qt.LeftButton
NO_BUTTON = QtCore.Qt.NoButton
DOCKER_WIDTH, DOCKER_HEIGHT = 300, 400
STARTED = "started"         # property of a timer the docker started


def hold_timers():
    """Timers only run when the session waits: a recording never depends on the clock."""
    QtCore.QTimer.start = lambda timer, *_interval: timer.setProperty(STARTED, True)


def digest(text_or_bytes):
    data = text_or_bytes.encode() if isinstance(text_or_bytes, str) else text_or_bytes

    return hashlib.sha256(data).hexdigest()[:12]


def is_painted_by_plugin(widget):
    return any("paintEvent" in vars(ancestor) and ancestor.__module__.startswith("colorz")
               for ancestor in type(widget).__mro__)


def by_position(widget):
    corner = widget.mapToGlobal(QtCore.QPoint(0, 0))

    return corner.y() // 12, corner.x()


def painted_digest(widget):
    image = widget.grab().toImage().convertToFormat(QtGui.QImage.Format_RGB32)
    bits = image.constBits()
    bits.setsize(image.byteCount())

    return digest(bytes(bits))


class Driver:
    def __init__(self, krita_application, docker):
        self.krita = krita_application
        self.docker = docker
        self.steps = []
        self.seen = []
        self.choice = None
        self.typed = (0.0, False)
        docker.resize(DOCKER_WIDTH, DOCKER_HEIGHT)
        docker.show()
        QtWidgets.QApplication.processEvents()
        self._watch_popups()

        painted = [child for child in docker.findChildren(QtWidgets.QWidget)
                   if is_painted_by_plugin(child)]
        painted.sort(key=by_position)
        self.wheel, *rest = painted
        self.swatch = next(widget for widget in rest if widget.width() == widget.height())
        rest.remove(self.swatch)
        self.sliders = dict(zip("LCh", rest))
        self.fields = dict(zip("LCh", sorted(docker.findChildren(QtWidgets.QDoubleSpinBox),
                                             key=by_position)))
        labels = sorted(docker.findChildren(QtWidgets.QLabel), key=by_position)
        self.texts = [label for label in labels if label.isVisible()]
        self.labels = {name: label for name in "LCh"
                       for label in self.texts if label.text() == name}

    def _watch_popups(self):
        """Menus and dialogs answer at once with the choice the session made."""
        def choose(menu, *_position):
            entries = self._entries(menu)
            self.seen.append([[action.text(), action.isEnabled(), action.isChecked()]
                              for action in entries])

            return next((action for action in entries
                         if self.choice and action.text().startswith(self.choice)), None)

        def ask(_parent, title, label, value, low, high, decimals):
            self.seen.append([title, label, round(value, 6), low, high, decimals])

            return self.typed

        def show_tip(_position, text, *_rest):
            self.seen.append(text)

        QtWidgets.QMenu.exec_ = choose
        QtWidgets.QInputDialog.getDouble = staticmethod(ask)
        QtWidgets.QToolTip.showText = staticmethod(show_tip)

    def _entries(self, menu):
        entries = []
        for action in menu.actions():
            entries += self._entries(action.menu()) if action.menu() else [action]

        return entries

    # --- what a person does -----------------------------------------------------
    def _send(self, widget, kind, spot, button, buttons, modifiers):
        point = QtCore.QPointF(*spot)
        QtWidgets.QApplication.sendEvent(
            widget, QtGui.QMouseEvent(kind, point, button, buttons, modifiers))

    def press(self, widget, spot, modifiers=NO_KEY):
        self._send(widget, QtCore.QEvent.MouseButtonPress, spot, LEFT, LEFT, modifiers)

    def move(self, widget, spot, modifiers=NO_KEY):
        self._send(widget, QtCore.QEvent.MouseMove, spot, NO_BUTTON, LEFT, modifiers)

    def hover(self, widget, spot):
        self._send(widget, QtCore.QEvent.MouseMove, spot, NO_BUTTON, NO_BUTTON, NO_KEY)

    def release(self, widget, spot):
        self._send(widget, QtCore.QEvent.MouseButtonRelease, spot, LEFT, NO_BUTTON, NO_KEY)

    def click(self, widget, spot, modifiers=NO_KEY):
        self.press(widget, spot, modifiers)
        self.release(widget, spot)

    def drag(self, widget, spots, modifiers=NO_KEY):
        first_spot, *next_spots = spots
        self.press(widget, first_spot, modifiers)
        for spot in next_spots:
            self.move(widget, spot, modifiers)
        self.release(widget, spots[-1])

    def double_click(self, widget, spot):
        self.click(widget, spot)
        self._send(widget, QtCore.QEvent.MouseButtonDblClick, spot, LEFT, LEFT, NO_KEY)
        self.release(widget, spot)
        QtWidgets.QApplication.processEvents()

    def menu(self, widget, spot, choice=None, typed=(0.0, False)):
        self.choice, self.typed = choice, typed
        point = QtCore.QPoint(*spot)
        QtWidgets.QApplication.sendEvent(widget, QtGui.QContextMenuEvent(
            QtGui.QContextMenuEvent.Mouse, point, widget.mapToGlobal(point)))

    def tip(self, widget, spot):
        point = QtCore.QPoint(*spot)
        QtWidgets.QApplication.sendEvent(widget, QtGui.QHelpEvent(
            QtCore.QEvent.ToolTip, point, widget.mapToGlobal(point)))

    def wait(self):
        """Let every timer run out once: the reading of Krita's colors, then the saving."""
        timers = self.docker.findChildren(QtCore.QTimer)
        for timer in sorted(timers, key=lambda timer: timer.isSingleShot()):
            if timer.property(STARTED):
                timer.setProperty(STARTED, not timer.isSingleShot())
                timer.timeout.emit()

    def set_krita_colors(self, foreground=None, background=None):
        """A color set elsewhere in Krita."""
        view = self.krita.window.view
        if foreground:
            view.foreground = type(view.foreground)(QtGui.QColor(foreground))
        if background:
            view.background = type(view.background)(QtGui.QColor(background))

    def type_text(self, field, text):
        """Over what the field holds, then Enter."""
        field.selectAll()
        for key, character in [*((0, character) for character in text),
                               (QtCore.Qt.Key_Return, "\r")]:
            QtWidgets.QApplication.sendEvent(
                field, QtGui.QKeyEvent(QtCore.QEvent.KeyPress, key, NO_KEY, character))

    def focus_by_click(self, widget):
        """The keyboard goes where Qt sends it on a click: these events do not move it."""
        while widget and not widget.focusPolicy() & QtCore.Qt.ClickFocus:
            widget = widget.parentWidget()
        if widget:
            widget.setFocus()

    def popup(self):
        """The fields of the offset popup, in reading order."""
        popup = QtWidgets.QApplication.activePopupWidget()
        fields = sorted(popup.findChildren(QtWidgets.QDoubleSpinBox), key=by_position)
        labels = sorted(popup.findChildren(QtWidgets.QLabel), key=by_position)
        self.seen.append([label.text() for label in labels] + [field.text() for field in fields])

        return popup, fields

    # --- what is seen -----------------------------------------------------------
    def note(self, name):
        """Write down everything visible now."""
        QtWidgets.QApplication.processEvents()
        view = self.krita.window.view
        widgets = {"wheel": self.wheel, "swatch": self.swatch, **self.sliders}
        tips = [widget.toolTip() for widget in
                [*widgets.values(), *self.fields.values(), *self.labels.values()]]
        saved = self.krita.settings.get(("colorz", "link"))
        self.steps.append({
            "step": name,
            "krita": [view.foreground.color.name(), view.background.color.name()],
            "sent": list(view.sent),
            "texts": " ".join(label.text() for label in self.texts),
            "fields": [field.text() for field in self.fields.values()],
            "styles": [label.styleSheet() for label in self.labels.values()],
            "painted": {key: painted_digest(widget) for key, widget in widgets.items()},
            "cursors": [int(widget.cursor().shape()) for widget in widgets.values()],
            "tips": digest(json.dumps(tips)),
            "seen": list(self.seen),
            "saved": json.loads(saved) if saved else None,
        })
        view.sent.clear()
        self.seen.clear()
