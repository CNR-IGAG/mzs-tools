# -----------------------------------------------------------------------------
# Copyright (C) 2018-2026, CNR-IGAG LabGIS <labgis@igag.cnr.it>
# Copyright (C) 2022-2026 Oslandia <qgis@oslandia.com>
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

import contextlib
import logging
from collections.abc import Callable
from functools import partial
from typing import cast

from qgis.core import Qgis, QgsMessageLog, QgsMessageOutput
from qgis.gui import QgisInterface, QgsMessageBar, QgsMessageBarItem
from qgis.PyQt.QtCore import QCoreApplication, QThread
from qgis.PyQt.QtWidgets import QPushButton, QWidget
from qgis.utils import iface as _iface

from ..__about__ import __title__
from . import settings as plg_prefs_hdlr

# Properly typed iface for better type checking
iface: QgisInterface = cast(QgisInterface, _iface)

# map python logging levels to QGIS message levels
QGIS_LEVELS = {
    logging.NOTSET: 4,
    logging.DEBUG: 4,
    logging.INFO: 0,
    logging.WARNING: 1,
    logging.ERROR: 2,
    logging.CRITICAL: 2,
}


def _is_main_thread() -> bool:
    """Check if the current thread is the thread of the QCoreApplication (the GUI thread)."""
    app = QCoreApplication.instance()
    return app is None or QThread.currentThread() == app.thread()


class MzSToolsLogger(logging.Handler):
    """Python logging handler for QgsMessageLog."""

    def __init__(self):
        """Initialize a logging handler outputting messages to QGIS message log."""
        super().__init__()

    def emit(self, record):
        self.log(record.getMessage(), log_level=QGIS_LEVELS.get(record.levelno, 0))

    @staticmethod
    def log(
        message: str,
        application: str = __title__,
        log_level: int = 0,
        push: bool = False,
        duration: int | None = None,
        # additional info (showMore)
        showmore_text: str | None = None,
        # widget
        button: bool = False,
        button_text: str | None = None,
        button_connect: Callable | None = None,
        # parent
        parent_location: QWidget | None = None,
    ) -> QgsMessageBarItem | None:
        """Send messages to QGIS messages windows and to the user as a message bar. \
        Plugin name is used as title. If debug mode is disabled, only warnings (1) and \
        errors (2) or with push are sent.

        Based on https://gitlab.com/Oslandia/qgis/template-qgis-plugin

        :param message: message to display
        :type message: str
        :param application: name of the application sending the message. \
        Defaults to __about__.__title__
        :type application: str, optional
        :param log_level: message level. Possible values: 0 (info), 1 (warning), \
        2 (critical), 3 (success), 4 (none - grey). Defaults to 0 (info)
        :type log_level: int, optional
        :param push: also display the message in the QGIS message bar in addition to \
        the log, defaults to False
        :type push: bool, optional
        :param duration: duration of the message in seconds. If not set, the \
        duration is calculated from the log level: `(log_level + 1) * 3`. seconds. \
        If set to 0, then the message must be manually dismissed by the user. \
        Defaults to None.
        :type duration: int, optional
        :param showmore_text: optional text for the "Show more" link in the message bar. \
        If not set, no "Show more" link is displayed. Defaults to None.
        :type showmore_text: str, optional
        :param button: display a button in the message bar. Defaults to False.
        :type button: bool, optional
        :param button_text: text label of the button. Defaults to None.
        :type button_text: str, optional
        :param button_connect: function to be called when the button is pressed. \
        If not set, a simple dialog (QgsMessageOutput) is used to dislay the message. \
        Defaults to None.
        :type button_connect: Callable, optional
        :param parent_location: parent location widget. \
        If not set, QGIS canvas message bar is used to push message, \
        otherwise if a QgsMessageBar is available in parent_location it is used instead. \
        Defaults to None.
        :type parent_location: Widget, optional

        :return: the message bar item, when a button is displayed (e.g. to remove it later), None otherwise

        :Example:

        .. code-block:: python

            log(message="Plugin loaded - INFO", log_level=0, push=False)
            log(message="Plugin loaded - WARNING", log_level=1, push=1, duration=5)
            log(message="Plugin loaded - ERROR", log_level=2, push=1, duration=0)
            log(
                message="Plugin loaded - SUCCESS",
                log_level=3,
                push=1,
                duration=10,
                button=True
            )
            log(message="Plugin loaded - TEST", log_level=4, push=0)
        """
        # if not debug mode and not push, let's ignore SUCCESS and TEST
        debug_mode = plg_prefs_hdlr.PlgOptionsManager.get_plg_settings().debug_mode
        if not debug_mode and not push and log_level > 2:
            return

        # if log_level is an int, convert it to Qgis.MessageLevel
        if isinstance(log_level, int):
            log_level = Qgis.MessageLevel(log_level)

        # ensure message is a string
        if not isinstance(message, str):
            try:
                message = str(message)
            except Exception as err:
                err_msg = f"Log message must be a string, not: {type(message)}. Trace: {err}"
                logging.error(err_msg)
                message = err_msg

        # send it to QGIS messages panel
        QgsMessageLog.logMessage(message=message, tag=application, notifyUser=push, level=log_level)

        # GUI objects must only be touched from the main thread: log calls from worker threads
        # (e.g. QgsTask.run()) are limited to the message log
        if not _is_main_thread():
            return

        # if level is 2 (critical), open the message log
        if iface is not None and log_level == 2:
            # iface.openMessageLog() may not be available in testing
            with contextlib.suppress(Exception):
                iface.openMessageLog()

        # optionally, display message on QGIS Message bar (above the map canvas)
        if push and iface is not None:
            msg_bar = None

            # QGIS or custom dialog
            if parent_location and isinstance(parent_location, QWidget):
                msg_bar = parent_location.findChild(QgsMessageBar)

            if not msg_bar:
                msg_bar = iface.messageBar()

            # calc duration
            if duration is None:
                duration = (log_level + 1) * 3

            # create message with/out a widget
            if button:
                # create output message
                notification = iface.messageBar().createMessage(title=application, text=message)
                widget_button = QPushButton(button_text or "More...")
                if button_connect:
                    widget_button.clicked.connect(button_connect)
                else:
                    mini_dlg = QgsMessageOutput.createMessageOutput()
                    mini_dlg.setTitle(application)
                    mini_dlg.setMessage(message, QgsMessageOutput.MessageType.MessageText)
                    widget_button.clicked.connect(partial(mini_dlg.showMessage, False))

                notification.layout().addWidget(widget_button)
                msg_bar.pushWidget(widget=notification, level=log_level, duration=duration)
                return notification

            else:
                # send simple message
                if showmore_text:
                    msg_bar.pushMessage(
                        title=application,
                        text=message,
                        showMore=showmore_text,
                        level=log_level,
                        duration=duration,
                    )
                else:
                    msg_bar.pushMessage(
                        title=application,
                        text=message,
                        level=log_level,
                        duration=duration,
                    )
