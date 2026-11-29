"""InfluxDB line-protocol helpers."""
from __future__ import annotations


def escape_tag(value) -> str:
    """Escape InfluxDB line-protocol tag-key/tag-value special characters (backslash, comma, equals, space).

    An unescaped comma is parsed as a new tag separator and corrupts the line ("missing tag value"); seen with
    a tag value that contained a comma, "LATITUDE,LONGITUDE".
    """
    value = str(value)
    return value.replace("\\", "\\\\").replace(",", "\\,").replace("=", "\\=").replace(" ", "\\ ")
