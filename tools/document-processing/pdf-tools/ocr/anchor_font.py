"""Compact Unicode font for the invisible OCR text layer.

The outlines are deliberately generic: this font is used ONLY with rendering
mode 3. One distinct glyph ID per Unicode scalar preserves PDF ToUnicode maps;
preview text is drawn independently with Qt's real fonts. It does not shape text.
"""

import io
import unicodedata


def supplementary_unicode_map(glyphs: dict[int, int]) -> bytes | None:
    """Supply UTF-16BE surrogate pairs when the embedded font contains non-BMP characters."""
    if max(glyphs, default=0) <= 0xffff:
        return None
    entries = [f"<{gid:04x}><{chr(code).encode('utf-16-be').hex()}>" for code, gid in glyphs.items()]
    parts = ["/CIDInit /ProcSet findresource begin 12 dict begin begincmap",
             "/CIDSystemInfo <</Registry (Adobe) /Ordering (UCS) /Supplement 0>> def",
             "/CMapName /OCRUnicode def /CMapType 2 def",
             "1 begincodespacerange <0000><FFFF> endcodespacerange"]
    for i in range(0, len(entries), 100):
        batch = entries[i:i + 100]
        parts.extend([f"{len(batch)} beginbfchar", *batch, "endbfchar"])
    parts.append("endcmap CMapName currentdict /CMap defineresource pop end end")
    return "\n".join(parts).encode("ascii")


def build_anchor_font(characters: set[int]) -> bytes:
    """Build an invisible-only font without downloading a full multilingual font."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    cmap = {code: f"u{code:06X}" for code in sorted(characters)}
    names = [".notdef", *cmap.values()]
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(names)
    builder.setupCharacterMap(cmap)
    metrics = {name: (600, 0) for name in names}
    for code, name in cmap.items():
        char = chr(code)
        if unicodedata.category(char) in ("Mn", "Me"):
            metrics[name] = (0, 0)
        elif char.isspace() or unicodedata.east_asian_width(char) in ("W", "F"):
            metrics[name] = (1000, 0)
    glyphs = {}
    for name in names:
        pen = TTGlyphPen(None)
        width = metrics[name][0]
        if width:
            pen.moveTo((0, -200))
            pen.lineTo((width, -200))
            pen.lineTo((width, 800))
            pen.lineTo((0, 800))
            pen.closePath()
        glyphs[name] = pen.glyph()
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics(metrics)
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "OCR Anchors", "styleName": "Regular",
                           "uniqueFontIdentifier": "OCRAnchors-Regular", "fullName": "OCR Anchors",
                           "psName": "OCRAnchors-Regular"})
    builder.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    builder.setupPost()
    buffer = io.BytesIO()
    builder.save(buffer)
    return buffer.getvalue()
