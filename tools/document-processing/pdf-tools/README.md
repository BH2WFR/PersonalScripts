# PDF desktop tools

The nine PDF applications use two window layouts. This guide defines their
shared interaction rules. Tool guides cover processing settings and output fidelity.

| Workflow | Tools | Primary action |
| --- | --- | --- |
| File list | [Compressor](#compression), [decryptor](#decryption) | Process checked files or the entire list |
| Single PDF, working copy | [Binarizer](binarizer/README.md), [OCR](ocr/README.md), [Rasterizer](rasterizer/README.md) | Process the document, review it, then save |
| Single PDF, direct save | [Bookmarks](bookmark_editor/README.md), [font replacement](font_replacer/README.md), [page splitting](page_splitter/README.md), [metadata](#metadata) | Review edits or settings, then save the PDF |

## Completion and progress

**Every completed whole-document operation and every completed batch must show
one result dialog and request native desktop attention.** Use
[`show_pdf_completion`](common/file_actions.py) for a processing result and
`show_pdf_output` for a published file. Both use `QApplication.alert` on the
owning window. The desktop decides how to signal an inactive window, for example
by flashing its taskbar button or bouncing its Dock icon.

- Report the user action once. A batch or bookmark recognition queue produces
  one summary after the final item, even if some files failed or needed no changes.
  Password retries, name conflicts and paused requests do not complete the job.
- Distinguish a working copy from a saved file. A finished conversion tells the
  user how to save it. A later save has its own confirmation with **Open path**.
  Direct saves combine the result and destination in one dialog.
- Report explicit DPI and document font scans. Automatic file inspection, page
  navigation and preview rendering stay silent. Trying OCR on one page can
  request attention without interrupting the preview with a dialog.
- Stopping a task clears progress without a success dialog. Show a failed
  document operation as an error. Include per-file failures in the batch summary.

[`TaskControls`](common/task_buttons.py) binds **Pause / Resume** and **Stop**
to the worker. Pause takes effect at a safe boundary. Stop also works while
paused. A page, encoding step or PDF save already in progress may finish first.
Recognition pauses between requests and keeps completed pages on Stop.

On Windows, [taskbar progress](../../../utils/docs/qt.md#taskbar-progress)
tracks the current operation, files in a batch or pages in a recognition queue.
An unknown total uses the activity indicator. Pausing changes its state and
finishing, failing or stopping clears it. The in-window progress bar remains
available on all platforms and shows the current file's stage during a batch.

## Single-document editors

Use **Open PDF**, **Close** where available and **Save PDF…** with
`configure_pdf_buttons`. The title follows `Tool Name - File Name` while a PDF
is open. Closing or replacing the document must account for unsaved changes.
The metadata editor uses property tabs. The other six editors share a page
preview between tool settings and the page/bookmark navigator.

### Preview toolbar

Promote the same [`PageToolbar`](common/page_toolbar.py) in every `PreviewPane`.
Call `bind_viewer` once. Keep previous/next, physical page number and count,
**Fit page**, **Fit width**, **100%**, the editable zoom percentage and **Auto fit**
in this order. Put tool-specific options in the tool's own controller and
`PreviewOptionsToolbar` on the right. Both toolbars support native overflow.

- Enter or leaving an input commits its value. Wheel zoom follows the pointer.
  Drag to pan. Auto fit fits each new page. Disable it to keep the zoom when
  turning pages. Comparing views of one page keeps the current position.
- With the preview focused, hold **Space** to see the original page. If
  **Show original** is checked, hold **Space** to see the processed result
  instead. Releasing the key or moving focus restores the selected view.
  The checkbox and processing settings stay unchanged.
- [`PageViewer`](common/viewer.py) redraws the visible PDF region at the
  display resolution. Text and paths stay sharp at any zoom. Each image keeps
  its placement and pixel dimensions. Image smoothing stops at 100%.
- At 100%, Bookmark Editor, Font Replacer and Page Splitter size PDF points
  using Qt's logical screen DPI (72 points per inch). [Binarizer](binarizer/README.md#profiles-and-previews)
  uses the main scan, Rasterizer uses the encoded page image and OCR uses its recognition input resolution, mapping
  one image pixel to one physical display pixel.
- In the viewer or **Pages**, PgUp/Left/Up and PgDn/Right/Down turn pages.
  Ctrl/Shift selects multiple rows without starting another preview.
  Focused settings and text editors retain their own shortcuts.
- Right-click to extract the source page with text and vectors or use the full
  page rendered on demand for image PDF, PNG or clipboard output. Image PDFs retain the
  paper size. Zoom, pan and guide overlays do not affect these outputs.
- [Page ranges](common/range_input.py) accept expressions such as `1,2,4-10`.
  **Odd** and **Even** filter physical page numbers with `|odd` and `|even`.

## Batch tools

[`BatchWindow`](common/batch_window.py) owns file selection, destinations,
sequential submission and the final counts. Add or drop PDFs together. File
checkboxes define the selection independently of row focus. **Selected** uses
checked files and **All** uses the full list. Removing rows only edits the list.

The context menu opens the clicked original or last saved result. Copying
paths uses checked files in list order, falling back to the clicked row.
Only existing outputs are copied. A new run reads the original inputs and
preserves checks and previous successful output details.

Choose one filename for a single file or a common destination folder for a
batch. Reserve distinct output paths. Conflicts offer **Rename**, **Overwrite**
and **Skip**. **Apply to all** never authorizes replacing an input. Each source
replacement requires separate consent. Other rows' inputs are protected.

### Compression

**Detect max DPI** checks selected files or the full list if none are checked.
It includes inline images and uses the larger effective DPI axis. Compression
can run without a scan. Only smaller results are published.

**Target DPI** uses the largest placement of an image across pages and nested
Forms. Smaller images are never enlarged. A one-bit scan is filtered at higher
precision and thresholded back to one bit without dithering. Reducing resolution
can discard fine detail even with lossless compression. Text and vector graphics
stay in the PDF. The optional `/Name` remains part of the image identity.

**Gray depth** and **Color depth** default to **Keep**. Each can cap the number
of bits per component at 1, 2, 4 or 8, independently of DPI. For example, a
4-bit cap on RGB gives 12 bits per pixel. A cap never increases precision.
**Dither when reducing bit depth** is off by default. It uses ordered dithering
only when the number of representable levels decreases. This can improve
gradients at the cost of grain and a larger stream. If the result grows, the
compressor tries the DPI change at the original depth.

**Convert color images to grayscale** is off by default. Eligible 8-bit RGB
images, including compatible ICC profiles, become DeviceGray before resizing
and then use the gray depth limit. JPEGs retain their native precision and
use the selected quality. **Allow JPEG for lossless images** tries JPEG below
quality 100 for ordinary 8-bit raw or Flate photos with more than 256 colors
or 16 gray levels. JPEG must save at least 20% against both the original and
the new lossless stream. Lower bit-depth requests take priority over this
conversion. Ordinary raw photos otherwise use Flate.

The native sample path handles 1, 2, 4, 8 and 16 bits per component, including
CMYK, calibrated colors, ICC profiles, Lab, Separation and DeviceN. Indexed
images and color-key masks retain their codes and use nearest-neighbor sampling.
Stencils and matching private masks follow the target dimensions. Transparency
planes retain their precision. Unambiguous inline images are replaced in place.

The compressor preserves native filters, predictors, decode arrays and fax
polarity. It supports raw, Flate, LZW, RunLength, ASCII85 and ASCIIHex wrappers,
common CCITT Group 3 and 4 streams, JPEG and compatible JPEG 2000 images.
Some codecs need Pillow with libtiff or OpenJPEG. Standalone JBIG2 uses the
optional `jbig2` executable from jbig2enc and verifies all decoded pixels.
Unsupported cases, including shared masks and JBIG2 symbol dictionaries,
retain their originals. Hover over the status to see the reasons.

**Compress non-image data** compresses eligible content and XML streams and
shares duplicate embedded font programs within each PDF. The font file entry
(`FontFile`, `FontFile2` or `FontFile3`), stream dictionary and SHA-256 digest
of the encoded bytes must match. Each font keeps its descriptor, character
mapping and metrics.

**Merge identical images** independently checks both SHA-256 hashes and rendering
properties before sharing page or Form image resources within a file.

### Decryption

New files are inspected together before their rows appear. The list shows
PDF/A identification, protection and opening-password requirements. Locked
metadata stays unknown until authentication. Enter the password during export
or cancel the prompt to skip that file. Unchanged ordinary PDFs need no copy.
The single-file console mode uses `--cli` or `-o OUTPUT.pdf` and has no GUI.

## Metadata

Common properties fall back to XMP when Info text is absent. Editing them also
updates the default translation or first creator in an existing packet.
**Multilingual…** edits title translations. Clearing the default also clears the
ordinary title. **Remove all multilingual titles** preserves the ordinary title.
The XMP tab accepts complete RDF/XML including additional schemas.

Output settings apply last. PDF/A identification alone does not establish
conformance. Encrypted or permission-restricted copies use AES-256 and remove
PDF/A identification.

## Shared modules

Each tool owns its settings, processing rules and result messages. Share code
through `common` or `utils` so that loading one tool never imports another
tool's engine. Keep worker code independent of Qt windows.

- [File actions](common/file_actions.py) use `Paths.document_output` beside
  the source. Numbering starts at `_2` and preserves the operation suffix.
  Rename is the default on conflict. Confirm replacing the open source separately,
  stage the result before replacement and reload the updated document.
  See the [shared PDF policy](../../../utils/docs/pdf.md).
- [Preferences](common/preferences.py) use `ConfigStore` and `config-pdf-tools.yaml`.
  PDF open dialogs share a directory history. Region and font dialogs have their
  own histories. API profiles use `utils.Llm` and `llm.yaml`. PDF passwords,
  recognition conversations and document drafts stay out of user settings.
- [`JobRunner`](common/jobs.py) sends one JSON request at a time to a persistent
  process. `EditorJobs` connects editor state, result handling and the busy
  cursor once per window. The worker owns the open source and all PDF edits.
- [Preview workers](common/pixel_transfer.py) send a single-page PDF through
  a [48 MB shared buffer](common/preview_buffer.py). When content changes,
  the original page travels with it if both fit. The [cache](common/page_cache.py)
  counts the stored streams toward its 512 MiB and 100-page limits.
  [Qt PDF](common/page_item.py) renders the visible area and reuses it when
  guides or OCR marks change. Each displayed view retains only its last clip.
- Copying, image export and bookmark recognition render the detached page
  on demand at 200 DPI within 12 million pixels by default. A page too large
  to transfer or impossible to extract uses bounded RGB instead. If the
  original cannot fit alongside the result, use **Show original** to load it.
- [Content streams](common/content_stream.py) use pypdf for syntax parsing in
  the binarizer and OCR. [Annotation transforms](common/annotations.py) use
  PyMuPDF alone so page splitting stays independent of pypdf. `utils.Pdf`
  handles inherited page resources and copying objects between documents.
- [`_pdf_tools.py`](../_pdf_tools.py) loads this directory as `personal_pdf_tools`.
  Each tool package follows its entry name without `pdf-`, using underscores
  in place of hyphens. For example, `pdf-page-splitter.py` loads `page_splitter`.
  Only the public scripts appear in the launcher. Keep the loader and package
  together in releases.

## Editing the Qt forms

Open the tool's main window form in Qt Creator. The settings panels and larger dialogs have their own forms.

| Tool | Main window | Other forms |
| --- | --- | --- |
| Binarizer | [mainwindow.ui](binarizer/mainwindow.ui) | [Profile settings](binarizer/settings.ui), [output settings](binarizer/output.ui) |
| Compressor and decryptor | [batch_window.ui](common/batch_window.ui) | [Compressor options](compressor/options.ui) |
| Bookmark editor | [mainwindow.ui](bookmark_editor/mainwindow.ui) | [Shared API settings](common/api_form.ui) |
| Font replacer | [mainwindow.ui](font_replacer/mainwindow.ui) | [Replacement rules](font_replacer/settings.ui) |
| Metadata editor | [mainwindow.ui](metadata_editor/mainwindow.ui) | [Properties](metadata_editor/properties.ui), [output settings](metadata_editor/output_options.ui), [multilingual titles](metadata_editor/titles.ui) |
| PDF OCR | [pdf_mainwindow.ui](ocr/pdf_mainwindow.ui) | [OCR settings](ocr/settings.ui), [model manager](ocr/models.ui) |
| Image to Text and Formula | [image_mainwindow.ui](ocr/image_mainwindow.ui) | [OCR settings](ocr/settings.ui), [model manager](ocr/models.ui), [shared API settings](common/api_form.ui) |
| Rasterizer | [mainwindow.ui](rasterizer/mainwindow.ui) | [Rendering and compression](rasterizer/settings.ui) |
| Page splitter | [mainwindow.ui](page_splitter/mainwindow.ui) | [Split and crop settings](page_splitter/settings.ui) |

Edit promoted controls in their own forms. Preserve object names used by the
controllers. Run `conda run -n base python _pyside6_uic.py` at the repository
root after form changes and keep each form with its generated Python module.
