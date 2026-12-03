# FROZEN REFERENCE, NOT PART OF THE PACKAGE. The script this tool grew out of, kept so that tests/golden can prove the package writes
# the same files. Only ticket references, internal names and internal addresses were removed (tests/test_scrub.py); no behaviour
# was changed. Do not edit it to follow the package: a difference the golden tests find is the thing they exist to show.
"""InfluxDB line-protocol helpers shared by the QC-flag writers."""
from __future__ import annotations


def escape_tag(value) -> str:
    """Escape InfluxDB line-protocol tag-key/tag-value special characters (backslash, comma, equals, space).

    An unescaped comma is parsed as a new tag separator and corrupts the line ("missing tag value"); confirmed
    against the ship's InfluxDB with the XBT tag value "LATITUDE,LONGITUDE".
    """
    value = str(value)
    return value.replace("\\", "\\\\").replace(",", "\\,").replace("=", "\\=").replace(" ", "\\ ")
