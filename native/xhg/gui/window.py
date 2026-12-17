# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The calibration tool's window: the board's parameters by tab, and every answer raw."""
import threading
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QMainWindow, QMessageBox, QPushButton, QScrollArea, QSpinBox,
                               QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from .. import board, boardbackup
from .i18n import tr
from .media import MediaPage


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
    def __init__(self, read, run=run_in_thread, fields=None, print_origin_test=None, confirm=None,
                 backup_folder=None, choose_file=None, show_text=None, read_log=None, save_bidir=None,
                 print_bidir=None, update_queue=None, print_ink_test=None, media_file=None):
        super().__init__()
        self.read, self.run = read, run
        self.write_bidir, self.print_bidir = save_bidir, print_bidir
        self._bidir_choice = "HIGH"
        self.fields = board.FIELDS if fields is None else fields
        self.print_origin_test = print_origin_test
        self.confirm = confirm or self._ask
        self.backup_folder = backup_folder or boardbackup.folder()
        self.choose_file = choose_file or self._choose_backup
        self.show_text = show_text or (lambda title, text: QMessageBox.information(self, title, text))
        self.read_log = read_log
        self.blocks = {}
        self.setWindowTitle(tr("XP600 calibration (maintop-linux)"))
        self.button = QPushButton(tr("Read from printer"))
        self.button.clicked.connect(self.refresh)
        self.status = QLabel(tr("Not read yet."))
        self.save_backup = QPushButton(tr("Save backup"))
        self.save_backup.clicked.connect(self._save_backup)
        self.compare_backup = QPushButton(tr("Compare with backup..."))
        self.compare_backup.clicked.connect(self._compare_backup)
        self.save_log = QPushButton(tr("Save board log..."))
        self.save_log.setEnabled(read_log is not None)
        self.save_log.clicked.connect(self._save_log)
        self.tabs = QTabWidget()
        top = QHBoxLayout()
        top.addWidget(self.button)
        top.addWidget(self.status, 1)
        top.addWidget(self.save_backup)
        top.addWidget(self.compare_backup)
        top.addWidget(self.save_log)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.addLayout(top)
        layout.addWidget(self.tabs)
        self.setCentralWidget(body)
        self._relay = self._print_relay = self._bidir_relay = None
        self._prints = 0                        # that are going on
        self.media = MediaPage(self.status.setText, run, self.confirm, update_queue, print_ink_test,
                               file=media_file, run_print=self._run_print)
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
            extras = ([self._origin_box()] if group == "Print setup"
                      else [self._bidir_box()] if group == "Alignment" else [])
            if group in board.PANEL:
                note = QLabel(tr(board.PANEL[group]))
                note.setWordWrap(True)
                extras.append(note)
            self.tabs.addTab(self._group_tab(rows, extras), tr(group))
        self.tabs.addTab(self.media, tr("Media"))          # the same page every time: it may have edits
        self.tabs.setCurrentIndex(max(current, 0))

    def _run_print(self, fn, done):
        self._prints += 1

        def finished(result, error):
            self._prints -= 1
            done(result, error)
        return self.run(fn, finished)

    def closeEvent(self, event):
        if self._prints and not self.confirm(tr("A print is still going on, and closing this window can stop "
                                                "it halfway. Close anyway?")):
            event.ignore()
        elif self.media.may_leave():
            event.accept()
        else:
            event.ignore()

    def _group_tab(self, rows, extras=()):
        if not rows and not extras:
            return QLabel(tr("Nothing here yet."))
        page = QWidget()
        outer = QVBoxLayout(page)
        form = QFormLayout()
        outer.addLayout(form)
        for extra in extras:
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

    # -- backups ------------------------------------------------------------
    def _save_backup(self):
        if not self.blocks:
            self.status.setText(tr("Read the printer first."))
            return
        path = boardbackup.save(self.blocks, self.backup_folder)
        self.status.setText(tr("Backup saved: {}").format(path))

    def _choose_backup(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Compare with backup..."), str(self.backup_folder),
                                              "JSON (*.json)")
        return path or None

    def _compare_backup(self):
        if not self.blocks:
            self.status.setText(tr("Read the printer first."))
            return
        path = self.choose_file()
        if not path:
            return
        found = boardbackup.differences(boardbackup.load(path), self.blocks, self.fields)
        text = "\n".join(f"{label} {old} -> {new}" for label, old, new in found) or tr("No differences.")
        self.show_text(tr("Compare with backup..."), text)

    def _save_log(self):
        self.save_log.setEnabled(False)
        self.status.setText(tr("Reading the board's log..."))
        self._log_relay = self.run(self.read_log, self._log_read)

    def _log_read(self, text, error):
        self.save_log.setEnabled(True)
        if error is not None:
            self.status.setText(str(error))
            return
        folder = Path(self.backup_folder)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"log-{datetime.now():%Y%m%d-%H%M%S}.txt"
        path.write_text(text)
        self.status.setText(tr("Board log saved: {}").format(path))

    # -- origin -------------------------------------------------------------
    def _origin_box(self):
        box = QGroupBox(tr("Origin"))
        layout = QVBoxLayout(box)
        self.origin_help = QLabel(tr(
            "The origin test is an L of 100 x 50 mm whose corner is the page origin: the top left corner "
            "of every page you print. Measure it on the paper to see where your prints land."))
        self.origin_help.setWordWrap(True)
        self.origin_print = QPushButton(tr("Print origin test..."))
        self.origin_print.setEnabled(self.print_origin_test is not None)
        self.origin_print.clicked.connect(self._print_origin)
        layout.addWidget(self.origin_help)
        layout.addWidget(self.origin_print)
        return box

    def _ask(self, text):
        return QMessageBox.question(self, self.windowTitle(), text) == QMessageBox.StandardButton.Yes

    def _print_origin(self):
        if not self.confirm(tr("This prints the origin test: 120 x 70 mm, a little black ink. "
                               "Is the paper ready?")):
            return
        self.origin_print.setEnabled(False)
        self.status.setText(tr("Printing the origin test..."))
        self._print_relay = self._run_print(self.print_origin_test, self._printed)

    def _printed(self, result, error):
        self.origin_print.setEnabled(True)
        self.status.setText(str(error) if error is not None else tr("Origin test printed."))

    # -- BI-DIR -------------------------------------------------------------
    def _bidir_box(self):
        box = QGroupBox("BI-DIR")
        layout = QVBoxLayout(box)
        self.bidir_help = QLabel(tr(
            "Print the pattern and find the number under the lines that line up best. Type that number "
            "in ADJUST and press Save; a backup of all parameters is made first, and the printer's panel "
            "must show IDLE. Then print the pattern again: the best lines should now be at 0."))
        self.bidir_help.setWordWrap(True)
        self.bidir_speed = QComboBox()
        self.bidir_speed.addItems(list(board.BIDIR_SPEEDS))
        self.bidir_speed.setCurrentText(self._bidir_choice)
        self.bidir_current = QLabel()
        self.bidir_adjust = QSpinBox()
        self.bidir_adjust.setRange(-20, 20)
        self.bidir_save = QPushButton(tr("Save"))
        self.bidir_save.setEnabled(self.write_bidir is not None)
        self.bidir_save.clicked.connect(self._save_bidir)
        self.bidir_print = QPushButton(tr("Print BI-DIR pattern..."))
        self.bidir_print.setEnabled(self.print_bidir is not None)
        self.bidir_print.clicked.connect(self._print_bidir)
        row = QHBoxLayout()
        row.addWidget(QLabel("SPEED:"))
        row.addWidget(self.bidir_speed)
        row.addWidget(self.bidir_current)
        row.addWidget(QLabel("ADJUST:"))
        row.addWidget(self.bidir_adjust)
        row.addWidget(self.bidir_save)
        row.addStretch(1)
        layout.addWidget(self.bidir_help)
        layout.addLayout(row)
        layout.addWidget(self.bidir_print)
        self.bidir_speed.currentTextChanged.connect(self._show_bidir)
        self._show_bidir()
        return box

    def _bidir_value(self, speed, blocks=None):
        return board.field(board.BIDIR_FIELDS[speed]).value(self.blocks if blocks is None else blocks)

    def _show_bidir(self):
        self._bidir_choice = self.bidir_speed.currentText()
        value = self._bidir_value(self._bidir_choice)
        self.bidir_current.setText(tr("now {}").format("?" if value is None else value))

    def _save_bidir(self):
        speed = self.bidir_speed.currentText()
        current = self._bidir_value(speed)
        if current is None:
            self.status.setText(tr("Read the printer first."))
            return
        adjust = self.bidir_adjust.value()
        if adjust == 0:
            self.status.setText(tr("Nothing to change."))
            return
        new = current + adjust
        if not self.confirm(tr("BI-DIR {} goes from {} to {}. A backup of all parameters is saved first, "
                               "and the printer's panel must show IDLE. Save?").format(speed, current, new)):
            return
        boardbackup.save(self.blocks, self.backup_folder)
        self.bidir_save.setEnabled(False)
        self.status.setText(tr("Saving BI-DIR..."))
        self._bidir_relay = self.run(lambda: self.write_bidir(speed, new),
                                     lambda blocks, error: self._bidir_saved(speed, new, blocks, error))

    def _bidir_saved(self, speed, new, blocks, error):
        if error is not None:
            self.bidir_save.setEnabled(True)
            self.status.setText(tr(str(error)))
            return
        self.show_blocks(blocks)
        value = self._bidir_value(speed)
        self.status.setText(tr("BI-DIR {} saved: {}.").format(speed, value) if value == new
                            else tr("The board still reports {}.").format(value))

    def _print_bidir(self):
        if not self.confirm(tr("This prints the BI-DIR pattern at speed HIGH: about 24 x 5 cm, a little ink. "
                               "Is the paper ready?")):
            return
        self.bidir_print.setEnabled(False)
        self.status.setText(tr("Printing the BI-DIR pattern..."))
        self._bidir_print_relay = self._run_print(self.print_bidir, self._bidir_printed)

    def _bidir_printed(self, result, error):
        self.bidir_print.setEnabled(True)
        self.status.setText(str(error) if error is not None else tr("BI-DIR pattern printed."))

    def _info_tab(self, blocks):
        rows = [(sub, offset, value) for sub, payload in sorted(blocks.items())
                for offset, value in board.words(payload)]
        table = QTableWidget(len(rows), 4)
        table.setHorizontalHeaderLabels([tr("Query"), tr("Offset"), "hex", tr("Value")])
        for i, (sub, offset, value) in enumerate(rows):
            for j, text in enumerate((f"{sub:#04x}", str(offset), f"{value:04x}", str(value))):
                table.setItem(i, j, QTableWidgetItem(text))
        table.verticalHeader().setVisible(False)
        page = QWidget()
        layout = QVBoxLayout(page)
        self.firmware = QLabel(tr("Firmware: {}").format(board.firmware(blocks) or "?"))
        layout.addWidget(self.firmware)
        layout.addWidget(table)
        return page
