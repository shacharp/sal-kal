"""Personal local-runner policy. This is not an OS sandbox."""
import os


def enabled():
    return os.environ.get("SAL_LOCAL") == "1"
