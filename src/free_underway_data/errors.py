class ProductError(Exception):
    """A product could not be fetched or read: reported, and the other products still run."""


class NoPosition(Exception):
    """No usable, recent ship position: nothing is written."""


class NothingToDo(NoPosition):
    """The voyage folder or its position file does not exist yet (a new voyage): not a failure, nothing is written."""
