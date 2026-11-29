import argparse

from . import __version__


def main(argv=None):
    ap = argparse.ArgumentParser(prog="free-underway-data")
    ap.add_argument("--version", action="version", version=__version__)
    ap.parse_args(argv)
    return 0
