# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The Media tab: the ink settings of every medium, and the ink test to find them."""
import os
from dataclasses import replace

import numpy as np
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout,
                               QInputDialog, QLabel, QPushButton, QVBoxLayout, QWidget)

from .. import chart, ink, inktest, media, rip
from .i18n import tr

INTENSITIES = (1, 2, 3, 4, 5)
SPINS = (("black", "Colour under pure black:"), ("k", "Black ink (K):"), ("c", "Cyan ink (C):"),
         ("m", "Magenta ink (M):"), ("y", "Yellow ink (Y):"), ("limit", "Most drops a pixel:"))
COLOURS = (("Black", (0, 0, 0)), ("Almost black", (16, 16, 16)), ("Dark grey", (64, 64, 64)), ("Dark red", (85, 5, 5)),
           ("Red", (255, 0, 0)), ("Blue", (0, 0, 255)), ("Green", (0, 128, 0)))


def drops_per_pixel(medium, ydpi=1080):
    """[(colour, drops like MainTop, drops with this medium)], or [] without a colour table."""
    file = chart.default_table(ydpi, medium.intensity)
    if not os.path.exists(file):
        return []
    table, _ = chart.load_table(file)
    colours = np.array([rgb for _, rgb in COLOURS], np.uint8)
    shares = rip.lookup(colours, table)
    before = ink.per_pixel(shares).sum(axis=1)
    if medium.deep_black:
        rip.deepen(shares, colours, rip.DEEP_BLACK)
    after = ink.per_pixel(shares, medium.ink).sum(axis=1)
    return [(name, float(a), float(b)) for (name, _), a, b in zip(COLOURS, before, after)]


class NumberSpin(QDoubleSpinBox):
    """Takes both 0.5 and 0,5. Qt skips the one that is not the locale's, so 0.5 became 0."""

    def _own(self, text):
        point = self.locale().decimalPoint()
        return text.replace(",", point).replace(".", point)

    def validate(self, text, pos):
        return super().validate(self._own(text), pos)

    def valueFromText(self, text):
        return super().valueFromText(self._own(text))


class MediaPage(QWidget):
    """status(text) shows a message; run(fn, done) runs fn beside the window; update_queue(media)
    puts the names in the print dialog (False if they were there); print_test(medium) prints
    the ink test."""

    def __init__(self, status, run, confirm, update_queue=None, print_test=None, ask_name=None, file=None,
                 run_print=None):
        super().__init__()
        self.status, self.run, self.confirm = status, run, confirm
        self.run_print = run_print or run
        self.update_queue, self.print_test = update_queue, print_test
        self.ask_name = ask_name or self._ask_name
        self.file = file
        self.media, self.shown = [], media.STANDARD
        self.waiting = False                    # for the print queue, maybe for a password
        self.help = QLabel(tr(
            "A medium is a set of ink settings with a name. Pick it under Medium in the print dialog. "
            "1 is the ink MainTop gives, 0 is none. Print the ink test on the material. First choose Colour "
            "under pure black, then Most drops a pixel (0 is no limit); change one ink only if a colour is "
            "still wrong. Print the test again: its last row shows all settings of the medium together."))
        self.help.setWordWrap(True)
        self.pick = QComboBox()
        self.pick.currentIndexChanged.connect(self._picked)
        self.new = QPushButton(tr("New..."))
        self.new.clicked.connect(self._new)
        self.delete = QPushButton(tr("Delete..."))
        self.delete.clicked.connect(self._delete)
        top = QHBoxLayout()
        top.addWidget(QLabel(tr("Medium:")))
        top.addWidget(self.pick, 1)
        top.addWidget(self.new)
        top.addWidget(self.delete)
        self.intensity = QComboBox()
        for value in INTENSITIES:
            self.intensity.addItem(f"{value}" + {1: tr(" (most ink)"), 5: tr(" (least ink)")}.get(value, ""), value)
        self.intensity.currentIndexChanged.connect(self._edited)
        form = QFormLayout()
        form.addRow(tr("Ink amount (Intensity):"), self.intensity)
        self.spins = {}
        for name, label in SPINS:
            spin = self.spins[name] = NumberSpin()
            if name == "limit":
                spin.setRange(0, ink.MOST)
                spin.setSingleStep(0.5)
                spin.setDecimals(1)
                spin.setSpecialValueText(tr("no limit"))
            else:
                spin.setRange(0, 1)
                spin.setSingleStep(0.05)
            spin.valueChanged.connect(self._edited)
            form.addRow(tr(label), spin)
        self.deep_black = QCheckBox(tr("Deep black (full black ink for very dark colours, for textile)"))
        self.deep_black.toggled.connect(self._edited)
        form.addRow("", self.deep_black)
        self.settings = QWidget()
        self.settings.setLayout(form)
        box = QGroupBox(tr("Drops a pixel"))
        self.drops = QLabel()
        QVBoxLayout(box).addWidget(self.drops)
        middle = QHBoxLayout()
        middle.addWidget(self.settings, 2)
        middle.addWidget(box, 1)
        self.save = QPushButton(tr("Save"))
        self.save.clicked.connect(self._save)
        self.test = QPushButton(tr("Print ink test..."))
        self.test.setEnabled(print_test is not None)
        self.test.clicked.connect(self._print_test)
        self.queue = QPushButton(tr("Update print dialog"))
        self.queue.clicked.connect(self._update_queue)
        bottom = QHBoxLayout()
        bottom.addWidget(self.save)
        bottom.addWidget(self.test)
        bottom.addWidget(self.queue)
        bottom.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addWidget(self.help)
        layout.addLayout(top)
        layout.addLayout(middle)
        layout.addLayout(bottom)
        layout.addStretch(1)
        try:
            self.media = media.load(self.file)
        except media.MediaError as e:           # do not write over a file that cannot be read
            self.help.setText(str(e))
            self.setEnabled(False)
        self._list(media.STANDARD)

    # -- showing ------------------------------------------------------------
    def _list(self, shown):
        self.pick.blockSignals(True)
        self.pick.clear()
        self.pick.addItems([m.name for m in [media.STANDARD, *self.media]])
        self.pick.setCurrentIndex([media.STANDARD, *self.media].index(shown))
        self.pick.blockSignals(False)
        self._show(shown)

    def _show(self, medium):
        self.shown = medium
        widgets = [self.intensity, self.deep_black, *self.spins.values()]
        for w in widgets:
            w.blockSignals(True)
        if self.intensity.findData(medium.intensity) < 0:
            self.intensity.addItem(f"{medium.intensity:g}", medium.intensity)
        self.intensity.setCurrentIndex(self.intensity.findData(medium.intensity))
        for name, spin in self.spins.items():
            spin.setValue(getattr(medium, name))
        self.deep_black.setChecked(medium.deep_black)
        for w in widgets:
            w.blockSignals(False)
        self.settings.setEnabled(medium != media.STANDARD)
        self._edited()

    def edited(self):
        """The medium as it is in the fields."""
        if self.shown == media.STANDARD:
            return self.shown
        new = {"intensity": self.intensity.currentData(), "deep_black": self.deep_black.isChecked()}
        for name, spin in self.spins.items():                # a value from the file may have more decimals
            old = getattr(self.shown, name)
            new[name] = old if abs(spin.value() - old) < 10 ** -spin.decimals() / 2 else round(spin.value(), 2)
        return replace(self.shown, **new)

    def _edited(self):
        medium = self.edited()
        self.save.setEnabled(medium != self.shown and not self.waiting)
        self.new.setEnabled(not self.waiting)
        self.delete.setEnabled(self.shown != media.STANDARD and not self.waiting)
        self.queue.setEnabled(self.update_queue is not None and not self.waiting)
        lines = []
        for name, *drops in drops_per_pixel(medium):
            before, after = (self.locale().toString(n, "f", 1) for n in drops)
            lines.append(f"{tr(name)}: {after}" + (f"  ({tr('MainTop')} {before})" if after != before else ""))
        self.drops.setText("\n".join(lines) or tr("There is no colour table for this Intensity."))

    # -- changing -----------------------------------------------------------
    def _change(self, old, medium):
        """Put `medium` in the place of `old` in the file (None: add or delete one); False
        (and a message) if that fails. Starts from the file: another window may have changed it."""
        try:
            new = media.load(self.file)
            place = next((i for i, m in enumerate(new) if old and m.slug == old.slug), len(new))
            new[place:place + 1] = [medium] if medium else []
            media.save(new, self.file)
        except (media.MediaError, OSError) as e:
            self.status(str(e))
            return False
        self.media = new
        return True

    def _save(self):
        medium = self.edited()
        if not self._change(self.shown, medium):
            return False
        self._list(medium)
        self.status(tr("{} saved.").format(medium.name))
        return True

    def may_leave(self):
        """Offer to save the edits; False if that fails, so that they are not lost."""
        return (self.edited() == self.shown
                or not self.confirm(tr("Save the changes to {}?").format(self.shown.name)) or self._save())

    def _picked(self, index):
        chosen = self.pick.itemText(index)
        if not self.may_leave():
            self.pick.blockSignals(True)
            self.pick.setCurrentText(self.shown.name)
            self.pick.blockSignals(False)
            return
        self._list(media.find(chosen, self.media))

    def _ask_name(self):
        name, ok = QInputDialog.getText(self, tr("New medium"), tr(
            "Name of the medium (it starts with the settings you see now):"))
        return name if ok else None

    def _new(self):
        name = (self.ask_name() or "").strip()
        if not name:
            return
        try:
            medium = replace(self.edited(), name=name)
        except media.MediaError as e:
            self.status(str(e))
            return
        if self._change(None, medium):
            self._list(medium)
            self._to_queue(tr("{} saved.").format(name))

    def _delete(self):
        if not self.confirm(tr("Delete the medium {}?").format(self.shown.name)):
            return
        name = self.shown.name
        if self._change(self.shown, None):
            self._list(media.STANDARD)
            self._to_queue(tr("{} deleted.").format(name))

    def _update_queue(self):
        """For after a cancelled password, or a change in the file itself."""
        try:
            self.media = media.load(self.file)
        except media.MediaError as e:
            self.status(str(e))
            return
        self._to_queue(tr("The media are in the print dialog."))

    def _to_queue(self, said):
        """Put the names in the print dialog if they are not there, after saying `said`."""
        self.status(said)
        if self.update_queue is None:
            return
        self.waiting = True
        self._edited()
        known = list(self.media)
        self._queue_relay = self.run(lambda: self.update_queue(known), self._in_queue)

    def _in_queue(self, changed, error):
        self.waiting = False
        self._edited()
        if error is not None:
            self.status(tr("Saved, but not in the print dialog yet: {}").format(tr(str(error))))
        elif changed:
            self.status(tr("The media are in the print dialog."))

    # -- ink test -----------------------------------------------------------
    def _print_test(self):
        medium = self.edited()
        size = (int(mm / 10 + 0.5) for mm in (inktest.WIDTH, inktest.HEIGHT))
        if not self.confirm(tr("This prints the ink test at Intensity {}: about {} x {} cm. Is the material "
                               "ready?").format(f"{medium.intensity:g}", *size)):
            return
        self.test.setEnabled(False)
        self.status(tr("Printing the ink test..."))
        self._test_relay = self.run_print(lambda: self.print_test(medium), self._tested)

    def _tested(self, result, error):
        self.test.setEnabled(True)
        self.status(tr(str(error)) if error is not None else tr("Ink test printed."))
