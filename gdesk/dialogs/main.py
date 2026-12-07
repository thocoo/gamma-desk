import sys, os
import logging
from pathlib import Path

from qtpy import QtGui, QtWidgets, QtCore
from qtpy.QtCore import Qt

from .. import config, gui, __release__, PROGNAME, DOC_HTML
from ..core import conf
from ..console import restart

from .about import AboutScreen
from ..panels.base import BasePanel
from ..ezdock.laystruct import LayoutStruct
from ..dicttree.widgets import DictionaryTreeDialog

logger = logging.getLogger(__name__)
respath = Path(config['respath'])
ICP = config.get('icon_px_folder', 'px16')


class NewPanelMenu(QtWidgets.QMenu):

    def __init__(self, parent=None, showIcon=False):
        super().__init__('New', parent)
        self.showpos = None
        if showIcon:
            self.setIcon(QtGui.QIcon(str(respath / 'icons' / ICP / 'application_add.png')))

        self.initactions()
        self.aboutToShow.connect(self.onAboutToShow)

    @property
    def panels(self):
        return QtWidgets.QApplication.instance().panels

    def onAboutToShow(self):
        self.showpos = QtGui.QCursor().pos()
        self.initactions()

    def initactions(self):
        self.clear()

        if not self.showpos:
            self.showpos = QtGui.QCursor().pos()

        panelClasses = BasePanel.userPanelClasses()

        self.liveActions = []

        for category, catPanelClasses in panelClasses.items():
            catMenu = QtWidgets.QMenu(category, self)
            self.addMenu(catMenu)
            for panelClass in catPanelClasses:
                if not panelClass.userVisible: continue
                try:
                    panelShortName =  panelClass.panelShortName
                except:
                    panelShortName = 'unkown'

                action = QtWidgets.QAction(f'{panelShortName} <{panelClass.__qualname__}>')

                if hasattr(panelClass, 'classIconFile'):
                    action.setIcon(QtGui.QIcon(panelClass.classIconFile))

                action.triggered.connect(CachedArgCall(self.newPanel, panelClass, self.parent().windowName, self.showpos))
                catMenu.addAction(action)
                self.liveActions.append(action)

    def newPanel(self, panelClass, windowName, showpos=None):
        if panelClass.panelCategory == 'plot':
            import pylab
            fig = pylab.figure()
        else:
            self.panels.new_panel(panelClass, windowName)


class PanelMenu(QtWidgets.QMenu):

    def __init__(self, parent=None, showIcon=False):
        super().__init__('Panel', parent)
        if showIcon:
            self.setIcon(QtGui.QIcon(str(respath / 'icons' / ICP / 'application_get.png')))
        self.initactions()
        self.aboutToShow.connect(self.onAboutToShow)

    def onAboutToShow(self):
        if not hasattr(gui, 'qapp'): return
        self.initactions()

    @property
    def panels(self):
        return QtWidgets.QApplication.instance().panels

    def preview(self):
        self.previews = PanelsFloatingPreviews()
        self.previews.preview()
        self.previews.exec_()

        self.previews.selectedPanel.select()
        self.previews.selectedPanel.show_me()

    def initactions(self):
        self.clear()        

        self.liveActions = []

        app = getattr(gui, "qapp", None)
        if app:
            keyseq = app.menuCallShortCuts['main'].get(('panel', 'previews...'), 'n/a')
            action = QtWidgets.QAction(f'Previews...\t{keyseq}', triggered=self.preview)
            self.addAction(action)
            self.liveActions.append(action)
            self.addSeparator()
        else:
            # Not sure why, but this helps to bring the menu into existence.
            self.addMenu("(in progress)")

        for category in self.panels.keys():
            panels = self.panels[category]
            selected_panid = self.panels.selected(category, panel=False)
            for panid in sorted(panels.keys()):

                panel = self.panels[category][panid]
                if panel.panid == selected_panid:
                    action = QtWidgets.QAction('*' + panel.windowTitle())
                else:
                    action = QtWidgets.QAction(panel.windowTitle())
                action.triggered.connect(CachedArgCall(self.showPanel, panel))
                action.setCheckable(True)
                action.setIcon(create_icon_with_disabled_mode(panel.classIconFile))

                if panel.panid == selected_panid:
                    action.setChecked(True)
                else:
                    action.setChecked(False)

                self.addAction(action)
                self.liveActions.append(action)

    def showPanel(self, panel):
        panel.show_me()
        panel.select()


class WindowMenu(QtWidgets.QMenu):

    def __init__(self, parent=None, showIcon=False):
        super().__init__('Window', parent)
        if showIcon:
            self.setIcon(QtGui.QIcon(str(respath / 'icons' / ICP / 'application_double.png')))
        self.initactions()
        self.aboutToShow.connect(self.onAboutToShow)

    @property
    def windows(self):
        return QtWidgets.QApplication.instance().windows

    def onAboutToShow(self):
        if not hasattr(gui, 'qapp'): return
        self.initactions()

    def preview(self):
        self.previews = WindowsFloatingPreviews()
        self.previews.preview()
        self.previews.exec_()

    def initactions(self):
        self.clear()

        self.liveActions = []

        app = getattr(gui, "qapp", None)
        if app:
            keyseq = gui.qapp.menuCallShortCuts['main'].get(('window', 'previews...'), 'n/a')
            action = QtWidgets.QAction(f'Previews...\t{keyseq}', triggered=self.preview)
            self.addAction(action)
            self.liveActions.append(action)
            self.addSeparator()
        else:
            # Not sure why, but this helps to bring the menu into existence.
            self.addMenu("(in progress)")

        for window_name in self.windows.keys():
            window = self.windows[window_name]
            action = QtWidgets.QAction(window_name)
            action.triggered.connect(CachedArgCall(self.showWindow, window))
            self.addAction(action)
            self.liveActions.append(action)

    def showWindow(self, window):
        window.show()
        window.raise_()


class CachedArgCall(object):
    def __init__(self, caller, *args, **kwargs):
        self.caller = caller
        self.args = args
        self.kwargs = kwargs

    def __call__(self):
        self.caller(*self.args, **self.kwargs)
     

def create_icon_with_disabled_mode(png_path: str) -> QtGui.QIcon:
    icon = QtGui.QIcon()

    # Load original pixmap
    color_pixmap = QtGui.QPixmap(png_path)

    # Add color version for normal mode
    icon.addPixmap(color_pixmap, state=QtGui.QIcon.State.On)

    # Create grayscale version
    gray_image = color_pixmap.toImage().convertToFormat(
        QtGui.QImage.Format.Format_Grayscale8
    )
    gray_pixmap = QtGui.QPixmap.fromImage(gray_image)

    # Add gray version for disabled mode
    icon.addPixmap(gray_pixmap, state=QtGui.QIcon.State.Off)

    return icon


class LayoutMenu(QtWidgets.QMenu):

    def __init__(self, parent=None, showIcon=False):
        super().__init__('Layout', parent)
        if showIcon:
            self.setIcon(QtGui.QIcon(str(respath / 'icons' / ICP / 'layout_content.png')))

        self.initactions()
        self.aboutToShow.connect(self.onAboutToShow)

    @property
    def panels(self):
        return QtWidgets.QApplication.instance().panels

    def onAboutToShow(self):
        self.initactions()

    def initactions(self):
        self.clear()

        action = QtWidgets.QAction('Name Layout...', self, triggered=self.saveLayout)
        self.addAction(action)
        self.addSeparator()

        self.addLayoutActions(self)

    def addLayoutActions(self, parent=None):
        shortcuts = dict((v,k) for k,v in config['shortcuts']['layout'].items())
        prefix = config['shortcuts']['layout']['prefix']

        for name, layout in config['layout'].items():
            shortcut = shortcuts.get(name, None)
            if shortcut is None:
                action = QtWidgets.QAction(name, parent)
            else:
                action = QtWidgets.QAction(f'{name}\t{prefix}{shortcut}', parent)
            caller = self.panels.restore_state_from_config
            action.triggered.connect(CachedArgCall(caller, name))
            parent.addAction(action)

    def saveLayout(self):
        layout_name = gui.dialog.getstring('Give it a name')
        if layout_name == '': return
        if layout_name == 'base':
            gui.dialog.msgbox(f"You can't overwrite {layout_name}", icon='warn')
        else:
            config['layout'][layout_name] = gui.qapp.panels.ezm.get_perspective()


class MainDialog(QtWidgets.QMainWindow):

    def __init__(self, panels):
        super().__init__()
        self.setWindowTitle(f'{PROGNAME} v{__release__}')
        self.panels = panels
        self.tabs = QtWidgets.QTabWidget(self)
        self.setCentralWidget(self.tabs)

        self.panels_layout = PanelsLayout(self, panels)
        self.tabs.addTab(self.panels_layout, 'Layout')

        self.initMenu()
        self.callerWindow = None

    @property
    def qapp(self):
        return QtWidgets.QApplication.instance()

    @property
    def windowName(self):
        return None

    def initMenu(self):
        if sys.platform == "darwin":
            # Menu contains customizations; OS can't render those.
            # Display the menu inside the app.
            self.menuBar().setNativeMenuBar(False)

        self.appMenu = self.menuBar().addMenu("&Application")
        
        self.appMenu.addAction(QtWidgets.QAction("Start Command Server", self, triggered=self.startCommandServer))

        act = QtWidgets.QAction("Restart", self,
            triggered=self.restart,
            statusTip=f"Restart {PROGNAME}",
            icon=QtGui.QIcon(str(respath / 'icons' / ICP / 'recycle.png')))
        self.appMenu.addAction(act)

        act = QtWidgets.QAction("Exit", self, shortcut=QtGui.QKeySequence.Quit,
            statusTip=f"Exit {PROGNAME}",
            triggered=self.qapp.quit,
            icon=QtGui.QIcon(str(respath / 'icons' / ICP / 'door_out.png')))

        self.appMenu.addAction(act)

        self.newMenu = NewPanelMenu(self)
        self.menuBar().addMenu(self.newMenu)

        self.panelMenu = PanelMenu(self)
        self.menuBar().addMenu(self.panelMenu)

        self.windowMenu = WindowMenu(self)
        self.menuBar().addMenu(self.windowMenu)

        self.layoutMenu = LayoutMenu(self)
        self.menuBar().addMenu(self.layoutMenu)

        self.configMenu = self.menuBar().addMenu("Config")
        self.configMenu.addAction(QtWidgets.QAction("View Config", self, triggered=self.showConfig,
            icon=QtGui.QIcon(str(respath / 'icons' / ICP / 'page_gear.png'))))

        self.configMenu.addAction(QtWidgets.QAction("Save Config", self, triggered=self.saveConfig))        
        
        #matplotlib.rcsetup.all_backends
        #'module://gdesk.matplotbe'

        self.helpMenu = self.menuBar().addMenu("Help")

        helpAct = QtWidgets.QAction("&Help", self, triggered=self.help)
        helpAct.setIcon(QtGui.QIcon(str(respath / 'icons' / ICP / 'help.png')))
        self.helpMenu.addAction(helpAct)
        
        reportIssueAct = QtWidgets.QAction(f"Report Issue", self, triggered=self.reportIssue)
        reportIssueAct.setIcon(QtGui.QIcon(str(respath / 'icons' / ICP / 'bug.png')))
        self.helpMenu.addAction(reportIssueAct)

        aboutGhQtAct = QtWidgets.QAction(f"About {PROGNAME}", self, triggered=self.about)
        self.helpMenu.addAction(aboutGhQtAct)

        self.helpMenu.addAction(QtWidgets.QAction("License", self, triggered=self.license))

        infoGhQtAct = QtWidgets.QAction("Instance Info", self, triggered=self.info)
        infoGhQtAct.setIcon(QtGui.QIcon(str(respath / 'icons' / ICP / 'information.png')))
        self.helpMenu.addAction(infoGhQtAct)

        aboutQtAct = QtWidgets.QAction("About Qt", self, triggered=self.qapp.aboutQt)
        self.helpMenu.addAction(aboutQtAct)

    def refresh(self):
        self.panels_layout.refresh()

    def exec_(self, callerWindow=None):
        self.callerWindow = callerWindow
        self.raise_()
        self.qapp.setActiveWindow(self)
        self.showNormal()

    def accept(self):
        self.dismiss()

    def dismiss(self):
        """Put the dialog away: minimize it, or hide it if configured so."""
        if config.get('show_panels_dialog', True):
            self.showMinimized()
        else:
            self.hide()


    def startCommandServer(self):
        qapp = self.qapp

        if qapp.cmdserver.socket_loop:
            gui.msgbox(f'Already running on TCP port {qapp.cmdserver.port}')
            pass
            
        else:
            qapp.cmdserver.start(qapp)
            gui.msgbox(f'Started on TCP port {qapp.cmdserver.port }')        

    def restart(self):
        restart()

    def showConfig(self):
        dt = DictionaryTreeDialog(config)
        dt.edit()
        config.update(dt.to_dict_list())

    def saveConfig(self):
        path = gui.putfilename('JSON (*.json)', file=config['save_config_file'])
        conf.save_config_json(path)

    def help(self):
        print("Opening %s" % DOC_HTML)
        os.system('start "help" "%s"' % DOC_HTML)
        
    def reportIssue(self):
        os.system('start "issue" "https://github.com/thocoo/gamma-desk/issues"')

    def about(self):
        aboutScreen = AboutScreen()
        aboutScreen.exec_()

    def license(self):
        message = open(respath / 'LICENSE.txt', 'r').read()
        self.qapp.panels['console'][0].clear()
        print(80 * '=')
        print(message)
        print(37 * '=' + ' EOD ' + 38 * '=')
        self.qapp.panels['console'][0].show_me()

    def info(self):
        message = self.qapp.cmdserver.host_info()
        print(message)
        self.qapp.panels['console'][0].show_me()

    def closeEvent(self, event):
        allHidden = True
        for window in self.qapp.windows.values():
            if window.isVisible():
                allHidden = False
                break

        if allHidden or self.qapp.quitting:
            event.accept()

        else:
            self.dismiss()
            self.callerWindow = None
            event.ignore()


class PanelsFloatingPreviews(QtWidgets.QDialog):

    def __init__(self):
        super().__init__()
        self.thumbs = []

        vbox = QtWidgets.QVBoxLayout()
        self.setLayout(vbox)

        font = self.font()
        font.setPointSize(font.pointSize() * 2)

        self.caption = QtWidgets.QLabel('Panels')
        self.caption.setFont(font)
        self.caption.setAlignment(Qt.AlignHCenter | Qt.AlignVCenter)
        vbox.addWidget(self.caption)

        self.boxlay = QtWidgets.QGridLayout()
        vbox.addLayout(self.boxlay)

        self.setWindowFlag(Qt.FramelessWindowHint)
        self.setWindowFlag(Qt.WindowStaysOnTopHint)

    @property
    def panels(self):
        return QtWidgets.QApplication.instance().panels

    def preview(self):
        total = sum((len(pans) for cat, pans in self.panels.items()))
        colcount = int((total*16/9)**0.5)

        index = 0
        for cat in self.panels.keys():
            selectedId = self.panels.selected(cat, panel=False)
            for panid in sorted(self.panels[cat].keys()):
                panel = self.panels[cat][panid]
                pixmap = panel.grab().scaled(160, 160, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)

                thumb = QtWidgets.QToolButton()
                thumb.setToolButtonStyle(QtCore.Qt.ToolButtonTextUnderIcon)
                thumb.setIcon(QtGui.QIcon(pixmap))
                thumb.setIconSize(pixmap.rect().size())
                thumb.setText(panel.short_title)
                if panel.panid == selectedId:
                    thumb.setDown(True)
                thumb.setToolTip(panel.long_title)
                thumb.clicked.connect(CachedArgCall(self.showPanel, panel))

                self.thumbs.append(thumb)

                self.boxlay.addWidget(thumb, index // colcount, index % colcount)

                index += 1

    def showPanel(self, panel):
        for thumb in self.thumbs:
            thumb.setParent(None)
            thumb.hide()

        self.thumbs = []
        self.hide()

        self.selectedPanel = panel


class WindowsFloatingPreviews(QtWidgets.QDialog):

    def __init__(self):
        super().__init__()
        self.thumbs = []

        self.setLayout(QtWidgets.QVBoxLayout())

        font = self.font()
        font.setPointSize(font.pointSize() * 2)

        self.caption = QtWidgets.QLabel('Windows')
        self.caption.setFont(font)
        self.caption.setAlignment(Qt.AlignHCenter | Qt.AlignVCenter)
        self.layout().addWidget(self.caption)

        self.boxlay = QtWidgets.QGridLayout()
        self.layout().addLayout(self.boxlay)

        self.setWindowFlag(Qt.FramelessWindowHint)
        self.setWindowFlag(Qt.WindowStaysOnTopHint)

    @property
    def windows(self):
        return QtWidgets.QApplication.instance().windows

    def preview(self):
        total = len(self.windows.items())
        colcount = int((total*16/9)**0.5)

        index = 0
        for window in self.windows.values():
            pixmap = window.grab().scaled(160, 160, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)

            thumb = QtWidgets.QToolButton()
            thumb.setToolButtonStyle(QtCore.Qt.ToolButtonTextUnderIcon)
            thumb.setIcon(QtGui.QIcon(pixmap))
            thumb.setIconSize(pixmap.rect().size())
            #thumb.setText(window.windowTitle())
            thumb.setText(window.name)
            thumb.setToolTip(window.windowTitle())
            thumb.clicked.connect(CachedArgCall(self.showWindow, window))

            self.thumbs.append(thumb)

            self.boxlay.addWidget(thumb, index // colcount, index % colcount)

            index += 1

        #self.show()

    def showWindow(self, window):
        window.showNormal()
        window.raise_()

        for thumb in self.thumbs:
            thumb.hide()

        self.thumbs = []
        self.hide()


class LayoutList(QtWidgets.QListWidget):

    def __init__(self, parent):
        super().__init__(parent=parent)
        self.currentItemChanged.connect(self.changeItem)

    def changeItem(self, item):
        if item is None: return
        layout = config['layout'][item.name]
        text = ''
        ls = LayoutStruct()
        for window in layout["windows"]:
            text += f'window: {window["name"]}\n'
            ls.root = window["docks"]
            text += ls.describe() + '\n\n'
        self.parent().parent().preview.setPlainText(text)


class PanelsLayout(QtWidgets.QWidget):

    def __init__(self, dialog, panels):
        super().__init__(parent=dialog)
        self.dialog = dialog
        self.panels = panels
        self.layout_list = LayoutList(self)
        self.preview = QtWidgets.QPlainTextEdit(self)
        console_font = QtGui.QFont(config['console']['font'], pointSize=config['console']['fontsize'])
        self.preview.setFont(console_font)
        self.preview.setWordWrapMode(QtGui.QTextOption.NoWrap)

        self.vbox = QtWidgets.QVBoxLayout()
        self.setLayout(self.vbox)

        self.box = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.vbox.addWidget(self.box)

        self.box.addWidget(self.layout_list)
        self.box.addWidget(self.preview)

        self.loadBtn = QtWidgets.QPushButton('Load')
        self.loadBtn.clicked.connect(self.loadLayout)

        hbox = QtWidgets.QHBoxLayout()
        hbox.addWidget(self.loadBtn)
        self.vbox.addLayout(hbox)
        self.refresh()

    def refresh(self):
        self.layout_list.clear()
        shortcuts = dict((v,k) for k,v in config['shortcuts']['layout'].items())
        for name, layout in config['layout'].items():
            description = layout.get('description', 'no description')
            if shortcuts.get(name, None):
                description += f"\n    [Ctrl+F{shortcuts.get(name, None)}]"
            item = QtWidgets.QListWidgetItem(f'{name}:\n     {description}')
            item.name = name
            self.layout_list.addItem(item)

    def loadLayout(self):
        item = self.layout_list.selectedItems()[0]
        self.panels.restore_state_from_config(item.name)
        self.dialog.accept()
