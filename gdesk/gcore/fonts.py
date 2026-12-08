"""Fonts that exist on the running platform and follow the application font.

Gamma Desk was designed on Windows with fonts like 'MS Shell Dlg 2', 'Consolas'
and 'Arial'. On other platforms these are missing, and fontconfig silently
substitutes something with different metrics. The same point size then looks
bigger or smaller depending on the widget.
"""
import sys
from functools import lru_cache

from qtpy import QtCore, QtGui, QtWidgets

from .. import config

# Windows dialog font alias; gdesk's default UI font on Windows.
WINDOWS_UI_FAMILY = 'MS Shell Dlg 2'

# Relative size of the ruler label levels: major, minor, sub-minor ticks.
RULER_LEVEL_SCALES = (1.0, 0.875, 0.75)
RULER_MIN_POINT_SIZE = 5.0

# On Windows the rulers keep their original look: Arial at 8/6/5pt.
WINDOWS_RULER_FAMILY = 'Arial'
WINDOWS_RULER_POINT_SIZE = 8
WINDOWS_RULER_LEVEL_OFFSETS = (0, -2, -3)


@lru_cache(maxsize=None)
def _installed_families():
    try:
        families = QtGui.QFontDatabase.families()  # Qt 6: static
    except TypeError:
        families = QtGui.QFontDatabase().families()  # Qt 5: instance method
    return frozenset(families)


def family_installed(family):
    return family in _installed_families()


def default_point_size():
    return config['console']['fontsize']


def ui_font(point_size=None):
    """The general user interface font, used as the application font."""
    if sys.platform == 'win32':
        font = QtGui.QFont(WINDOWS_UI_FAMILY)
    else:
        font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.GeneralFont)
    font.setPointSizeF(point_size or default_point_size())
    return font


def mono_font(point_size=None, family=None):
    """The fixed-pitch font for the console and numeric values.

    Uses family (default config['console']['font']) when it is installed,
    otherwise the desktop's fixed-pitch font.
    """
    if family is None:
        family = config['console'].get('font')
    if family and family_installed(family):
        font = QtGui.QFont(family)
    else:
        font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont)
    font.setStyleHint(QtGui.QFont.Monospace)
    font.setPointSizeF(point_size or default_point_size())
    return font


def apply_app_font(qapp):
    """Set the application font and drop all per-class fonts.

    QApplication.setStyle() (also called by qdarktheme.setup_theme()) reloads
    the per-class fonts of the platform theme in Qt 6, so labels, menus, status
    bars and buttons fall back to the desktop font. Call this again after every
    style change.
    """
    qapp.setFont(ui_font())

    # Before the event loop runs, Qt does not tell existing widgets about the
    # new application font, so widgets created earlier keep the old one.
    event = QtCore.QEvent(QtCore.QEvent.ApplicationFontChange)
    for widget in QtWidgets.QApplication.allWidgets():
        QtWidgets.QApplication.sendEvent(widget, event)


def app_point_size():
    size = QtWidgets.QApplication.font().pointSizeF()
    return size if size > 0 else default_point_size()


def ruler_font(level=0):
    """Font for ruler and axis labels, derived from the application font.

    config['ruler_font_size'] overrides the size of the major labels.
    On Windows, Arial is used with the original sizes (8/6/5pt by default).
    """
    if sys.platform == 'win32' and family_installed(WINDOWS_RULER_FAMILY):
        base = config.get('ruler_font_size') or WINDOWS_RULER_POINT_SIZE
        font = QtGui.QFont(WINDOWS_RULER_FAMILY)
        font.setPointSizeF(max(1, base + WINDOWS_RULER_LEVEL_OFFSETS[level]))
        return font

    base = config.get('ruler_font_size') or app_point_size()
    font = QtGui.QFont(QtWidgets.QApplication.font())
    font.setPointSizeF(max(RULER_MIN_POINT_SIZE, base * RULER_LEVEL_SCALES[level]))
    return font
