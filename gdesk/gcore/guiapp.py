import sys, os
import logging
import psutil
from pathlib import Path
import ctypes

try:
    import qdarktheme
except ImportError:
    qdarktheme = None
from qtpy import QtGui, QtCore, API_NAME
from qtpy.QtCore import Qt
from qtpy.QtWidgets import QApplication, QShortcut

from ..utils.qt import using_pyqt

from qtpy.QtGui import QGuiApplication

if API_NAME in ['PySide6', 'PyQt6']:    
    # Workaround for https://github.com/thocoo/gamma-desk/issues/34
    from qtpy.QtGui import QPainterPath
    if not hasattr(QPainterPath, "Element"):
        QPainterPath.Element = None
else:
    from qtpy.QtWidgets import QDesktopWidget
   
from qtpy.QtGui import QIcon, QKeySequence
from qtpy.QtCore import Qt

from .. import gui, config, PROGNAME

from ..core.history import History
from ..core.watcher import CommandServer

from ..utils import new_id_using_keys

from .qgc import QGarbageCollector
from .threadcom import HandOver
from .utils import getMenuAction, relax_menu_trace

from ..panels.window import MainWindow
from ..panels.panels import Panels
from ..panels.base import thisPanel

from ..dialogs.main import MainDialog

here = Path(__file__).parent
respath = Path(config['respath'])
logger = logging.getLogger(__name__)


def build_app_icon():
    """
    Build a multi-resolution QIcon from all the bundled logo sizes.

    A QIcon backed by a single small pixmap gets rescaled by the OS to
    whatever size it needs (taskbar, Alt-Tab, title bar, high-DPI...).
    On Windows that rescale sometimes fails silently and the shell falls
    back to the generic default icon, so register every available size
    and let the OS pick the closest match instead of scaling one up.
    """
    icon = QIcon()
    logo_dir = respath / 'logo'

    for px in (16, 32, 48, 64, 96, 128):
        logo_file = logo_dir / f'logo_{px}px.png'
        if logo_file.exists():
            icon.addFile(str(logo_file), QtCore.QSize(px, px))

    if icon.isNull():
        logger.warning(f'No app icon found in {logo_dir}')

    return icon


if using_pyqt():
    # get trace iso hard crash on PyQt5 exception
    # https://stackoverflow.com/questions/35596250/pyqt5-gui-crashes-when-qtreewidget-is-cleared/35610971#35610971
    def except_hook(cls, exception, traceback):
        sys.__excepthook__(cls, exception, traceback)

    sys.excepthook = except_hook


class WaitCursorContext(object):
    def __init__(self, qapp, message=None):
        self.qapp = qapp
        self.message = message
        self.window = self.qapp.activeWindow()
        if not self.window in self.qapp.windows.values():
            self.window = None
        
    def __enter__(self):
        self.qapp.setOverrideCursor(Qt.WaitCursor)
        if not self.message is None:
            #TO DO, bring this to the relevant window status bar
            #self.qapp.panels['console'][0].addText(f'{self.message}\n')
            logger.info(self.message)
            
            if not self.window is None:
                self.window.statusBar().showMessage(self.message)
            
        self.qapp.processEvents()
        
    def __exit__(self, exc_type, exc, exc_tb):
        self.qapp.restoreOverrideCursor()
        self.qapp.processEvents()
        
        if not self.window is None:
            self.window.statusBar().clearMessage()                       

      
class ShortCutHostWatcher(QtCore.QObject):
    """
    Re-host the application shortcuts when a candidate host window is shown or hidden.

    A QShortcut only fires while its parent widget is visible, even with
    Qt.ApplicationShortcut context. The application shortcuts are therefore
    kept on a visible window.
    """

    def __init__(self, qapp):
        super().__init__(qapp)
        self.qapp = qapp

    def eventFilter(self, obj, event):
        if event.type() in (QtCore.QEvent.Show, QtCore.QEvent.Hide):
            # Defer, so the visibility state is final when retargeting.
            QtCore.QTimer.singleShot(0, self.qapp.retargetShortCuts)
        return False


class GuiApplication(QApplication):
    lastWindowId = 0

    def __init__(self, shell, argv):
        self.shell = shell

        if sys.platform == 'win32':
            # Declare the process per-monitor-DPI-aware *before* Qt/QApplication
            # initializes, so Windows stops bitmap-stretching the window when it's
            # dragged onto a monitor with a different scale factor.
            # See https://github.com/thocoo/gamma-desk/issues/72
            try:
                # PER_MONITOR_AWARE_V2, Windows 10 1703+
                ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
            except (AttributeError, OSError):
                try:
                    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
                except (AttributeError, OSError):
                    try:
                        ctypes.windll.user32.SetProcessDPIAware()
                    except (AttributeError, OSError):
                        pass

        if hasattr(Qt, 'AA_UseHighDpiPixmaps'):
            QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

        super().__init__(argv)

        # True while quit() is closing the windows, see quit()
        self.quitting = False

        # Configure app name so that WM_CLASS can be recognized by the desktop environment.
        self.setApplicationName(config.get("application_name", "gdesk"))
        self.setOrganizationName(config.get("organization_name", "Gamma Desk"))

        if sys.platform == "darwin":
            # Menu contains customizations; OSX can't draw these in its top-of-screen menu.
            # Instead, let Qt draw the menu inside the app window.
            self.setAttribute(Qt.AA_DontUseNativeMenuBar)
        
        self.windows = dict()
        self.unnamed_windows = []
        self.panels = Panels(self)
        
        self.appIcon = build_app_icon()
        
        self.setWindowIcon(self.appIcon)
        self.handover = HandOver(self)
                
        self.history = History(self.shell.logdir.logpath)

        #self.setFont(QtGui.QFont(config['console']['font'], pointSize=config['console']['fontsize']))
        self.setFont(QtGui.QFont('MS Shell Dlg 2', pointSize=config['console']['fontsize']))        

        if os.name == 'nt':
            # This is needed to display the app icon on the taskbar on Windows 7
            myappid = f'{PROGNAME}' # arbitrary string
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)           
            
        # Style Options
        # Windows         very old style of buttons
        # Fusion         
        # windows11       Some broken, inconsistance aqua style. Default in PySdie6
        # windowsvista    Tuned well, default of PySide2
        
        if config.get('style') is not None:
            self.setStyle(config.get('style')) 
            
        self.gc = QGarbageCollector(self)
        self.gc.enable()

        self.selected_group = dict()
        self.radio_group = dict()
        
        self.bindicon = QtGui.QIcon()
        self.bindicon.addFile(str(respath / 'icons' / 'bind_12px.png'), state=QIcon.On)
        self.bindicon.addFile(str(respath / 'icons' / 'broken_12px.png'), state=QIcon.Off)  
        
        self.resizeicon = QtGui.QIcon()
        self.resizeicon.addFile(str(respath / 'icons' / 'arrow_down_8px.png'), state=QIcon.Off)
        self.resizeicon.addFile(str(respath / 'icons' / 'arrow_right_8px.png'), state=QIcon.On)
                
        self.focusChanged.connect(self.checkPanelActive)
        
        self.menuCallShortCuts = dict()
        self.menuCallShortCuts['main'] = dict()

        # Must be created after appIcon exists (set above) - a window
        # constructed before the app has an icon can end up with no taskbar
        # icon at all even after setWindowIcon() is called on it later.
        self.appShortCuts = []
        self.appShortCutsEnabled = True
        self.shortCutHostWatcher = ShortCutHostWatcher(self)

        self.panelsDialog = MainDialog(self.panels)
        self.panelsDialog.setWindowIcon(self.appIcon)
        self.panelsDialog.installEventFilter(self.shortCutHostWatcher)

        if config.get('show_panels_dialog', True):
            self.panelsDialog.showMinimized()
        
        
    def screenInfo(self):
        logger.info(
            f"Qt API: {API_NAME}, "
            f"QT_ENABLE_HIGHDPI_SCALING={os.environ.get('QT_ENABLE_HIGHDPI_SCALING')}, "
            f"QT_SCALE_FACTOR_ROUNDING_POLICY={os.environ.get('QT_SCALE_FACTOR_ROUNDING_POLICY')}"
        )

        for screen in self.screens():
            name = screen.name()
            size = screen.size()
            width = size.width()
            height = size.height()
            depth = screen.depth()
            scale = screen.devicePixelRatio()

            print(f'{name}: {width}x{height}x{depth} scale: {scale}')
            logger.info(f'Screen {name}: {width}x{height}x{depth} devicePixelRatio={scale}')


    def setShortCuts(self):        
        for layid in range(1,10):
            self.setShortCut(f"{config['shortcuts']['layout']['prefix']}{layid}",
                lambda layid=layid: self.panels.restore_state_from_config(layid))
        
        self.setPanelsDialogShortCut(config['shortcuts']['application restart'], ['Application', 'Restart'])        
        self.setPanelsDialogShortCut(config['shortcuts']['help'], ['Help', 'Help'])
        self.setPanelsDialogShortCut(config['shortcuts']['instance info'], ['Help', 'Instance Info'])
        self.setPanelsDialogShortCut(config['shortcuts']['panel preview'], ['Panel', 'Previews...'])
        self.setPanelsDialogShortCut(config['shortcuts']['window preview'], ['Window', 'Previews...'])
        
        self.setShortCut(config['shortcuts']['new panel'], lambda : self.showNewPanelDialog())
        
        for keySequence, menuCallParams in config["shortcutmenu"].items():
            for category, action_names in menuCallParams.items():
                if not category in self.menuCallShortCuts.keys():
                    self.menuCallShortCuts[category] = dict()
                self.menuCallShortCuts[category][relax_menu_trace(action_names)] = keySequence
                
            self.setShortCut(keySequence, lambda keySequence=keySequence: self.menuShortCutCall(keySequence))
        
        
    def setShortCut(self, keySequence, func):
        sc = QShortcut(QKeySequence(keySequence), self.shortCutHost(), func)
        sc.setContext(Qt.ApplicationShortcut)
        sc.setEnabled(self.appShortCutsEnabled)
        self.appShortCuts.append(sc)
        return sc

    def shortCutHost(self):
        """
        Return the widget to host the application shortcuts on.

        The Panels Dialog is preferred, otherwise the first visible window.
        Falls back to the Panels Dialog if nothing is visible.
        """
        candidates = [self.panelsDialog] + list(self.windows.values())
        for widget in candidates:
            if widget.isVisible():
                return widget
        return self.panelsDialog

    def retargetShortCuts(self):
        host = self.shortCutHost()
        for sc in self.appShortCuts:
            if sc.parent() is not host:
                sc.setParent(host)
        
        
    def setPanelsDialogShortCut(self, keySequence, menuTrace):
        menuTrace = relax_menu_trace(menuTrace)
        
        def caller():
            action = getMenuAction(self.panelsDialog.menuBar(), menuTrace)
            action.trigger()
            
        try:
            action = getMenuAction(self.panelsDialog.menuBar(), menuTrace)
            action.setText(f'{action.text()}\t{keySequence}')
            
        except KeyError:
            pass
            
        self.menuCallShortCuts['main'][menuTrace] = keySequence
        self.setShortCut(keySequence, caller)
        
    def menuShortCutCall(self, keySequence):
        shortCutParams = config["shortcutmenu"][keySequence]

        if len(shortCutParams) == 1:
            category, action_names = next(iter(shortCutParams.items()))
            panid = None
            
        else:
            category, panid, action_names = None, None, None
            
            for category in reversed(self.panels.keys()):
                panids = list(self.panels[category].keys())
                if len(panids) == 0: continue
                if category in shortCutParams.keys():
                    for panid in reversed(panids):
                        panel = self.panels[category][panid]
                        if panel.window() == self.activeWindow():
                            action_names = shortCutParams[category]
                            break
                    if not action_names is None: break
            else:
                category = None    
                
        if category is None:
            return
            
        elif category == 'window':
            window = self.activeWindow()
            action = getMenuAction(window.windowMenu, action_names)
            action.trigger()
        else:
            action = self.panels.get_menu_action(category, panid, action_names)
            if not action is None:
                action.trigger()
        
    def checkPanelActive(self, old, new):        
        #This function is probably more called then needed !
        logger.debug(f'focus changed from {old} to {new}')
        if new is None: return
        try:
            panel = thisPanel(new)        
            if panel is None: return
            logger.debug(f'Selecting panel {panel.category}#{panel.panid}')
            panel.select()
        except Exception as ex:
            #Do not print any error message in the gui
            #It would emit focusChanged and lead to infinite loop
            sys.__stdout__.write(str(ex))
            sys.__stdout__.flush()            
        
    @property 
    def mainWindow(self):
        return self.windows['main']
        
    def showDialog(self):
        self.panelsDialog.refresh()
        self.panelsDialog.exec_(self.activeWindow())    
        
    def showNewPanelDialog(self):
        self.panelsDialog.newMenu.exec_(QtGui.QCursor.pos())    

    def closePanel(self):
        window = self.activeWindow()
        panel = self.panels[window.activeCategory][window.activePanId]
        panel.close_panel()       
        
    def newWindow(self, name=None, parentName=None, width=None, height=None):
        if name is None:
            keys = [eval(k.split(' ')[1]) for k in self.windows.keys() if k.startswith('window ')]            
            key = new_id_using_keys(keys)
            name = f'window {key}'
        self.windows[name] = window = MainWindow(self, name, parentName)
        window.setWindowIcon(self.appIcon)        
        window.installEventFilter(self.shortCutHostWatcher)

        # winId() forces creation of the native window handle so windowHandle()
        # is available immediately, without waiting for show().
        window.winId()
        window.windowHandle().screenChanged.connect(
            lambda screen, w=window: logger.info(
                f"Window '{w.name}' moved to screen '{screen.name()}' "
                f"(devicePixelRatio={screen.devicePixelRatio()})"
            )
        )
        
        if not height is None and not width is None:
            window.resize(width, height)

        return window
        
    def getActiveWindow(self):
        for winname, window in self.windows.items():
            if window.isActiveWindow():
                return window           
                
    def cycleTagLevel(self):
        self.getActiveWindow().cycle_tag_level()                            
                
    def toggleFullScreen(self):
        self.getActiveWindow().fullScreen()            
        
    def toggleMenuStatusbar(self):
        self.getActiveWindow().toggleMenuStatusbar()            
        
    def toggleShortCuts(self):
        self.appShortCutsEnabled = not self.appShortCutsEnabled
        for sc in self.appShortCuts:
            sc.setEnabled(self.appShortCutsEnabled)
        state = 'enabled' if self.appShortCutsEnabled else 'disabled'
        logger.info(f'Application shortcuts {state}')
        
    def deleteWindow(self, window):
        if isinstance(window, str):
            winname = window
        else:
            winname = window.name        
        window = self.windows.pop(winname)        
        container = self.panels.ezm.containers.pop(winname)
        # Move the shortcuts away before the window gets deleted with them
        self.retargetShortCuts()
        window.deleteLater()
        
    def deleteEmptyWindows(self, check=False):
        for winname in list(self.windows.keys()):
            if winname == 'main':
                continue            
            window = self.windows[winname]
            
            if window.container.is_empty(check):                
                self.deleteWindow(winname)             
                
    def waitCursor(self, message=None):
        return WaitCursorContext(self, message)
                
    def quit(self, *args):
        # *args: menu actions may pass the checked state
        # On Qt 6, quit() first asks every top-level window to close and
        # cancels the quit if one refuses. The Panels Dialog refuses while
        # another window is visible, so depending on the (arbitrary) order
        # of the windows, quit() did nothing.
        # Flag the quit so the windows accept to close.
        self.quitting = True
        try:
            super().quit()
        finally:
            self.quitting = False

    def hideWindow(self, window=None):
        if not window is None:
            window.hide()
        
        #Close if no window visible
        visibles = [win.isVisible() for win in self.windows.values()]
        
        if sum(visibles) == 0 and not self.quitting:
            self.panelsDialog.showNormal()                               
            
    def setBusyCursor(self):
        self.setOverrideCursor(Qt.BusyCursor)
    
    
    def restoreCursor(self):
        self.restoreOverrideCursor()


def configure_color_scheme(qapp):
    """
    Configure either 'Light' or 'Dark' mode.

    In some cases (Windows/Ubuntu, Qt6, ...) Qt can deduct this from the OS.
    On other platforms, or if you want to deviate, this requires `gdesk.conf` setting
    'color_scheme' set to either 'Dark' or 'White'.

    To make dark mode work, use either PySide6 or PyQt6.
    To make dark mode work outside of Windows, install third-party package 'pyqtdarktheme'.
    To make *forced* dark mode work, install 'pyqtdarktheme' also on Windows.
    """
    if not hasattr(Qt, "ColorScheme"):
        # Dark mode not implemented for older Qt versions.
        # Light mode is the only thing we can do.
        qapp.color_scheme = "Light"
        return

    force_color_scheme = config.get("color_scheme", None)
    if force_color_scheme in (None, "Auto"):
        # Use the color scheme as deducted by Qt.
        color_scheme = QApplication.instance().styleHints().colorScheme().name
        if color_scheme not in ("Dark", "Light"):
            # Qt reports 'Unknown' when the platform gives no hint (e.g. some
            # Wayland compositors without a platform theme). Guess from the palette.
            palette = qapp.palette()
            window = palette.color(QtGui.QPalette.ColorRole.Window).lightness()
            text = palette.color(QtGui.QPalette.ColorRole.WindowText).lightness()
            color_scheme = "Dark" if window < text else "Light"
    elif force_color_scheme in ("Dark", "Light"):
        color_scheme = force_color_scheme
    else:
        raise ValueError("Color scheme should be 'Auto', 'Light' or 'Dark'.")

    # Make the color scheme available as gui._qapp.color_scheme.
    qapp.color_scheme = color_scheme

    if force_color_scheme in ("Dark", "Light") and not qdarktheme:
        # Can not enforce dark mode.
        raise NotImplementedError(
            f"Can not enforce color scheme without third-part package 'pyqtdarktheme': '{force_color_scheme}'."
            "\nPlease install pyqtdarktheme or use color scheme 'Auto'.",
        )

    if color_scheme == "Dark" and qdarktheme:
        # Load dark theme and color palette.
        qdarktheme.setup_theme("dark")
        dark_palette = qdarktheme.load_palette("dark")
        qapp.setPalette(dark_palette)

    if force_color_scheme == "Light":
        # Load light theme and color palette.
        qdarktheme.setup_theme("light")
        light_palette = qdarktheme.load_palette("light")
        qapp.setPalette(light_palette)


def eventloop(shell, init_code=None, init_file=None, console_id=0, pictures=None):
    """
    The GUI Process and Thread running the eventloop
    """            
    shell.logdir.find_log_path()
    
    qapp = GuiApplication(shell, sys.argv)           
    qapp.setShortCuts()    
    
    if API_NAME in ['PySide6', 'PyQt6']:
        qapp.color_scheme = QGuiApplication.styleHints().colorScheme()
        
    configure_color_scheme(qapp)
    
    desktopGeometry = QGuiApplication.primaryScreen().availableGeometry()        
    width, height = int(desktopGeometry.width()*3/5), int(desktopGeometry.height()*3/5)
    
    # To run in a new thread but on the same gui process
    # panid = qapp.mainWindow.newThread()
    qapp.newWindow('main', None, width, height)
    qapp.mainWindow.show()
    # Host the shortcuts on a visible window right away, not only once
    # the event loop handles the deferred retarget of the show event.
    qapp.retargetShortCuts()
    
    # qtRectangle = qapp.mainWindow.frameGeometry()    
    # centerPoint = desktopGeometry.center()
    # qtRectangle.moveCenter(centerPoint)
    # qapp.mainWindow.move(qtRectangle.topLeft())
    
    # Make sure the gui proxy for the main thread is created
    qapp.panels.restore_state_from_config('base')
       
    if not config['debug']['skip_restore_perspective']:
        if config['default_perspective'] != 'base':
            qapp.panels.restore_state_from_config(config['default_perspective'])
    
    qapp.processEvents()        
    qapp.screenInfo()    
    qapp.cmdserver = CommandServer(shell)
    
    if not init_file is None:
        local = True
        cmd = {'cmd': 'execute_file', 'args': (init_file, console_id, local)}
        qapp.cmdserver.cmd_queue.put(cmd)
        
    if not init_code is None:
        cmd = {'cmd': 'execute_code', 'args': (init_code, console_id)}
        qapp.cmdserver.cmd_queue.put(cmd)        
        
    gdesk_startup = os.environ.get("GDESKSTARTUP")
    if gdesk_startup and Path(gdesk_startup).exists():
        print(f"Executing GDESKSTARTUP: '{gdesk_startup}'")
        cmd = {'cmd': 'execute_file', 'args': (gdesk_startup, console_id)}
        qapp.cmdserver.cmd_queue.put(cmd)        

    if not pictures is None:
        cmd = {'cmd': 'open_images', 'args': pictures}
        qapp.cmdserver.cmd_queue.put(cmd)            
        
    cmd = config.get('init_command')       
    qapp.cmdserver.cmd_queue.put(cmd)
    
    qapp.cmdserver.start_queue_loop(qapp)
    
    if config['watcher']:
        qapp.cmdserver.start(qapp)    
        
    qapp.exec_()
    
    #Kill all the children
    if not config.get('keep_children', False):
        parent = psutil.Process(os.getpid())
        for child in parent.children(recursive=True):
            child.kill()
        
    from pylab import plt
    plt.close('all')
    
    sys.stdout = sys.__stdout__
    sys.stderr = sys.__stderr__
    print(f'Exiting {PROGNAME}. Releasing lock.')   
    shell.logdir.release_lock_file()    
