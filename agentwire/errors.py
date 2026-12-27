"""The one exception a command raises to stop with a message for the user."""


class AgentwireError(Exception):
    """Printed as ``Error: ...`` (or ``{"success": false}``) with exit code 1."""
