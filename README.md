# Personal Scripts

[中文版（Chinese）](./README_zh.md)

**GitHub**: https://github.com/BH2WFR/PersonalScripts

**License: GPL v3**

**A collection of cross-platform utility scripts for personal use**, covering PDF processing, file links, video downloads, system tools, and more.

Most tools run on the command line. Some have a graphical interface.

**Highlights** (see [Script List](#script-list) for the complete list; bold entries are key features):

> - **Research**
>   - **A powerful viewer for matrices, signals, point clouds, and 3D models** supports `.npy`, `.npz`, `.mat`, `.csv`, `.xls`, and `.xlsx` data, as well as PLY (`.ply`) and STEP (`.stp`) models. Explore 1D arrays, view 2D matrices as images or 3D surfaces, and inspect 1D slices and their derivatives. Open images as matrices, inspect the magnitude and phase of complex data, apply Fourier and Laplace transforms, compare multiple matrices, and export cropped matrices or slices.
>   - Batch image cropping tool
> - **Windows**
>   - **One-click Windows event log clearing tool**
>   - **Android USB tethering history cleaner**, which stops local connection numbers from increasing each time USB tethering is enabled
>   - Force-restart `Windows Audio` or other system services, which can temporarily fix audio redirection failures in RDP sessions
>   - Force-**empty the Recycle Bin** to remove undeletable 0 KB items sometimes left there after deleting OneDrive files
>   - **Add every `.exe`/`.com` file under a specified directory to Windows Firewall blocking rules**
>   - Toolset for registering applications as Open With handlers for specified file extensions
>   - Wrap any Python script in a CMD launcher suitable for use as a file association
>   - Remap keyboard keys through the Windows registry
>   - Identify the process blocking USB drive ejection from the Windows event log
>   - **Launch programs with a specific code page (encoding), language and time zone**
> - **macOS**
>   - **NTFS read-write mounting tool** based on ntfs-3g-mac
>   - Display utilities for **disabling a MacBook's built-in screen while an external display is connected**, rotating displays, and adjusting external-display brightness
>   - Wrap any Python script as a `.app` suitable for use as a file association
> - **File system**
>   - **Symbolic-link tools** for creating symbolic or hard links and recursively inspecting links in a directory
>   - Repair Windows file symlinks that incorrectly point to directories by converting them to directory symlinks (SYMLINKD)
>   - **Batch file timestamp editor** with timestamp backup and restore, plus per-file random jitter during modification
>   - **Batch truncation of overlong filenames** while preserving extensions
>   - **Batch file hash calculation**
>   - Recursive cleanup tool for files such as `Thumbs.db` and `.DS_Store`
>   - Find which processes are using a file or directory
> - **Document tools**
>   - **PDF decryption and editing-restriction removal**
>   - **PDF table-of-contents (bookmark) injector** that uses a vision LLM to read a book's table of contents and adds the resulting entries to the PDF
>   - **PDF compressor** (compresses embedded images using the specified DPI and JPEG quality)
>   - **Scanned PDF binarization tool** (can further reduce file size)
>   - **PDF page-label editor**
>   - Batch PDF font replacement
>   - Split double-page PDF scans down the middle
>   - Edit PDF metadata such as the author and title
>   - Run OCR on PDFs
>   - Convert images to text with OCR or transcribe formulas to LaTeX with a vision LLM
>   - **Automated document screenshot tool** that turns pages and saves document screenshots
> - **Network tools**
>   - **Interactive manual rclone synchronization tool** with reusable profile support
>   - Tool for serving a local website project containing `index.html` as a web service
> - **Multimedia tools**
>   - Bilibili video downloader based on BBDown
>   - Web video downloader based on yt-dlp, including m3u8 streams
>   - Video time-trimming tool based on FFmpeg
>   - Audio recorder for system sound and microphone
> - **Symbol and keyboard tools**
>   - **Auto Typer** simulates keystrokes to enter text in web VNC sessions that do not support pasting
>   - On-screen keyboard
>   - **Text and path processor** extracts full paths from files copied in Explorer or Finder, handles environment-variable prefixes, converts Windows path separators and MSYS paths, joins lines and expands ligatures in text copied from PDFs, converts styled letters and digits, replaces or removes whitespace, and converts between full-width and half-width characters
>   - Unicode character inspector
>   - **Global keyboard and mouse hook tester**
> - **System tools**
>   - **System log viewer** for startup, shutdown, sleep, USB ejection, errors, updates and network authentication on Windows, Linux and macOS
>   - Run preset commands from a profile
>   - Network repair tools
>   - **Window Inspector** shows details about a window and its process. Select a window by dragging the circular finder onto it. Adjust its **opacity**, keep it **always on top**, enable **click-through**, or re-enable disabled buttons.
> - **Productivity tools**
>   - **Solid or hollow overlays** cover subtitles or frame a passage to make it easier to read.

Most scripts support both interactive mode and command-line arguments. Run `python <script-name>.py --help` for usage details.



## Configuration and Launch Guide

- **Conda and Python environments:**

  - The launchers prefer the bundled Python. When using Conda, the default environment is `base`.

  - If Conda is not installed, **Miniconda is recommended** because it is much smaller than Anaconda.

  - Python **3.13+** is required.

  - Required Python packages:

    - **Launcher dependencies (required):**

      Both launchers require `PyYAML` and `pathspec`. The GUI launcher also requires `PySide6` and `filelock`, plus `pywin32` on Windows.

    - See the [Script List](#script-list) for each tool's dependencies.

  - **Install Python dependencies for the launcher and all tools, including research scripts.**

    ```sh
    conda run -n base python -m pip install -r requirements.txt
    ```

    `requirements-internal.txt` is for internal project use only.

- **Optional portable Python environment.** To build a release, install the project requirements and make Git and uv available on PATH. Open the menu from the project root:

  ```sh
  conda run --no-capture-output -n base python package-project.py
  ```

  You can also use the Python in `deps/python/` to run either command. `build-runtime` updates dependencies in place. `package` checks the runtime, updates it if needed and creates the archive in `BUILD/`. Use Conda Python with `package --refresh` to rebuild CPython and all dependencies before packaging. Add `--with-resources` to include local tools and OCR models.

- **Windows:**

  - **Only Windows 10 and later are supported.** Throughout this document, `Windows` refers to Windows 10 or later.

  - Use **Scoop** to install command-line tools and **WinGet** to install GUI applications.

    > **Manually downloading executables and managing command-line tools through `PATH` is strongly discouraged.**
    > Package managers save considerable setup time and can check for updates automatically.

  - **PowerShell 7** is recommended instead of the built-in Windows PowerShell 5.

  - Scripts marked `[SUDO]` require administrator privileges on Windows. Windows first tries `gsudo`, then Windows sudo in inline mode, and finally the system UAC prompt. You can install [gsudo](https://github.com/gerardog/gsudo) with `scoop install gsudo`.

  - For Bash support, **install Git**. At startup, the launcher derives the Git Bash path from the location of the `git` command.

    - A future version may also search for Bash through Cygwin and prefer it over Git Bash.

- **macOS:**

  - Use **Homebrew** to install command-line tools (formulae) and GUI applications (casks).
  - Some tools, such as `macos/display-manager`, support only Macs with Apple Silicon processors.

- **Linux:**

  - On headless Linux systems, the launcher hides tools that require a graphical session, including GUI applications and screenshot tools.
  - Some keyboard-hook and screenshot tools require X11. On Wayland, the command-line launcher hides these tools and the GUI launcher shows them in gray.

- **Other:**

  - [**UniGetUI**](https://github.com/Devolutions/UniGetUI) is recommended for managing system package managers through a graphical interface. It makes software installed through package managers easy to find, install, and upgrade, and supports Scoop/WinGet on Windows and Homebrew on macOS.
  - If a script's purpose or implementation is unclear, use an AI coding agent to help you understand and operate it.

- **Environment variables:**

  - **Add this project directory to the `PATH` environment variable** so that the launcher can be started directly with `run-script.ps1` or `run-script.sh`.
  - See the launcher section below for personal launcher settings.

- **Command-line tools and Python libraries required by individual scripts:**

  - See the tables in [Script List](#script-list). Install the listed command-line tools and Python libraries through a **package manager** where possible.

    **Reference installation commands (examples only; do not copy and run them blindly):**

    ```sh
    # Windows (Scoop)
    scoop install ffmpeg yt-dlp aria2 smartmontools ghostscript
    
    # macOS (Homebrew)
    brew install ffmpeg yt-dlp aria2 smartmontools ghostscript ntfs-3g
    brew install --cask macfuse
    
    # Linux (APT): commands may differ by distribution and release, and custom repositories may be required
    sudo apt install ffmpeg yt-dlp aria2 smartmontools ghostscript
    ```

### Project Structure

Core utility package: `utils/` — shared console, environment, system, path, interaction, PDF and model-API helpers, re-exported through `utils/__init__.py`. PDF and GUI dependencies load only when needed.

- **All utility scripts** are stored under **`./tools/`**, including `./tools/network`, `./tools/research`, and `./tools/windows`.

  - Omit the `tools` level when searching for or launching a script. For example, launch `./tools/network/rclone-sync.py` as `network/rclone-sync.py` or `rclone-sync`.

- Every Python script **depends on the shared `./utils` package**, which provides interactive text and path input, interactive menus, path handling, privilege elevation, dependency checks, ANSI escape-code colors, and other shared functionality.

  > **Do not copy a utility script out of the project and run it by itself.** It will fail because the dependencies in `utils` cannot be found.

- After editing a PySide6 form in Qt Creator, run `conda run -n base python _pyside6_uic.py` from the repository root. It compiles every `.ui` file under `tools/` into a `ui_<name>.py` module in the same directory. Commit the edited form and its generated module together.

### Using the Launcher

The GUI and command-line launchers share the same configuration file. Use the entries below from the project directory or an extracted release. The wrappers look first for the bundled Python in `deps/python/`, then for Conda. They read the Conda environment name from `~/.config/PersonalScripts/conda-env.txt` and use `base` if the file is missing or empty. If Conda is unavailable, they use Python on `PATH`.

| Platform | GUI launcher | Command-line launcher |
| --- | --- | --- |
| Windows | Double-click `run-script-gui.bat` or run `.\run-script-gui.ps1` in PowerShell | Double-click `run-script.bat` or run `.\run-script.ps1` in PowerShell |
| macOS | Double-click `run-script-gui.command` in Finder or run `./run-script-gui.sh` in Terminal | Double-click `run-script.command` in Finder or run `./run-script.sh` in Terminal |
| Linux | Run `./run-script-gui.sh` in a desktop session | Run `./run-script.sh` in a terminal |

#### GUI Launcher `run-script-gui.py`

Browse every tool on the **All** tab or choose a category. The last tab, **platform-specified**, groups tools specific to Windows, Linux, or macOS. The **Category** column shows each tool’s original group. For example, `macos/ntfs-3g-mount-manager.py` also appears on the **Filesystem** tab, and its category is still `macos`. Hover over a grayed-out row to see why the tool is unavailable. `[GUI]` marks graphical tools, and `[SUDO]` marks tools that require elevated privileges on the current platform.

Double-click a tool or select it and click **Run** to start it in a new process with the launcher’s current privileges. **Run Unelevated** starts the tool as a standard user. The tool can still request elevation if it needs administrator privileges. Enter any extra arguments in **Arguments**, enclosing paths that contain spaces in double quotes. The field clears after a successful launch.

On Windows, **Launcher → Prefer Windows Terminal** sets a saved preference for opening command-line tools in Windows Terminal. Choose **Launcher → Install Shortcut** to add the GUI launcher to your Windows Start menu or to `~/Applications/` on macOS.

#### Command-Line Launcher `run-script.py`

With no arguments, the launcher lists the tools available for your operating system, architecture, and desktop session. Enter a number or script name to run a tool. You can include arguments in the same input, such as `15 --help`. If you know the script name, supply it directly on the command line. The launcher passes the remaining arguments through to the tool.

| Task | Windows PowerShell | macOS / Linux |
| --- | --- | --- |
| List available tools | `.\run-script.ps1 --list` | `./run-script.sh --list` |
| Show help for a tool | `.\run-script.ps1 http-server --help` | `./run-script.sh http-server --help` |
| Serve the current directory on localhost | `.\run-script.ps1 http-server . --bind 127.0.0.1 --port 8080` | `./run-script.sh http-server . --bind 127.0.0.1 --port 8080` |

You can omit directories and file extensions. For example, `http-server` and `network/http-server.py` select the same tool. If several scripts match, the launcher lists them so you can choose one. To narrow the search, prefix the name with `@0:` for the main script directory, `@1:` for the first additional group, or `@test:` for the test group when enabled. Run `python run-script.py --env-info --list` to inspect the interpreter and shell environment.

#### Shared Launcher Configuration

Both launchers read tool directories, platform filters, and GUI and elevation markers from [launcher-config.yaml](./launcher-config.yaml). Put personal overrides in `~/.config/PersonalScripts/launcher-config.patch.yaml`. Use `category-aliases` to list a tool under additional GUI tabs that correspond to existing directory categories.

For command-line tools listed in `keep-terminal-after-exit`, the GUI launcher keeps the final output visible until you press Enter. List each tool by its path relative to the script root, for example `filesystem/disk-inventory.py`.

To include your own script directories, add them to the `additional-paths` list in `~/.config/PersonalScripts/launcher.yaml`. Relative paths are resolved from the project root. Each additional directory appears as **Additional [N]**. The test group is disabled by default. Set `launcher.test.enabled` to `true` in your personal overrides to show **Test**.

### Other Features

- **Interactive input:**

  - End multiline input with EOF (Windows: `Ctrl+Z`, then `Enter`; Linux/macOS: `Ctrl+D`).
  - **Path input expands environment variables** (`$VAR`/`${VAR}` on Linux/macOS and `%VAR%` on Windows).
    Only defined variables are expanded; undefined variables remain unchanged.

  - Multiple-path prompts support glob patterns (`*`/`?`/`[abc]`) for batch matching.
    Patterns with no matches are treated as literal paths.

- **Application settings**

  Some scripts read and save their settings as `*.yaml` files in `~/.config/PersonalScripts/`.

  On Linux and macOS, tools you start with `sudo` from your own account still use that directory in your home folder. Only a direct root login uses root's configuration directory (typically `/root/.config/PersonalScripts` on Linux).

---

## Script List

### PDF Tools

These tools support password-protected input and save new PDFs without password,
editing restrictions, or PDF/A identification. Source files are retained.

| Script | Description | Requirements |
|------|------|------|
| [`tools/document-processing/ghostscript-pdf-compressor.py`](tools/document-processing/ghostscript-pdf-compressor.py) | **PDF compressor** based on Ghostscript:<br />Compresses PDFs with standard or custom resolution and quality settings, including password-protected input. | `ghostscript`<br />**Python pkg:** `PyMuPDF` |
| [`tools/document-processing/pdf-compressor.py`](tools/document-processing/pdf-compressor.py) | **(GUI) Batch PDF image compressor**<br />Reduce photo resolution and JPEG quality, compress one-bit scans losslessly and merge duplicate images while retaining text and vector graphics. | **Python pkgs:** `PySide6`, `PyMuPDF`, `Pillow` (optional libtiff for Group 4), `PyYAML` |
| [`tools/document-processing/pdf-font-replacer.py`](tools/document-processing/pdf-font-replacer.py) | **(GUI) PDF font and text-color replacement**<br />Replace text fonts and colors throughout a PDF while preserving layout and line spacing. | **Python pkgs:** `PySide6`, `PyMuPDF`, `fonttools`, `tqdm` |
| [`tools/document-processing/image-to-text-and-formula.py`](tools/document-processing/image-to-text-and-formula.py) | **(GUI) Image to Text and Formula**<br />Run offline OCR on text or individual formulas in local files and clipboard images, singly or in batches. A vision API can transcribe screenshots containing text and formulas to Markdown or LaTeX, with separate conversations for text and formula recognition. | **Python pkgs:** `PySide6`, `Pillow`, `PyMuPDF`, `rapidocr`, `onnxruntime`, `numpy`, `opencv-python`, `litellm`, `openai`, `httpx`, `truststore`, `markdown-it-py`<br />**Optional Python pkgs:** `paddlepaddle` (CPU) and `tokenizers` (offline LaTeX)<br />**Optional components:** `LaTeX_OCR_rec` model (offline LaTeX), Qt WebEngine and local MathJax 2 assets (preview) |
| [`tools/document-processing/pdf-ocr.py`](tools/document-processing/pdf-ocr.py) | **(GUI) Local OCR for scanned PDFs** adds a compact, searchable layer for paragraph and whole-page copying. It can clear old OCR and deskew scans automatically or with a manual angle for each page. | **Python pkgs:** `PySide6`, `PyMuPDF`, `pypdf`, `Pillow`, `fonttools`, `rapidocr>=3.10,<4`, `onnxruntime`, `numpy`, OpenCV; extension languages require model downloads. |
| [`tools/document-processing/pdf-binarizer.py`](tools/document-processing/pdf-binarizer.py) | **(GUI) Scanned PDF binarization and compression**<br />Compress scans while retaining deskew corrections and searchable OCR text. Apply adaptive thresholds and process illustrations, shaded text and vectors separately. | **Python pkgs:** `PySide6`, `PyMuPDF`, `pypdf`, `Pillow` (optional libtiff for Group 4), `numpy`, `opencv-python`, `tqdm`, `PyYAML`, `cryptography` |
| [`tools/document-processing/pdf-rasterizer.py`](tools/document-processing/pdf-rasterizer.py) | **(GUI) PDF page rasterizer**<br />Turn mixed text, vector graphics and photos into one image per page. Set resolution, supersampling, color and compression by page range or keep selected pages unchanged. | **Python pkgs:** `PySide6`, `PyMuPDF`, `Pillow` (optional libtiff for Group 4), `PyYAML` |
| [`tools/document-processing/pdf-decryptor.py`](tools/document-processing/pdf-decryptor.py) | **(GUI) Batch PDF decryptor**<br />Remove encryption, editing restrictions and PDF/A identification from PDFs. | **Python pkgs:** `PyMuPDF`, `PySide6`, `PyYAML` |
| [`tools/document-processing/pdf-metadata-editor.py`](tools/document-processing/pdf-metadata-editor.py) | **(GUI) PDF properties, custom fields and XMP metadata editor**<br />Save a copy with optional PDF/A identification, permission restrictions or an opening password. | **Python pkgs:** `PySide6`, `PyMuPDF`, `PyYAML` |
| [`tools/document-processing/pdf-bookmark-editor.py`](tools/document-processing/pdf-bookmark-editor.py) | **(GUI) Scanned PDF table-of-contents recognition, bookmark and page-label editor**<br />Select a table-of-contents region and use a cloud or local vision model to read it page by page and add the entries as PDF bookmarks. Edit **page labels** and the bookmark tree. | **Python pkgs:** `PySide6`, `PyMuPDF`, `PyYAML` |
| [`tools/document-processing/pdf-page-splitter.py`](tools/document-processing/pdf-page-splitter.py) | **(GUI) Scanned PDF page splitter**<br />Split double-page scans into individual pages. | **Python pkgs:** `PySide6`, `PyMuPDF`, `tqdm` |
| [`tools/document-processing/document-screenshot.py`](tools/document-processing/document-screenshot.py) | **(GUI) Automatic page turning and screenshots**<br />Turn pages automatically and save screenshots of a selected screen region.<br />Avoid using this tool to bypass copyright protection. The project accepts no responsibility for disputes arising from such use. | **Windows/macOS/Linux X11**; Wayland is not supported<br />macOS: Accessibility, Input Monitoring and Screen Recording permissions<br />**Python pkgs:** `mss`, `pynput`, `Pillow` |

### Video Download

| Script | Description | Requirements |
|------|------|------|
| [`tools/download/bbdown-bilibili-downloader.py`](tools/download/bbdown-bilibili-downloader.py) | **Bilibili video downloader based on BBDown:**<br />(quality/audio only/subtitles/danmaku/multiple APIs)<br />Note: BBDown is no longer maintained; Bilibili downloads will be migrated to yt-dlp later. | `BBDown`, `ffmpeg`, `aria2` (optional) |
| [`tools/download/yt-dlp-video-downloader.py`](tools/download/yt-dlp-video-downloader.py) | **Video downloader based on yt-dlp:**<br />(quality/audio/subtitles/cookies/playlists) | `yt-dlp`, `ffmpeg`, `deno` (optional) |
| [`tools/download/yt-dlp-m3u8-downloader.py`](tools/download/yt-dlp-m3u8-downloader.py) | **m3u8/HLS stream downloader based on yt-dlp** | `yt-dlp`, `ffmpeg` |

### Multimedia

| Script | Description | Requirements |
|------|------|------|
| [`tools/multimedia/ffmpeg-video-trimmer.py`](tools/multimedia/ffmpeg-video-trimmer.py) | **Video trimming tool based on FFmpeg:**<br />Note: this trims **by time**; it does not crop the picture. | `ffmpeg` |
| [`tools/multimedia/audio-recorder.py`](tools/multimedia/audio-recorder.py) | **(GUI) Microphone and system audio recorder:**<br />Record a microphone or stereo system audio directly to WAV or MP3, or record in memory and listen before saving. | **Python packages:** PySide6 ≥ 6.8, NumPy, PyAudioWPatch (Windows), pyobjc-framework-Cocoa (macOS). FFmpeg with `fd` support (`libmp3lame` for MP3). System audio requires PulseAudio-compatible `pactl` and `parec` on Linux, or macOS 13+ with Swift. |
| [`tools/research/image-cropper.py`](tools/research/image-cropper.py) | **Batch image-cropping tool based on OpenCV:**<br />Crops images to a selected ROI. | **Python pkgs:** `opencv-python`, `numpy` |

### File System/Disk Mounting

| Script | Description | Requirements |
|------|------|------|
| [`tools/filesystem/disk-inventory.py`](tools/filesystem/disk-inventory.py) | **Disk and partition inventory:** Shows a device tree with mount points, drive letters, labels, capacities, and full native IDs. | Windows: `pwsh` 7; Linux: `lsblk`; macOS: `diskutil` |
| [`tools/filesystem/path-in-use.py`](tools/filesystem/path-in-use.py) | **File/directory usage query:** Lists the PIDs and executable paths of processes using a file or directory. Supports recursive directory checks, including drive roots and mount points. | `psutil`;<br />**Elevation required** |
| [`tools/filesystem/openssl-file-hasher.py`](tools/filesystem/openssl-file-hasher.py) | **File hash calculator based on OpenSSL:**<br />Processes files in batches and supports common algorithms provided by OpenSSL, including `md5` and `sha256`. | `openssl` |
| [`tools/filesystem/filename-shortener.py`](tools/filesystem/filename-shortener.py) | **Automatic long-filename truncation tool:**<br />Counts the UTF-8 encoded byte length and truncates filenames that exceed a specified limit (143 bytes by default, for compatibility with Synology encrypted-folder limits).<br />Extensions are **preserved**, and collisions receive an automatic `_1`, `_2`, and so on before the extension. | |
| [`tools/filesystem/file-timestamp-editor.py`](tools/filesystem/file-timestamp-editor.py) | **File and folder timestamp editor**<br />Change creation, modification and access times with optional random jitter. Back up and restore timestamps for all files and folders under a selected directory. | |
| [`tools/macos/ntfs-3g-mount-manager.py`](tools/macos/ntfs-3g-mount-manager.py) | **macOS only. Read-write NTFS mounting with ntfs-3g-mac**<br />Scan for NTFS partitions automatically, then mount, unmount or eject them. | **macOS only**<br />**Elevation required**<br />Allow kernel extensions from identified developers in Safe Mode, then install the `macFUSE` kernel extension and the `ntfs-3g-mac` mounting tool. |

### File System/Symbolic Link Tools

| Script | Description | Requirements |
| ------ | ----------- | ------------ |
| [`tools/filesystem/link-creator.py`](tools/filesystem/link-creator.py) | **Symbolic and hard link creator:**<br />Batch-create links to selected files and folders in a destination directory. Supports relative targets, mirroring and conflict handling, plus directory symlinks (SYMLINKD) and junctions on Windows. | **Elevation required** |
| [`tools/filesystem/link-scanner.py`](tools/filesystem/link-scanner.py) | **Recursive symbolic and hard link scanner:**<br />List links, detect missing targets and cycles, and repair or remove broken links. On Windows, also list directory symlinks and junctions and repair file symlinks that point to directories. |  |
| [`tools/windows/directory-symlink-repair.py`](tools/windows/directory-symlink-repair.py) | **Windows only.** Convert file symlinks (SYMLINK) that point to directories into **directory symlinks** (SYMLINKD). This repairs inaccessible links created by sync tools that handle file and directory symlinks alike on Linux and Windows. | **Windows only** |
| [`tools/filesystem/link-utils-gui.py`](tools/filesystem/link-utils-gui.py) | **(GUI) Filesystem link utilities:**<br />Combines the three tools above to create links in batches, find missing targets and cycles, and retarget broken links. On Windows it can also repair directory symlinks that point to files. | **Python package:** `PySide6`. The Windows GUI runs as a standard user and can request elevation for creation and scanning. |

### File System/Permission Tools

| Script | Description | Requirements |
| ------ | ----------- | ------------ |
| [`tools/filesystem/executable-bit-setter.sh`](tools/filesystem/executable-bit-setter.sh) | **Linux/macOS only. Batch executable permissions for scripts**<br />Find files recursively by extension (default: `.py` and `.sh`) and apply `chmod +x`. | **Linux/macOS**<br />**Elevation required** |
| [`tools/filesystem/git-executable-bit-setter.ps1`](tools/filesystem/git-executable-bit-setter.ps1) | **Windows only. Batch executable permissions for scripts in Git**<br />Apply `git update-index --chmod=+x` to staged `.py` and `.sh` files so they are executable when cloned on Linux or macOS. | **Windows**<br />`git` |
| [`tools/macos/quarantine-remover.py`](tools/macos/quarantine-remover.py) | **macOS only**, a tool for **removing `quarantine` and `provenance` attributes from files in batches**, based on the `xattr` command. | **macOS only** |

### Network Tools

| Script | Description | Requirements |
|------|------|------|
| [`tools/network/tailscale-refresh-routes.py`](tools/network/tailscale-refresh-routes.py) | **Tailscale subnet-route restart tool:**<br />Restores subnet routing on macOS when it stops working after a device returns home and then leaves again. | `tailscale` |
| [`tools/network/rclone-sync.py`](tools/network/rclone-sync.py) | **Manual rclone task runner with personal YAML configurations**<br />Use reusable profiles and machine-specific subtasks to sync, copy, move or compare file and directory pairs across cloud storage and USB drives. Locate removable drives by volume label. | `rclone`<br />**Python pkg:** `PyYAML`<br />Volume discovery: Windows `pwsh` 7; Linux `lsblk`; macOS `diskutil` |
| [`tools/network/network-info-uploader.py`](tools/network/network-info-uploader.py) | **Local network-interface information collector and uploader:**<br />Collects local IP addresses and other interface details from `ipconfig` or `ip addr` and uploads them to S3 for remote access using the connection settings and encrypted credentials in the `upload-ipaddress` section of the user's `config.yaml`.<br />A future revision is planned to update dynamic DNS (DDNS) records directly. | **Python pkg:** `boto3` |
| [`tools/windows/firewall-app-blocker.py`](tools/windows/firewall-app-blocker.py) | **Windows only. Firewall rules for blocking network access by `.exe` and `.com` files**<br />**Recursively find executables under a selected path**, then add blocking rules or remove them to restore access. | **Windows only**<br />**Elevation required** |
| [`tools/network/http-server.py`](tools/network/http-server.py) | **Local HTTP server:** Serves files from a local directory or hosts a website containing `index.html`. | |

### Open With

| Script | Description | Requirements |
| ------ | ----------- | ------------ |
| [`tools/windows/file-association-manager.py`](tools/windows/file-association-manager.py) | **Windows only. Register an executable as an Open With handler**<br />Associate selected file extensions with an application, including portable applications. | **Windows only**<br />**Elevation required** |
| [`tools/others/script-to-app.py`](tools/others/script-to-app.py) | **App-style launchers for Python scripts**<br />Launch an existing script in a chosen Conda environment without packaging it. Create a `.cmd` launcher on Windows, a movable or renameable app on macOS, or a Linux file handler for selected MIME types or all files. | **Desktop environment required**<br />Linux requires Bash and a desktop terminal (`desktop-file-utils` optional).<br />**Elevation required on all platforms** |

### Keyboard and Text

| Script | Description | Requirements |
| ------ | ----------- | ------------ |
| [`tools/input-and-text/auto-typer.py`](tools/input-and-text/auto-typer.py) | **(GUI) Auto Typer** simulates typing to enter clipboard or manually edited text into the foreground window one character at a time.<br />It uses simulated keystrokes to mimic pasting in **web VNC sessions without paste support**.<br />It sends ASCII characters as simulated keystrokes and attempts to send other characters as system Unicode events. | **Windows/macOS only**<br />**Python package:** `PySide6`.<br />macOS also requires `pyobjc-framework-Cocoa`, `pyobjc-framework-Quartz` and Accessibility permission.<br />**Elevation required on Windows only** |
| [`tools/input-and-text/screen-keyboard.py`](tools/input-and-text/screen-keyboard.py) | **(GUI) Screen Keyboard** supports one-shot modifiers, long-press locking and a numeric keypad.<br />Layer mode turns `CapsLock` into the layer key used by [custom-karabiner-config](https://github.com/BH2WFR/custom-karabiner-config) and [custom-autohotkey-config](https://github.com/BH2WFR/custom-autohotkey-config). | **Windows/macOS only**<br />**Python package:** `Tkinter`<br />macOS also requires PyObjC Cocoa/Quartz and Accessibility permission. In layer mode, Karabiner requires CGEventTap fallback.<br />**Elevation required on Windows only** |
| [`tools/input-and-text/keyboard-hook-viewer.py`](tools/input-and-text/keyboard-hook-viewer.py) | **Global keyboard and mouse hook monitor**<br />Displays mouse scroll deltas. On macOS, it also shows trackpad pressure, pinch-to-zoom and rotation events. On Linux, it uses X11 XRecord.<br />For legitimate keyboard testing, custom hotkeys and authorized automation only. The project accepts no responsibility for misuse. | **Windows/macOS/Linux X11** only. Wayland is unsupported.<br />macOS: `pyobjc-framework-Quartz` and Input Monitoring (Accessibility for sending input).<br />Linux: `python-xlib` |
| [`tools/input-and-text/text-path-processor.py`](tools/input-and-text/text-path-processor.py) | **(GUI) Text and Path Processor**<br />**1.** Extract full paths from files and folders copied or dragged from Explorer, Finder or a Linux file manager, then convert them line by line. Handle environment variables, change Windows path separators, convert to MSYS paths, or add and remove the `file://` prefix.<br />**2.** Replace line breaks with spaces and expand ligatures in text copied from PDFs.<br />**3.** Convert letters and digits to styled Unicode characters, adjust spacing and indentation, or switch between full-width and half-width characters. | **Python package:** `PySide6`.<br />On macOS, `pyobjc-framework-Cocoa` is optional for reading native Finder filename lists. |
| [`tools/input-and-text/unicode-inspector.py`](tools/input-and-text/unicode-inspector.py) | **(GUI) Unicode text inspector** displays code points, UTF-8 bytes, names and categories, highlights invisible characters, and provides text statistics and copyable reports. | **Python pkg:** `PySide6` |
| [`tools/windows/keyboard-remapper.py`](tools/windows/keyboard-remapper.py) | **(GUI) Registry-based keyboard mapping editor for Windows:**<br />Remap or disable keys, with optional backup and restore of mappings. | **Windows only**<br />**Python package:** `PySide6`<br />**Elevation required**. Changes take effect after a Windows restart. |
| [`tools/windows/locale-launcher.py`](tools/windows/locale-launcher.py) | **(GUI) Per-program locale launcher for Windows:**<br />Run a program with a specific region, code page, UI language, time zone, working directory and arguments. Useful for older games that display text using a regional code page. | **Windows 10+ only**<br />**Python package:** `PySide6`<br />Optional UAC elevation at launch. |

### Input Method Tools

| Script | Description | Requirements |
| ------ | ----------- | ------------ |
| [`tools/IME/rime-aux-code-generator.py`](tools/IME/rime-aux-code-generator.py) | Extracts first or first/last codes from Rime shape dictionaries to build auxiliary-code schemes, with configurable single-code handling and character filters. The auxiliary codes are used with the Lua scripts provided by [https://github.com/HowcanoeWang/rime-lua-aux-code](https://github.com/HowcanoeWang/rime-lua-aux-code). | **Python pkgs:** `PyYAML`, `tqdm` |
| [`tools/IME/rime-userdict-to-dict.py`](tools/IME/rime-userdict-to-dict.py) | Converts Rime user dictionary text snapshots or exports into `.dict.yaml`, excluding deleted entries and supporting frequency-based weight scaling. | **Python pkgs:** `PyYAML`, `tqdm` |

### Display Tools

| Script | Description | Requirements |
| ------ | ----------- | ------------ |
| [`tools/windows/display-info-viewer.py`](tools/windows/display-info-viewer.py) | **Windows only. Screen resolution and scaling viewer**<br />Check the remote computer’s resolution and scaling in an RDP session when Windows Settings does not show them. | **Windows only** |
| [`tools/macos/display-manager.py`](tools/macos/display-manager.py) | **Apple Silicon Macs only. Display manager**<br />Rotate displays, adjust built-in and external display brightness (via DDC/CI), diagnose color modes and force RGB output on external displays.<br />**Toggle the MacBook’s built-in display while an external monitor is connected** with `--toggle-built-in`. **Display rotation and external brightness adjustment are also supported.** Tested on macOS Tahoe 26.x. Compatibility with other versions depends on private macOS APIs. | **macOS only** (Apple Silicon)<br />**Optional Python pkg:** `pyobjc-framework-Cocoa` |

### Privacy and Cleanup

| Script | Description | Requirements |
| ------ | ----------- | ------------ |
| [`tools/windows/recycle-bin-cleaner.py`](tools/windows/recycle-bin-cleaner.py) | **Windows only. Force-empty the Recycle Bin**<br />Remove **0 KB files or folders that remain after emptying the Recycle Bin**. For symbolic links, remove only the link itself. | **Windows only**<br />**Elevation required** |
| [`tools/windows/event-log-cleaner.py`](tools/windows/event-log-cleaner.py) | **Windows only. One-click system event log cleanup**<br />Cleared logs cannot be recovered. | **Windows only**<br />**Elevation required** |
| [`tools/windows/privacy-cleaner.py`](tools/windows/privacy-cleaner.py) | **Windows only. Privacy cleanup**<br />Clear File Explorer history, event logs, DNS cache, browser data, credentials and temporary files, with confirmation for each category.<br />**Use at your own risk.** | **Windows only**<br />**Elevation required** |
| [`tools/macos/privacy-cleaner.py`](tools/macos/privacy-cleaner.py) | macOS-only **privacy-trace cleanup tool:**<br />Covers recent items, Finder state, shell history, browser data, caches, logs, and more.<br />Warning: **Use at your own risk.** | **macOS only**<br />Optional: `brew install trash`<br />**Elevation required** |
| [`tools/filesystem/os-junk-cleaner.py`](tools/filesystem/os-junk-cleaner.py) | **Recursive cleanup tool for OS-generated junk files:**<br />(`.DS_Store`, `__MACOSX__`, `Thumbs.db`, and others) | |
| [`tools/windows/android-rndis-record-cleaner.py`](tools/windows/android-rndis-record-cleaner.py) | Windows-only tool for **removing stale Android USB tethering/RNDIS records from the registry:**<br />Prevents the network connection number from continually increasing each time USB tethering is enabled after connecting an Android device. | **Windows only**<br />**Elevation required** |

### System Tools

| Script | Description | Requirements |
| ------ | ----------- | ------------ |
| [`tools/windows/device-ejection-history.py`](tools/windows/device-ejection-history.py) | **Failed device ejection log viewer**<br />Diagnose a blocked USB eject using the process, device or file system identified in Windows event logs. | **Windows only**;<br />**Elevation required** |
| [`tools/windows/service-restarter.py`](tools/windows/service-restarter.py) | **Windows only. Force-restart system services**<br />Choose whether to wait for the restart. The `Windows Audio` preset **can temporarily restore sound redirection from the remote computer in an RDP session**. | **Windows only**<br />**Elevation required** |
| [`tools/others/power-status-viewer.py`](tools/others/power-status-viewer.py) | **Charger and battery information viewer**<br />**On macOS, see how much power the computer is drawing to charge.** Readings come from `ioreg` on macOS, PowerShell CIM/WMI on Windows and `/sys/class/power_supply` on Linux. Available fields depend on firmware and drivers. **macOS provides the most complete readings.** | **Best on macOS**; other systems are also supported, with some fields unavailable because of firmware or driver limitations |
| [`tools/others/window-inspector.py`](tools/others/window-inspector.py) | **(GUI) Window Inspector**<br />Drag the finder onto an ad popup or inspect the foreground window to see **window and process details**, highlight the window, inspect its controls, or terminate an unresponsive process.<br />On Windows, you can keep the target window **always on top**, adjust its **opacity**, enable **click-through** for tracing, or re-enable disabled buttons in native Win32 interfaces. | **Windows 10+ (administrator) / macOS (current user)**; `PySide6`, `psutil`. macOS requires PyObjC Cocoa, Quartz and ApplicationServices; window actions and control inspection require Accessibility permission. |
| [`tools/others/system-event-viewer.py`](tools/others/system-event-viewer.py) | **(GUI) Cross-platform system log and event viewer**<br />Review power events, logins, faults, device and network changes, updates, and resource or service issues. Includes SSH and Windows RDP/SMB connection and authentication records, plus logs showing why a device could not be ejected. | **macOS / Windows 10+ / Linux with systemd**; coverage depends on retained logs/reports and OS services; Windows Security/share events require prior auditing; Linux lock and hang detection is limited<br />**Python pkg:** `PySide6` |
| [`tools/others/disk-smart-info-viewer.py`](tools/others/disk-smart-info-viewer.py) | **Disk health information viewer based on smartmontools:**<br />Lists SMART-capable disks and displays detailed attributes such as total writes, power-on time, and remaining life. | `smartmontools`<br />**Elevation required** |
| [`tools/macos/rdp-clipboard-image-repair.py`](tools/macos/rdp-clipboard-image-repair.py) | **macOS only. RDP clipboard image repair**<br />When an image copied from Windows through Windows App (RDP) will not paste on macOS, convert TIFF clipboard data mislabeled as PNG into a valid PNG. Use `--force` to repair without confirmation. | **macOS only**<br />Built-in `osascript` and AppKit |

### Productivity Tools

| Script | Description | Requirements |
| ------ | ----------- | ------------ |
| [`tools/others/screen-mask.py`](tools/others/screen-mask.py) | **(GUI) Screen Mask** covers subtitles with always-on-top color blocks or frames the passage you are reading with a hollow border. | **Windows / macOS / Linux graphical desktop**<br />**Python package:** `PySide6`. macOS also requires `pyobjc-framework-Cocoa`. |

### Software Launching

| Script | Description | Requirements |
| ------ | ----------- | ------------ |
| [`tools/macos/run-pdf2zh.sh`](tools/macos/run-pdf2zh.sh) | macOS-only launcher for **pdf2zh-next** ([PDFMathTranslate-next](https://github.com/PDFMathTranslate-next/PDFMathTranslate-next)). | **macOS only** |

### Command Presets

| Script | Description | Requirements |
|------|------|------|
| [`tools/others/command-runner.py`](tools/others/command-runner.py) | **Preset command runner**<br />Choose a configuration file, then select a saved command or script from its menu. See the [configuration sample](tools/others/run-commands-schema-sample.yaml) for details. | **Python pkg:** `PyYAML`<br />Programs or runtimes required by the selected preset |

### Research Tools

| Script | Description | Requirements |
|------|------|------|
| [`tools/research/matrix-viewer.py`](tools/research/matrix-viewer.py) | **(GUI) Matrix and signal viewer for scientific research**<br />Explore arrays, matrices and XYZ point clouds with optional grayscale or RGB columns from NPY, NPZ, MAT, CSV, TXT and Excel files, open images as matrices and switch between channels, read and write PLY point clouds and meshes with optional colors, and view STEP models and Gmsh meshes. Compare matrices in 2D, 3D, slice and slice-derivative views, inspect complex magnitude and phase, apply Fourier or Laplace transforms, convert values to decibels, crop by coordinate or value range, and export matrices, slices or images with selectable bit depth and float input range. | **Python pkgs:** `numpy`, `opencv-python`, `Pillow`, `matplotlib`, `PySide6`, `pyqtgraph`, `pyvista`, `pyvistaqt`, `vtk`, `scipy`, `PyYAML`, `h5py`, `openpyxl`, `xlrd`, `gmsh` (required only for STEP and MSH import) |
| [`tools/research/pattern-generator.py`](tools/research/pattern-generator.py) | **Structured-light projection pattern generator:**<br />Generates sinusoidal stripes with selectable left/top-edge, center, or right/bottom-edge pixel sampling, plus standard Gray-code sequences.<br />Not intended for non-specialists. | **Python pkgs:** `opencv-python`, `numpy` |

### Test/Helper Scripts

| Script | Description | Requirements |
|------|------|------|
| [`test/link-fixture-generator.py`](test/link-fixture-generator.py) | Rebuild a sample tree of valid, broken and cyclic links in a chosen directory. Windows samples also cover junctions and link type mismatches. | A filesystem supporting symbolic links and hard links. Windows requires NTFS and elevation. |
| [`test/print-argv.py`](test/print-argv.py)<br>[`test/print-argv.sh`](test/print-argv.sh)<br>[`test/print-argv.ps1`](test/print-argv.ps1) | **Command-line argument printer:**<br />Prints every `argv` argument passed to the script, for checking whether arguments are being forwarded correctly. | |
