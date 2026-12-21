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

"""Unit tests for path utilities and file search functions."""

import shutil
from pathlib import Path

import pytest

from mzs_tools.plugin_utils import misc
from mzs_tools.plugin_utils.misc import (
    get_file_path,
    get_path_for_name,
    get_subdir_path,
    project_file_path,
    rmtree_with_retry,
)


class TestPathUtils:
    """Test path utility functions."""

    def test_get_subdir_path_existing(self, tmp_path):
        """Test finding an existing subdirectory."""
        # Create test directory structure
        test_subdir = tmp_path / "TestSubDir"
        test_subdir.mkdir()

        result = get_subdir_path(tmp_path, "testsubdir")
        assert result == test_subdir

        # Test case sensitivity
        result = get_subdir_path(tmp_path, "TESTSUBDIR")
        assert result == test_subdir

    def test_get_subdir_path_nonexistent(self, tmp_path):
        """Test searching for non-existent subdirectory."""
        result = get_subdir_path(tmp_path, "nonexistent")
        assert result is None

    def test_get_subdir_path_nested(self, tmp_path):
        """Test finding subdirectory in nested structure."""
        # Create nested directory structure
        nested_dir = tmp_path / "level1" / "level2" / "TargetDir"
        nested_dir.mkdir(parents=True)

        result = get_subdir_path(tmp_path, "targetdir")
        assert result == nested_dir

    def test_get_file_path_existing(self, tmp_path):
        """Test finding an existing file."""
        # Create test file
        test_file = tmp_path / "TestFile.txt"
        test_file.write_text("test content")

        result = get_file_path(tmp_path, "testfile.txt")
        assert result == test_file

        # Test case sensitivity
        result = get_file_path(tmp_path, "TESTFILE.TXT")
        assert result == test_file

    def test_get_file_path_nonexistent(self, tmp_path):
        """Test searching for non-existent file."""
        result = get_file_path(tmp_path, "nonexistent.txt")
        assert result is None

    def test_get_file_path_nested(self, tmp_path):
        """Test finding file in nested structure."""
        # Create nested file structure
        nested_file = tmp_path / "level1" / "level2" / "target.txt"
        nested_file.parent.mkdir(parents=True)
        nested_file.write_text("test content")

        result = get_file_path(tmp_path, "target.txt")
        assert result == nested_file

    def test_get_path_for_name_file(self, tmp_path):
        """Test finding file with generic path search."""
        # Create test file
        test_file = tmp_path / "TestItem.txt"
        test_file.write_text("test content")

        result = get_path_for_name(tmp_path, "testitem.txt")
        assert result == test_file

    def test_get_path_for_name_directory(self, tmp_path):
        """Test finding directory with generic path search."""
        # Create test directory
        test_dir = tmp_path / "TestItem"
        test_dir.mkdir()

        result = get_path_for_name(tmp_path, "testitem")
        assert result == test_dir

    def test_get_path_for_name_nonexistent(self, tmp_path):
        """Test searching for non-existent path."""
        result = get_path_for_name(tmp_path, "nonexistent")
        assert result is None

    def test_get_path_for_name_priority(self, tmp_path):
        """Test that files are found before directories when names match."""
        # Create both file and directory with same name
        test_file = tmp_path / "TestItem.txt"
        test_file.write_text("test content")
        test_dir = tmp_path / "nested" / "TestItem"
        test_dir.mkdir(parents=True)

        result = get_path_for_name(tmp_path, "testitem.txt")
        assert result == test_file

        result = get_path_for_name(tmp_path, "testitem")
        # Should find the directory since we're looking for exact name match
        assert result == test_dir


class TestRmtreeWithRetry:
    """rmtree_with_retry waits on Windows for files locked by another handle."""

    @staticmethod
    def _locked_rmtree(monkeypatch, failures: int) -> list:
        """Make shutil.rmtree fail with a sharing violation the first ``failures`` times."""
        calls = []
        real_rmtree = shutil.rmtree

        def rmtree(path, *args, **kwargs):
            calls.append(path)
            if len(calls) <= failures:
                raise PermissionError(32, "The process cannot access the file", str(path))
            real_rmtree(path, *args, **kwargs)

        monkeypatch.setattr(misc.shutil, "rmtree", rmtree)
        return calls

    def test_windows_retries_until_released(self, tmp_path, monkeypatch):
        project = tmp_path / "project"
        (project / "db").mkdir(parents=True)
        calls = self._locked_rmtree(monkeypatch, failures=2)
        monkeypatch.setattr(misc.os, "name", "nt")

        rmtree_with_retry(project, timeout=5, interval=0.01)

        assert not project.exists()
        assert len(calls) == 3

    def test_windows_raises_after_timeout(self, tmp_path, monkeypatch):
        project = tmp_path / "project"
        project.mkdir()
        self._locked_rmtree(monkeypatch, failures=10**6)
        monkeypatch.setattr(misc.os, "name", "nt")

        with pytest.raises(PermissionError):
            rmtree_with_retry(project, timeout=0.05, interval=0.01)
        assert project.exists()

    def test_other_platforms_do_not_retry(self, tmp_path, monkeypatch):
        project = tmp_path / "project"
        project.mkdir()
        calls = self._locked_rmtree(monkeypatch, failures=1)
        monkeypatch.setattr(misc.os, "name", "posix")

        with pytest.raises(PermissionError):
            rmtree_with_retry(project, timeout=5, interval=0.01)
        assert len(calls) == 1

    def test_missing_directory_is_ignored(self, tmp_path):
        rmtree_with_retry(tmp_path / "missing")


class TestProjectFilePath:
    def test_windows_separators_and_spaces(self):
        assert project_file_path(Path("/p"), " Allegati\\Documenti\\a.pdf ") == Path("/p/Allegati/Documenti/a.pdf")

    def test_relative_posix(self):
        assert project_file_path(Path("/p"), "./Allegati/a.pdf") == Path("/p/Allegati/a.pdf")
