"""InfluxDB line-protocol helpers shared by the QC-flag writers."""
from __future__ import annotations


def escape_tag(value) -> str:
    """Escape InfluxDB line-protocol tag-key/tag-value special characters (backslash, comma, equals, space).

    An unescaped comma is parsed as a new tag separator and corrupts the line ("missing tag value"); confirmed
    against the ship's InfluxDB with the XBT tag value "LATITUDE,LONGITUDE".
    """
    value = str(value)
    return value.replace("\\", "\\\\").replace(",", "\\,").replace("=", "\\=").replace(" ", "\\ ")
