"""Keep the binarizer's original interface to the shared JBIG2 encoder."""

from ..common.jbig2 import Candidate, encode, executable, matches

__all__ = ["Candidate", "encode", "executable", "matches"]
