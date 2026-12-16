# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The Media tab: the ink settings of every medium, and the ink test to find them."""
import os
from dataclasses import replace

import numpy as np
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout,
                               QInputDialog, QLabel, QPushButton, QVBoxLayout, QWidget)

from .. import chart, ink, media, rip
from .i18n import tr

INTENSITIES = (1, 2, 3, 4, 5)
SPINS = (("black", "Colour under black:"), ("k", "Black ink (K):"), ("c", "Cyan ink (C):"),
         ("m", "Magenta ink (M):"), ("y", "Yellow ink (Y):"), ("limit", "Most drops a pixel:"))
COLOURS = (("Black", (0, 0, 0)), ("Dark grey", (64, 64, 64)), ("Dark red", (85, 5, 5)),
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


class MediaPage(QWidget):
    """status(text) shows a message; run(fn, done) runs fn beside the window; update_queue(media)
    puts the names in the print dialog; print_test(medium) prints the ink test."""

    def __init__(self, status, run, confirm, update_queue=None, print_test=None, ask_name=None, file=None):
        super().__init__()
        self.status, self.run, self.confirm = status, run, confirm
        self.update_queue, self.print_test = update_queue, print_test
        self.ask_name = ask_name or self._ask_name
        self.file = file
        self.media, self.shown = [], media.STANDARD
        self.help = QLabel(tr(
            "A medium is a set of ink settings with a name. Pick it under Medium in the print dialog. "
            "1 is the ink MainTop gives, 0 is none. Print the ink test on the material, look up which "
            "number looks best in each row, and fill in those numbers here."))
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
            spin = self.spins[name] = QDoubleSpinBox()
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
        bottom = QHBoxLayout()
        bottom.addWidget(self.save)
        bottom.addWidget(self.test)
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
            self.status(str(e))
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
        own = medium != media.STANDARD
        self.settings.setEnabled(own)
        self.delete.setEnabled(own)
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
        self.save.setEnabled(medium != self.shown)
        self.drops.setText("\n".join(
            f"{tr(name)}: {after:.1f}" + (f"  ({tr('MainTop')} {before:.1f})" if f"{after:.1f}" != f"{before:.1f}" else "")
            for name, before, after in drops_per_pixel(medium)) or tr("There is no colour table for this Intensity."))

    # -- changing -----------------------------------------------------------
    def _write(self, new):
        """Write the list of media; False (and a message) if that fails."""
        try:
            media.save(new, self.file)
        except (media.MediaError, OSError) as e:
            self.status(str(e))
            return False
        self.media = list(new)
        return True

    def _save(self):
        medium = self.edited()
        if not self._write([medium if m == self.shown else m for m in self.media]):
            return False
        self._list(medium)
        self.status(tr("{} saved.").format(medium.name))
        return True

    def _picked(self, index):
        chosen = [media.STANDARD, *self.media][index]
        if self.edited() != self.shown and self.confirm(tr("Save the changes to {}?").format(self.shown.name)):
            if not self._save():
                self._list(self.shown)
                return
        self._list(chosen)

    def _ask_name(self):
        name, ok = QInputDialog.getText(self, tr("New medium"), tr(
            "Name of the medium (it starts with the settings you see now):"))
        return name.strip() if ok else None

    def _new(self):
        name = self.ask_name()
        if not name:
            return
        try:
            medium = replace(self.edited(), name=name)
            media.check([*self.media, medium])
        except media.MediaError as e:
            self.status(str(e))
            return
        if self._write([*self.media, medium]):
            self._list(medium)
            self._to_queue()

    def _delete(self):
        if not self.confirm(tr("Delete the medium {}?").format(self.shown.name)):
            return
        if self._write([m for m in self.media if m != self.shown]):
            self._list(media.STANDARD)
            self._to_queue()

    def _to_queue(self):
        if self.update_queue is None:
            self.status(tr("The list of media is saved."))
            return
        self.status(tr("Putting the list of media in the print dialog..."))
        known = list(self.media)
        self._queue_relay = self.run(lambda: self.update_queue(known), self._in_queue)

    def _in_queue(self, result, error):
        self.status(tr("The media are in the print dialog.") if error is None
                    else tr("Saved, but not in the print dialog yet: {}").format(tr(str(error))))

    # -- ink test -----------------------------------------------------------
    def _print_test(self):
        medium = self.edited()
        if not self.confirm(tr("This prints the ink test at Intensity {}: about 19 x 17 cm. Is the material "
                               "ready?").format(f"{medium.intensity:g}")):
            return
        self.test.setEnabled(False)
        self.status(tr("Printing the ink test..."))
        self._test_relay = self.run(lambda: self.print_test(medium), self._tested)

    def _tested(self, result, error):
        self.test.setEnabled(True)
        self.status(str(error) if error is not None else tr("Ink test printed."))
