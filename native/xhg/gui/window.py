# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The calibration tool's window: the board's parameters by tab, and every answer raw."""
import threading

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QMainWindow, QMessageBox, QPushButton, QScrollArea, QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from .. import board
from .i18n import tr


class _Relay(QObject):
    done = Signal(object, object)       # result, error


def run_in_thread(fn, done):
    """Run fn in a thread; done(result, error) is called in the window's thread."""
    relay = _Relay()
    relay.done.connect(done)

    def work():
        try:
            result = fn()
        except Exception as e:          # shown in the window, not lost in the thread
            relay.done.emit(None, e)
        else:
            relay.done.emit(result, None)
    threading.Thread(target=work, daemon=True).start()
    return relay


class MainWindow(QMainWindow):
    def __init__(self, read, run=run_in_thread, fields=None, print_origin_test=None, confirm=None):
        super().__init__()
        self.read, self.run = read, run
        self.fields = board.FIELDS if fields is None else fields
        self.print_origin_test = print_origin_test
        self.confirm = confirm or self._ask
        self.blocks = {}
        self._left_mm = 0.0
        self.setWindowTitle(tr("XP600 calibration (maintop-linux)"))
        self.button = QPushButton(tr("Read from printer"))
        self.button.clicked.connect(self.refresh)
        self.status = QLabel(tr("Not read yet."))
        self.tabs = QTabWidget()
        top = QHBoxLayout()
        top.addWidget(self.button)
        top.addWidget(self.status, 1)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.addLayout(top)
        layout.addWidget(self.tabs)
        self.setCentralWidget(body)
        self._relay = self._print_relay = None
        self.show_blocks({})

    def refresh(self):
        self.button.setEnabled(False)
        self.status.setText(tr("Reading..."))
        self._relay = self.run(self.read, self._read_done)

    def _read_done(self, blocks, error):
        self.button.setEnabled(True)
        if error is not None:
            self.status.setText(str(error))
            return
        self.status.setText(tr("Read from the printer."))
        self.show_blocks(blocks)

    def show_blocks(self, blocks):
        self.blocks = blocks
        current = self.tabs.currentIndex()
        self.tabs.clear()
        self.tabs.addTab(self._info_tab(blocks), tr("Info"))
        for group, rows in board.by_group(blocks, self.fields).items():
            extra = self._origin_box() if group == "Print setup" else None
            self.tabs.addTab(self._group_tab(rows, extra), tr(group))
        self.tabs.setCurrentIndex(max(current, 0))

    def _group_tab(self, rows, extra=None):
        if not rows and extra is None:
            return QLabel(tr("Nothing here yet."))
        page = QWidget()
        outer = QVBoxLayout(page)
        form = QFormLayout()
        outer.addLayout(form)
        if extra is not None:
            outer.addWidget(extra)
        outer.addStretch(1)
        for field, value in rows:
            text = ("" if value is None else value if isinstance(value, str)
                    else f"{value:.1f}" if isinstance(value, float) else str(value))
            edit = QLineEdit(f"{text} {field.unit}".strip() if text else "")
            edit.setReadOnly(True)
            form.addRow(field.label, edit)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        return scroll

    # -- origin -------------------------------------------------------------
    def _origin_box(self):
        box = QGroupBox(tr("Origin"))
        form = QFormLayout(box)
        self.origin_print = QPushButton(tr("Print origin test..."))
        self.origin_print.setEnabled(self.print_origin_test is not None)
        self.origin_print.clicked.connect(self._print_origin)
        self.origin_left = QDoubleSpinBox()
        self.origin_left.setRange(-500, 500)
        self.origin_left.setDecimals(1)
        self.origin_left.setSingleStep(0.5)
        self.origin_left.setSuffix(" mm")
        self.origin_left.setValue(self._left_mm)
        self.origin_left.valueChanged.connect(self._origin_changed)
        self.origin_advice = QLabel()
        self.origin_advice.setWordWrap(True)
        form.addRow(self.origin_print)
        form.addRow(tr("Move the print to the left by (negative = right):"), self.origin_left)
        form.addRow(self.origin_advice)
        self._origin_changed(self._left_mm)
        return box

    def _origin_changed(self, value):
        self._left_mm = value
        current = board.origin_mm(self.blocks)
        if current is None:
            self.origin_advice.setText(tr("Read the printer first."))
            return
        self.origin_advice.setText(tr(
            "PRT ORIGIN is now {current:.1f} mm. Set PRT. ORIGIN POS. on the printer's panel to {new} mm: "
            "in standby press the left or right key until it shows that value, then the confirm key. "
            "Then read the printer again.").format(current=current, new=board.panel_origin(current, value)))

    def _ask(self, text):
        return QMessageBox.question(self, tr("Origin test"), text) == QMessageBox.StandardButton.Yes

    def _print_origin(self):
        if not self.confirm(tr("This prints the origin test: 120 x 70 mm, a little black ink. "
                               "Is the paper ready?")):
            return
        self.origin_print.setEnabled(False)
        self.status.setText(tr("Printing the origin test..."))
        self._print_relay = self.run(self.print_origin_test, self._printed)

    def _printed(self, result, error):
        self.origin_print.setEnabled(True)
        self.status.setText(str(error) if error is not None else tr("Origin test printed."))

    def _info_tab(self, blocks):
        rows = [(sub, offset, value) for sub, payload in sorted(blocks.items())
                for offset, value in board.words(payload)]
        table = QTableWidget(len(rows), 4)
        table.setHorizontalHeaderLabels([tr("Query"), tr("Offset"), "hex", tr("Value")])
        for i, (sub, offset, value) in enumerate(rows):
            for j, text in enumerate((f"{sub:#04x}", str(offset), f"{value:04x}", str(value))):
                table.setItem(i, j, QTableWidgetItem(text))
        table.verticalHeader().setVisible(False)
        return table
