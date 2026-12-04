"""Small animation helpers shared by the window: fade a widget in (optionally
rising into place) and drop the effect once it lands, so nothing keeps paying
for an opacity layer after the transition."""
from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QTimer, QVariantAnimation
from PySide6.QtWidgets import QGraphicsOpacityEffect


def fade_in(widget, ms=260, rise=0, delay=0):
    for name in ("_fade_anim", "_slide_anim"):
        old = getattr(widget, name, None)
        if old is not None:
            old.stop()
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    fade = QPropertyAnimation(effect, b"opacity", widget)
    fade.setStartValue(0.0)
    fade.setEndValue(1.0)
    fade.setDuration(ms)
    fade.setEasingCurve(QEasingCurve.OutCubic)
    widget._fade_anim = fade

    lay = widget.layout()
    slide = None
    if rise and lay is not None:
        if not hasattr(widget, "_rest_margins"):
            widget._rest_margins = lay.contentsMargins()
        m = widget._rest_margins
        slide = QVariantAnimation(widget, startValue=float(rise), endValue=0.0, duration=ms,
                                  easingCurve=QEasingCurve.OutCubic)
        slide.valueChanged.connect(lambda v: lay.setContentsMargins(
            m.left(), m.top() + int(v), m.right(), max(0, m.bottom() - int(v))))
        slide.finished.connect(lambda: lay.setContentsMargins(m))
        lay.setContentsMargins(m.left(), m.top() + rise, m.right(), max(0, m.bottom() - rise))
    widget._slide_anim = slide

    def landed():
        if widget.graphicsEffect() is effect:
            widget.setGraphicsEffect(None)
    fade.finished.connect(landed)

    def start():
        fade.start()
        if slide is not None:
            slide.start()
    if delay:
        QTimer.singleShot(delay, start)
    else:
        start()
