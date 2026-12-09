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


def classFactory(iface):
    """Return the plugin instance: the GUI plugin (MzSTools, in mzs_tools.py), or only the processing provider
    when QGIS runs without a GUI (qgis_process).

    :param iface: A QGIS interface instance, None in qgis_process.
    :type iface: QgisInterface | None
    """
    if iface is None:
        # headless (qgis_process): only the processing provider is loaded
        from .processing.provider import MzSToolsProcessingPlugin

        return MzSToolsProcessingPlugin()

    from .mzs_tools import MzSTools

    return MzSTools(iface)
