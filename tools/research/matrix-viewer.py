#!/usr/bin/env python3


import argparse
import importlib
import importlib.util
import os
from pathlib import Path
import sys
from typing import Callable, cast

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from utils import *  # noqa: E402

HELP = f"""{FLYellow}MATRIX AND SIGNAL VIEWER{CRst}

Explore arrays, tables, images and 3D geometry in linked raw-data, 1D, 2D and 3D views.
Supports complex data, slices, derivatives, transforms and numeric, image, PLY and figure exports.
Plain array exports do not retain inverse-transform metadata.

{FLYellow}Requirements:{CRst}
  numpy, opencv-python, Pillow, matplotlib, PySide6, pyqtgraph, pyvista,
  pyvistaqt, vtk, scipy, h5py, openpyxl, PyYAML. Optional: xlrd for XLS, gmsh for STEP/MSH.

{FLYellow}Usage:{CRst}
  python matrix-viewer.py [FILE ...] [--key NAME] [--mode MODE]
      [--channel-axis AXIS] [--max-edge auto|SIZE]
  MODE: matrix, signal, xy or points; indices and axes are zero-based.
  Inputs: NPY/NPZ/MAT, Excel, CSV/TXT, images, PLY point clouds/meshes, STEP and Gmsh MSH.
  Point tables: XYZ rows or columns, XYZ + grayscale (4 columns) or XYZ + RGB (6 columns).
"""

if __name__ == "__main__" and sys.argv[1:] in (["--help"], ["-h"]):
    Console.print_help_and_exit(HELP)

"""Implementation notes.

These implementation notes guide maintenance of the private matrix-viewer package.

Windows directory releases use matrix-viewer/packaging/MatrixViewer.spec with
PyInstaller in the selected build environment. The spec stages this private
package under its import name, collects lazy VTK modules, disables UPX and audits
dependency origins. Frozen launches import that package directly; source launches
keep the file-based loader. Distribute the whole MatrixViewer directory.
The sibling _matrix_viewer_install.py prompts for an install directory and Conda
environment (initially base), then updates only changed release files. Base can
use current-user packages; other environments retain isolated package searches.
Unchanged runtime libraries retain their original contents and timestamps.

Store test matrices that need permanent preservation in
matrix-viewer/test-matrixes/ relative to this script (repository-relative:
tools/research/matrix-viewer/test-matrixes/). This directory already contains
many test matrices; reuse them where appropriate. To avoid Git repository
bloat, each matrix file should preferably be no larger than 20 KB.

Numeric files accept nonempty dense 1D/2D boolean, integer, real and complex
arrays. NPY/NPZ Unicode/byte-string arrays and MATLAB char arrays of rank 1/2
open in Raw data only, with source values and clipboard copying retained.
Plots, derivatives, numeric processing and numeric export are disabled for text;
numeric session bundling requires closing raw-only string entries first.
Object/pickle arrays, MATLAB string objects/cells and rank-3 strings remain
unsupported. Byte strings display as UTF-8 with invalid bytes escaped; MATLAB
v7.3 char matrices retain UTF-16 code-unit positions. CSV/Excel retain numeric
table validation rather than silently treating malformed numbers as text.
MATLAB legacy/v7.3 files expose supported top-level variables like NPZ
members in the matrix list. MATLAB row/column vectors default to
signal mode without squeezing the stored source array.
Numeric 3D arrays in NPY/NPZ/MAT prompt for a channel axis or Don't open.
Splitting creates separate 2D matrices named with source member, axis and channel
index (zero-based), preserving dtype and complex values. Metadata inspection
precedes decoding; skipping one member retains the other selected members.
The smallest dimension is suggested as the channel axis, preferring the last
axis on ties. Skipping all incoming arrays retains the existing workspace.
NPZ/MAT files with multiple members open a checkbox list with Select all/none
and source dimensions. NPZ always shows this dialog, including single-member
archives, with an Include NPZ filename in matrix names checkbox (on by default).
Uncheck it for member-only display names; full source identity stays in tooltips.
The matrix tree uses manually resizable columns and horizontal scrolling, with
the name column widest initially; refreshing entries retains adjusted widths.
Only selected matrices are loaded. XLSX/XLSM/XLS worksheets
use the same list, with independent one-based row/column bounds and header mode.
CSV/TXT also offer range/header/delimiter settings before numeric conversion.
Excel reads cached formula results; missing XLSX/XLSM caches report the source
cell. Legacy XLS uses xlrd; blank saved results become gaps, and Excel error or
date/time cells report their coordinates. XLS/XLSM are data-only input; export
writes XLSX workbooks. Imported indices start at zero after excluding headings.
Transform > Laplace converts an indexed/XY signal (including complex values)
to a complex 2D plane with sigma rows and angular-frequency omega columns.
Complex sources first choose the current channel or both real/imaginary parts;
the forward settings retain that choice. Inverse Laplace requires full complex
input and disables the channel choice with an explanation.
The 2D view fits those axes independently so narrow sigma ranges remain readable.
Choose dt/unit, sigma range/count, optional zero padding, precision and explicit
crop/bounds/zero filling. Defaults preserve the full input, with 129 sigma rows
over ±4 / duration. Output is limited to 1 GiB; exponential spans are limited
to 30 to avoid extreme numerical conditioning. Computation starts on Generate.
Inverse Laplace uses one complete sigma row, defaulting to the row nearest zero
for recorded planes. It restores the source length and coordinates as a complex
1D signal; preprocessing is not undone. External/reloaded complex planes need
the row's sigma, angular-frequency step, column order, original length and origin.
The finite-record convention is dt * FFT(f[n] * exp(-sigma*n*dt)), with centered
frequencies and time zero at the first selected sample. Full frequency columns
are required for inversion. Exported arrays omit the in-session metadata.
Transform > Data conversion creates a new full-resolution matrix from the active
channel, its current crop or selected slice, with optional source value bounds.
Context menus open the chosen operation directly. For complex sources, operations
that support both inputs offer current-channel or full-complex input. The settings
offer only operations compatible with that choice; there is no automatic fallback
from complex values to a scalar channel when changing the operation.
Highlighted rows with the same opening mode and real/complex/image category can
share conversion settings. Batch results are staged before insertion. Component
conversions rebuild one complex result per source from Cartesian or polar parts,
preserving the unselected part. Magnitude (dB) is derived from the new result.
Operations include amplitude dB (20 log10(abs(x)/reference)), power dB
(10 log10(x/reference)), angle conversion, magnitude, logarithms, affine scaling
and linear normalization. Normalization uses the finite extrema or a chosen
percentile pair, with configurable output endpoints and optional clipping.
Clip by percentile clamps each input to its own percentile bounds in source units.
Crop by value uses explicit inclusive bounds. Phase wrapping accepts radians and
retains the selected half-open interval on generated complex workspace documents.
Wrapped radians and unit complex samples convert in either direction for signals,
grids and slices. These operations validate finite inputs and retain NaN and signed infinity.
dB defaults to a 0 dB peak and -120 dB floor; fixed positive references and an
optional floor are configurable. All-zero peak inputs use reference 1. Undefined
real logs, negative power and nonfinite inputs become gaps. Full complex input
is available for amplitude dB, magnitude, affine scaling and unit-complex phase recovery; other operations
use the selected real component. XY converts Y and points convert Z without
sorting or changing coordinates. Color composites use grayscale height. Results
retain physical axes, carry formula/source provenance in tooltips, and support
normal viewing and export. Value conversions discard FFT/Laplace inverse records.
The Transform menu retains Fourier alongside Laplace. Both run in background
workers and ask whether to display only the generated matrix after completion.
Transform > Complex matrix merge combines independently selected matrix channels
as real + imaginary or nonnegative linear magnitude + phase (rad/deg). Complete
source channels must have matching shapes and sample grids; crop, bounds and
overlay alignment are ignored. XY inputs require the same unique uniform grid.
Generated results retain full complex storage and appear as new matrix entries.
Numeric tables, including selected text ranges and individual archive members,
offer XY or XYZ interpretations in addition to the full matrix. Real three-column
tables default to XYZ. Four and six columns default to matrix and optionally use
the trailing column as grayscale or the trailing three as RGB. The input color
range (Auto, 0–1 or 0–255) applies before cropping and never changes source data.
Cancel keeps the current session. Images and explicit --mode choices skip the
prompt; complex arrays offer 2D only because XY/XYZ require real coordinates.
Unsupported types (object, struct, cell, sparse), higher-dimensional
arrays above rank 3 and unreadable files produce an error dialog with the file and reason.
The left-side matrix tree chooses a source array or archive member. Its children
choose image channels/combinations, numeric channels or a complex array's
real/imaginary part, phase (rad) or magnitude. Matrix names can be changed
for the session without renaming source files; metadata remains in the selector.
Open and replace (Ctrl+O) replaces the session; Open (Ctrl+Shift+O) or dropping
another file appends. File commands and Fit views sit in the matrix panel,
leaving the top of the window for plots. Right-click matrix rows for visibility,
rename, color, processing and export actions; right-clicking selects the editing
target without changing visibility. Plot menus group View, Appearance, Slice
(2D sources only), Data and Export in a consistent order. Numeric matrix/channel/
slice exports and rendered-image exports share Export, with separate headings.
Process active matrix uses a fixed caption without the matrix name; its tooltip
retains the source identity. Raw menus group Selection, Navigation and Table
controls without changing the active matrix. A 3D right drag still rolls the camera.
Every canvas has a Scaling menu and a manual Scaling dialog linked from View
settings. Images, signals, slices and derivatives accept explicit X/Y ranges
(including scientific notation) and independent x2/x1.2 or divide-by-2/1.2 zoom.
Each axis menu also offers Reset: fit that flat axis to displayed data, or
restore that 3D scene multiplier to one, preserving other axes. Manual
axis edits release the XY lock; explicit slice Y edits also disable Auto Y on
slice change. Apply auto scaling fits once, unlike continuous auto-range.
3D offers positive scene X/Y/Z multipliers (1e-12..1e12), composed after the
per-matrix height/alignment settings. All surfaces, points, clipping caps and
slice markers share the display transform; labels/picking undo it. Numeric
exports retain coordinates while figure exports retain the displayed scaling.
XY, YZ, ZX and XYZ equal-unit presets match the second axis to the first (XYZ
resets all three to one). Matched stretch alignments revert to original, with
translation alignments retained. Presets involving Z disable auto matrix height
and set per-matrix height to one. Presets fit the camera without rotating it;
subsequent independent axis edits preserve camera direction and distance.
Apply auto scaling restores the usual height balance once, leaving continuous
matrix height off. Per-matrix continuous height remains available explicitly.
Equal data-unit scales do not calibrate pixel coordinates into physical distances.
By default, matrix heights span roughly 30% of the longer XY side; point clouds
keep a height multiplier of one.
Linear plots and 3D grids share zero-anchored decimal tick steps. Automatic
3D boxes expand to the enclosing ticks while fixed Z limits stay exact.
Zoom adjusts coordinate ticks without moving the 3D bounding box. Turning off
Auto-update ticks keeps the current grid per matrix and view for this session.
Small/large 3D Z ranges show a power-of-ten multiplier in the axis title;
tick labels update with height scaling, cropping, slice markers and overlays.
This changes annotations only; coordinate geometry and source values are retained.
Image, signal and derivative context menus offer X:Y scale 1:1 (data units).
Uncheck it for independent axes. The choice persists across single/overlay views;
locked plots link wheel zoom and retain equal unit lengths when resized/exported,
expanding a visible range if necessary. This does not convert physical units.
NPZ/MAT/Excel members appear in a resizable tree with file/member names. Multichannel
matrices are expandable groups without checkboxes; single-channel matrices are
checkable rows without a channel child. Single matrix mode is the default:
clicking a channel or single-channel matrix displays it exclusively; clicking a
multichannel matrix expands its channels without changing visibility.
Hide / Hide all controls appear only in Multiple matrices mode.
Multiple matrices mode allows checkboxes to combine compatible channels, including channels of one matrix,
with independent colors and opacity. Switching back retains the edited checked channel,
or the first checked channel if the edited one is hidden. In multiple mode,
row clicks only choose the editing target; checkboxes control visibility.
Adding files in single mode retains the list but shows
only the new file's first member. Close / Close all release session data without deleting files.
Rename remains in the context menu and on F2; Close all is folded into Close's
arrow menu to keep the matrix panel compact.
Indexed signals and XY tables can share a plot; matrices and point clouds form separate groups.
XY alignment supports original coordinates, start/end, center and stretch,
relative to a selectable reference (the first matrix by default). Alignment
only transforms display coordinates; derivatives keep source coordinates.
Z alignment for overlaid surfaces and point clouds supports original, minimum,
maximum, center and stretch relative to the same reference. It is applied after
each layer's height multiplier, using visible full-resolution value bounds.
3D surfaces, clipping caps and slice markers move together; 2D images, signal
values and numeric exports are unchanged. Constant-height stretch uses centering.
2D overlays encode scalar intensity in opacity, and 3D overlays use solid meshes.
RGBA overlays retain explicit byte levels when downsampled; moving profile lines
repaint the full image viewport without rebuilding unchanged image buffers.
Automatic 3D overlay height uses the combined range of visible automatic layers,
so bounding one component cannot excessively magnify an unbounded component.
The first nonempty 3D overlay fits its camera even when loaded through a hidden tab.
Aligned matrix slices use the nearest source row/column and identify its index.
Moving a slice automatically fits the signal and derivative Y ranges by default,
including overlays. Disable Auto Y on slice change in the profile context menu
to retain Y scale. X zoom is unchanged; Fit curve can refit the current plot.
First-time derivative display still fits its data and remains lazily computed.
Both 3D slice styles use the shared 3D color setting, including in overlay mode.
Show Inf / -Inf / NaN markers is off by default, with editable blue/green/magenta
colors per channel. Signals place Inf/-Inf at the visible finite maximum/minimum
and NaN at zero; without finite visible samples the infinity markers also use zero.
Nonfinite X coordinates cannot be plotted. Matrix images mark original pixels
with opaque colors. 1D nonfinite dots default to 3 px; the
per-channel size control accepts 0.5 to 20 px and leaves 2D pixel coloring intact.
Highlight clipped values defaults on; turning it off retains
clamping and normal curve/image/surface colors. Appearance options preserve raw
values, processed numeric export semantics and lazy derivative caches. Figure
exports include the currently enabled annotations.
Raw data follows the selected visible channel in the matrix list. Mesh tables
switch between points, explicit edges and faces, with zero-based point IDs
and optional RGB bytes. STEP tables describe the tessellated display mesh.
MSH imports use source coordinates in node-tag order, explicit lines and
surfaces, and exterior volume faces. Higher-order elements use their corners.
Volume connectivity and simulation fields are not retained.
Curve legends sit beside the title outside the plot, scrolling horizontally
when needed. Overlay derivatives are lazy and cached for each source slice.

Includes inclusive X/Y source-index cropping, lazy gap-aware derivatives,
X-only or XY curve zoom, and adjustable 3D sampling and height.
2D matrices offer Image/Points rendering; 3D height fields offer Surface/Points.
render_style is the canonical definition of 1D CurveStyle (Line/Points/Both),
2D ImageStyle and 3D SurfaceStyle; 1D control/settings integer IDs remain stable.
2D/3D canvas menus expose Appearance for the visible active channel: rendering
style, point size, colormap, overlay solid color/opacity and clipping color.
The Light/Dark background setting applies to 1D and 2D plots. Matrix height fields
start with an unlit height map on white. XYZ geometry starts with glossy Auto
on deep blue (#333366). SurfaceProfile defines both sets of defaults and their
YAML representation. SurfaceState resolves channel, overlay and shared settings.
SurfaceControls connects both 3D panels to that state. Only explicit edits seed
future channels. Single views of the same family share lighting. Overlay
lights remain local to the overlay. Each family's
background is shared across its channels and controls axis and legend contrast.
Menu numeric fields mirror existing
controls and also ignore wheel input. Signal/derivative menus include point size.
View parameters edits the visible center and zoom for each plot, or the
target, eye, orientation, projection and zoom for a 3D scene. Copy view
places a versioned JSON snapshot on the clipboard. Paste view preserves
displayed coordinates. Paste relative remaps the center offset and framing
using each plot axis span or the 3D bounding diagonal. Camera zoom uses the
vertical span at the focal plane. Match the canvas aspect ratio and geometry
scales for comparable 3D exports. Neither paste changes the source data.
Explicit plot ranges release conflicting aspect, Y range and slice Auto Y locks.

View settings buttons beside the plot tabs/profile open one live appearance
dialog with 1D, 2D, 3D, Colors and Markers pages. Opening settings never changes
the visible plot tab or computes derivatives. Color-range reset leaves data
bounds intact. The sidebar retains interpretation, index/value crops, sampling
and overlay alignment. XYZ clouds and meshes offer coordinate coloring with
optional glossy lighting, unlit original colors when available, and glossy
material. Glossy color maps retain the unlit legend and ignore material color
overrides. Overlays keep their per-layer color sources. Coordinate layout
below the coloring controls keeps the axis selectors and X/Y swap together.
An optional second row shows storage direction and the input color range
when applicable. XYZ tables show storage direction only when both are possible.
The 3D Color mode submenu mirrors the available rendering choices.
Share color settings carries the colormap, coordinate and other colors
across channels in single matrix mode. Lock color range expands the scale
across files and channels. Matrix values share one scale between 2D and 3D.
Point and model X, Y and Z each have their own bounds and lock. A view
without a scalar color map hides range controls and retains the saved bounds.
For a single XYZ scan, the sidebar and Appearance menu offer an experimental
Surface patches preview, off by default. Use Patch settings to adjust neighborhood
support, projection and edge limits for this window. Confirming changes
rebuilds an active preview once. Restore Defaults resets all thresholds.
The preview uses up to 1,500,000 valid points at full density, ignoring the point
budget. Local spacing and tangent planes reject unsupported connections.
Unconnected points remain visible. The projection assumes a single sheet,
so steep folds or overlapping layers may leave gaps or produce false faces.
Switching matrices turns the preview off. Each prepared matrix keeps its
latest patch geometry in memory for quick reuse. Replacing the data frame
or changing the patch settings requires new geometry. Data exports retain
the original geometry unless Surface patches + unconnected points is
selected for PLY. That target writes the preview's full vertex table and
triangle indices with its applied crop and bounds. Reopen with Open points,
edges and faces to retain the mesh and isolated points.
The status bar shows patch stages and file counts
during multi-file imports.
Point value filters always use Z. Glossy Auto uses PLY and STEP point, edge and face colors,
falling back to the default material for uncolored geometry. Material properties
previews color overrides and reflection together. Auto restores the source colors.
Each open channel keeps its own material and sidebar Shininess value, even
in overlays. Reopening a file starts with the default material.
The sidebar Light source selector switches lights directly. Light properties
opens from the sidebar, canvas menu or 3D settings. It
previews the source, position and four scene-wide gains. Cancel restores
the previous light without changing any material. Diffuse
light, fill light and the ambient floor range from 0% to 200%. Specular
highlights range from 0% to 400%. Reset light levels restores all four to
100% without changing light position or material. Each layer retains its own
reflection coefficients and shininess. Increase Specular highlights to brighten
reflections without lifting shadows. Reduce shininess for a broader highlight.
Glossy views can use a movable point light, a parallel headlight or a
camera point light. The camera point light follows the view from above
the eye and casts diverging rays even in orthographic projection.
The parallel headlight follows the camera axis across the entire view.
Its fill broadens the diffuse response. Bright diffuse colors roll off
together across RGB channels to retain their hue before specular highlights.
Switching sources retains the movable light's position and reuses normals.
The camera point light combines broad fill with one Blinn-Phong highlight.
The movable light's fill is proportional to the missing fraction of direct
diffuse light before the gains are applied. At zero fill only the selected
light and ambient floor remain.
Specular highlights blend the shaded
color toward white to preserve highlight detail on bright surfaces.
The movable light handle is a shaded white sphere on dark backgrounds and amber
on light backgrounds. Behind geometry the outline stays visible. The entire
disk inside the outline accepts drag and wheel gestures through the model.
The handle color never tints the light.
Wheel depth changes follow the light's projection ray. The gesture stays on
the light until the pointer moves away, even if the marker becomes occluded.
Live material edits reuse the current geometry and normals. All model coloring
modes share a face edge setting for black or inverted RGB outlines. Imported
line segments have a separate visibility switch. Glossy meshes keep sharp
creases while smoothing adjacent facets on curved surfaces. Binary PLY exports
preserve XYZ, explicit edges, complete polygons and optional source colors.
Auto retains coordinate precision. Choosing float32 or float64 rounds XYZ to
the selected type without changing colors or connectivity. STEP and MSH
are import-only formats. Their display geometry can be saved as PLY.
The Transform menu can
create a colorless copy while retaining the full geometry and source entry.
Slice navigation keeps only its selection controls.
Colors, slice lift/opacity, rendering styles and point sizes live in the dialog;
consistent Appearance submenus retain common shortcuts in every canvas menu.
Discrete points preserve sample positions and scalar/image colors. Each channel
retains separate 1D, 2D and 3D point diameters (0.5–64 screen pixels, default 2).
Signal and derivative samples share the 1D size; nonfinite annotations retain
their independent controls. Overlays can mix image/points or surface/points.
Maximum grid edge initially uses Auto for zoom-dependent 2D points and 3D grids.
A positive edge fixes the sampling density and zero keeps all samples.
Unconnected XYZ clouds initially use viewport-based Auto and also support fixed
point budgets or all points. The viewer remembers the last Auto/All choice separately
for grids and clouds. Meshes with faces or edges retain their complete connectivity.
Only valid sampled vertices are drawn, including isolated points beside gaps;
point-mode clipping colors clamped samples without introducing new vertices.
Nonfinite annotations in 2D remain filled pixels. Image pixels, 1D curves,
hover readouts and numeric exports retain full source resolution. Figure exports
retain the active rendering style and sampled point count.
Value bounds can be reverted independently of X/Y cropping and color limits.
XY derivatives use sorted actual X coordinates and treat repeated X as gaps.
The derivative tab computes on demand and reuses unchanged data and plots.
Actual derivative calculations print source row/column indices and timing.
Uses native Qt Fusion painting with compact layouts: main content margins are
2 px at the top and 6 px elsewhere; panel padding and vertical gaps are 2 px.
The three resize dividers are blue, amber on hover and orange while dragging.
All viewer combo boxes and integer/decimal spin boxes ignore wheel changes,
including while focused. Typing, arrow keys and buttons remain available;
wheel events can scroll the containing panel. Open dropdown lists stay scrollable.
Images expose source channels, stored bit depth, weighted luminance and the
arithmetic mean of R/G/B. Images with alpha also offer grayscale composited
over a per-channel background (default white) in source units. For MA images
the original M channel supplies grayscale without alpha. Scalar channels
support Z coloring with optional glossy lighting. Composite RGB/RGBA/M/MA views keep
image colors in 2D and 3D. Image loading prints decoder diagnostics.
Monochrome images hide RGB color. All images offer RGBA modes only when a
source alpha channel exists; RGB images never acquire a synthetic A channel.
RGB/RGBA color profiles overlay R/G/B[/A] curves; gray+alpha overlays M/A.
RGBA/gray+alpha profiles multiply color/monochrome by normalized alpha before
filtering and differentiation, while A remains an independent source-value curve.
Channel derivatives load on demand. Colors are red/green/blue, black M and dark
yellow A; filtering and derivative jump checks apply to each channel separately.
Raw data is available as a read-only spreadsheet. Two-row/column tables can
be XY signals. Point tables can supply XYZ alone or include gray or RGB values. CSV/TXT accepts
UTF-8, comma/semicolon/tab or whitespace separators, an optional textual header and empty
cells (NaN). Point clouds retain physical XYZ proportions by default.
Pure XYZ clouds support statistical and radius outlier removal over all source
points or the current crop. Preview sampling affects rendering only.
TXT files must contain numeric CSV-style tables; unrecognized text reports a
load error. Raw table columns default to 48 px and can be adjusted below the table.
1D/XY data use full-height 1D plot, 1D Derivative and Raw data tabs in one row,
hiding 2D/3D-only controls.
Returning to a matrix restores the linked image/surface and profile layout.
An image-only Hexadecimal checkbox formats 8-bit integer source values as
#VV, #RRGGBB, #RRGGBBAA or #GGAA (gray+alpha). It is disabled for floating-point
and 16-bit image matrices. Clipboard copies use
the displayed format; numeric arrays and exports keep their original values.
Right-click Export opens an independent modal settings window for selected
slices, current results or original matrices as NPY, MAT (variable 'matrix'),
XLSX, CSV or tab-separated TXT. The left sidebar contains no export controls.
Export channel appears only for multichannel/complex sources and selects the
active real-valued component; uncheck crop/bounds to retain its complete values.
Whole multichannel matrix exports retain every source channel and its axis order;
spatial/sample crop applies across channels and bounds apply to each channel.
Original image export retains all original pixels, including alpha. Slice export
is hidden in signal mode. XY cropping and value bounds can be applied separately.
Hidden/nonfinite samples become NaN in processed arrays. Full-resolution 2D
matrices can become XYZ point clouds (nonfinite points omitted); 1D signals
can become two-row/column XY tables, retaining original sample coordinates.
Color channel exports use grayscale; whole-image export keeps source channels.
Original export preserves the source dtype and complex values.
Complex single-matrix exports first ask for Current channel or Complex data
(real + imaginary), including 1D signals, 2D matrices and their 1D slices.
The matrix panel and export window explicitly identify complex sources.
Both components are preserved without value bounds when choosing Complex data;
Current channel exports only the displayed scalar values. Choosing Current channel
from Export original matrix exports the full component without crop or bounds.
Detection uses the source dtype, including zero imaginary parts. Complex CSV/TXT
produces matching _real/_imag files. Visible-matrix exports keep displayed channels.
XLSX uses one worksheet per matrix (real/imaginary sheets for complex data),
with 1D values in columns. Large integers and NaN/Inf use numeric text. Excel
row/column limits and unsupported precision raise errors; NPY preserves dtypes.
MAT stores 1D arrays as column vectors. Default filenames include the source
member, processing ranges and layout; existing names receive a numeric suffix.
Export scope chooses the selected source, its current channel or all visible matrices.
The matrix-list context menu also offers Export > All matrices as NPZ/MAT/XLSX.
This packs each source group once, including unchecked matrices and generated
results, using full original values without display-channel conversion, cropping,
bounds or alignment. Images contribute their original channels as separate 2D
arrays; derived display combinations are not duplicated. NPZ preserves array
shapes/dtypes and complex values without pickle; MAT keeps complex variables and
stores 1D arrays as columns; XLSX uses separate real/imaginary worksheets and
column vectors. Names follow each format's restrictions and gain unique suffixes.
NPY remains a single-array format. Bundles save numeric data, not view settings,
physical-axis metadata or inverse-transform history. Packing runs in the export
worker, and the single destination is replaced atomically after serialization.
The 1D slice context menu offers Add visible slices to matrices: each current
curve becomes an independent, unchecked 1D entry in the session. It retains
source-index crop, physical/aligned coordinates, alpha weighting and its own
value-bound settings. Complex sources ask for the displayed scalar channels or
both parts in one complex 1D array (without value bounds), just as slice file
export does. Identical complex slices from one source are added only once;
cancelling any question cancels the batch. RGB(A)/MA views contribute each
displayed trace. Moving/removing the source does
not change these copies. This writes no files and does not persist after closing.
Visible exports apply the displayed channel, crop, value bounds and XY alignment,
retaining each source as a separate full-resolution XY or XYZ table. Camera
zoom, 3D height multipliers and Z alignment are excluded. MAT packs separate named variables;
XLSX packs separate worksheets; NPY/CSV/TXT use one file per matrix. Separate files (including complex text's
real/imaginary pair) each get a save dialog with a descriptive default filename.
All destinations are collected before writing; cancelling cancels the batch.
Image and channel exports use fixed pixel units, including after cropping.
PNG keeps M, MA, RGB and RGBA at their original 8- or 16-bit integer depth
by default. For uint16, choosing 8-bit divides all channels by 257 and rounds.
Export > Image opens a separate pixel export dialog for all channels or the
current scalar channel. Float images use [0, 1], [0, 255], [0, 65535] or
finite custom limits. Values are clipped to that range, mapped linearly and
rounded to the requested depth, including alpha. Float PNG defaults to 8 bits
and supports 16 bits. The input range defaults to [0, 1].
BMP always uses 8-bit grayscale or RGB. Hidden samples become zero.
For non-image matrices, grayscale PNG/BMP maps the finite minimum and maximum
to 0 and 255 after crop/bounds. Constants and nonfinite gaps become black.
Entirely nonfinite matrices are rejected. No axes, colormap,
camera or overlay alignment is baked into these matrix images; use Export figure
for the rendered view. Saves report progress/completion inside the export dialog.
Export figure opens a separate preview dialog for the current 2D image, 3D
surface/cloud, 1D signal/slice or derivative, including visible overlays.
It preserves zoom, camera, colors, axes, colorbars and selection markers while
omitting GUI controls and hover cursors. Output supports PNG, lossless TIFF,
JPEG, and SVG for 2D/1D plots (embedded pixels for image data, vector curves/text).
Choose image width/height, print DPI, transparent background (except JPEG),
optional title and a wrapped full-name legend. Aspect locking links width and
height to the original plot; unlock it to set both dimensions independently.
The final dimensions include annotations. Axes reflow and 3D is rendered in the
new viewport; original viewer geometry/ranges/camera are restored afterward.
Default width is 2400 px and DPI is 300. 2D/curve exports disable screen
downsampling temporarily; 3D uses the existing sampled mesh at higher image
resolution. Only selecting derivative export requests its lazy computation.
Closing the dialog restores the original tabs. Saves replace files atomically.

Fourier opens a modal FFT/IFFT dialog for the selected signal, image channel,
complex matrix, crop or slice. Results become independent complex matrices in
the tree. Input range distinguishes full matrices/signals, cropped matrices/signals,
full 1D Slice and cropped 1D Slice, with the selected source row/column named.
Full scopes ignore current X/Y and value bounds. Cropped real channels use the
inclusive X/Y region and Z/value bounds. Finite outliers default to their nearest
bound, with 0/valid maximum/valid minimum alternatives, independently of the
viewer's Clamp/Hide mode. NaN, +Inf and -Inf each offer 0 (default), valid maximum
or valid minimum. Extrema use original finite, in-bound samples from the selected
input, before replacement; an empty reference pool requires zero filling.
Full complex input replaces an entire sample with 0+0j if either component is
nonfinite. Complex phase channels only offer zero filling; nonfinite original
complex samples are phase gaps. Both full complex and phase input ignore Z/value
bounds but retain X/Y cropping. Phase views also disable value bounds in the UI.
Samples are never deleted or compressed; replacement counts are logged and stored
in transform provenance. Original data remain unchanged.
The dialog snapshots row/column, crop and bounds when opened; full Slice spans
the entire selected source axis and crop Slice retains the crop's axis origin.
A completion dialog offers to display only the new result (Yes) or
keep the current view and add it unchecked (No).
FFT uses complete centered spectra; IFFT restores recorded axes and
normalization for generated spectra. IFFT is available only for complex sources,
locks full complex input and excludes cropped frequency scopes and value bounds.
Full 1D slices remain available along complete frequency axes.
Sampling intervals/units, axes, padding,
normalization, precision, optional mean removal and periodic windows are configurable.
XY input must have unique uniformly spaced X. Point clouds are unsupported. Calculations run on
demand in a worker at full resolution. Frequency coordinates are shared by plots,
surfaces, profiles, derivatives and coordinate-table exports. Complex display
offers Real, Imaginary, Magnitude, Phase (rad) and Magnitude (dB). The dB view
uses the selected region's peak as 0 dB and an adjustable floor (default -120 dB).
Data conversion provides custom dB references and degree-valued phase as separate
matrices. Complex data remain intact. Ordinary exported array files do not retain Fourier metadata;
external IFFT requires specifying spectrum order, frequency spacing and normalization.
Windowing, mean removal and value bounds cannot be undone by IFFT.

Command-line files load sequentially into one workspace in argument order.
Import errors or canceled selections skip that file and continue with the next.
--key, --mode and --channel-axis apply to each command-line file; mode/axis
overrides select the first imported matrix in each file. Single matrix mode
displays the last successfully added file's first matrix and retains the others.
"""


PACKAGE_NAME = "personal_matrix_viewer"
DEPENDENCIES = "numpy opencv-python Pillow matplotlib PySide6 pyqtgraph pyvista pyvistaqt vtk scipy h5py openpyxl xlrd PyYAML"


def _grid_edge_argument(text: str) -> int:
    if text.lower() == "auto":
        return -1
    try:
        edge = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("expected auto or an integer") from None
    if edge < 0 or edge == 1:
        raise argparse.ArgumentTypeError("expected auto, 0 (full resolution) or at least 2")
    return edge


def main() -> int:
    """Parse arguments and run the GUI, returning its exit status.

    Side effects:
        Selects PySide6 for this process, imports the viewer package, opens
        a Qt window and runs its event loop. Prints dependency errors.
    """
    Console.initialize_ansi_output()
    parser = Console.argument_parser(HELP)
    parser.add_argument("files", nargs="*", type=Path, metavar="file", help="Files to open in argument order; omit for an empty GUI")
    parser.add_argument("--key", help="Initial MAT variable, NPZ member, Excel worksheet or image matrix label for each file (e.g. R, G, B, A, Monochrome)")
    parser.add_argument("--mode", choices=("matrix", "signal", "xy", "points"),
                        help="Interpret the first matrix in each file as a matrix, signal, XY table, or XYZ, XYZM or XYZRGB cloud")
    parser.add_argument("--channel-axis", type=int, help="Channel axis for the first imported matrix in each file (negative indices accepted)")
    parser.add_argument("--max-edge", type=_grid_edge_argument, metavar="auto|SIZE",
                        help="Override the remembered grid sampling for this launch: auto, 0 for all samples, or an edge of at least 2")
    args = parser.parse_intermixed_args()

    # ── dependency checks and package loading ──────────────
    Console.set_locale_utf8()
    os.environ["QT_API"] = "pyside6"
    os.environ["PYQTGRAPH_QT_LIB"] = "PySide6"
    package_dir = Path(__file__).with_name("matrix-viewer")
    try:
        importlib.import_module("openpyxl")
        importlib.import_module("yaml")
        if not getattr(sys, "frozen", False):
            spec = importlib.util.spec_from_file_location(
                PACKAGE_NAME, package_dir / "__init__.py",
                submodule_search_locations=[str(package_dir)],
            )
            if spec is None or spec.loader is None:
                raise ImportError(f"Cannot load viewer from {package_dir}")
            package = importlib.util.module_from_spec(spec)
            sys.modules[PACKAGE_NAME] = package
            spec.loader.exec_module(package)
        app_module = importlib.import_module(f"{PACKAGE_NAME}.application.app")
    except ImportError as exc:
        print(f"{FLRed}Viewer dependency could not be imported: {exc}{CRst}")
        print(f"Install with: conda run -n base python -m pip install {DEPENDENCIES}")
        return 1
    System.enable_dpi_awareness()
    run = cast(Callable[[list[Path], str | None, str | None, int | None, int | None], int], app_module.run)
    return run(args.files, args.key, args.mode, args.channel_axis, args.max_edge)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
