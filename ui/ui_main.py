# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'main.ui'
##
## Created by: Qt User Interface Compiler version 6.12.1
##
## WARNING! All changes made in this file will be lost when recompiling UI file!
################################################################################

from PySide6.QtCore import (QCoreApplication, QDate, QDateTime, QLocale,
    QMetaObject, QObject, QPoint, QRect,
    QSize, QTime, QUrl, Qt)
from PySide6.QtGui import (QAction, QBrush, QColor, QConicalGradient,
    QCursor, QFont, QFontDatabase, QGradient,
    QIcon, QImage, QKeySequence, QLinearGradient,
    QPainter, QPalette, QPixmap, QRadialGradient,
    QTransform)
from PySide6.QtWidgets import (QAbstractItemView, QAbstractScrollArea, QApplication, QCheckBox,
    QComboBox, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMainWindow, QMenu, QMenuBar,
    QPushButton, QSizePolicy, QSpacerItem, QStackedWidget,
    QStatusBar, QTableView, QTextEdit, QTreeView,
    QVBoxLayout, QWidget)

from window.connection_combo import ConnectionComboBox

class Ui_MainWindow(object):
    def setupUi(self, MainWindow):
        if not MainWindow.objectName():
            MainWindow.setObjectName(u"MainWindow")
        MainWindow.resize(756, 598)
        icon = QIcon()
        icon.addFile(u"../resource/icons/icons.icns", QSize(), QIcon.Mode.Normal, QIcon.State.Off)
        MainWindow.setWindowIcon(icon)
        self.actionAdd = QAction(MainWindow)
        self.actionAdd.setObjectName(u"actionAdd")
        self.actionFindDjangoKey = QAction(MainWindow)
        self.actionFindDjangoKey.setObjectName(u"actionFindDjangoKey")
        self.actionClearDjangoCache = QAction(MainWindow)
        self.actionClearDjangoCache.setObjectName(u"actionClearDjangoCache")
        self.actionContact = QAction(MainWindow)
        self.actionContact.setObjectName(u"actionContact")
        self.centralwidget = QWidget(MainWindow)
        self.centralwidget.setObjectName(u"centralwidget")
        self.verticalLayout = QVBoxLayout(self.centralwidget)
        self.verticalLayout.setSpacing(4)
        self.verticalLayout.setObjectName(u"verticalLayout")
        self.horizontalLayout = QHBoxLayout()
        self.horizontalLayout.setSpacing(10)
        self.horizontalLayout.setObjectName(u"horizontalLayout")
        self.connectionList = ConnectionComboBox(self.centralwidget)
        self.connectionList.setObjectName(u"connectionList")

        self.horizontalLayout.addWidget(self.connectionList)

        self.connectButton = QPushButton(self.centralwidget)
        self.connectButton.setObjectName(u"connectButton")

        self.horizontalLayout.addWidget(self.connectButton)

        self.addButton = QPushButton(self.centralwidget)
        self.addButton.setObjectName(u"addButton")

        self.horizontalLayout.addWidget(self.addButton)

        self.editButton = QPushButton(self.centralwidget)
        self.editButton.setObjectName(u"editButton")

        self.horizontalLayout.addWidget(self.editButton)

        self.cloneButton = QPushButton(self.centralwidget)
        self.cloneButton.setObjectName(u"cloneButton")

        self.horizontalLayout.addWidget(self.cloneButton)

        self.deleteButton = QPushButton(self.centralwidget)
        self.deleteButton.setObjectName(u"deleteButton")
        self.deleteButton.setEnabled(True)

        self.horizontalLayout.addWidget(self.deleteButton)

        self.horizontalLayout.setStretch(0, 3)
        self.horizontalLayout.setStretch(1, 1)
        self.horizontalLayout.setStretch(2, 1)
        self.horizontalLayout.setStretch(3, 1)
        self.horizontalLayout.setStretch(4, 1)
        self.horizontalLayout.setStretch(5, 1)

        self.verticalLayout.addLayout(self.horizontalLayout)

        self.horizontalLayout_2 = QHBoxLayout()
        self.horizontalLayout_2.setSpacing(10)
        self.horizontalLayout_2.setObjectName(u"horizontalLayout_2")
        self.dbList = QComboBox(self.centralwidget)
        self.dbList.setObjectName(u"dbList")

        self.horizontalLayout_2.addWidget(self.dbList)

        self.TypeLabel = QLabel(self.centralwidget)
        self.TypeLabel.setObjectName(u"TypeLabel")

        self.horizontalLayout_2.addWidget(self.TypeLabel, 0, Qt.AlignRight)

        self.typeShowInput = QLineEdit(self.centralwidget)
        self.typeShowInput.setObjectName(u"typeShowInput")
        self.typeShowInput.setEnabled(True)
        self.typeShowInput.setReadOnly(True)

        self.horizontalLayout_2.addWidget(self.typeShowInput)

        self.ttlLabel = QLabel(self.centralwidget)
        self.ttlLabel.setObjectName(u"ttlLabel")

        self.horizontalLayout_2.addWidget(self.ttlLabel, 0, Qt.AlignRight)

        self.ttlShowEditInput = QLineEdit(self.centralwidget)
        self.ttlShowEditInput.setObjectName(u"ttlShowEditInput")

        self.horizontalLayout_2.addWidget(self.ttlShowEditInput)

        self.saveContentButton = QPushButton(self.centralwidget)
        self.saveContentButton.setObjectName(u"saveContentButton")
        self.saveContentButton.setEnabled(True)

        self.horizontalLayout_2.addWidget(self.saveContentButton)

        self.refreshContentButton = QPushButton(self.centralwidget)
        self.refreshContentButton.setObjectName(u"refreshContentButton")
        self.refreshContentButton.setEnabled(True)

        self.horizontalLayout_2.addWidget(self.refreshContentButton)

        self.horizontalLayout_2.setStretch(0, 4)
        self.horizontalLayout_2.setStretch(1, 1)
        self.horizontalLayout_2.setStretch(2, 1)
        self.horizontalLayout_2.setStretch(3, 1)
        self.horizontalLayout_2.setStretch(4, 2)
        self.horizontalLayout_2.setStretch(5, 1)
        self.horizontalLayout_2.setStretch(6, 1)

        self.verticalLayout.addLayout(self.horizontalLayout_2)

        self.horizontalLayout_7 = QHBoxLayout()
        self.horizontalLayout_7.setSpacing(10)
        self.horizontalLayout_7.setObjectName(u"horizontalLayout_7")
        self.verticalLayout_7 = QVBoxLayout()
        self.verticalLayout_7.setSpacing(4)
        self.verticalLayout_7.setObjectName(u"verticalLayout_7")
        self.keySearchRow = QWidget(self.centralwidget)
        self.keySearchRow.setObjectName(u"keySearchRow")
        self.keySearchLayout = QHBoxLayout(self.keySearchRow)
        self.keySearchLayout.setObjectName(u"keySearchLayout")
        self.keySearchLayout.setContentsMargins(0, 0, 0, 0)
        self.searchInput = QLineEdit(self.keySearchRow)
        self.searchInput.setObjectName(u"searchInput")
        self.searchInput.setClearButtonEnabled(True)

        self.keySearchLayout.addWidget(self.searchInput)


        self.verticalLayout_7.addWidget(self.keySearchRow)

        self.keyList = QTreeView(self.centralwidget)
        self.keyList.setObjectName(u"keyList")
        self.keyList.setEditTriggers(QAbstractItemView.DoubleClicked)
        self.keyList.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.keyList.setUniformRowHeights(True)
        self.keyList.header().setVisible(False)

        self.verticalLayout_7.addWidget(self.keyList)

        self.loadMoreKeyButton = QPushButton(self.centralwidget)
        self.loadMoreKeyButton.setObjectName(u"loadMoreKeyButton")

        self.verticalLayout_7.addWidget(self.loadMoreKeyButton)

        self.horizontalLayout_6 = QHBoxLayout()
        self.horizontalLayout_6.setSpacing(10)
        self.horizontalLayout_6.setObjectName(u"horizontalLayout_6")
        self.addKeyButton = QPushButton(self.centralwidget)
        self.addKeyButton.setObjectName(u"addKeyButton")

        self.horizontalLayout_6.addWidget(self.addKeyButton)

        self.refreshKeysButton = QPushButton(self.centralwidget)
        self.refreshKeysButton.setObjectName(u"refreshKeysButton")

        self.horizontalLayout_6.addWidget(self.refreshKeysButton)


        self.verticalLayout_7.addLayout(self.horizontalLayout_6)

        self.keyTreeLayout = QHBoxLayout()
        self.keyTreeLayout.setSpacing(10)
        self.keyTreeLayout.setObjectName(u"keyTreeLayout")
        self.treeCheckBox = QCheckBox(self.centralwidget)
        self.treeCheckBox.setObjectName(u"treeCheckBox")
        self.treeCheckBox.setChecked(True)

        self.keyTreeLayout.addWidget(self.treeCheckBox)

        self.expandAllButton = QPushButton(self.centralwidget)
        self.expandAllButton.setObjectName(u"expandAllButton")

        self.keyTreeLayout.addWidget(self.expandAllButton)

        self.collapseAllButton = QPushButton(self.centralwidget)
        self.collapseAllButton.setObjectName(u"collapseAllButton")

        self.keyTreeLayout.addWidget(self.collapseAllButton)

        self.keyTreeLayout.setStretch(1, 1)
        self.keyTreeLayout.setStretch(2, 1)

        self.verticalLayout_7.addLayout(self.keyTreeLayout)


        self.horizontalLayout_7.addLayout(self.verticalLayout_7)

        self.stackedContents = QStackedWidget(self.centralwidget)
        self.stackedContents.setObjectName(u"stackedContents")
        self.infoTablePage = QWidget()
        self.infoTablePage.setObjectName(u"infoTablePage")
        self.verticalLayout_3 = QVBoxLayout(self.infoTablePage)
        self.verticalLayout_3.setSpacing(4)
        self.verticalLayout_3.setObjectName(u"verticalLayout_3")
        self.verticalLayout_3.setContentsMargins(0, 0, 0, 0)
        self.infoRow = QWidget(self.infoTablePage)
        self.infoRow.setObjectName(u"infoRow")
        self.horizontalLayout_5 = QHBoxLayout(self.infoRow)
        self.horizontalLayout_5.setObjectName(u"horizontalLayout_5")
        self.horizontalLayout_5.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel(self.infoRow)
        self.label.setObjectName(u"label")

        self.horizontalLayout_5.addWidget(self.label)

        self.horizontalSpacer_3 = QSpacerItem(288, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.horizontalLayout_5.addItem(self.horizontalSpacer_3)

        self.infoSearchLineEdit = QLineEdit(self.infoRow)
        self.infoSearchLineEdit.setObjectName(u"infoSearchLineEdit")

        self.horizontalLayout_5.addWidget(self.infoSearchLineEdit)


        self.verticalLayout_3.addWidget(self.infoRow)

        self.infoTable = QTableView(self.infoTablePage)
        self.infoTable.setObjectName(u"infoTable")

        self.verticalLayout_3.addWidget(self.infoTable)

        self.stackedContents.addWidget(self.infoTablePage)
        self.contentStrEditPage = QWidget()
        self.contentStrEditPage.setObjectName(u"contentStrEditPage")
        self.contentStrEditPage.setAutoFillBackground(False)
        self.verticalLayout_2 = QVBoxLayout(self.contentStrEditPage)
        self.verticalLayout_2.setSpacing(4)
        self.verticalLayout_2.setObjectName(u"verticalLayout_2")
        self.verticalLayout_2.setContentsMargins(0, 0, 0, 0)
        self.contentStrRow = QWidget(self.contentStrEditPage)
        self.contentStrRow.setObjectName(u"contentStrRow")
        self.horizontalLayout_4 = QHBoxLayout(self.contentStrRow)
        self.horizontalLayout_4.setObjectName(u"horizontalLayout_4")
        self.horizontalLayout_4.setContentsMargins(0, 0, 0, 0)
        self.contentTypeList = QComboBox(self.contentStrRow)
        self.contentTypeList.addItem(u"Auto")
        self.contentTypeList.addItem(u"Plain text")
        self.contentTypeList.addItem(u"JSON")
        self.contentTypeList.addItem(u"Pickle")
        self.contentTypeList.addItem(u"MessagePack")
        self.contentTypeList.setObjectName(u"contentTypeList")

        self.horizontalLayout_4.addWidget(self.contentTypeList)

        self.sizeLabel = QLabel(self.contentStrRow)
        self.sizeLabel.setObjectName(u"sizeLabel")

        self.horizontalLayout_4.addWidget(self.sizeLabel)

        self.djangoKeyLabel = QLabel(self.contentStrRow)
        self.djangoKeyLabel.setObjectName(u"djangoKeyLabel")

        self.horizontalLayout_4.addWidget(self.djangoKeyLabel)

        self.djangoKeyEdit = QLineEdit(self.contentStrRow)
        self.djangoKeyEdit.setObjectName(u"djangoKeyEdit")
        self.djangoKeyEdit.setFrame(False)
        self.djangoKeyEdit.setReadOnly(True)

        self.horizontalLayout_4.addWidget(self.djangoKeyEdit)

        self.horizontalSpacer_2 = QSpacerItem(0, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.horizontalLayout_4.addItem(self.horizontalSpacer_2)

        self.horizontalLayout_4.setStretch(3, 1)

        self.verticalLayout_2.addWidget(self.contentStrRow)

        self.contentStrEdit = QTextEdit(self.contentStrEditPage)
        self.contentStrEdit.setObjectName(u"contentStrEdit")
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(self.contentStrEdit.sizePolicy().hasHeightForWidth())
        self.contentStrEdit.setSizePolicy(sizePolicy)
        self.contentStrEdit.setAutoFillBackground(False)

        self.verticalLayout_2.addWidget(self.contentStrEdit)

        self.stackedContents.addWidget(self.contentStrEditPage)
        self.contentTablePage = QWidget()
        self.contentTablePage.setObjectName(u"contentTablePage")
        sizePolicy1 = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        sizePolicy1.setHorizontalStretch(0)
        sizePolicy1.setVerticalStretch(0)
        sizePolicy1.setHeightForWidth(self.contentTablePage.sizePolicy().hasHeightForWidth())
        self.contentTablePage.setSizePolicy(sizePolicy1)
        self.contentTablePage.setAutoFillBackground(False)
        self.verticalLayout_6 = QVBoxLayout(self.contentTablePage)
        self.verticalLayout_6.setSpacing(4)
        self.verticalLayout_6.setObjectName(u"verticalLayout_6")
        self.verticalLayout_6.setContentsMargins(0, 0, 0, 0)
        self.contentTableRow = QWidget(self.contentTablePage)
        self.contentTableRow.setObjectName(u"contentTableRow")
        self.horizontalLayout_3 = QHBoxLayout(self.contentTableRow)
        self.horizontalLayout_3.setObjectName(u"horizontalLayout_3")
        self.horizontalLayout_3.setContentsMargins(0, 0, 0, 0)
        self.addMemberButton = QPushButton(self.contentTableRow)
        self.addMemberButton.setObjectName(u"addMemberButton")

        self.horizontalLayout_3.addWidget(self.addMemberButton)

        self.maxLabel = QLabel(self.contentTableRow)
        self.maxLabel.setObjectName(u"maxLabel")

        self.horizontalLayout_3.addWidget(self.maxLabel)

        self.maxLineEdit = QLineEdit(self.contentTableRow)
        self.maxLineEdit.setObjectName(u"maxLineEdit")

        self.horizontalLayout_3.addWidget(self.maxLineEdit)

        self.minLabel = QLabel(self.contentTableRow)
        self.minLabel.setObjectName(u"minLabel")

        self.horizontalLayout_3.addWidget(self.minLabel)

        self.minLineEdit = QLineEdit(self.contentTableRow)
        self.minLineEdit.setObjectName(u"minLineEdit")

        self.horizontalLayout_3.addWidget(self.minLineEdit)

        self.scanSearchLineEdit = QLineEdit(self.contentTableRow)
        self.scanSearchLineEdit.setObjectName(u"scanSearchLineEdit")

        self.horizontalLayout_3.addWidget(self.scanSearchLineEdit)

        self.horizontalSpacer = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.horizontalLayout_3.addItem(self.horizontalSpacer)


        self.verticalLayout_6.addWidget(self.contentTableRow)

        self.contentTable = QTableView(self.contentTablePage)
        self.contentTable.setObjectName(u"contentTable")
        sizePolicy.setHeightForWidth(self.contentTable.sizePolicy().hasHeightForWidth())
        self.contentTable.setSizePolicy(sizePolicy)
        self.contentTable.setSizeAdjustPolicy(QAbstractScrollArea.AdjustIgnored)
        self.contentTable.setEditTriggers(QAbstractItemView.DoubleClicked)
        self.contentTable.horizontalHeader().setCascadingSectionResizes(True)
        self.contentTable.horizontalHeader().setDefaultSectionSize(100)

        self.verticalLayout_6.addWidget(self.contentTable)

        self.loadMoreContentButton = QPushButton(self.contentTablePage)
        self.loadMoreContentButton.setObjectName(u"loadMoreContentButton")

        self.verticalLayout_6.addWidget(self.loadMoreContentButton)

        self.stackedContents.addWidget(self.contentTablePage)

        self.horizontalLayout_7.addWidget(self.stackedContents)

        self.horizontalLayout_7.setStretch(0, 1)
        self.horizontalLayout_7.setStretch(1, 2)

        self.verticalLayout.addLayout(self.horizontalLayout_7)

        MainWindow.setCentralWidget(self.centralwidget)
        self.menubar = QMenuBar(MainWindow)
        self.menubar.setObjectName(u"menubar")
        self.menubar.setGeometry(QRect(0, 0, 756, 24))
        self.menubar.setDefaultUp(True)
        self.menuConnects = QMenu(self.menubar)
        self.menuConnects.setObjectName(u"menuConnects")
        self.menuKeys = QMenu(self.menubar)
        self.menuKeys.setObjectName(u"menuKeys")
        self.menuHelp = QMenu(self.menubar)
        self.menuHelp.setObjectName(u"menuHelp")
        MainWindow.setMenuBar(self.menubar)
        self.statusbar = QStatusBar(MainWindow)
        self.statusbar.setObjectName(u"statusbar")
        MainWindow.setStatusBar(self.statusbar)

        self.menubar.addAction(self.menuConnects.menuAction())
        self.menubar.addAction(self.menuKeys.menuAction())
        self.menubar.addAction(self.menuHelp.menuAction())
        self.menuConnects.addAction(self.actionAdd)
        self.menuKeys.addAction(self.actionFindDjangoKey)
        self.menuKeys.addAction(self.actionClearDjangoCache)
        self.menuHelp.addAction(self.actionContact)

        self.retranslateUi(MainWindow)

        self.stackedContents.setCurrentIndex(0)


        QMetaObject.connectSlotsByName(MainWindow)
    # setupUi

    def retranslateUi(self, MainWindow):
        MainWindow.setWindowTitle(QCoreApplication.translate("MainWindow", u"Reedis", None))
        self.actionAdd.setText(QCoreApplication.translate("MainWindow", u"Add", None))
        self.actionFindDjangoKey.setText(QCoreApplication.translate("MainWindow", u"Find Django Key\u2026", None))
#if QT_CONFIG(shortcut)
        self.actionFindDjangoKey.setShortcut(QCoreApplication.translate("MainWindow", u"Ctrl+G", None))
#endif // QT_CONFIG(shortcut)
        self.actionClearDjangoCache.setText(QCoreApplication.translate("MainWindow", u"Clear Django Cache\u2026", None))
        self.actionContact.setText(QCoreApplication.translate("MainWindow", u"Contact", None))
        self.connectButton.setText(QCoreApplication.translate("MainWindow", u"Connect", None))
        self.addButton.setText(QCoreApplication.translate("MainWindow", u"Add", None))
        self.editButton.setText(QCoreApplication.translate("MainWindow", u"Edit", None))
#if QT_CONFIG(tooltip)
        self.cloneButton.setToolTip(QCoreApplication.translate("MainWindow", u"Add a connection starting from a copy of this one", None))
#endif // QT_CONFIG(tooltip)
        self.cloneButton.setText(QCoreApplication.translate("MainWindow", u"Clone", None))
        self.deleteButton.setText(QCoreApplication.translate("MainWindow", u"Delete", None))
        self.TypeLabel.setText(QCoreApplication.translate("MainWindow", u"Type", None))
        self.typeShowInput.setPlaceholderText("")
        self.ttlLabel.setText(QCoreApplication.translate("MainWindow", u"TTL", None))
        self.ttlShowEditInput.setPlaceholderText("")
        self.saveContentButton.setText(QCoreApplication.translate("MainWindow", u"Save", None))
        self.refreshContentButton.setText(QCoreApplication.translate("MainWindow", u"Refresh", None))
#if QT_CONFIG(tooltip)
        self.searchInput.setToolTip(QCoreApplication.translate("MainWindow", u"Typing filters the loaded keys; Return searches the whole db", None))
#endif // QT_CONFIG(tooltip)
        self.searchInput.setPlaceholderText(QCoreApplication.translate("MainWindow", u"Filter keys, Return: whole db", None))
        self.loadMoreKeyButton.setText(QCoreApplication.translate("MainWindow", u"Load More", None))
        self.addKeyButton.setText(QCoreApplication.translate("MainWindow", u"Add Key", None))
        self.refreshKeysButton.setText(QCoreApplication.translate("MainWindow", u"Refresh Keys", None))
#if QT_CONFIG(tooltip)
        self.treeCheckBox.setToolTip(QCoreApplication.translate("MainWindow", u"Group keys into folders by \":\"", None))
#endif // QT_CONFIG(tooltip)
        self.treeCheckBox.setText(QCoreApplication.translate("MainWindow", u"Tree", None))
#if QT_CONFIG(tooltip)
        self.expandAllButton.setToolTip(QCoreApplication.translate("MainWindow", u"Open every folder", None))
#endif // QT_CONFIG(tooltip)
        self.expandAllButton.setText(QCoreApplication.translate("MainWindow", u"Expand All", None))
#if QT_CONFIG(tooltip)
        self.collapseAllButton.setToolTip(QCoreApplication.translate("MainWindow", u"Close every folder", None))
#endif // QT_CONFIG(tooltip)
        self.collapseAllButton.setText(QCoreApplication.translate("MainWindow", u"Collapse All", None))
        self.label.setText(QCoreApplication.translate("MainWindow", u"Redis Info List", None))
        self.infoSearchLineEdit.setText("")
        self.infoSearchLineEdit.setPlaceholderText(QCoreApplication.translate("MainWindow", u"Search Key", None))

        self.sizeLabel.setText(QCoreApplication.translate("MainWindow", u"Size: 0", None))
        self.djangoKeyLabel.setText(QCoreApplication.translate("MainWindow", u"Django key:", None))
        self.addMemberButton.setText(QCoreApplication.translate("MainWindow", u"Add member", None))
        self.maxLabel.setText(QCoreApplication.translate("MainWindow", u"Max", None))
        self.maxLineEdit.setText(QCoreApplication.translate("MainWindow", u"+", None))
        self.minLabel.setText(QCoreApplication.translate("MainWindow", u"Min", None))
        self.minLineEdit.setText(QCoreApplication.translate("MainWindow", u"-", None))
        self.scanSearchLineEdit.setText("")
        self.scanSearchLineEdit.setPlaceholderText(QCoreApplication.translate("MainWindow", u"Enter to Search", None))
        self.loadMoreContentButton.setText(QCoreApplication.translate("MainWindow", u"Load More", None))
        self.menuConnects.setTitle(QCoreApplication.translate("MainWindow", u"Connects", None))
        self.menuKeys.setTitle(QCoreApplication.translate("MainWindow", u"Keys", None))
        self.menuHelp.setTitle(QCoreApplication.translate("MainWindow", u"Help", None))
    # retranslateUi

