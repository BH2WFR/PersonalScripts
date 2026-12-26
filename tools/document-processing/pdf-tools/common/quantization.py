"""Shared ordered dithering and PDF sample packing."""

import numpy as np
from numpy.typing import NDArray


def ordered_values(size: tuple[int, int]) -> NDArray[np.float32]:
    """Tile a centered 8 by 8 Bayer threshold matrix over the sample grid."""
    matrix = np.array([[0, 2], [3, 1]], dtype=np.float32)
    for _ in range(2):
        matrix = np.block([[4 * matrix, 4 * matrix + 2], [4 * matrix + 3, 4 * matrix + 1]])
    tile = np.asarray((matrix + .5) / matrix.size - .5, dtype=np.float32)
    width, height = size
    return np.tile(tile, ((height + 7) // 8, (width + 7) // 8))[:height, :width]


def pack_rows(indices: NDArray[np.uint8], bits: int) -> NDArray[np.uint8]:
    """Pack each row independently, high bits first; pad odd widths with zero."""
    count = 8 // bits
    padded = np.pad(indices, ((0, 0), (0, (-indices.shape[1]) % count)))
    packed = np.zeros((len(indices), padded.shape[1] // count), dtype=np.uint8)
    for offset in range(count):
        np.bitwise_or(packed, padded[:, offset::count] << (8 - bits * (offset + 1)), out=packed)
    return packed
