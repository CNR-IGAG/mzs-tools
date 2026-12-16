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

"""Machinery shared by the import of the punctual and linear survey data.

A survey import reads a hierarchy of tables (siti -> indagini -> parametri [-> curve]) from an MDB, an SQLite
database or a set of CSV files, and writes it into the project database. Every site is written in a single
transaction (SAVEPOINT) with its descendants: a site that cannot be inserted is not imported at all, while a
descendant that cannot be inserted is skipped with its own descendants (nested SAVEPOINT), keeping the site and
the rest of its data.

``QgsTask.run()`` runs in a worker thread: it only uses its own database connections and plain Python data, never
iface, QgsProject or the project layers.
"""

import csv
import logging
import shutil
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PureWindowsPath

from qgis.core import QgsGeometry, QgsTask, QgsVectorLayer
from qgis.utils import spatialite_connect

from ..__about__ import DEBUG_MODE
from ..core.mzs_project_manager import MzSProjectManager
from ..plugin_utils.misc import retry_on_lock
from .access_db_connection import NOTE_SIZE, AccessDbConnection

ATTACHMENTS_REL_PATH = "./Allegati/Documenti/"

SAVEPOINT = "import_site"
CHILD_SAVEPOINT = "import_child"


def _is_lock_error(error: Exception) -> bool:
    """A database lock: the whole site is retried (retry_on_lock), the child is not skipped."""
    return isinstance(error, sqlite3.OperationalError) and "database is locked" in str(error)


@dataclass(frozen=True)
class TableSpec:
    """Description of one table of the survey hierarchy.

    Field names are the ones of the standard (MDB / CSV / SQLite) sources, and are also the named parameters of
    `insert_sql`. Child tables receive the stored ID of their parent in the `:parent_id` parameter.
    """

    name: str  # table name in the project DB, in SQLite sources and key of the CSV files
    mdb_name: str  # table name in MDB sources
    pkey: str  # source primary key field
    columns: tuple[str, ...]  # fields read from the sources (must include the pkey, parent_pkey and id_field)
    insert_sql: str
    id_field: str | None = None  # source ID field
    id_column: str | None = None  # ID column of the project DB, assigned by the DB triggers
    id_infix: str | None = None  # field holding the "type" part of the ID: parent ID + type + pkey
    parent_pkey: str | None = None  # field referencing the source pkey of the parent
    numeric: tuple[str, ...] = ()  # fields to normalize as numbers when read from CSV
    aliases: dict[str, str] = field(default_factory=dict)  # alternative lowercase CSV headers
    null_if_empty: tuple[str, ...] = ()  # sites only: fields where an empty string means NULL
    attachment: str | None = None  # field holding an attachment file name
    check_depths: bool = False  # amend inconsistent prof_top / prof_bot / spessore
    valore_appoggio: bool = False  # non numeric "valore" goes to "valore_appoggio"

    @property
    def required(self) -> tuple[str, ...]:
        return tuple(f for f in (self.parent_pkey, self.pkey, self.id_field) if f)

    @property
    def int_fields(self) -> tuple[str, ...]:
        return tuple(f for f in (self.parent_pkey, self.pkey) if f)


def normalize_decimal(text: str) -> str | None:
    """Return the canonical float representation of a number written with a decimal comma or point.

    "1,5" -> "1.5", "1.234,5" -> "1234.5", "1,234.5" -> "1234.5". Returns None if `text` is not a number.
    """
    s = text.strip().replace(" ", "")
    if "," in s and "." in s:
        # the last separator is the decimal one
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    else:
        s = s.replace(",", ".")
    try:
        return repr(float(s))
    except ValueError:
        return None


def _as_float(value) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(normalize_decimal(str(value)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _int_key(value) -> str:
    """Source primary keys are compared as strings: "1", 1 and "1.0" must be the same key."""
    try:
        return str(int(float(value)))
    except (TypeError, ValueError):
        return str(value)


def read_csv_table(spec: TableSpec, file_path, logger: logging.Logger) -> list[dict]:
    """Read the rows of a CSV file (UTF-8 with or without BOM, or cp1252; ; , or tab separated).

    Every row has all the fields of `spec.columns`: the columns missing from the file are empty. Numbers written
    with a decimal comma are normalized.
    """
    # utf-8-sig skips the BOM added by Excel; cp1252 is the encoding of legacy Windows exports.
    # The encoding is detected before parsing, so that the parsing warnings are logged once
    try:
        with open(file_path, encoding="utf-8-sig") as csvfile:
            for _line in csvfile:
                pass
        encoding, errors = "utf-8-sig", "strict"
    except UnicodeDecodeError:
        logger.debug(f"{file_path} is not encoded as UTF-8, reading it as cp1252")
        encoding, errors = "cp1252", "replace"
    return _read_csv_table(spec, file_path, encoding, errors, logger)


def _read_csv_table(spec: TableSpec, file_path, encoding: str, errors: str, logger: logging.Logger) -> list[dict]:
    lookup = {column.lower(): column for column in spec.columns}
    lookup.update(spec.aliases)
    with open(file_path, encoding=encoding, errors=errors, newline="") as csvfile:
        header_line = csvfile.readline()
        csvfile.seek(0)
        delimiter = max((";", ",", "\t"), key=header_line.count)
        reader = csv.reader(csvfile, delimiter=delimiter)

        header_map = {}
        for idx, name in enumerate(next(reader, [])):
            column = lookup.get(name.strip().lower())
            if column:
                header_map[column] = idx
        logger.debug(f"CSV field mapping for {spec.name}: {header_map}")

        missing = [f for f in spec.required if f not in header_map]
        if missing:
            raise ValueError(f"CSV file {file_path} is missing required fields: {missing}")
        optional_missing = [c for c in spec.columns if c not in header_map]
        if optional_missing:
            logger.warning(f"Columns not found in {Path(file_path).name}, left empty: {optional_missing}")

        rows = []
        for raw in reader:
            if not any(cell.strip() for cell in raw):
                continue
            row = dict.fromkeys(spec.columns, "")
            for column, idx in header_map.items():
                if idx < len(raw):
                    row[column] = raw[idx].strip()
            for column in spec.numeric:
                if row[column]:
                    normalized = normalize_decimal(row[column])
                    if normalized is None:
                        logger.warning(f"{spec.name}: '{row[column]}' in {column} is not a number")
                    else:
                        row[column] = normalized
            if not all(row[f] for f in spec.required):
                logger.warning(f"Skipping a row of {spec.name} with empty required fields {spec.required}")
                continue
            rows.append(row)
    return rows


def read_sqlite_table(connection: sqlite3.Connection, spec: TableSpec) -> list[dict]:
    """Read the rows of a table of an SQLite source (same dict format as AccessDbConnection.get_table_data)."""
    # identifiers come from the TableSpec constants
    cursor = connection.execute(f"SELECT {', '.join(spec.columns)} FROM {spec.name}")  # noqa: S608  # nosec B608
    try:
        rows = []
        for values in cursor:
            row = {}
            for column, value in zip(spec.columns, values, strict=True):
                if column in spec.numeric and column not in spec.int_fields:
                    row[column] = value
                else:
                    row[column] = "" if value is None else value
            rows.append(row)
        return rows
    finally:
        cursor.close()


def amend_depths(row: dict, label: str, logger: logging.Logger) -> None:
    """Fix the depth fields that would violate the DB constraints (negative thickness, top below bottom)."""
    top, bot, spessore = (_as_float(row.get(k)) for k in ("prof_top", "prof_bot", "spessore"))
    if top is not None and bot is not None and top > bot:
        logger.warning(f"prof_top > prof_bot in {label}, check prof values!")
        # one of prof_bot or prof_top is probably wrong, drop prof_bot to avoid further errors
        row["prof_bot"] = None
    if spessore is not None and spessore < 0:
        logger.warning(f"Negative spessore in {label}, check prof values!")
        row["spessore"] = None
        row["prof_bot"] = None


class SurveyImportTask(QgsTask):
    """Base class of the survey import tasks: subclasses define the tables of the hierarchy."""

    TASK_DESCRIPTION: str
    SHAPEFILE: str  # key of proj_paths
    CSV_GROUP: str  # key of csv_files
    SITE: TableSpec
    LEVELS: tuple[TableSpec, ...]  # children tables, each one child of the previous one (the first of the site)

    def __init__(
        self,
        proj_paths: dict,
        data_source: str,
        mdb_password: str | None = None,
        csv_files: dict | None = None,
        adapt_counters: bool = True,
        prj_manager: MzSProjectManager | None = None,
    ):
        super().__init__(self.TASK_DESCRIPTION, QgsTask.Flag.CanCancel)

        self.iterations = 0
        self.exception = None
        self.sites_imported = 0
        self.sites_failed = 0
        self.sites_skipped = 0
        self.children_failed = 0
        # children skipped while importing the current site (counted only if the site is imported)
        self._site_children_failed = 0

        # the logger is configured in the import data dialog module
        self.logger = logging.getLogger("mzs_tools.tasks.import_data")

        self.data_source = data_source
        self.mdb_password = mdb_password
        self.csv_files = csv_files

        # run() must not use the project manager: everything it needs is read here, in the main thread
        prj_manager = prj_manager if prj_manager is not None else MzSProjectManager.instance()
        self.db_path = Path(prj_manager.db_path)  # type: ignore[arg-type]
        self.project_path = Path(prj_manager.project_path)  # type: ignore[arg-type]

        self.proj_paths = proj_paths
        self.mdb_path = proj_paths["CdI_Tabelle.mdb"]["path"]
        self.sqlite_path = proj_paths["CdI_Tabelle.sqlite"]["path"]
        self.shapefile_path = proj_paths[self.SHAPEFILE]["path"]
        documents_path = proj_paths["Documenti"]["path"]
        self.documents_path = Path(documents_path) if documents_path else None

        # option to adapt the primary keys of the imported data to avoid conflicts with existing data
        self.adapt_counters = adapt_counters

        self.db_connection: sqlite3.Connection | None = None
        self.sqlite_connection: sqlite3.Connection | None = None
        self.mdb_connection: AccessDbConnection | None = None

        self.sites: dict[str, dict] = {}
        self.children: list[dict[str, dict]] = []  # per level: parent source pkey -> {row key: row}
        self.sequences: dict[str, int] = {}
        self._documents_index: dict[str, Path] | None = None

    # ------------------------------------------------------------------ task

    def run(self):
        self.logger.info(f"{'#' * 15} Starting task {self.description()}")
        if DEBUG_MODE:
            self.logger.warning(f"\n{'#' * 50}\n# Running in DEBUG MODE! Data will be DESTROYED! #\n{'#' * 50}")

        self.iterations = 0
        self.sites_imported = self.sites_failed = self.sites_skipped = self.children_failed = 0
        try:
            return self._run()
        except Exception as e:
            self.logger.error(f"Error in task {self.description()}: {e}")
            self.exception = e
            return False
        finally:
            self._close_connections()

    def _run(self) -> bool:
        shapefile = QgsVectorLayer(str(self.shapefile_path), self.SHAPEFILE, "ogr")
        if not shapefile.isValid():
            raise ValueError(f"Cannot open {self.shapefile_path}")
        num_siti = shapefile.featureCount()
        self.logger.info(f"{num_siti} features detected in '{self.SHAPEFILE}'")
        if num_siti == 0:
            self.logger.warning("Shapefile is empty, nothing to do.")
            return True

        self.db_connection = spatialite_connect(
            str(self.db_path), isolation_level=None
        )  # autocommit: explicit SAVEPOINTs
        for spec in (self.SITE, *self.LEVELS):
            self.sequences[spec.name] = self._get_sequence(spec.name)

        self.logger.info(f"Getting data from {self.data_source}")
        self._load_data()

        if DEBUG_MODE:
            self.logger.warning(f"{'#' * 15} Deleting all {self.SITE.name}!")
            self.db_connection.execute(f"DELETE FROM {self.SITE.name}")  # noqa: S608  # nosec B608

        for feature in shapefile.getFeatures():
            if self.isCanceled():
                return False
            self.iterations += 1
            self.setProgress(self.iterations * 100 / num_siti)
            self._import_feature(feature)

        self.logger.info(
            f"{self.SITE.name}: {self.sites_imported} imported, {self.sites_failed} failed "
            f"(rolled back), {self.sites_skipped} skipped; {self.children_failed} related records not imported"
        )
        return True

    def finished(self, result):
        if result:
            self.logger.info(f"Task {self.description()} completed with {self.iterations} iterations")
        else:
            if self.exception is None:
                self.logger.warning(f"Task {self.description()} was canceled")
            else:
                self.logger.error(f"Task {self.description()} failed: {self.exception}")
                raise self.exception

    def cancel(self):
        self.logger.warning(f"Task {self.description()} was canceled")
        super().cancel()

    def _close_connections(self):
        for name, connection in (
            ("mdb", self.mdb_connection),
            ("spatialite", self.db_connection),
            ("SQLite", self.sqlite_connection),
        ):
            if connection:
                self.logger.debug(f"Closing {name} connection...")
                try:
                    connection.close()
                except Exception as e:
                    self.logger.warning(f"Error closing {name} connection: {e}")
        self.mdb_connection = self.db_connection = self.sqlite_connection = None

    # ------------------------------------------------------------ source data

    def _load_data(self):
        if self.data_source == "mdb":
            connection = AccessDbConnection(str(self.mdb_path), password=self.mdb_password)
            connection.open()
            self.mdb_connection = connection
        elif self.data_source == "sqlite":
            self.sqlite_connection = sqlite3.connect(str(self.sqlite_path))
        elif self.data_source == "csv":
            if not self.csv_files:
                raise ValueError("No CSV files provided")
        else:
            raise ValueError(f"Unknown data source '{self.data_source}'")

        self.sites = {row[self.SITE.id_field]: row for row in self._read_rows(self.SITE)}
        self.children = []
        for spec in self.LEVELS:
            index = defaultdict(dict)
            for row in self._read_rows(spec):
                index[row[spec.parent_pkey]][row[spec.id_field or spec.pkey]] = row
            self.children.append(index)

    def _read_rows(self, spec: TableSpec) -> list[dict]:
        if self.data_source == "mdb":
            rows = self.mdb_connection.get_table_data(spec.mdb_name, spec.columns)  # type: ignore[union-attr]
        elif self.data_source == "sqlite":
            rows = read_sqlite_table(self.sqlite_connection, spec)  # type: ignore[arg-type]
        else:
            path = self.csv_files[self.CSV_GROUP].get(spec.name)  # type: ignore[index]
            if not path:
                self.logger.warning(f"No CSV file for {spec.name}")
                return []
            self.logger.debug(f"Reading {spec.name} data from {path}")
            rows = read_csv_table(spec, path, self.logger)
        for row in rows:
            for column in spec.int_fields:
                row[column] = _int_key(row[column])
        self.logger.info(f"Read {len(rows)} records from {spec.name} ({self.data_source})")
        return rows

    def _get_sequence(self, table: str) -> int:
        row = self.db_connection.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (table,)).fetchone()  # type: ignore[union-attr]
        return row[0] if row else 0

    # ------------------------------------------------------------------ sites

    def _import_feature(self, feature):
        site_id = feature[self.SITE.id_field]
        self.logger.debug(f"Processing feature {site_id}")
        source_row = self.sites.get(site_id)
        if source_row is None:
            self.logger.warning(f"{self.SITE.id_field} {site_id} not found in {self.data_source}, skipping")
            self.sites_skipped += 1
            return

        geometry = feature.geometry()
        if geometry.isNull():
            self.logger.warning(f"Feature {site_id} has no geometry, skipping feature.")
            self.sites_skipped += 1
            return
        geometry = self._site_geometry(QgsGeometry(geometry), site_id)

        try:
            self._import_site_tree(source_row, geometry.asWkt())
        except Exception as e:
            self.logger.error(f"Error importing {self.SITE.name} {site_id} (rolled back with all its data): {e}")
            self.sites_failed += 1
        else:
            self.sites_imported += 1
            self.children_failed += self._site_children_failed

    def _site_geometry(self, geometry: QgsGeometry, site_id: str) -> QgsGeometry:
        if geometry.get().is3D():
            self.logger.warning(f"Feature {site_id} is 3D. Z value will be dropped.")
            geometry.get().dropZValue()
        return geometry

    @retry_on_lock()
    def _import_site_tree(self, source_row: dict, wkt: str):
        """Insert a site and its descendants: nothing if the site fails, the site without the failing descendants
        otherwise."""
        connection = self.db_connection
        site = self._prepare_site(source_row, wkt)
        # reset on every attempt: a retried site starts again from scratch
        self._site_children_failed = 0
        connection.execute(f"SAVEPOINT {SAVEPOINT}")  # type: ignore[union-attr]
        try:
            site_id = self._insert_row(self.SITE, site)
            self._insert_children(0, source_row[self.SITE.pkey], site_id)
            # outermost savepoint (autocommit connection): its release commits the site
            connection.execute(f"RELEASE {SAVEPOINT}")  # type: ignore[union-attr]
        except BaseException:
            # also after a failed RELEASE (e.g. database busy), which leaves the transaction open.
            # A RAISE(ROLLBACK) in a trigger has already ended the transaction
            if connection.in_transaction:  # type: ignore[union-attr]
                connection.execute("ROLLBACK")  # type: ignore[union-attr]
            raise

    def _prepare_site(self, source_row: dict, wkt: str) -> dict:
        spec = self.SITE
        row = dict(source_row)
        for column in spec.null_if_empty:
            if row[column] in ("", None):
                row[column] = None
        row["geom"] = wkt
        row[spec.pkey] = self._adapt_pkey(spec, row[spec.pkey])
        row["note_sito"] = self._site_note(row["note_sito"])
        return row

    def _site_note(self, original_note: str | None) -> str:
        """The original note, followed by the import note only if the result fits the CdI_Tabelle note column
        (longer notes would be truncated on export, losing the end of the original note)."""
        import_note = (
            f"[MzS Tools] Dati del sito, indagini e parametri correlati importati da {self.data_source} "
            f"in data {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        )
        if not original_note:
            return import_note
        note = f"{original_note}\n{import_note}"
        return note if len(note) <= NOTE_SIZE else original_note

    # -------------------------------------------------------------- children

    def _insert_children(self, level: int, parent_source_pkey: str, parent_id: str):
        if level >= len(self.LEVELS):
            return
        spec = self.LEVELS[level]
        for source_row in self.children[level].get(parent_source_pkey, {}).values():
            self._insert_child_tree(level, spec, source_row, parent_id)

    def _insert_child_tree(self, level: int, spec: TableSpec, source_row: dict, parent_id: str):
        """Insert a child with its descendants; on failure skip it with its descendants, keeping the rest."""
        connection = self.db_connection
        label = source_row.get(spec.id_field) if spec.id_field else source_row[spec.pkey]
        connection.execute(f"SAVEPOINT {CHILD_SAVEPOINT}")  # type: ignore[union-attr]
        try:
            row = self._prepare_child(spec, source_row, parent_id)
            stored_id = self._insert_row(spec, row)
            # children are linked to the ID stored by the DB, which triggers may have rewritten
            self._insert_children(level + 1, source_row[spec.pkey], stored_id)
        except Exception as e:
            # a lock is retried for the whole site; a RAISE(ROLLBACK) in a trigger has already ended the
            # transaction, losing the site too
            if _is_lock_error(e) or not connection.in_transaction:  # type: ignore[union-attr]
                raise
            connection.execute(f"ROLLBACK TO {CHILD_SAVEPOINT}")  # type: ignore[union-attr]
            connection.execute(f"RELEASE {CHILD_SAVEPOINT}")  # type: ignore[union-attr]
            self._site_children_failed += 1
            self.logger.error(f"{spec.name} {label} not imported (with its related data): {e}")
            return
        connection.execute(f"RELEASE {CHILD_SAVEPOINT}")  # type: ignore[union-attr]

    def _prepare_child(self, spec: TableSpec, source_row: dict, parent_id: str) -> dict:
        row = {k: (None if v == "" else v) for k, v in source_row.items()}
        row["parent_id"] = parent_id
        label = row.get(spec.id_field) if spec.id_field else row[spec.pkey]

        if spec.valore_appoggio:
            valore = str(row["valore"] or "").strip()
            row["valore_appoggio"] = valore if valore and _as_float(valore) is None else None
        if spec.check_depths:
            amend_depths(row, str(label), self.logger)

        row[spec.pkey] = self._adapt_pkey(spec, row[spec.pkey])
        if spec.id_field and spec.id_infix:
            # the same ID that the DB triggers assign
            old_id = row[spec.id_field]
            row[spec.id_field] = f"{parent_id}{row[spec.id_infix] or ''}{row[spec.pkey]}"
            self._copy_row_attachment(spec, row, old_id)
        return row

    def _adapt_pkey(self, spec: TableSpec, pkey) -> int:
        offset = self.sequences[spec.name] if self.adapt_counters else 0
        return int(pkey) + offset

    def _copy_row_attachment(self, spec: TableSpec, row: dict, old_id: str):
        if not spec.attachment or not row.get(spec.attachment) or not self.documents_path:
            return
        if not self.documents_path.exists():
            return
        try:
            file_name = self.copy_attachment(row[spec.attachment], old_id, row[spec.id_field])
            if file_name:
                row[spec.attachment] = ATTACHMENTS_REL_PATH + file_name
        except Exception as e:
            self.logger.warning(f"Error copying {spec.name} attachment {row[spec.attachment]}: {e}")

    def _insert_row(self, spec: TableSpec, row: dict) -> str | None:
        """Insert a row and return the ID stored by the DB (triggers may have rewritten the one inserted)."""
        connection = self.db_connection
        try:
            cursor = connection.execute(spec.insert_sql, row)  # type: ignore[union-attr]
            rowid = cursor.lastrowid
            cursor.close()
        except Exception as e:
            self.logger.error(f"Error inserting {spec.name} {row.get(spec.id_field or spec.pkey)}: {e}")
            raise
        if not spec.id_column:
            return None
        # identifiers come from the TableSpec constants
        sql = f"SELECT {spec.id_column} FROM {spec.name} WHERE pkuid = ?"  # noqa: S608  # nosec B608
        stored = connection.execute(sql, (rowid,)).fetchone()  # type: ignore[union-attr]
        if not stored or stored[0] is None:
            raise ValueError(f"No {spec.id_column} stored for {spec.name} {rowid}")
        return stored[0]

    # ------------------------------------------------------------ attachments

    def copy_attachment(self, attachment_file_name: str, old_id: str, new_id: str) -> str | None:
        """Copy an attachment in the project folder, and return the name of the copied file.

        When the survey gets a new ID the file is renamed after it. Returns None when the source is not found.
        """
        if self.documents_path is None:
            return None
        windows_path = PureWindowsPath(attachment_file_name)  # names coming from MDBs are Windows paths
        file_path = self.documents_path.joinpath(*windows_path.parts)
        if not file_path.is_file():
            found = self._find_in_documents(windows_path.name)
            if found is None:
                self.logger.warning(f"Attachment {file_path} not found, skipping")
                return None
            self.logger.info(f"Found attachment {windows_path.name} in {found}")
            file_path = found

        dest_path = self.project_path / "Allegati" / "Documenti"
        dest_path.mkdir(parents=True, exist_ok=True)
        target_name = f"{new_id}_[{file_path.stem}]{file_path.suffix}" if old_id != new_id else file_path.name
        target = dest_path / target_name
        if target.exists():
            self.logger.debug(f"Attachment {target_name} already exists in {dest_path}, skipping")
        else:
            shutil.copy(file_path, target)
            self.logger.debug(f"Attachment {attachment_file_name} copied to project folder as {target_name}")
        return target_name

    def _find_in_documents(self, file_name: str) -> Path | None:
        if self._documents_index is None:
            self._documents_index = {}
            for path in self.documents_path.rglob("*"):  # type: ignore[union-attr]
                if path.is_file():
                    self._documents_index.setdefault(path.name, path)
        return self._documents_index.get(file_name)
