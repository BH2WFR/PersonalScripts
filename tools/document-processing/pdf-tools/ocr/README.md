# PDF OCR

The [shared preview](../README.md#preview-toolbar) shows the original or a
colored OCR overlay alongside a read-only text tab. **Try OCR on this page**
previews recognition without creating a savable working copy.
**Run OCR** adds text and applies page deskew when enabled in **Layout**.
**Deskew** rotates included pages without adding a text layer. It uses existing
text geometry when available. For scans without usable text it reuses cached
recognition or runs OCR, unless **Keep OCR layer** is active. Manual angles
bypass recognition during **Deskew**. Previewing a page never starts OCR.
**Clear OCR** removes the hidden text.
In **Layout**, **Set PDF page rotation to 0°** moves the stored 90°, 180° or 270° rotation
into the coordinates of the page contents. It keeps the scan and searchable text aligned
and retains the original image streams. Ignored pages keep their rotation.
This action can fix sideways selection in readers such as Readest.
After an edit the preview shows the working copy. **Show original** displays
the input page before all edits, including applied deskew. Hold **Space**
over the focused preview to compare the two views at the same zoom and position.
**Show original** affects only the preview. **Save PDF…** and single-page
PDF or image exports use the same result in either view.
Saving to another file keeps the comparison available. Reopening a PDF or
replacing the input sets a new original. See the [shared save policy](../README.md#shared-modules).

Settings are grouped into **OCR** (ignored pages, languages and recognition),
**Layout** (tiles, text anchors and page deskew), **Preprocess** (input-only image cleanup),
and **Preview** (overlay appearance).

The companion [Image to Text and Formula](../../image-to-text-and-formula.py) accepts local files, batch drops and
clipboard images. Each row shows display dimensions and encoded file size. Clipboard
sizes refer to temporary PNGs. Adding an image opens its preview. GIF and TIFF
inputs use their first frame. The current row supplies the image preview,
recognized text and API exchange.

Select one or more rows, or choose **Select all** in the toolbar or context
menu. **Recognize selected** processes new and failed images in list order.
It skips completed images, including those marked **No text found**.
**Re-recognize selected** processes every selected image and replaces its
previous result. **Copy all**, **Save** and **Formula preview** combine the
retained results in list order. **Remove selected** removes rows from the
queue without deleting source files. Right-click a row to rename it in the
queue or copy or save its source image.

Each completed run requests desktop attention and shows one summary for the
original selection, even when every image was skipped. The total counts images
with recognized text, images with no text, previously completed images skipped
in this run and failures. Stopping a run does not show a completion dialog.

Local OCR runs on CPU. Each Vision API mode keeps its own conversation for
each endpoint until the window closes. Successful requests and replies
accumulate across runs. **Context images** in API settings limits all images
in each request (default 5). At 0, all images due for recognition go in one request
and all images in the active conversation carry over to the next request.
With a positive limit, current images take priority.
For seven new images with a limit of five, the second request contains the
last three images of the first group and both remaining images. Earlier text
and replies remain in context. Clear the active conversation or select **Reset
context before each API request** for independent groups. Set the image limit
to one as well for independent single-image requests. Failed, stopped or
unmatched replies do not enter history. Multi-image requests require an ordered
JSON array with one transcription per current image.

**Recognition** stores independent preferences for both modes. Select plain
text, Markdown, a LaTeX fragment or a complete LaTeX document. Document export
wraps the batch in one Unicode ctexart document for XeLaTeX. Markdown and LaTeX
fragments have live math previews. Full documents display source. Math formatting includes inline
and display delimiters, grouping related equation lines, retaining existing
numbers and preserving mathematical bold separately from prose. Choose which
document structures and styles to keep, reading order, line breaks and any
custom instructions. Isolated letters are identified as variables by context.

**API exchange** shows the selected image's most recent recognition request. Images
submitted together share the same HTTP exchange. Select Request
or Response to inspect the HTTP method and endpoint, status, JSON or error body.
If recognition fails, the viewer opens **Response** for the affected image
and keeps the selection intact.
An explicit API test opens its own response. Selecting an image returns to its
exchange. The viewer shows the server's reply when available, or the connection
error if the request never received a response.
Image data is abbreviated in the viewer; **Copy raw body** includes the full
serialized payload. Removing or rerunning the last image associated with a request
releases its stored bodies. Closing the window clears the session files.

**Local formula — PaddleOCR** accepts one tightly cropped equation per image.
Install the optional PaddlePaddle CPU runtime and tokenizers in the
environment running Image to Text and Formula. Select **Install model** in formula mode to download
the official files (98.9 MiB) into `deps/ocr-models/LaTeX_OCR_rec/`. Downloads resume at verified
file boundaries. **Uninstall model** removes the downloaded files. Recognition is enabled once the runtime and model are available. The worker loads the PaddleOCR graph directly with Paddle Inference once per batch. This model
recognizes mathematical structure from grayscale input. For a whole screenshot
containing prose and equations, use the Vision API formula mode.

**Formula preview** appears for Markdown, LaTeX fragments and local formula recognition.
It updates as each image completes. Qt WebEngine displays
the output at 100% at the start of each run. Use the wheel to zoom at the pointer,
drag with the left button to pan, or Shift-drag to select text. Right-click either
preview for **Fit to window**, **Original size (100%)** or **Reset view**. Reset
centers and fits the source image, or returns the formula preview to its starting
position at 100%. Original size preserves the current center and uses full source
pixels in the image preview. The preview renders
locally generated HTML from markdown-it-py and MathJax 2 SVG output. If OCR places
a row-ending tag such as `\tag{6}` inside a standalone `aligned` block, the preview
renders the number beside that row. Copied and saved LaTeX retains the transcription.
A formula
that MathJax cannot parse appears as red LaTeX source. **Copy image** and
**Save image...** export the source at full resolution from Image preview, or
the entire typeset result at natural scale from Formula preview. Saved images
use PNG. Run the
following in the same Conda environment that launches the tool, then restart it:

```sh
conda install "conda-forge::mathjax=2.7.7"
```

The preview finds the Conda package automatically. It also recognizes assets
shipped with Spyder or nbclassic. To set it up manually, extract the
[MathJax 2.7.9 release](https://github.com/mathjax/MathJax/releases/tag/2.7.9)
with its directory structure intact so that the environment contains
`share/mathjax/MathJax.js`. Qt WebEngine comes with the matching PySide6-Addons
package. The preview tab shows the active interpreter and any missing components.
The required Python package `markdown-it-py` provides Markdown formatting. In LaTeX fragments MathJax typesets
delimited math and supported equation environments. The surrounding text and
document-layout commands appear as source. Copy and Save use the original transcription.

Both tools gray out missing language extensions. Install one in **Manage models**
and close the dialog to enable it. Removing the last selected extension restores
the default Chinese and English selection.

## Recognition and storage

RapidOCR 3.10 uses small PaddleOCR ONNX models on CPU. The wheel bundles the
PP-OCRv6 small detector/Chinese-Japanese-English recognizer and the v2 angle
classifier (about 30 MiB of models). **Manage models** is available even before
opening a PDF. It lists bundled and extension models, versions, installed sizes
and the total local footprint, with Download / Repair, Verify, Delete and Open
folder actions. The local inventory is offline; only Download contacts the model
host. Downloaded PP-OCRv5 mobile recognizers live in
`deps/ocr-models/` under the project root. To reuse existing downloads, copy the
`.onnx` files from `~/.config/PersonalScripts/models/pdf-ocr/` into this directory
and the `LaTeX_OCR_rec/` folder from `~/.config/PersonalScripts/models/image-ocr/`
alongside them. Korean is about 12.9 MiB; Thai is about
7.55 MiB. These are model-file sizes, excluding shared runtime packages.

The catalog reads URLs and SHA-256 hashes from the installed RapidOCR registry.
Downloads are explicit, streamed in the serial worker, and staged beside the
destination. Hash verification and a final cancellation check precede atomic
replacement. Failed/cancelled downloads remove the temporary stage and retain any
old file; retry starts a fresh download (no partial resume). Pause/Stop act between
chunks; a stalled network read can take up to its 10-second inactivity timeout.
Bundled models are read-only. Delete removes just the selected extension file;
inference sessions are released first, and existing PDFs/results remain intact.
Missing or corrupt models stop inference with a manager/repair hint instead of
silently downloading. Active model files are verified before creating sessions.
Updating RapidOCR refreshes the available registry; the GUI does not install or
upgrade Python packages or fetch unlisted model URLs.
The language checklist defaults to Chinese and English. Chinese, Japanese and
English share one multilingual recognizer; Korean/English uses the Korean model.
Selecting Korean together with Chinese or Japanese runs both pipelines, resolving overlapping lines by
recognition confidence; scores are not calibrated across models, so use a
document-specific language selection when possible. Checkboxes select models, not
a strict output-character whitelist. At least one language must remain checked.
Old language presets are migrated when preferences are read; new preferences
store a `languages` list. For local text OCR, no GPU, PaddlePaddle, PaddleX or LLM is
required. Recognition is local; model downloads are the only network operation.
The language list also exposes extension groups: Latin (v5), East Slavic,
Cyrillic, Greek, Arabic, Thai, Devanagari, Tamil and Telugu. Download the matching
model, then check its language/group in OCR settings. English explicitly selected
with these groups retains the bundled English pipeline; Korean/English keeps its
existing single-model behavior. Only selected pipelines are loaded. Selecting
many groups increases memory and inference time; use the document's languages.
The bundled PP-OCRv6 model already declares French, German, Spanish, Portuguese,
Vietnamese and other Latin-script languages; the Latin v5 entry is an optional
specialized alternative. See the
[versioned model routes](https://github.com/RapidAI/RapidOCR/blob/v3.10.0/python/rapidocr/default_models.yaml).

`rapidocr` and `onnxruntime` occupy roughly 84 MiB installed in the tested Windows
Python 3.13 environment, including the bundled models and bytecode. The additional
OmegaConf/FlatBuffers packages and Korean model bring this installation to about
99 MiB; already installed shared dependencies and pip caches are additional. The runtime imports
`cv2`: an existing working OpenCV installation is sufficient, although RapidOCR
declares `opencv-python-headless`. Avoid installing competing OpenCV wheels over
one another; when reusing OpenCV, install RapidOCR with `--no-deps` and provide
its other declared dependencies. The project retains its existing OpenCV choice.

Recognition, grouping, automatic deskew and preview settings are saved in the `ocr` section of
`config-pdf-tools.yaml`. Manual angles, ignore ranges, PDF passwords, results and page pixels are
not persisted. Opening a PDF with invisible OCR offers **Keep OCR layer** or **Clear OCR**.
Keeping the layer enables deskew from the existing text geometry and disables recognition.
Clearing removes invisible or fully transparent text from every page, including ignored pages.
Visible text, images and annotations retain their positions. Save the cleaned copy directly
or run new OCR on the included pages. Visible native text is masked during recognition.

**Deskew pages from text and borders** is off by default. The estimated angle uses neighboring
body lines of similar size and orientation. When there are too few long lines, an aligned
column of at least 12 distinct short rows spanning a fifth of the page can supply the angle,
as on a contents page. Both estimates use text positions on the page and work without PDF bookmarks.
Isolated labels and text in detected grids or illustrations are excluded by default.
Page rules and hollow frames around paragraphs leave the enclosed text
eligible for deskew.
Pages with insufficient agreement are left in place. For long lines with
enough visible characters, the estimator also measures the ink inside each
text line. This refines rounded OCR angles and balances slightly different
slopes across the page. For sparse text, short captions or text concentrated
in a narrow band, the estimator checks long rules in the top and bottom
quarters. If they slope in opposite directions, the text must confirm the
net direction before the page rotates. A single rotation cannot straighten
curved lines.

When a scan has some recognized text but too few aligned lines, the
estimator checks for at least three long borders spanning the top and
bottom quarters or at least five distinct borders in each of two columns
spanning 40% of the page height. Both edges of a stroke count once. A
single box or header cannot trigger a correction. Border-only estimates
are limited to 3° of tilt and 0.3° of variation, or tighter user limits.

**Transform page objects** is the default every time PDF OCR opens. It moves
the original images, text, drawings and annotations together without decoding
and re-encoding the image streams.

**Rebuild scan** applies the rotation to the main scan's pixels at the original
resolution. It preserves the color space, bit depth and compression method.
Protected crops rotate as objects and retain their original encoded data.
JPEG re-encoding can lose detail even with the same quantization tables.
Rebuild applies only to the current session. The former **Binarize rebuilt
image** setting is ignored. Use [PDF Binarizer](../binarizer/README.md) for
intentional conversion.

The preview and completion dialog report object rotation when the original
format cannot be rebuilt safely. This includes unsupported filters, masked
or ambiguous backgrounds and scans above 32 megapixels. Supported backgrounds
include one-bit Flate and CCITT Group 4 scans (also wrapped in Flate), and
eight-bit grayscale or RGB scans with plain Flate or JPEG compression.

**Shift content to reduce clipping** translates significant ink toward the fixed page bounds,
discounting isolated specks. Ignored pages are skipped by deskew and OCR.

**Advanced deskew** controls which lines contribute to the angle. The default
minimum is three supporting lines. Lines more than 12° from horizontal or
vertical are ignored. At least 65% of the eligible line length in the dominant
direction must fall within 0.7° of the weighted median. Corrections smaller
than 0.05° are skipped. Turn off **Exclude tables and figures** to let text
inside those regions contribute.

**Show deskew analysis** replaces the recognition overlay with green lines
through supporting text or along borders used in its place. Dashed orange
outlines mark regions excluded from text analysis.
For an image-only page, run **Try OCR on this page** first. An existing text
layer can supply the lines directly. Analysis marks appear only in the preview.

**Manual angle for this page** overrides automatic estimation, including its
angle limits. Enter a correction from −30° to +30° (positive clockwise).
Use 0° to leave the page untouched by deskew, or uncheck the override to
restore automatic estimation. You can set several pages before applying
**Deskew** or **Run OCR**. Each applied override clears to avoid rotating
the same page twice. Resetting advanced deskew clears the current page's
override and restores automatic detection defaults. Closing the PDF discards
all pending overrides.

Results are cached per page for the active recognition settings. Changing OCR,
tiling or preprocessing parameters clears them. Changing grouping, deskew,
anchor margins, preview appearance or ignored pages reuses recognition. Pause/Stop
take effect between inference calls/pages and while inserting anchors. Completed
page results remain available after stopping. Native inference must finish its
current call. Model downloads have chunk-level checkpoints. The [preview
cache](../README.md#shared-modules) is independent of OCR results.

**Text orientation** controls the reading direction of each detected line.
All modes straighten the detected quadrilateral before recognition.

- **Off** uses the detector's crop orientation without a classification pass.
- **−100° to +100°** (default for new settings) measures the line direction
  relative to the displayed page's rightward horizontal. Upright and moderately
  slanted lines keep the in-range direction. Within 10° of vertical, both
  directions fit, so the classifier chooses between them.
- **All directions** also allows upside-down horizontal or slanted text. Use
  it for scans containing inverted material. The classifier can flip an
  upright line in error.

These modes apply to PDF OCR and local image text OCR. Existing checked and
unchecked preferences map to All directions and Off, respectively. Orientation
is estimated per detected line. Accuracy depends on the detector finding
the line and, where both readings are allowed, on the classifier.

## Tiles, anchors and preprocessing

Tiled recognition is off by default. When enabled, a page is rendered once
(within the shared 24-megapixel OCR limit), then processed in overlapping square
crops, default 1600 pixels with 20% overlap. The detector's maximum side still
applies to each crop. Tiles run serially with cancellation checkpoints between
calls. Coordinates are mapped to the whole page; overlap midpoints assign each
anchor to one tile, followed by cross-tile overlap suppression for positional
jitter. Nearby horizontal line fragments are joined for text copying and export.
Long words or lines cut by a seam may need a larger overlap or tile.
Reading order remains approximate, particularly for columns and vertical text.

English positions default to words; Characters requests letter coordinates for
English/numeric lines. Chinese character coordinates remain enabled. Horizontal
and vertical anchor margins default to 0%; each value applies on both sides,
relative to the original anchor width/height along its text axes. For example,
10% vertical adds 10% of the original height at both top and bottom; -10% shrinks
each side. Raw cached anchors are immutable. The preview displays the adjusted boxes and export uses
them to place the connected lines, without rerunning inference.

Preprocessing defaults to off and never changes source pixels in the output.
Options are grayscale conversion, Auto levels (1st/99th luminance percentiles),
local contrast (CLAHE, configurable clip limit), and either 3×3 median filtering
or gentle bilateral filtering. Denoising precedes contrast; cleanup runs before
tiling, and existing text is masked afterwards. Color is retained unless grayscale
is selected. These operations preserve geometry; no deskew or page warping is
performed. Inspect recognition after enabling cleanup: contrast can amplify noise
and median filtering can remove punctuation or thin strokes. The page preview
continues to show the original scan beneath the recognized text.

## PDF output and anchors

Under **Layout → Text anchors**, **Connect text by** defaults to **Page body**.
Each detected line is a continuous PDF string or positioned text array. Compatible
lines share a text object in reading order, with their own baseline and position.
Body grouping follows aligned, similarly sized lines within each column and can
continue across paragraph indents. Three or more aligned rows of short cells
usually copy row by row. When a wide gap separates two columns of closely
spaced text, each column reads from top to bottom. This keeps captions beside
different illustrations separate. Narrow labels and numeric values still
favor row-by-row copying.
Rotated figure and axis labels keep their detected reading direction. A label
with a different baseline can occur between body lines or table cells without
splitting the paragraph or breaking the row pairing.
**Paragraph** breaks at larger gaps and indents.
**Line** keeps one text object per OCR line. **Line height tolerance** sets how
much detected height can differ from the first line of a block (default 20%).
Line height estimates type size in scans. Tables, side notes and complex columns
can require a different grouping. Readers determine the clipboard's line breaks.

**Advanced text grouping** measures line spacing, indentation and column gaps
in line heights. **Page body** allows a distance of 3.5 between line starts
and a right indent of 3. **Paragraph** defaults to 1.7 and 0.65. Each mode
remembers its own values. The maximum change in reading direction defaults
to 10°. **Min column gap** defaults to 4. Reduce it if short captions are
being paired across a gutter. Turn off **Detect tables** to read aligned
fields down their columns. **Reset grouping defaults** resets both modes
and the line height tolerance.

**PDF text spacing** defaults to **Maximum compression**, fitting each complete
line between its detected endpoints. This keeps the fewest positioning commands;
individual glyphs in an irregularly spaced line can drift. **Adaptive** corrects
accumulated drift, and **Precise positions** adjusts toward each detected token
start. Both modes include spacing adjustments when fitting the line to its
detected endpoints. Forward adjustments are limited to avoid synthetic spaces on copy.
Changing any of these export settings reuses cached OCR. The colored preview
shows the text at its detection anchors. Blue outlines mark multi-line text
blocks, teal outlines mark single lines and purple outlines mark table rows.
The toolbar legend follows the selected grouping mode.
Each outline follows the text direction and the start and end of each
line, leaving paragraph indents and short final lines visible. It updates when the grouping,
height tolerance or anchor margins change. **Show original** hides both overlays.
To rebuild a previously exported layer, clear it and run OCR again.

Run OCR adds hidden text while preserving scan images, native text, links, annotations,
bookmarks and page labels. The shared save policy removes encryption and PDF/A identification.
Replacing the open source requires separate confirmation.

RapidOCR character/word quadrilaterals are normalized in rendered-page space,
then mapped back to PDF user space using the page's crop, scale and rotation. New text shares a compact embedded font across the document.
It contains only the Unicode characters needed by the transcription and anchors,
with a distinct glyph ID per character, a Unicode map for copying, and zero
advance for nonspacing marks. Its generic outlines are used in invisible text
rendering mode 3. This avoids full-font downloads and retains
Unicode mappings for Thai/Indic/Arabic text. Original fonts are not rewritten.
The anchor font is not suitable for visible text. Complex shaping is not
performed: RTL/mixed-direction copying and reading order can differ across PDF
viewers, and word/line anchors remain approximate. The preview draws independently with Qt's
chosen font and color and never enters the exported PDF. Character positions are
estimated by the OCR recognizer: highlighting is approximate, especially for
vertical or curved text. This tool prioritizes usable anchors over transcription
accuracy or complex reading order.

The recognized-text tab can show the current page or all recognized pages with
page separators. At the top of the OCR settings, the ignored-page list shows
physical pages and bookmark titles, followed by a separator. **Add pages** accepts
ranges such as `1,2,5-10`; **Add current** adds the displayed page. Duplicate pages
are merged, **Remove** includes selected rows again, and **Clear** empties the list.
Right-click in Pages or Bookmarks to ignore/include selected
pages; bookmarks refer only to their destination pages, not entire chapters.

Implementation: `model.py` validates settings/results and adjusts anchor margins;
`backend.py` owns inference, `tiling.py` owns overlap geometry and deduplication,
and `preprocessing.py` owns input cleanup; `models.py` owns the trusted registry,
download/checksum/storage logic, `model_dialog.py` owns model management, and
`anchor_font.py` supplies the invisible Unicode font. `text_layout.py` groups
detected lines for selection and copying;
`deskew.py` estimates angles, `page_transform.py` moves page objects and
`scan.py` handles format-preserving pixel rotation.
`engine.py` owns masking/coordinate mapping/text insertion; `worker.py` owns source
and result lifetimes; `panel.py` and `app.py` own GUI state. Check with
`python -m unittest discover -s test -p "test_pdf_ocr*.py"`.
