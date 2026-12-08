"""Three failure classes. The engine routes each one differently."""


class Blocked(RuntimeError):
    """The run cannot continue and a human must decide: a contract or integrity problem."""


class Infrastructure(RuntimeError):
    """A tool, process or sandbox failure that left the working copy intact; retryable."""


class InvalidReport(ValueError):
    """The worker returned something that is not a valid report for this attempt."""
