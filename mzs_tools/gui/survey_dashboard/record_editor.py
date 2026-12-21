# -----------------------------------------------------------------------------
# Copyright (C) 2018-2026, CNR-IGAG LabGIS <labgis@igag.cnr.it>
# Copyright (C) 2027, F. Pennica, G. Cosentino
# This file is part of MzS Tools.
#
# MzS Tools is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# MzS Tools is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with MzS Tools.  If not, see <https://www.gnu.org/licenses/>.
# -----------------------------------------------------------------------------

"""Form widget generated from a TableSpec, used to view and edit a single record."""

import shutil
from pathlib import Path

from qgis.gui import QgsDateTimeEdit
from qgis.PyQt.QtCore import QCoreApplication, QDate, QDateTime, QTime, QUrl, pyqtSignal
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QSizePolicy,
    QStackedWidget,
    QStyle,
    QToolButton,
    QWidget,
)

from ...core.mzs_project_manager import MzSProjectManager
from ...plugin_utils.misc import project_file_path
from .log_model import LITHOLOGY_PARAM_TYPES, parse_float
from .repository import SurveyRepository
from .schema import DATE_DISPLAY_FORMAT, DATE_STORAGE_FORMAT, ID_PLACEHOLDER, FieldSpec, TableSpec

HARD_STYLE = "border: 1px solid red; border-radius: 3px;"
SOFT_STYLE = "border: 1px solid orange; border-radius: 3px;"

DOCUMENTS_DIR = ("Allegati", "Documenti")
STORED_DOCUMENTS_DIR = "./Allegati/Documenti"

PARAM_TYPE_FIELDS = ("tipo_parpu", "tipo_parln")


def _to_text(value) -> str:
    """Text shown in a line edit for a stored value."""
    return "" if value is None else str(value)


class RecordEditor(QWidget):
    """Edit form for one record of a table described by a TableSpec."""

    changed = pyqtSignal()

    def __init__(self, spec: TableSpec, repo: SurveyRepository, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._spec = spec
        self._repo = repo
        self._kind = kind

        self._widgets: dict[str, QWidget] = {}
        # widgets that carry the issue style (differs from the form widget for composite fields)
        self._targets: dict[str, list[QWidget]] = {}
        self._base_tooltips: dict[str, str] = {}
        self._file_edits: dict[str, QLineEdit] = {}
        self._valore_stack: QStackedWidget | None = None
        self._valore_line: QLineEdit | None = None
        self._valore_combo: QComboBox | None = None
        # attached files to delete from disk once the record is saved
        self._files_to_delete: set[Path] = set()

        self._record: dict | None = None
        self._parent_record: dict | None = None
        self._is_new = False
        self._loading = False
        self._dirty = False
        self._parse_errors: dict[str, str] = {}
        self._prefilled_top: str | None = None

        self._type_field = next((n for n in PARAM_TYPE_FIELDS if any(f.name == n for f in spec.fields)), None)

        self._form = QFormLayout(self)
        self._form.setContentsMargins(0, 0, 0, 0)
        for field in spec.fields:
            widget = self._create_widget(field)
            self._widgets[field.name] = widget
            self._targets.setdefault(field.name, [widget])
            self._base_tooltips[field.name] = ""
            # wrapping labels: long (translated) labels must not force the minimum width of the dock
            label = QLabel(field.label)
            label.setWordWrap(True)
            label.setToolTip(field.label)
            self._form.addRow(label, widget)

    # ------------------------------------------------------------------ public API

    def load(self, record: dict | None, parent_record: dict | None, is_new: bool, has_children: bool) -> None:
        """Fill the form from a record (or an empty draft when is_new) and reset the dirty flag."""
        self._loading = True
        try:
            self._record = record
            self._parent_record = parent_record
            self._is_new = is_new
            self._prefilled_top = None
            self._files_to_delete = set()
            self._parse_errors = {}
            self._populate_param_types()
            for field in self._spec.fields:
                self._set_field(field, self._initial_value(field))
            self._update_valore_page()
            self._apply_locks(has_children and not is_new)
            self._clear_issues()
        finally:
            self._loading = False
        self._dirty = False

    def values(self) -> tuple[dict, dict[str, str]]:
        """Return (values by field name, parse errors by field name).

        Readonly fields are omitted, except the parent foreign key of a new record.
        """
        values: dict = {}
        errors: dict[str, str] = {}
        for field in self._spec.fields:
            name = field.name
            kind = field.kind
            if kind == "readonly":
                if self._is_new and name == self._spec.parent_fk:
                    values[name] = self._parent_id()
                continue
            widget = self._widgets[name]
            if kind == "text":
                values[name] = widget.text().strip() or None  # type: ignore[attr-defined]
            elif kind == "multiline":
                values[name] = widget.toPlainText().strip() or None  # type: ignore[attr-defined]
            elif kind == "real":
                text = widget.text().strip()  # type: ignore[attr-defined]
                if not text:
                    values[name] = None
                else:
                    number = parse_float(text)
                    if number is None:
                        errors[name] = self.tr("Invalid number")
                    else:
                        values[name] = number
            elif kind == "int":
                text = widget.text().strip()  # type: ignore[attr-defined]
                if not text:
                    values[name] = None
                else:
                    try:
                        values[name] = int(text)
                    except ValueError:
                        errors[name] = self.tr("Invalid integer")
            elif kind == "date":
                values[name] = None if widget.isNull() else widget.dateTime().toString(DATE_STORAGE_FORMAT)  # type: ignore[attr-defined]
            elif kind == "lookup":
                values[name] = widget.currentData()  # type: ignore[attr-defined]
            elif kind == "file":
                values[name] = self._file_edits[name].text().strip() or None
            elif kind == "valore":
                if self._valore_stack.currentIndex() == 1:  # type: ignore[union-attr]
                    values[name] = self._valore_combo.currentData()  # type: ignore[union-attr]
                else:
                    values[name] = self._valore_line.text().strip() or None  # type: ignore[union-attr]
        self._parse_errors = errors
        return values, errors

    def set_values(self, values: dict) -> None:
        """Set field values programmatically (the form becomes dirty)."""
        fields = {f.name: f for f in self._spec.fields}
        for name, value in values.items():
            field = fields.get(name)
            if field is not None:
                self._set_field(field, value)

    def show_issues(self, hard: dict, soft: dict) -> None:
        """Highlight fields with hard errors (red) or soft warnings (orange); parse errors count as hard."""
        hard_messages = {name: [str(m) for m in msgs] for name, msgs in hard.items()}
        for name, message in self._parse_errors.items():
            hard_messages.setdefault(name, []).append(message)
        self._clear_issues()
        for name in self._widgets:
            hard_list = hard_messages.get(name, [])
            soft_list = [str(m) for m in soft.get(name, [])]
            if not hard_list and not soft_list:
                continue
            style = HARD_STYLE if hard_list else SOFT_STYLE
            tooltip = "\n".join(hard_list + soft_list)
            for target in self._targets[name]:
                target.setStyleSheet(style)
                target.setToolTip(tooltip)

    def is_dirty(self) -> bool:
        return self._dirty

    def files_to_delete(self) -> list[Path]:
        """Attached files whose deletion was requested, still to delete after a successful save.

        Files linked again by a file field of the form are excluded.
        """
        linked = {self._repo.resolve_file(edit.text()) for edit in self._file_edits.values()}
        return sorted(path for path in self._files_to_delete if path not in linked)

    # ------------------------------------------------------------------ widget creation

    def _create_widget(self, field: FieldSpec) -> QWidget:
        name = field.name
        kind = field.kind
        if kind == "text":
            edit = QLineEdit()
            edit.textChanged.connect(lambda *_a, n=name: self._on_edited(n))
            return edit
        if kind == "multiline":
            plain = QPlainTextEdit()
            # the notes take the spare height of the form
            plain.setMinimumHeight(70)
            plain.textChanged.connect(lambda n=name: self._on_edited(n))
            return plain
        if kind in ("real", "int"):
            edit = QLineEdit()
            edit.textChanged.connect(lambda *_a, n=name: self._on_edited(n))
            return edit
        if kind == "date":
            date_edit = QgsDateTimeEdit()
            date_edit.setAllowNull(True)
            date_edit.setDisplayFormat(DATE_DISPLAY_FORMAT)
            date_edit.setCalendarPopup(True)
            date_edit.dateTimeChanged.connect(lambda *_a, n=name: self._on_edited(n))
            return date_edit
        if kind == "lookup":
            return self._create_lookup(field)
        if kind == "file":
            return self._create_file_widget(name)
        if kind == "valore":
            return self._create_valore_widget(name)
        # readonly
        edit = QLineEdit()
        edit.setReadOnly(True)
        return edit

    def _create_lookup(self, field: FieldSpec) -> QComboBox:
        name = field.name
        combo = QComboBox()
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(10)
        if field.lookup:
            self._fill_combo(combo, self._repo.lookup(field.lookup))
        if name == "classe_ind":
            combo.currentIndexChanged.connect(lambda *_a: self._on_classe_changed())
        elif name in PARAM_TYPE_FIELDS:
            combo.currentIndexChanged.connect(lambda *_a: self._on_type_changed())
        combo.currentIndexChanged.connect(lambda *_a, n=name: self._on_edited(n))
        return combo

    def _create_file_widget(self, name: str) -> QWidget:
        container = QWidget()
        # a plain QWidget expands vertically by default: keep it as tall as its line edit
        container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        edit = QLineEdit()
        edit.setReadOnly(True)
        layout.addWidget(edit, 1)

        style = self.style()
        choose = QToolButton()
        choose.setText("…")
        choose.setToolTip(self.tr("Choose file"))
        choose.clicked.connect(lambda *_a, n=name: self._choose_file(n))
        open_button = QToolButton()
        open_button.setIcon(style.standardIcon(QStyle.StandardPixmap.SP_FileIcon))
        open_button.setToolTip(self.tr("Open file"))
        open_button.clicked.connect(lambda *_a, n=name: self._open_file(n))
        clear = QToolButton()
        clear.setIcon(style.standardIcon(QStyle.StandardPixmap.SP_DialogCloseButton))
        clear.setToolTip(self.tr("Clear"))
        clear.clicked.connect(lambda *_a, n=name: self._clear_file(n))
        for button in (choose, open_button, clear):
            layout.addWidget(button)

        def refresh_buttons(text: str) -> None:
            open_button.setEnabled(bool(text))
            clear.setEnabled(bool(text))

        edit.textChanged.connect(refresh_buttons)
        edit.textChanged.connect(lambda *_a, n=name: self._on_edited(n))
        refresh_buttons("")

        self._file_edits[name] = edit
        self._targets[name] = [edit]
        return container

    def _create_valore_widget(self, name: str) -> QWidget:
        stack = QStackedWidget()
        # a QStackedWidget expands vertically by default: keep it as tall as a line edit/combo box
        stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        line = QLineEdit()
        combo = QComboBox()
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(10)
        self._fill_combo(combo, self._repo.lookup("vw_tipo_gt"))
        stack.addWidget(line)
        stack.addWidget(combo)
        line.textChanged.connect(lambda *_a, n=name: self._on_edited(n))
        combo.currentIndexChanged.connect(lambda *_a, n=name: self._on_edited(n))
        self._valore_stack = stack
        self._valore_line = line
        self._valore_combo = combo
        self._targets[name] = [line, combo]
        return stack

    # ------------------------------------------------------------------ combo helpers

    @staticmethod
    def _fill_combo(combo: QComboBox, options) -> None:
        """Replace the items with an empty item followed by (data, text) options."""
        combo.blockSignals(True)
        try:
            combo.clear()
            combo.addItem("", None)
            for data, text in options:
                combo.addItem(str(text), data)
        finally:
            combo.blockSignals(False)

    @staticmethod
    def _set_combo(combo: QComboBox, value, add_missing: bool = True) -> None:
        """Select the item with the given data; a missing value is appended as '<value> (?)' when add_missing."""
        if value is None or value == "":
            combo.setCurrentIndex(0)
            return
        for index in range(combo.count()):
            data = combo.itemData(index)
            if data is not None and str(data) == str(value):
                combo.setCurrentIndex(index)
                return
        if not add_missing:
            combo.setCurrentIndex(0)
            return
        combo.addItem(f"{value} (?)", value)
        combo.setCurrentIndex(combo.count() - 1)

    def _populate_tipo_ind(self) -> None:
        combo = self._widgets.get("tipo_ind")
        if combo is None:
            return
        classe_widget = self._widgets.get("classe_ind")
        classe = classe_widget.currentData() if classe_widget is not None else None  # type: ignore[attr-defined]
        self._fill_combo(combo, self._repo.tipo_ind_options(self._kind, classe))  # type: ignore[arg-type]

    def _populate_param_types(self) -> None:
        if self._type_field is None:
            return
        tipo_ind = self._parent_record.get("tipo_ind") if self._parent_record else None
        options = self._repo.param_type_options(self._kind, tipo_ind)
        self._fill_combo(
            self._widgets[self._type_field],  # type: ignore[arg-type]
            [(code, f"{description} [{unit}]" if unit else description) for code, description, unit in options],
        )

    def _is_lithology(self) -> bool:
        if self._type_field is None:
            return False
        return self._widgets[self._type_field].currentData() in LITHOLOGY_PARAM_TYPES  # type: ignore[attr-defined]

    def _update_valore_page(self) -> None:
        if self._valore_stack is not None:
            self._valore_stack.setCurrentIndex(1 if self._is_lithology() else 0)

    # ------------------------------------------------------------------ value setting

    def _initial_value(self, field: FieldSpec):
        record = self._record or {}
        if field.kind == "readonly":
            if field.name == self._spec.id_field and self._is_new:
                return ID_PLACEHOLDER
            if field.name == self._spec.parent_fk and record.get(field.name) is None:
                return self._parent_id()
        return record.get(field.name)

    def _parent_id(self):
        if self._parent_record is None or self._spec.parent_fk is None:
            return None
        return self._parent_record.get(self._spec.parent_fk)

    def _set_field(self, field: FieldSpec, value) -> None:
        name = field.name
        widget = self._widgets[name]
        kind = field.kind
        if kind in ("text", "real", "readonly"):
            widget.setText(_to_text(value))  # type: ignore[attr-defined]
        elif kind == "int":
            if isinstance(value, float) and value.is_integer():
                value = int(value)
            widget.setText(_to_text(value))  # type: ignore[attr-defined]
        elif kind == "multiline":
            widget.setPlainText(_to_text(value))  # type: ignore[attr-defined]
        elif kind == "date":
            self._set_date(widget, value)
        elif kind == "lookup":
            if name == "tipo_ind":
                self._populate_tipo_ind()
            self._set_combo(widget, value)  # type: ignore[arg-type]
        elif kind == "file":
            self._file_edits[name].setText(_to_text(value))
        elif kind == "valore":
            self._valore_line.setText(_to_text(value))  # type: ignore[union-attr]
            self._set_combo(self._valore_combo, value, add_missing=self._is_lithology())  # type: ignore[arg-type]

    @staticmethod
    def _set_date(widget: QWidget, value) -> None:
        if value is None or value == "":
            widget.clear()  # type: ignore[attr-defined]
            return
        text = str(value)
        date_time = QDateTime.fromString(text, DATE_STORAGE_FORMAT)
        if not date_time.isValid():
            date = QDate.fromString(text[:10], "yyyy-MM-dd")
            if not date.isValid():
                widget.clear()  # type: ignore[attr-defined]
                return
            date_time = QDateTime(date, QTime(0, 0))
        widget.setDateTime(date_time)  # type: ignore[attr-defined]

    # ------------------------------------------------------------------ behaviours

    def _on_edited(self, name: str) -> None:
        if self._loading:
            return
        self._dirty = True
        self._parse_errors.pop(name, None)
        self._clear_issue(name)
        self.changed.emit()

    def _on_classe_changed(self) -> None:
        if self._loading:
            return
        combo = self._widgets.get("tipo_ind")
        if combo is None:
            return
        previous = combo.currentData()  # type: ignore[attr-defined]
        self._populate_tipo_ind()
        self._set_combo(combo, previous, add_missing=False)  # type: ignore[arg-type]

    def _on_type_changed(self) -> None:
        self._update_valore_page()
        if not self._loading:
            self._prefill_prof_top()

    def _prefill_prof_top(self) -> None:
        """New parametro: start from the deepest prof_bot of the siblings with the same type."""
        top_edit = self._widgets.get("prof_top")
        if not self._is_new or top_edit is None or self._type_field is None or self._parent_record is None:
            return
        current = top_edit.text().strip()  # type: ignore[attr-defined]
        if current and current != self._prefilled_top:
            return
        param_type = self._widgets[self._type_field].currentData()  # type: ignore[attr-defined]
        if param_type is None:
            return
        siblings = self._repo.list_children(self._spec.table, self._parent_id())
        bottoms = [parse_float(row.get("prof_bot")) for row in siblings if row.get(self._type_field) == param_type]
        bottoms = [b for b in bottoms if b is not None]
        text = _to_text(max(bottoms)) if bottoms else ""
        self._prefilled_top = text or None
        top_edit.setText(text)  # type: ignore[attr-defined]

    def _apply_locks(self, locked: bool) -> None:
        if self._spec.table.startswith("indagini_"):
            names = ("classe_ind", "tipo_ind")
        elif self._spec.table == "parametri_puntuali":
            names = ("tipo_parpu",)
        else:
            names = ()
        tooltip = self.tr(
            "Cannot change the type of a record that has child records: the ID would change and orphan them"
        )
        for name in names:
            widget = self._widgets.get(name)
            if widget is None:
                continue
            widget.setEnabled(not locked)
            self._base_tooltips[name] = tooltip if locked else ""
            widget.setToolTip(self._base_tooltips[name])

    # ------------------------------------------------------------------ issues

    def _clear_issue(self, name: str) -> None:
        for target in self._targets[name]:
            target.setStyleSheet("")
            target.setToolTip(self._base_tooltips.get(name, "") if target is self._widgets[name] else "")

    def _clear_issues(self) -> None:
        for name in self._widgets:
            self._clear_issue(name)

    # ------------------------------------------------------------------ files

    def _project_path(self) -> Path | None:
        return MzSProjectManager.instance().project_path

    def _clear_file(self, name: str) -> None:
        """Remove the link to the attached file, asking whether the file itself must be deleted too."""
        edit = self._file_edits[name]
        value = edit.text().strip()
        path = self._repo.resolve_file(value)
        if path is None or not path.is_file():
            edit.clear()
            return
        pkuid = None if self._is_new or self._record is None else self._record.get("pkuid")
        exclude = set() if pkuid is None else {(self._spec.table, pkuid)}
        n_other = self._repo.count_file_references(value, exclude)
        if n_other:
            QMessageBox.information(
                self,
                self.tr("Remove attachment"),
                self.tr("The file '{}' is also linked by {} other records: only the link is removed.").format(
                    value, n_other
                ),
            )
            edit.clear()
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(self.tr("Remove attachment"))
        box.setText(self.tr("Remove the link to '{}' from the record, or also delete the file?").format(value))
        box.setInformativeText(self.tr("The file is deleted from the project folder when the record is saved."))
        link_button = box.addButton(self.tr("Remove link only"), QMessageBox.ButtonRole.AcceptRole)
        delete_button = box.addButton(self.tr("Delete file"), QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(link_button)
        box.exec()
        clicked = box.clickedButton()
        if clicked is delete_button:
            self._files_to_delete.add(path)
        elif clicked is not link_button:
            return
        edit.clear()

    def _open_file(self, name: str) -> None:
        project_path = self._project_path()
        value = self._file_edits[name].text().strip()
        if project_path is None or not value:
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(project_file_path(project_path, value))))

    def _choose_file(self, name: str) -> None:
        project_path = self._project_path()
        if project_path is None:
            return
        documents_dir = project_path.joinpath(*DOCUMENTS_DIR)
        start_dir = documents_dir if documents_dir.exists() else project_path
        file_name, _filter = QFileDialog.getOpenFileName(self, self.tr("Select file"), str(start_dir))
        if not file_name:
            return
        source = Path(file_name)

        try:
            relative = source.resolve().relative_to(documents_dir.resolve())
            self._file_edits[name].setText(f"{STORED_DOCUMENTS_DIR}/{relative.as_posix()}")
            return
        except ValueError:
            pass

        prefix = self._file_prefix()
        target_name = f"{prefix}_{source.name}" if prefix else source.name
        target = documents_dir / target_name
        if target.exists():
            answer = QMessageBox.question(
                self,
                self.tr("File already exists"),
                self.tr("The file '{}' already exists in the project attachments. Overwrite it?").format(target_name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        try:
            documents_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        except (OSError, shutil.Error) as e:
            QMessageBox.critical(self, self.tr("Error"), self.tr("Unable to copy the file: {}").format(e))
            return
        self._file_edits[name].setText(f"{STORED_DOCUMENTS_DIR}/{target_name}")

    def _file_prefix(self) -> str | None:
        """ID prefix for copied files: the survey ID (id_indpu / id_indln)."""
        spec = self._spec
        if spec.table == "parametri_puntuali" or self._is_new:
            # parent survey (parametri) or parent site (new survey)
            source, key = (self._parent_record if self._is_new else self._record), spec.parent_fk
        else:
            source, key = self._record, spec.id_field
        value = (source or {}).get(key) if key else None
        return str(value) if value else None

    # ------------------------------------------------------------------ i18n

    def tr(self, message: str) -> str:
        return QCoreApplication.translate(self.__class__.__name__, message)
