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

Opening a PDF, turning pages or changing a setting that affects pixels
refreshes the preview. Lossless codec and Flate level changes apply to the
next conversion without rerunning the current preview.
**Show original** stays active across page turns. An amber label reminds you
when it hides a processing change. **Region boxes** starts checked for each
new PDF. It shows detected areas without enabling detection. Hover inside
a box to inspect the mode, bit depth and compression of the cached preview.

| Outline | Meaning |
| --- | --- |
| Red | Illustration |
| Green | Colored lettering |
| Purple | Shaded or reversed lettering |
| Dashed orange | Uncertain shaded lettering using the fallback setting |
| Blue | Image selected in the Images list |

The outlines stay out of the PDF. Toggling them reuses cached detections.
The original view may need to run detection. Skipped pages have no boxes.

A cache hit displays immediately. Original views bypass the 300 ms delay used
for processed previews. A newer selection supersedes a pending render. The
cache keeps an original and the latest processed view per page, including
image placements and region overlays. Reopen the document after external edits
to the source or region JSON.

At **100%**, one pixel in the image covering the largest visible area maps to
one physical screen pixel. If its horizontal and vertical DPI differ, their
geometric mean preserves the page proportions. Other images retain their PDF
placements and render at their own resolutions. **Show original** and profile
changes keep the same area in view, so the percentage can change when the
reference image changes. Smaller scales smooth the display of one-bit scans.

Copying and image export render the page on demand at 300 DPI within
16 million pixels. Pages without images use those dimensions for 100%.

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
| `smart_crop.py` | Single-use image checks, visible bounds and cropped placement |
| `raster.py` | Levels, supersampling, sharpening and 1-bit encoding |
| [Shared JBIG2 encoder](../common/jbig2.py) | Optional generic-region encoding and decoded pixel verification |
| `regions.py` | Detection, overlap resolution, denoising and crop codecs |
| `shaded.py` | Local stroke polarity, reversed lettering and divider preservation |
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

**Target DPI** sets the one-bit grid for each image placement. By
default each axis is capped at the source image's effective native resolution.
**Render at target DPI** also enlarges lower-resolution images. Both policies
reduce higher-resolution scans. Preview and export use the same profile.

**Lanczos supersampling** changes only the internal thresholding grid. At 3×,
each output pixel takes the majority of nine binary samples. Ties at 2× or 4×
use the original-size threshold decision. With a 250 DPI target and native
sampling, a 200 DPI scan stays at 200 DPI even at 4×. The output stays one bit
per pixel. Higher factors cost more time and memory.

For ordinary images, inline images and images in nested forms, MuPDF renders
the original color space and Decode mapping before thresholding. This includes
packed 2- and 4-bit gray, 16-bit components, indexed palettes, calibrated and
ICC colors, CMYK, Lab, Separation and DeviceN. Named color spaces follow the
local resource dictionary. An unresolved name stops conversion. Transparency
is preserved separately from the binary foreground.

The right-side Images tab lists the displayed page's image placements, PDF
encoding of the cached preview, effective DPI, pixel dimensions and position
in points from the page's top left. Right-click a row and choose **Zoom to
native pixels** to center that image at its own resolution within the zoom
limits. Click a row to outline it in blue. Click again, empty space or Esc
to clear the outline.
Above the list, the summary gives page size in points and millimeters, the
reference image's effective DPI and the separate output raster dimensions.
Detection and crop extraction use the original rendering before levels and
binarization. The thresholded image has white holes underneath the illustration
crops. An isolated PDF transparency group preserves placement, clipping,
transparency and layer visibility. Text-only pages acquire no raster images.
Existing 1-bit stencil masks retain their shape and inherited color.

Changed pages and forms receive private resource dictionaries. Before processing,
shared image/form resources on skipped pages are also copied. Read-only fonts and
annotation appearances remain shared. Within a profile, matching uses of one
source image share the encoded result. In one-bit recompression, the final
pixel dimensions determine reuse. Two halves of a spread can have different
page boxes or deskew angles and still use one scan. Ordinary binarization also
accounts for fractional sampling, color resources and local region overrides.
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

## Trimming hidden image margins

**Text → Resolution → Smart crop** is off by default. Enable it when a scan
extends beyond the visible page or a rectangular clipping path. The tool
maps the visible bounds back into the image, rounds outward and keeps two
extra pixels at each cut edge. It skips trims that save less than 2% of the
pixels. A small PDF form positions the result without moving text or changing
the page size. Keep the source if you may need the hidden margins later.

Ordinary binarization trims the sampled image before processing text and
illustrations, including protected color and grayscale regions. Check the
preview because removing a margin can change automatic detection.
**Recompress 1-bit only** trims only eligible black-and-white images.
On an unchanged grid, **Which is smallest** keeps the original stream if
the trimmed encoding plus estimated form overhead would cost as much or more.

The tool skips shared scans, repeated placements, inline images, patterns,
images with masks and complex clipping paths. Preview and single-page export
check sharing in the entire source. Opposite pages of a spread keep the
complete scan. This option cannot remove sensitive content reliably.

## Recompressing an existing one-bit PDF

On the **Text** tab, enable **Recompress 1-bit only** for a previously
binarized scan. Set **Target DPI** to 250 for small print or try 200
for a smaller file. The target caps each image axis independently. A 500 DPI
scan can be reduced to 250 DPI while a 144 DPI scan keeps its original pixels.

This mode processes opaque one-bit DeviceGray images with standard or inverted
black and white values. It leaves color covers, grayscale crops, indexed
artwork, masks and vector paint in place. It ignores text enhancements, region
overrides and detection settings. Switching back restores the profile's
ordinary binarization settings.

**Ink coverage** sets the minimum fraction of black area in a reduced pixel.
At 50%, a half-black pixel becomes black. Lower the value to strengthen thin
strokes or raise it to separate touching strokes. Check diagrams, punctuation
and reversed headings. Reducing the resolution discards detail. If the old
conversion already damaged lettering, use the original scan when available.

**Which is smallest** compares lossless encodings of the resulting pixels.
On an unchanged grid, it can retain an already compressed source stream
when that would save space. Uncompressed images always use an explicit
encoding to prevent automatic fax compression during the final PDF save.
**Try lossless JBIG2** adds a verified candidate on export. Neither setting can reduce the space used by unrelated vector
outlines or embedded fonts.

## Image settings

Under **Text → Binarization**, each profile has its own **1-bit compression**.
**Which is smallest** (default) compares the [available encodings](../README.md#compression)
for each image. To force one method, choose **Flate**, **CCITT Group 4** or
**CCITT Group 4 + Flate**. The **Images** tab reports the actual encoding.

**Flate level** defaults to 9. Level 0 stores data without compression, 1 favors
speed and 9 favors size. The level applies to both Flate candidates in automatic
mode. Group 4 alone has no level setting. The two Group 4 options require
Pillow with libtiff.

**Try lossless JBIG2** adds a candidate for binary backgrounds on export in
**Which is smallest** mode. It requires `jbig2` from jbig2enc on PATH and
uses a temporary PNG. It uses generic regions without symbol substitution.
The exporter keeps the existing encoding if the candidate fails, is larger,
or decodes to different pixels. Streams below 1 KiB skip this comparison.
Leave this off for readers that lack JBIG2 support. The preview uses the
standard codecs.

This setting covers binary scan backgrounds, cleaned text crops and rasterized
one-bit vector fills. It preserves the binary pixels and leaves protected color
and grayscale crops on their own settings. Thresholding and resampling can
still change scan detail.

Fixed thresholding defaults to 180. Sauvola defaults to window 31, k 0.2, R 128.
Sauvola compares horizontal and vertical bars with the paper on either side
to keep faded strokes solid when the window sees only ink. This correction
stays in the one-bit layer and needs no region box. If other wide strokes
still look hollow, try a window about twice the sampled stroke width.

Under **Cleanup**, **Smooth dense halftones** softens dense midtone patterns
before fixed thresholding. It can save space on noisy illustrations and erase
fine details. Inspect fine print, diagrams and reversed labels in the preview.

Levels, internal resampling and sharpening precede binarization. The window and
radius scale with supersampling. Speck removal runs on the final binary grid
using distances scaled from 240 DPI. These enhancements and the three detectors
start off.

## Special text

**Detect shaded text** and **Detect colored text** work independently of
**Protect illustrations automatically** and of each other. Each has its own
threshold. Start at 0.80. Higher thresholds require stronger detection evidence.

### Shaded text

- **Preserve text polarity** keeps reversed labels white on black and removes
  pale backgrounds behind dark ink. **Black on white** also reverses dark
  labels within their detected outline. Both produce one-bit pixels and work
  with either threshold method on the Text tab.
- **Gray2** and **Gray4** retain four and sixteen gray levels. **Keep original**
  preserves sampled tones. These modes use lossless Flate independently of
  picture quality, sharpening and background whitening.
- **Uncertain regions** defaults to Gray4 to retain narrow strokes and mixed
  tones. Select Black on white here as well as under Processing mode to
  normalize even uncertain labels.
- **Local contrast** starts at 1.2. **Stroke adjustment** thickens or thins
  one-bit strokes. **Preserve borders and dividers** helps retain straight
  rules and outlines when changing polarity.

The detector separates light lettering from grain on dark title strips
and looks for short, rotated labels inside diagrams. It keeps the original
angle when converting white letters to black.
When a strip touches a ruled table, the header and shaded body can have
separate boxes with opposite text polarities. In illustrated cards with
separate prose, picture protection can cover just the drawings. Repeated
aligned cards help confirm uncertain labels. Check thin rules and faint
white lettering in the preview.

### Colored text

**Binarize with text** applies local contrast enhancement and the Text tab
settings to the detected strokes. **Follow illustration settings** explicitly
uses the image controls. **Color4** and **Color8** keep 16 or 256 colors with
lossless Flate, no dithering and separate contrast (default 1.5, off at 1).

## Illustrations

Enable **Protect illustrations automatically** on the Images tab. Text-first,
Balanced and Image-first use thresholds of 1.0, 0.8 and 0.6. Detection uses
texture, connected outlines, stroke color and spacing. Small symbols can
resemble characters and very pale lettering can escape detection.

Pictures retain their sampled resolution by default. For soft scans, try
**Enlarge pictures 2×** and **Image sharpening (%)** at 80–110.
Picture enlargement is independent of text supersampling. Crops that would
exceed eight million pixels after enlargement stay at their sampled size.
Sharpening (0–300%, default 0) runs before color reduction.
Enlargement costs time and space. Excess sharpening emphasizes noise.

The two background whitening options default off. Each turns pixels white
when every RGB channel reaches its own white point (default 235, off at 255).
Lower values can erase pale details. Text whitening applies to Follow, Color4
and Color8 and uses Flate to preserve white. Picture whitening keeps the
selected codec. JPEG can reintroduce near-white pixels.

`keep` and `gray8` use JPEG (quality 30 by default) or lossless Flate;
`gray8` removes color without reducing the 256 available gray levels. `gray2`,
`gray4`, `color2`, `color4` use genuine packed 2/4-bit Flate images (4/16 levels or
palette colors). `color8` uses 8-bit palette indices (256 colors), unlike `gray8`
which removes color. Quantization/contrast can lose detail; Flate preserves the
resulting indices exactly. For packed grayscale and palette images the preview
uses fast Flate. Single-page and whole-document saves also compare PNG filters
to minimize size without changing any pixels. Dithering and general crop
contrast default off.

## Optional review files

The GUI Output tab controls workers, automatic preview opening and optional review
files. Region JSON is bound to the source SHA-256 and page count. Rectangles use
normalized displayed-page coordinates, origin top-left, x right/y down. A listed
page overrides detection, `[]` means no boxes, and missing pages use automatic
detection when enabled. Page objects can contain `defaults` and `regions`.
Each region can override `mode`, `dither`, `contrast`, `quality`, `codec`,
`white_point`, `enlarge` and `sharpen`. The optional `color_text` field
(`binary`, `follow`, `color4`, `color8`) marks lettering. Only `binary` puts
it in the page layer. The alternative `shaded_mode` field accepts `preserve`,
`black`, `gray2`, `gray4` or `keep`. Its `reversed`, `uncertain`, `stroke` and
`rules` fields retain the detected polarity, fallback status and local settings.
The resolved mode is reused on import. The `text` and `text-invert` crop modes
remain available for explicit one-bit overlays.

The engine maps page rectangles to each intersected image; rotated or sheared
rectangles use enclosing bounds. Sidecar annotations are review PNGs, not PDF
annotations. Export paths derive from the chosen PDF path; skipped pages are
omitted. The JSON always records resolved crop settings.

Run regression checks from the repository root with:

```text
conda run -n base python -m unittest discover -s test -p "test_pdf_binarize*.py"
```
