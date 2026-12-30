"""Small, scale-independent Fluent controls shared by the shell and setup."""
import ctypes
import os

from PySide6.QtCore import Qt, QRectF, QPointF, QSize
from PySide6.QtGui import (QColor, QIcon, QPainter, QPen, QPixmap, QPainterPath,
                           QLinearGradient, QPolygonF)
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
                               QButtonGroup, QLabel, QSizePolicy)


def dark_frame(window):
    if os.name == "nt":
        try:
            flag = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(int(window.winId())), 20, ctypes.byref(flag), 4)
        except (AttributeError, OSError):
            pass


def glyph(name, tint="#dfdfdf", size=20):
    pix = QPixmap(size*3, size*3)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size*3/24, size*3/24)
    p.setPen(QPen(QColor(tint),1.65,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
    def path(*points):
        p.drawPolyline(QPolygonF([QPointF(*v) for v in points]))
    def box(x,y,w,h):
        p.drawRoundedRect(QRectF(x,y,w,h),1.8,1.8)
    if name=="Dashboard":
        for x in (3,14):
            for y in (3,14):
                box(x,y,7,7)
    elif name=="Queue":
        box(3,4,18,12)
        path((6,20),(18,20))
        path((10,7.5),(15,10),(10,12.5),(10,7.5))
    elif name=="Channels":
        p.drawEllipse(QPointF(12,12),2,2)
        for r in (6,10):
            for angle in (-45,135):
                p.drawArc(QRectF(12-r,12-r,2*r,2*r),angle*16,90*16)
    elif name=="Schedule":
        box(3,5,18,16)
        path((3,10),(21,10))
        for x in (8,16):
            path((x,3),(x,7))
        path((8,15),(11,18),(16,13))
    elif name=="History":
        p.drawArc(QRectF(3,3,18,18),180*16,318*16)
        path((2,5),(2,11),(8,11))
        path((12,7),(12,12),(16,14))
    elif name=="Settings":
        for y,x in ((5,8),(12,16),(19,10)):
            path((3,y),(x-2,y))
            path((x+2,y),(21,y))
            p.drawEllipse(QPointF(x,y),2,2)
    elif name=="Account":
        p.drawEllipse(QPointF(12,7),4,4)
        box(4,14,16,7)
    elif name=="Posted":
        p.drawEllipse(QPointF(12,12),9,9)
        path((8,12),(11,15),(16,9))
    else:
        path((12,3),(12,21))
        path((3,12),(21,12))
    p.end()
    pix.setDevicePixelRatio(3)
    return QIcon(pix)


class Artwork(QWidget):
    """Layered video tiles drawn at the current display scale."""
    def __init__(self):
        super().__init__()
        self.setFixedSize(185,125)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self,event):
        from gui.app import ACCENT
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(93,62)
        for angle,dx,dy,shade in ((12,13,-5,0),(-11,-11,-2,1),(0,0,7,2)):
            p.save()
            p.translate(dx,dy)
            p.rotate(angle)
            gradient=QLinearGradient(-52,-36,50,40)
            gradient.setColorAt(0,QColor(ACCENT).lighter(124-shade*10))
            gradient.setColorAt(1,QColor("#516de5" if shade else "#917cee"))
            p.setOpacity((.36,.68,1)[shade])
            p.setBrush(gradient)
            p.setPen(QPen(QColor(255,255,255,95),1))
            p.drawRoundedRect(QRectF(-54,-36,108,72),10,10)
            p.restore()
        p.setBrush(QColor("#ffffff"))
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygonF([QPointF(-8,-7),QPointF(15,7),QPointF(-8,21)]))
        p.end()


class Sections(QWidget):
    """Only the selected section contributes to the page's scroll height."""
    def __init__(self):
        super().__init__()
        self.outer=QVBoxLayout(self)
        self.outer.setContentsMargins(0,0,0,0)
        self.outer.setSpacing(12)
        self.row=QHBoxLayout()
        self.row.setSpacing(4)
        self.row.addStretch()
        self.outer.addLayout(self.row)
        self.group=QButtonGroup(self)
        self.panels=[]
        self.group.idClicked.connect(self.show_section)

    def add(self, name, *widgets):
        index=len(self.panels)
        tab=QPushButton(name)
        tab.setObjectName("section")
        tab.setCheckable(True)
        tab.setCursor(Qt.PointingHandCursor)
        self.group.addButton(tab,index)
        self.row.insertWidget(index,tab)
        panel=QWidget()
        body=QVBoxLayout(panel)
        body.setContentsMargins(0,0,0,0)
        body.setSpacing(12)
        for item in widgets:
            if isinstance(item,QWidget):
                body.addWidget(item)
            else:
                body.addLayout(item)
        self.outer.addWidget(panel)
        self.panels.append(panel)
        panel.setVisible(index==0)
        tab.setChecked(index==0)

    def show_section(self,index):
        self.group.button(index).setChecked(True)
        for i,panel in enumerate(self.panels):
            panel.setVisible(i==index)
