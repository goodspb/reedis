# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'find_django_key.ui'
##
## Created by: Qt User Interface Compiler version 6.12.1
##
## WARNING! All changes made in this file will be lost when recompiling UI file!
################################################################################

from PySide6.QtCore import (QCoreApplication, QDate, QDateTime, QLocale,
    QMetaObject, QObject, QPoint, QRect,
    QSize, QTime, QUrl, Qt)
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QCursor,
    QFont, QFontDatabase, QGradient, QIcon,
    QImage, QKeySequence, QLinearGradient, QPainter,
    QPalette, QPixmap, QRadialGradient, QTransform)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QDialog, QDialogButtonBox,
    QLabel, QLineEdit, QSizePolicy, QVBoxLayout,
    QWidget)

class Ui_FindDjangoKeyDialog(object):
    def setupUi(self, FindDjangoKeyDialog):
        if not FindDjangoKeyDialog.objectName():
            FindDjangoKeyDialog.setObjectName(u"FindDjangoKeyDialog")
        FindDjangoKeyDialog.resize(420, 110)
        self.verticalLayout = QVBoxLayout(FindDjangoKeyDialog)
        self.verticalLayout.setObjectName(u"verticalLayout")
        self.label = QLabel(FindDjangoKeyDialog)
        self.label.setObjectName(u"label")

        self.verticalLayout.addWidget(self.label)

        self.keyNameInput = QLineEdit(FindDjangoKeyDialog)
        self.keyNameInput.setObjectName(u"keyNameInput")

        self.verticalLayout.addWidget(self.keyNameInput)

        self.buttonBox = QDialogButtonBox(FindDjangoKeyDialog)
        self.buttonBox.setObjectName(u"buttonBox")
        self.buttonBox.setStandardButtons(QDialogButtonBox.Cancel|QDialogButtonBox.Ok)

        self.verticalLayout.addWidget(self.buttonBox)


        self.retranslateUi(FindDjangoKeyDialog)
        self.buttonBox.accepted.connect(FindDjangoKeyDialog.accept)
        self.buttonBox.rejected.connect(FindDjangoKeyDialog.reject)

        QMetaObject.connectSlotsByName(FindDjangoKeyDialog)
    # setupUi

    def retranslateUi(self, FindDjangoKeyDialog):
        FindDjangoKeyDialog.setWindowTitle(QCoreApplication.translate("FindDjangoKeyDialog", u"Find Django Key", None))
        self.label.setText(QCoreApplication.translate("FindDjangoKeyDialog", u"Key name, as passed to cache.get():", None))
    # retranslateUi

