class ProductError(Exception):
    """A product could not be fetched or read: reported, and the other products still run."""


class NoDayField(ProductError):
    """`history --valid-on-day`: the provider has no field valid on the sample day. The product writes an empty row and says so."""


class NoPosition(Exception):
    """No usable, recent ship position: nothing is written."""


class NothingToDo(NoPosition):
    """The voyage folder or its position file does not exist yet (a new voyage): not a failure, nothing is written."""
