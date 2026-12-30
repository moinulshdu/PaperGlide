"""Line icons, drawn in the color of the theme."""
from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

P = {
    'phones': '<path d="M4 14v-2a8 8 0 0116 0v2"/><rect x="3" y="13.500" width="4.200" height="6.500" rx="1.800"/><rect x="16.800" y="13.500" width="4.200" height="6.500" rx="1.800"/>',
    'saved': '<path d="M12 4v11M7.500 11l4.500 4.500 4.500-4.500M5 20h14"/>',
    'book': '<path d="M12 6.500c-2-1.700-5-2.200-8.500-2v13.500c3.500-.2 6.500.3 8.500 2 2-1.700 5-2.200 8.500-2V4.500c-3.500-.2-6.500.3-8.500 2zM12 6.500V20"/>',
    'wave': '<path d="M3 9v4M6.500 6v10M10 8.500v5M13.500 5v7"/><path d="M18 9v10M14.800 16l3.200 3.200L21.200 16"/>',
    'list': '<rect x="3.500" y="4" width="17" height="6.500" rx="1.800"/><rect x="3.500" y="13.500" width="17" height="6.500" rx="1.800"/><path d="M6.500 7.200h6M6.500 16.700h6"/>',
    'bold': '<path d="M7 4.500h6a3.700 3.700 0 010 7.400H7zM7 11.900h7a3.800 3.800 0 010 7.600H7z" stroke-width="2.600"/>',
    'italic': '<path d="M10 4.500h7M7 19.500h7M14 4.500l-4 15"/>',
    'alignl': '<path d="M4 6h16M4 10.500h10M4 15h16M4 19.500h10"/>',
    'alignc': '<path d="M4 6h16M7 10.500h10M4 15h16M7 19.500h10"/>',
    'alignr': '<path d="M4 6h16M10 10.500h10M4 15h16M10 19.500h10"/>',
    'peak': '<path d="M3 19c5 0 5-14 9-14s4 14 9 14"/><path d="M12 5v14" stroke-dasharray="2 2.500"/>',
    'cutx': '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M2 12h20"/>',
    'cuty': '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M12 2v20"/>',
    'cutfree': '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M3 18L21 6"/>',
    'bar': '<rect x="9" y="3" width="6" height="18" rx="1.500"/><path d="M9 8h6M9 12h6M9 16h6"/>',
    'curves': '<path d="M3 20h18M4 16c4 0 4-9 8-9s4 6 8 6"/><path d="M4 11c4 0 5-6 8-6"/>',
    'printer': '<path d="M7 9V4h10v5M7 17H5a2 2 0 01-2-2v-4a2 2 0 012-2h14a2 2 0 012 2v4a2 2 0 01-2 2h-2"/><rect x="7" y="14" width="10" height="6" rx="1"/>',
    'star': '<path d="M12 4l2.400 5.100 5.600.7-4.100 3.800 1.100 5.500-5-2.800-5 2.800 1.100-5.500L4 9.800l5.600-.7z"/>',
    'secprev': '<path d="M19 6l-6 6 6 6M12.500 6l-6 6 6 6M4 6v12"/>',
    'secnext': '<path d="M5 6l6 6-6 6M11.500 6l6 6-6 6M20 6v12"/>',
    'eq': '<path d="M17.500 7.500V5H7l5 7-5 7h10.500v-2.500"/>',
    'edit': '<path d="M4 20l1-4L16.500 4.500a2.100 2.100 0 013 3L8 19z"/>',
    'chev': '<path d="M6 9.500l6 6 6-6" stroke-width="2.400"/>',
    'area': '<path d="M4 8V5a1 1 0 011-1h3M16 4h3a1 1 0 011 1v3M20 16v3a1 1 0 01-1 1h-3M8 20H5a1 1 0 01-1-1v-3"/><path d="M8 15l3-4 2 2 3-5"/>',
    'straight': '<path d="M5.500 9.500L15 5l4 9.500L9.500 19z" stroke-dasharray="2.500 2.500"/><path d="M3 21h18"/>',
    'moon': '<path d="M19 14.500A8 8 0 019.500 5 8 8 0 1019 14.500z"/>',
    'sum': '<path d="M17 7V5H6l6.500 7L6 19h11v-2"/>',
    'queue': '<path d="M4 6h11M4 11h11M4 16h6M14 14v7l6-3.500z"/>',
    'compare': '<rect x="3" y="4" width="7.500" height="16" rx="1.500"/><rect x="13.500" y="4" width="7.500" height="16" rx="1.500"/><path d="M5.500 9h2.500M16 9h2.500M16 13h2.500"/>',
    'sync': '<path d="M7.500 18.500a4.500 4.500 0 01-.6-8.960 5.500 5.500 0 0110.600 1.100 4 4 0 01.2 7.860z"/><path d="M9.500 14.200l1.900 1.900 3.300-3.600"/>',
    'syncbad': '<path d="M7.500 18.500a4.500 4.500 0 01-.6-8.960 5.500 5.500 0 0110.600 1.100 4 4 0 01.2 7.860z"/><path d="M12.200 11.200v3M12.200 16.300v.1"/>',
    'play': '<path d="M8 5l11 7-11 7z"/>',
    'share': '<path d="M12 15V4M8 8l4-4 4 4M5 12v7a1 1 0 001 1h12a1 1 0 001-1v-7"/>',
    'words': '<path d="M5 4h11a3 3 0 013 3v13H8a3 3 0 01-3-3zM5 17a3 3 0 013-3h11M9 8h6"/>',
    'panel': '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16"/>',
    'grid': '<rect x="4" y="4" width="6" height="7" rx="1.5"/><rect x="14" y="4" width="6" height="7" rx="1.5"/><rect x="4" y="14" width="6" height="6" rx="1.5"/><rect x="14" y="14" width="6" height="6" rx="1.5"/>',
    'fig': '<path d="M4 4v16h16M7 15l4-5 3 3 5-7"/>',
    'notes': '<path d="M6 3h9l4 4v14H6zM9 9h6M9 13h6M9 17h4"/>',
    'cursor': '<path d="M6 4l12 7-5.5 1.5L10 18z"/>',
    'snap': '<path d="M4 8V5a1 1 0 011-1h3M16 4h3a1 1 0 011 1v3M20 16v3a1 1 0 01-1 1h-3M8 20H5a1 1 0 01-1-1v-3M8 10h8M8 14h5"/>',
    'snaprect': '<path d="M4 8V5a1 1 0 011-1h3M16 4h3a1 1 0 011 1v3M20 16v3a1 1 0 01-1 1h-3M8 20H5a1 1 0 01-1-1v-3"/><rect x="8" y="8" width="8" height="8" rx="1"/>',
    'snappage': '<path d="M7 3h7l4 4v14H7zM14 3v4h4"/>',
    'hl': '<path d="M9 14l-2 4h5l1-2M9 14l7-9 4 3-7 8zM4 21h16"/>',
    'ul': '<path d="M7 4v7a5 5 0 0010 0V4M5 20h14"/>',
    'strike': '<path d="M17 7c-1-2-3-3-5-3-3 0-5 1.500-5 4 0 2 1.500 3 5 4M4 12h16M7 16c.5 2.500 2.500 4 5 4 3 0 5-1.500 5-4 0-1-.3-2-1-3"/>',
    'squig': '<path d="M7 3v6a5 5 0 0010 0V3M4 20l2.700-2.500L9.300 20l2.700-2.500 2.700 2.500 2.700-2.500L20 20"/>',
    'text': '<path d="M5 6V4h14v2M12 4v16M9 20h6"/>',
    'note': '<path d="M4 5h16v11H10l-4 4v-4H4zM8 9h8M8 12h5"/>',
    'pen': '<path d="M4 20l1-4L16 5l3 3L8 19z"/>',
    'rect': '<rect x="4" y="6" width="16" height="12" rx="1"/>',
    'ellipse': '<ellipse cx="12" cy="12" rx="8.500" ry="6.500"/>',
    'line': '<path d="M5 19L19 5"/>',
    'arrow': '<path d="M5 19L19 5M11 5h8v8"/>',
    'erase': '<path d="M9 20h11M5.500 15.500l9-10a2 2 0 013 0l2 2a2 2 0 010 3L12 19H8.500l-3-2.500z"/>',
    'sign': '<path d="M3 17c4-9 7-12 8-9s-5 9-2 9 4-5 6-5 0 4 2 4 2-1 4-2M3 21h18"/>',
    'more': '<circle cx="5" cy="12" r="1.300"/><circle cx="12" cy="12" r="1.300"/><circle cx="19" cy="12" r="1.300"/>',
    'tools': '<path d="M14 6a4 4 0 015-3l-2.500 2.500 2 2L21 5a4 4 0 01-5 5L8 18a2.100 2.100 0 01-3-3z"/>',
    'one': '<rect x="4" y="4" width="16" height="16" rx="2.500"/>',
    'vs': '<rect x="4" y="4" width="16" height="16" rx="2.500"/><path d="M12 4v16"/>',
    'hs': '<rect x="4" y="4" width="16" height="16" rx="2.500"/><path d="M4 12h16"/>',
    'link': '<path d="M10 14a4 4 0 006 0l3-3a4 4 0 00-6-6l-1 1M14 10a4 4 0 00-6 0l-3 3a4 4 0 006 6l1-1"/>',
    'search': '<circle cx="11" cy="11" r="6.500"/><path d="M16 16l4.500 4.500"/>',
    'up': '<path d="M5 4h14M12 20V9M7 13l5-5 5 5"/>',
    'back': '<path d="M9 14l-5-5 5-5M4 9h10a6 6 0 010 12h-3"/>',
    'x': '<path d="M7 7l10 10M17 7L7 17"/>',
    'plus': '<path d="M12 5v14M5 12h14"/>',
    'minus': '<path d="M5 12h14"/>',
    'gear': '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    'menu': '<path d="M4 7h16M4 12h16M4 17h16"/>',
    'fitw': '<path d="M4 5v14M20 5v14M7 12h10M9.500 9L7 12l2.500 3M14.500 9l2.500 3-2.500 3"/>',
    'fitp': '<path d="M6 3h12v18H6zM12 7v10M9.500 9.500L12 7l2.500 2.500M9.500 14.500L12 17l2.500-2.500"/>',
    'fitc': '<path d="M4 4h6v16H4zM14 4h6v16h-6z"/><path d="M16 9h2M16 12h2M16 15h2" />',
    'ruler': '<path d="M3 15L15 3l6 6L9 21zM7 11l2 2M10 8l3 3M13 5l2 2"/>',
    'graph': '<path d="M4 4v16h16"/><circle cx="8" cy="15" r="1.200"/><circle cx="12" cy="10" r="1.200"/><circle cx="17" cy="7" r="1.200"/>',
    'table': '<rect x="4" y="5" width="16" height="14" rx="1.500"/><path d="M4 10h16M4 14.500h16M10 5v14"/>',
    'speak': '<path d="M4 10v4h4l5 4V6L8 10zM16 9a4 4 0 010 6M18.500 6.500a8 8 0 010 11"/>',
    'stop': '<rect x="7" y="7" width="10" height="10" rx="1.500"/>',
    'pause': '<path d="M9 6v12M15 6v12"/>', 'play': '<path d="M8 5l11 7-11 7z"/>',
    'ocr': '<path d="M4 8V5a1 1 0 011-1h3M16 4h3a1 1 0 011 1v3M20 16v3a1 1 0 01-1 1h-3M8 20H5a1 1 0 01-1-1v-3M9 16l3-8 3 8M10 13.500h4"/>',
    'cite': '<path d="M9 7c-3 1-4 3-4 6v4h5v-5H7.500c0-2 .5-3 2.500-3.500zM18 7c-3 1-4 3-4 6v4h5v-5h-2.500c0-2 .5-3 2.500-3.500z"/>',
    'trash': '<path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13M10.500 11v5M13.500 11v5"/>',
    'undo': '<path d="M8 13L4 9l4-4M4 9h10a5 5 0 010 10h-3"/>', 'redo': '<path d="M16 13l4-4-4-4M20 9H10a5 5 0 000 10h3"/>',
    'save': '<path d="M5 4h11l3 3v13H5zM8 4v5h7V4M8 20v-6h8v6"/>',
    'open': '<path d="M3 19V6h6l2 2h8v3M3 19l3-8h16l-3 8z"/>',
    'down': '<path d="M6 9l6 6 6-6"/>', 'right': '<path d="M9 6l6 6-6 6"/>',
    'mark': '<path d="M7 4h10v16l-5-4-5 4z"/>',
    'less': '<path d="M20 6H11M20 12H11M20 18H4M7.500 6L4 9l3.500 3"/>', 'inside': '<path d="M20 6H11M20 12H11M20 18H4M4 6l3.500 3L4 12"/>',
    'above': '<path d="M12 19V6M6.500 11L12 5.500l5.500 5.500"/>', 'below': '<path d="M12 5v13M6.500 13l5.500 5.500 5.500-5.500"/>',
    'prev': '<path d="M18 6l-8 6 8 6zM6 6v12"/>', 'next': '<path d="M6 6l8 6-8 6zM18 6v12"/>',
    'audio': '<path d="M9 18V6l10-2v12"/><circle cx="6.500" cy="18" r="2.500"/><circle cx="16.500" cy="16" r="2.500"/>',
    'move': '<path d="M12 3v18M3 12h18M9.500 5.500L12 3l2.500 2.500M9.500 18.500L12 21l2.500-2.500M5.500 9.500L3 12l2.500 2.500M18.500 9.500L21 12l-2.500 2.500"/>',
    'addpt': '<circle cx="9.500" cy="14.500" r="4.500"/><path d="M18 4v7M14.500 7.500h7"/>',
    'pick': '<path d="M4 20l1-4 8-8 3 3-8 8zM12 7l5 5M15 6l2.500-2.500a1.400 1.400 0 012 0l1 1a1.400 1.400 0 010 2L18 9"/>',
    'voice': '<circle cx="12" cy="8" r="3.500"/><path d="M5 20c.6-4 3.400-6 7-6s6.400 2 7 6"/>',
    'check': '<path d="M5 12l5 5 9-10"/>', 'rot': '<path d="M19 12a7 7 0 11-2-5M19 3v5h-5"/>',
}


@lru_cache(maxsize=600)
def pixmap(name, color, size=20, dpr=2.0):
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="%s" stroke-width="1.8" '
           'stroke-linecap="round" stroke-linejoin="round">%s</svg>') % (color, P[name])
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, size * dpr, size * dpr))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(name, color, on=None, size=20):
    ic = QIcon()
    for d in (1.0, 2.0, 3.0):
        ic.addPixmap(pixmap(name, color, size, d), QIcon.Mode.Normal, QIcon.State.Off)
        ic.addPixmap(pixmap(name, on or color, size, d), QIcon.Mode.Normal, QIcon.State.On)
    return ic
