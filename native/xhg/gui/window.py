# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The calibration tool's window: the board's parameters by tab, and every answer raw."""
import threading

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPushButton,
                               QScrollArea, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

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
    def __init__(self, read, run=run_in_thread, fields=None):
        super().__init__()
        self.read, self.run = read, run
        self.fields = board.FIELDS if fields is None else fields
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
        self._relay = None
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
        current = self.tabs.currentIndex()
        self.tabs.clear()
        self.tabs.addTab(self._info_tab(blocks), tr("Info"))
        for group, rows in board.by_group(blocks, self.fields).items():
            self.tabs.addTab(self._group_tab(rows), tr(group))
        self.tabs.setCurrentIndex(max(current, 0))

    def _group_tab(self, rows):
        if not rows:
            return QLabel(tr("Nothing here yet."))
        page = QWidget()
        form = QFormLayout(page)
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
