"""argreed: read command-line options. No dependencies."""

from .parser import (
    Option,
    OptionError,
    Parser,
    closest,
)

__all__ = [
    "Option",
    "OptionError",
    "Parser",
    "closest",
]
__version__ = "0.1.0"
