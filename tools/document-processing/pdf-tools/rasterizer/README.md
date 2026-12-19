# PDF Rasterizer

Rasterizer paints the visible page, including text, vector graphics and images,
into one opaque image. The original paper size, crop, rotation, page labels,
bookmarks and ordinary document metadata stay in the full PDF. Processed pages
lose text selection, search, hidden OCR text and editable form controls. File
size can grow, especially for text documents. Use the original for editing.

## Profiles and preview

The `default` profile applies to all pages initially. Select one or more pages
and click a profile, or right-click a profile and choose **Apply to pages…**.
For example, apply `no-processing` to `1,-1` to keep both covers. Page ranges
use physical numbers and accept filters such as `all|odd`. Skipped pages keep
their content and interactivity, so the result can contain a mix of image and
searchable pages.

**Add copy** creates an independent profile for the selection. Editing a
profile changes every page using it. Profiles last for the open document.
The preview uses the final image codec. The size below the settings measures
the encoded image alone. Hold **Space** over the focused viewer to compare
views. See the [shared preview controls](../README.md#preview-toolbar).

## Rendering and compression

- **Output DPI** sets the final pixel density from 36 to 1200. At 300 DPI
  with 2× supersampling, the renderer samples at 600 DPI and reduces to
  300 DPI using Lanczos. Select 1× for direct rendering. Higher factors
  increase processing time. Rendering uses overlapping bands. If the final
  canvas exceeds the memory or dimension limit, lower the DPI for that page.
- **Background** fills transparent parts of the page. An opaque white object
  remains white. Visible annotation and form appearances are included by
  default. Turn off **Include visible annotations** to omit them. Links are
  removed unless **Keep clickable links** is checked.
- RGB and grayscale support JPEG or lossless Flate. JPEG defaults to quality
  95 and full color sampling (4:4:4). For black and white, pixels below the
  threshold become black after downsampling. Automatic compression chooses
  the smallest available lossless encoding. CCITT Group 4 needs Pillow with
  libtiff. Flate level changes compression effort without changing pixels.

## Saving

**Rasterize entire PDF** processes the original using the current assignments,
even while **Show original** is checked. Pause and stop are available at safe
boundaries. **Save PDF…** publishes the last successful working copy. A failed
or stopped run leaves the previous copy available. Use the preview context
menu to save only the displayed page. A single page cannot retain links to
other pages. The [PDF output policy](../../../../utils/docs/pdf.md) removes
encryption and PDF/A identification. Rasterization is not a redaction tool.

## Implementation

[mainwindow.ui](mainwindow.ui), [settings.ui](settings.ui) and [app.py](app.py)
belong to Rasterizer. The [worker](worker.py) retains a read-only preview
source and opens a private reader for conversion. The [engine](engine.py)
writes a private image resource and content stream on each processed page,
leaving shared resources on skipped pages intact.
