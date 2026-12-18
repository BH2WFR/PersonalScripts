# PDF Binarizer

See the [shared workflow](../README.md#single-document-editors) for navigation,
zoom, page extraction, task controls and output naming.

## Profiles and previews

New PDFs assign every page, including covers, to `default`. The two built-ins
`default` and `no-processing` cannot be renamed or deleted. Select pages with
Ctrl/Shift and click a profile, or use **Apply to pages…** with a nonempty
[page range](../README.md#preview-toolbar). Turning a page loads its existing
assignment. The list omits the default profile's ranges.

**Add copy** duplicates the selected settings under a new name, using the
default settings when copying `no-processing`. Editing a profile updates every
page assigned to it. Deleting a profile requires choosing a replacement.
Profiles and assignments last until the PDF is closed or replaced.

Opening a PDF, turning pages or committing a setting refreshes the preview.
**Show original** stays active across page turns. An amber label reminds you
when it hides a processing change. **Red boxes** shows detected illustration
regions. Toggling cached outlines does not rerender the result. On an original
page the worker may need to run detection. Pages assigned to `no-processing`
have no detected regions.

A cache hit displays immediately. Original views bypass the 300 ms delay used
for processed previews. A newer selection supersedes a pending render. The
cache keeps an original and the latest processed view per page, including
image placements and region overlays. Reopen the document after external edits
to the source or region JSON. Preview rendering is capped at 300 DPI and
16 million pixels independently of export resolution.

## Conversion and saving

Right-click **Save shown page with binarizer settings** for a single processed
page. Destinations outside that page and the full outline require a whole PDF.

**Binarize entire PDF** processes the original and stages a private working copy.
The completion dialog compares the original and processed sizes, including the
signed difference and percentage. A failed or stopped run keeps the last result.
**Save PDF…** copies it without reprocessing. After settings change,
**Save previous PDF…** requires confirmation. Run the conversion again to include
the new settings. Optional [review files](#optional-review-files) are published
after the PDF. A separate copy failure is reported in the save dialog.

## Ownership

| Module | Responsibility |
| --- | --- |
| `app.py`, `panel.py` | Desktop window and grouped profile controls |
| `project.py`, `worker.py` | Session profiles, validated worker messages and isolated processing |
| `settings.py` | Immutable settings, defaults and validation |
| `workflow.py` | Authentication, page skips, safe output and sidecar files |
| `objects.py` | Resource isolation, transforms, image jobs and vector colors |
| `raster.py` | Levels, enlargement, sharpening and 1-bit encoding |
| `regions.py` | Region detection, shaded-text cleanup, denoising and crop codecs |
| `chromatic.py` | Colored foreground, sparse frame splitting and text-like color classification |

## Processing

For a scan with an OCR layer, the binarizer replaces the image in the page's
private resources. It keeps the original image placement, clipping, page
rotation and searchable text. Both [OCR](../ocr/README.md) deskew methods
are supported. A correction matrix stays in the page instructions, while a
scan with rotated pixels is processed in its corrected orientation. Neither
method needs another OCR pass.

Ordinary scans keep their original content streams. Inline images, a resource
used at different sampling sizes and vector paint changes can require rewriting
instructions. Text strings, fonts and rendering modes are retained. Links,
annotations, widgets, metadata and bookmark destinations follow the
[ordinary PDF save policy](../../../../utils/docs/pdf.md).

Images inside nested Form XObjects and inline images are supported. Their axis
lengths on the page determine sampling at **Sampling target (DPI)**. By default
each axis is capped at the source image's effective native resolution.
**Render at target DPI** asks the PDF renderer to enlarge a lower-DPI image;
this can preserve visible pixel steps. The separate **Lanczos text enlargement**
resizes the sampled grayscale before binarization. For example, native sampling
of a 96-DPI JPEG followed by 3x Lanczos yields roughly 288-DPI one-bit text.
Both sampling modes reduce higher-DPI images; neither setting changes viewer zoom.
Preview and export use the same policy, saved separately in each profile.
The right-side Images tab lists the displayed page's image placements, PDF
encoding, effective DPI, pixel dimensions and position in points from the page's
top left. Original and processed views list their own elements. Click a row to
outline it in blue; click again, empty space or Esc to clear the outline.
Above the list, page size is shown in points and millimeters. A main-scan DPI
appears when one image covers at least 80% of the page, while preview DPI is
calculated from the actual displayed raster size; PDF pages have no intrinsic DPI.
Detection and crop extraction use the original rendering before levels and
binarization. The thresholded image has white holes underneath the illustration
crops. An isolated PDF transparency group preserves placement, clipping,
transparency and layer visibility. Text-only pages acquire no raster images.
Existing 1-bit stencil masks retain their shape and inherited color.

Changed pages and forms receive private resource dictionaries. Before processing,
shared image/form resources on skipped pages are also copied. Read-only fonts and
annotation appearances remain shared. Identical processed image uses at the same
size/settings share the encoded result; differing page region overrides do not.
MuPDF stays on the main thread. A bounded worker queue owns independent Pillow
images; cancellation closes all images and waits for encoders before cleanup.

The vector-color setting defaults to **off**. When on, solid strokes/fills become
black unless their color is white; their geometry stays vector. Source colors
are restored before any following text. Tiling patterns are processed recursively,
retaining their text and vector paths. Gradients and shading patterns are rendered
as separate 1-bit paint images with alpha masks at base DPI, without rasterizing
the surrounding page. Transparency/blending remain PDF graphics-state effects;
black paint may therefore appear gray when the source specifies partial opacity.

Processed previews start with a fresh extract of the physical page. Full
conversion reopens the source and isolates resources per profile.

## Image settings

Under **Text → Binarization**, each profile has its own **1-bit compression**.
**Which is smallest** (default) compares the [available encodings](../README.md#compression)
for each image. To force one method, choose **Flate**, **CCITT Group 4** or
**CCITT Group 4 + Flate**. The **Images** tab reports the actual encoding.

**Flate level** defaults to 9. Level 0 stores data without compression, 1 favors
speed and 9 favors size. The level applies to both Flate candidates in automatic
mode. Group 4 alone has no level setting. The two Group 4 options require
Pillow with libtiff.

This setting covers binary scan backgrounds, cleaned text crops and rasterized
one-bit vector fills. It preserves the binary pixels and leaves protected color
and grayscale crops on their own settings. Thresholding and resampling can
still change scan detail.

Fixed thresholding defaults to 180; Sauvola defaults to window 31, k 0.2, R 128.
Image processing order: detect/crop, levels, Lanczos enlargement, optional Unsharp
Mask, binarize, shaded-text cleanup, isolated-speck removal, white holes and crops.
Levels, sharpening, denoising, shaded cleanup and region detection default off;
upscale defaults to 1. Window and radius are specified in base pixels and scale
with enlargement. Crop resolution stays at base DPI. Speck size/distance scale
from 240 DPI and protect nearby punctuation.

Shaded-text cleanup requires Sauvola and considers local text polarity. Gradient
fills can become white; flat reversed labels retain white text on black. Uncertain
panels follow the selected crop depth without contrast enhancement. Preview is
recommended for faint lettering. Explicit region lists override automatic crops.

Detection profiles text-first/balanced/image-first use 1.0/0.8/0.6 thresholds.
Higher values protect fewer regions; these are heuristic scores, not probabilities.
Detection combines gray texture with a separate color-foreground pass. The latter
retains small colored text/icons and large illustrations, suppresses pale paper
and color fringes next to neutral ink, and splits sparse decorative frames so
their body text can still be binarized. Very faint colors can fall below detection;
use Red boxes to review difficult pages.

**Colored text mode** defaults to **Follow illustration settings**. The optional
Color4/Color8 paths encode text-like colored strokes in 16/256 indexed colors,
with separate contrast (default 1.5, 1 disables it), no dithering, and lossless
Flate. Detection is geometric/color-based, not OCR: small monochrome icons can
qualify too. Text embedded in a larger illustration follows that illustration;
explicit imported regions retain their own resolved settings. Each profile has
independent settings for the current PDF.

**Whiten text crop background** is an independent, initially disabled option
for detected colored text, including Follow mode. Pixels become pure white when
all source RGB channels reach **Text crop white point** (default 235). Lower
values remove more background but may erase pale strokes. This runs before crop
contrast and palette quantization; these crops use Flate, with a reserved white
palette entry, to keep the cleaned pixels exactly white. It does not change
ordinary illustrations or the black/white points for binary text.

**Whiten image crop background** separately cleans automatically protected
illustrations and uncertain shaded-text panels. It defaults off, with an
**Image crop white point** of 235. The same RGB test runs before contrast and
quantization, with 255 leaving the source unchanged. Detected colored text keeps
its own whitening controls, even in Follow mode; imported region lists remain
authoritative. The image codec is retained to avoid unexpectedly inflating large
illustrations: JPEG can reintroduce near-white pixels, while Flate preserves
cleaned white exactly. Lower white points can remove pale illustration details.

`keep` and `gray8` use JPEG (quality 30 by default) or lossless Flate;
`gray8` removes color without reducing the 256 available gray levels. `gray2`,
`gray4`, `color2`, `color4` use genuine packed 2/4-bit Flate images (4/16 levels or
palette colors). `color8` uses 8-bit palette indices (256 colors), unlike `gray8`
which removes color. Quantization/contrast can lose detail; Flate preserves the
resulting indices exactly. Dithering and general crop contrast default off.

## Optional review files

The GUI Output tab controls workers, automatic preview opening and optional review
files. Region JSON is bound to the source SHA-256 and page count. Rectangles use
normalized displayed-page coordinates, origin top-left, x right/y down. A listed
page overrides detection, `[]` means no boxes, and missing pages use automatic
detection when enabled. Each region can override mode, dither, contrast, quality
and codec, plus `white_point` (255 leaves source white unchanged); page objects can contain `defaults` and `regions`. Later boxes paint on
top. `text`/`text-invert` modes produce cleaned binary text overlays.

The engine maps page rectangles to each intersected image; rotated or sheared
rectangles use enclosing bounds. Sidecar annotations are review PNGs, not PDF
annotations. Export paths derive from the chosen PDF path; skipped pages are
omitted. The JSON always records resolved crop settings.

Run regression checks from the repository root with:

```text
conda run -n base python -m unittest discover -s test -p "test_pdf_binarize*.py"
```
