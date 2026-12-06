"""NumPy array types shared by matrix documents, processing and renderers."""

import numpy as np
from numpy.typing import NDArray

type IntegerScalar = (np.int8 | np.int16 | np.int32 | np.int64 | np.longlong
                      | np.uint8 | np.uint16 | np.uint32 | np.uint64 | np.ulonglong)
type RealScalar = np.bool_ | IntegerScalar | np.float16 | np.float32 | np.float64 | np.longdouble
type ComplexScalar = np.complex64 | np.complex128 | np.clongdouble
type Array = NDArray[RealScalar | ComplexScalar]
type StringArray = NDArray[np.str_ | np.bytes_]
type SourceArray = Array | StringArray
type RealArray = NDArray[RealScalar]
type ComplexArray = NDArray[ComplexScalar]
type FloatArray = NDArray[np.float64]
type BoolArray = NDArray[np.bool_]
type IndexArray = NDArray[np.int64]
type ClipArray = NDArray[np.int8]
type ColorArray = NDArray[np.uint8]
