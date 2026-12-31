# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'clear_django_cache.ui'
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
    QFormLayout, QLabel, QLineEdit, QSizePolicy,
    QVBoxLayout, QWidget)

class Ui_ClearDjangoCacheDialog(object):
    def setupUi(self, ClearDjangoCacheDialog):
        if not ClearDjangoCacheDialog.objectName():
            ClearDjangoCacheDialog.setObjectName(u"ClearDjangoCacheDialog")
        ClearDjangoCacheDialog.resize(420, 150)
        self.verticalLayout = QVBoxLayout(ClearDjangoCacheDialog)
        self.verticalLayout.setObjectName(u"verticalLayout")
        self.formLayout = QFormLayout()
        self.formLayout.setObjectName(u"formLayout")
        self.formLayout.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.prefixLabel = QLabel(ClearDjangoCacheDialog)
        self.prefixLabel.setObjectName(u"prefixLabel")

        self.formLayout.setWidget(0, QFormLayout.ItemRole.LabelRole, self.prefixLabel)

        self.prefixInput = QLineEdit(ClearDjangoCacheDialog)
        self.prefixInput.setObjectName(u"prefixInput")

        self.formLayout.setWidget(0, QFormLayout.ItemRole.FieldRole, self.prefixInput)

        self.versionLabel = QLabel(ClearDjangoCacheDialog)
        self.versionLabel.setObjectName(u"versionLabel")

        self.formLayout.setWidget(1, QFormLayout.ItemRole.LabelRole, self.versionLabel)

        self.versionInput = QLineEdit(ClearDjangoCacheDialog)
        self.versionInput.setObjectName(u"versionInput")

        self.formLayout.setWidget(1, QFormLayout.ItemRole.FieldRole, self.versionInput)


        self.verticalLayout.addLayout(self.formLayout)

        self.buttonBox = QDialogButtonBox(ClearDjangoCacheDialog)
        self.buttonBox.setObjectName(u"buttonBox")
        self.buttonBox.setStandardButtons(QDialogButtonBox.Cancel|QDialogButtonBox.Ok)

        self.verticalLayout.addWidget(self.buttonBox)


        self.retranslateUi(ClearDjangoCacheDialog)
        self.buttonBox.accepted.connect(ClearDjangoCacheDialog.accept)
        self.buttonBox.rejected.connect(ClearDjangoCacheDialog.reject)

        QMetaObject.connectSlotsByName(ClearDjangoCacheDialog)
    # setupUi

    def retranslateUi(self, ClearDjangoCacheDialog):
        ClearDjangoCacheDialog.setWindowTitle(QCoreApplication.translate("ClearDjangoCacheDialog", u"Clear Django Cache", None))
        self.prefixLabel.setText(QCoreApplication.translate("ClearDjangoCacheDialog", u"KEY_PREFIX:", None))
        self.prefixInput.setPlaceholderText(QCoreApplication.translate("ClearDjangoCacheDialog", u"none, as in Django by default", None))
        self.versionLabel.setText(QCoreApplication.translate("ClearDjangoCacheDialog", u"Version:", None))
        self.versionInput.setPlaceholderText(QCoreApplication.translate("ClearDjangoCacheDialog", u"every version", None))
    # retranslateUi

