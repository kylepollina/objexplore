from ._version import __version__
from .objexplore import explore

# Kept for backwards compatibility: older code reads `objexplore.version`.
version = __version__

__all__ = ["__version__", "explore", "version"]
