"""The app's own icon set, drawn on a 16px grid with 1.25px strokes, square
caps and mitred corners so they sit crisply next to 13px text. Rendered from
inline SVG in any theme color; kept in code so the app ships no image files."""
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_F = 'fill="currentColor" stroke="none"'
_DIM = 'opacity=".45"'

PATHS = {
    # -- effects --------------------------------------------------------------
    "solid": '<rect x="2.5" y="2.5" width="11" height="11"/>'
             '<rect x="5" y="5" width="6" height="6" ' + _F + '/>',
    "gradient": '<rect x="2.5" y="2.5" width="11" height="11"/>'
                '<rect x="5" y="5" width="2" height="6" ' + _F + ' opacity=".3"/>'
                '<rect x="7" y="5" width="2" height="6" ' + _F + ' opacity=".6"/>'
                '<rect x="9" y="5" width="2" height="6" ' + _F + '/>',
    "rainbow": '<path d="M2.5 12.5a5.5 5.5 0 0 1 11 0"/><path d="M5 12.5a3 3 0 0 1 6 0" ' + _DIM + '/>'
               '<path d="M1.5 12.5h13"/>',
    "wave": '<path d="M1.5 8c1.6-4 3.4-4 5 0s3.4 4 5 0c.7-1.8 1.6-2.7 3-2.7"/>',
    "flux": '<circle cx="6" cy="6.5" r="4"/><circle cx="10" cy="9.5" r="4" ' + _DIM + '/>',
    "music": '<path d="M3 6.5v3M5.5 4.5v7M8 2.5v11M10.5 5v6M13 7v2"/>',
    "bars": '<path d="M1.5 13.5h13"/><path d="M3.5 13v-4M6.5 13V4M9.5 13V7M12.5 13v-2.5"/>',
    "blackhole": '<circle cx="8" cy="8" r="5.5"/><circle cx="8" cy="8" r="2" ' + _F + '/>',
    "ripple": '<circle cx="8" cy="8" r="1.5" ' + _F + '/><circle cx="8" cy="8" r="4"/>'
              '<circle cx="8" cy="8" r="6.5" ' + _DIM + '/>',
    "split": '<path d="M8 2v12" ' + _DIM + '/><path d="M5.5 5L2.5 8l3 3M10.5 5l3 3-3 3"/>',
    "flow": '<path d="M1.5 5h8M1.5 8h11M1.5 11h6"/><path d="M11 3.5l2.5 1.5L11 6.5"/>',
    "splash": '<rect x="6.5" y="6.5" width="3" height="3" ' + _F + '/>'
              '<path d="M8 1.5v2.5M8 12v2.5M1.5 8H4M12 8h2.5M3.4 3.4l1.8 1.8M10.8 10.8l1.8 1.8'
              'M3.4 12.6l1.8-1.8M10.8 5.2l1.8-1.8"/>',
    "radio": '<circle cx="8" cy="8" r="1.25" ' + _F + '/>'
             '<path d="M10.8 5.2a4 4 0 0 1 0 5.6M5.2 10.8a4 4 0 0 1 0-5.6"/>'
             '<path d="M12.9 3.1a7 7 0 0 1 0 9.8M3.1 12.9a7 7 0 0 1 0-9.8" ' + _DIM + '/>',
    "trail": '<rect x="2" y="11" width="2" height="2" ' + _F + ' opacity=".3"/>'
             '<rect x="5.5" y="8.5" width="2" height="2" ' + _F + ' opacity=".55"/>'
             '<rect x="9" y="6" width="2" height="2" ' + _F + ' opacity=".8"/>'
             '<rect x="12" y="2.5" width="2.5" height="2.5" ' + _F + '/>',
    "flame": '<path d="M8 1.5c.5 2.5 4.5 4 4.5 8a4.5 4.5 0 0 1-9 0c0-1.8.8-3 1.8-3.8 0 1.6.8 2.6 1.8 2.6'
             ' 0-2.6-.9-4.5.9-6.8z"/>',
    "drop": '<path d="M8 1.8l3.6 5a4.4 4.4 0 1 1-7.2 0z"/>',
    "radar": '<circle cx="8" cy="8" r="6"/><circle cx="8" cy="8" r="3" ' + _DIM + '/>'
             '<path d="M8 8l4.2-4.2"/>',
    "matrix": '<path d="M3.5 1.5v6M8 1.5v9M12.5 1.5v3.5" ' + _DIM + '/>'
              '<rect x="2.5" y="8.5" width="2" height="2" ' + _F + '/>'
              '<rect x="7" y="11.5" width="2" height="2" ' + _F + '/>'
              '<rect x="11.5" y="6" width="2" height="2" ' + _F + '/>',
    "crosshair": '<circle cx="8" cy="8" r="4.5"/><path d="M8 1v4M8 11v4M1 8h4M11 8h4"/>',
    "sparkle": '<path d="M8 1.5l1.4 5.1 5.1 1.4-5.1 1.4L8 14.5 6.6 9.4 1.5 8l5.1-1.4z"/>',
    "eraser": '<path d="M2 14h12" ' + _DIM + '/><path d="M5.5 12.5L2.8 9.8l6.4-6.4 4.4 4.4-4.7 4.7z"/>'
              '<path d="M6.5 6.1l3.9 3.9"/>',
    "monitor": '<rect x="1.5" y="2.5" width="13" height="8.5"/><path d="M5 14h6M8 11v3"/>',

    # -- interface --------------------------------------------------------------
    "keyboard": '<rect x="1.5" y="4" width="13" height="8"/>'
                '<path d="M4 6.5h1M7.5 6.5h1M11 6.5h1M5 9.5h6"/>',
    "star": '<path d="M8 1.8l1.9 4 4.3.5-3.2 2.9.9 4.3L8 11.3l-3.9 2.2.9-4.3L1.8 6.3l4.3-.5z"/>',
    "play": '<path d="M4.5 3v10l8-5z" ' + _F + '/>',
    "stop": '<rect x="4" y="4" width="8" height="8" ' + _F + '/>',
    "more": '<rect x="2.5" y="7.25" width="1.5" height="1.5" ' + _F + '/>'
            '<rect x="7.25" y="7.25" width="1.5" height="1.5" ' + _F + '/>'
            '<rect x="12" y="7.25" width="1.5" height="1.5" ' + _F + '/>',
    "sliders": '<path d="M1.5 4.5h3M8.5 4.5h6M1.5 11.5h7M12.5 11.5h2"/>'
               '<rect x="4.5" y="2.5" width="4" height="4"/><rect x="8.5" y="9.5" width="4" height="4"/>',
    "copy": '<rect x="5.5" y="5.5" width="8" height="8"/><path d="M10.5 5.5v-3h-8v8h3"/>',
    "terminal": '<rect x="1.5" y="2.5" width="13" height="11"/><path d="M4.5 6l2 2-2 2M8.5 10.5h3"/>',
    "download": '<path d="M8 2v8M4.5 6.5L8 10l3.5-3.5M2.5 13.5h11"/>',
    "info": '<circle cx="8" cy="8" r="6.5"/><path d="M8 7v4.5M8 4.5v1"/>',
    "alert": '<path d="M8 2l6.5 11.5h-13z"/><path d="M8 6.5v3.5M8 11.5v1"/>',
    "x": '<path d="M4 4l8 8M12 4l-8 8"/>',
    "check": '<path d="M3 8.5l3.2 3.2L13 4.8"/>',
    "reset": '<path d="M3.2 6A5.5 5.5 0 1 1 2.5 8.5"/><path d="M2.5 2.5V6.5h4"/>',
    "bookmark": '<path d="M4 2.5h8v11L8 10.5l-4 3z"/>',
    "search": '<circle cx="7" cy="7" r="4.5"/><path d="M10.5 10.5L14 14"/>',
    "plus": '<path d="M8 3v10M3 8h10"/>',
    "minus": '<path d="M3 8h10"/>',
    "chevron-down": '<path d="M4 6l4 4 4-4"/>',
    "chevron-right": '<path d="M6 4l4 4-4 4"/>',
    "zap": '<path d="M9 1.5L3.5 9h4L7 14.5 12.5 7h-4z"/>',
    "power": '<path d="M8 1.5v6"/><path d="M4.6 3.9a5.5 5.5 0 1 0 6.8 0"/>',
    "pencil": '<path d="M2.5 13.5l.6-3L10.5 3l2.5 2.5-7.5 7.4z"/><path d="M9 4.5l2.5 2.5"/>',
    "trash": '<path d="M2 4h12M6 4V2h4v2M3.5 4l.8 10h7.4l.8-10M6.5 6.5v5M9.5 6.5v5"/>',
    "palette": '<rect x="2" y="2" width="5" height="5"/><rect x="9" y="2" width="5" height="5" ' + _F + '/>'
               '<rect x="2" y="9" width="5" height="5" ' + _F + ' opacity=".45"/>'
               '<rect x="9" y="9" width="5" height="5"/>',
    "rocket": '<path d="M9.5 2.5h4v4L8 12 4 8z"/><path d="M5.5 9.5L2 13M4 6.5H2L3.5 5M9.5 12v2l1.5-1.5"/>',
    "plug": '<path d="M5.5 1.5v3M10.5 1.5v3M3.5 4.5h9V8a4.5 4.5 0 0 1-9 0zM8 12.5v2"/>',
    "external": '<path d="M9 2.5h4.5V7M13.5 2.5L7.5 8.5M11 9.5v4H2.5V5h4"/>',
    "type": '<path d="M3 4.5v-2h10v2M8 2.5v11M5.5 13.5h5"/>',
    "sun": '<circle cx="8" cy="8" r="3"/><path d="M8 1v1.5M8 13.5V15M1 8h1.5M13.5 8H15M3 3l1 1M12 12l1 1'
           'M3 13l1-1M12 4l1-1"/>',
    "camera": '<path d="M1.5 4.5h3l1.5-2h4l1.5 2h3v9h-13z"/><circle cx="8" cy="8.5" r="2.5"/>',
    "maximize": '<path d="M2 6V2h4M10 2h4v4M14 10v4h-4M6 14H2v-4"/>',
    "minimize": '<path d="M6 2v4H2M14 6h-4V2M10 14v-4h4M2 10h4v4"/>',
    "command": '<rect x="5.5" y="5.5" width="5" height="5"/>'
               '<path d="M5.5 5.5H4a1.5 1.5 0 1 1 1.5-1.5zM10.5 5.5V4A1.5 1.5 0 1 1 12 5.5z'
               'M10.5 10.5H12A1.5 1.5 0 1 1 10.5 12zM5.5 10.5V12A1.5 1.5 0 1 1 4 10.5z"/>',
    "help": '<circle cx="8" cy="8" r="6.5"/><path d="M6 6.2a2 2 0 1 1 2.8 1.8c-.5.3-.8.7-.8 1.3v.4'
            'M8 11.5v1"/>',
    "broadcast": '<circle cx="8" cy="8" r="1.5" ' + _F + '/>'
                 '<path d="M5.2 5.2a4 4 0 0 0 0 5.6M10.8 5.2a4 4 0 0 1 0 5.6"/>',
    "layers": '<path d="M8 2l6.5 3.5L8 9 1.5 5.5z"/><path d="M1.5 9L8 12.5 14.5 9" ' + _DIM + '/>',
    "dot": '<circle cx="8" cy="8" r="3" ' + _F + '/>',
}

_cache = {}


def svg(name, color):
    body = PATHS[name].replace("currentColor", color)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" fill="none" '
            f'stroke="{color}" stroke-width="1.25" stroke-linecap="square" '
            f'stroke-linejoin="miter">{body}</svg>')


def pixmap(name, color, size=16):
    dpr = QGuiApplication.instance().devicePixelRatio() if QGuiApplication.instance() else 1.0
    key = (name, color, size, dpr)
    pm = _cache.get(key)
    if pm is None:
        pm = QPixmap(int(size * dpr), int(size * dpr))
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        QSvgRenderer(QByteArray(svg(name, color).encode())).render(p, QRectF(0, 0, size * dpr, size * dpr))
        p.end()
        pm.setDevicePixelRatio(dpr)
        _cache[key] = pm
    return pm


def icon(name, color, size=16):
    return QIcon(pixmap(name, color, size))
