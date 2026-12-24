# Personal Scripts

[Click Here to read English version](./README.md)

**GitHub**: https://github.com/BH2WFR/PersonalScripts

**开源协议：GPL v3**

**个人常用的跨平台脚本合集**，涵盖 PDF 处理、文件管理、视频下载和系统维护等。多数脚本在命令行中运行，部分提供图形界面。

**主要特色功能**（重点加粗，完整清单见[脚本列表](#脚本列表)）

> - **研究相关**
>   - **矩阵、信号、点云和三维模型查看器**。可将矩阵显示为二维图像或三维曲面，查看切片及其导数，对比多个矩阵并裁剪导出。支持复数幅相分析、傅里叶变换和拉普拉斯变换。还可将图片作为矩阵打开，或将数值表绘制成彩色点云
>   - 图片批量裁剪工具，可按选定区域裁剪多张图片
> - **Windows 相关**
>   - **Windows 事件日志一键清理工具**
>   - **Android USB 网络共享记录清理工具**，避免每次开启共享时网络连接编号都递增
>   - 系统服务强制重启工具。远程桌面（RDP）的音频重定向失效时，可尝试重启 `Windows Audio`
>   - **回收站强制清空工具**，可清除 OneDrive 残留的 0 KB 文件和文件夹
>   - **防火墙规则批量配置工具**，可阻止指定目录及其子目录下的 `.exe` 和 `.com` 文件联网
>   - 文件关联管理器，可按扩展名添加或移除「打开方式」中的应用程序
>   - Python 脚本关联工具，可为脚本生成 `.cmd` 启动器，方便将其设为某类文件的「打开方式」
>   - 键盘映射编辑器，通过注册表修改按键映射
>   - **U 盘弹出故障排查工具**，可从系统日志中找出阻止 U 盘安全弹出的进程
>   - **多语言程序启动器**，可为不支持 Unicode 的旧版软件和游戏单独指定代码页、界面语言和时区
>   - **文件和目录权限修复工具**，可批量授权，让当前用户无需提权就能读写原本受限的文件
>   - 显示器信息查看器，可查看本机或 RDP 会话中的屏幕分辨率和缩放比例
> - **macOS 相关**
>   - **NTFS 分区挂载工具**，基于 ntfs-3g-mac，支持读写
>   - **MacBook 显示器管理工具**，外接显示器时可**关闭内置屏幕**，也可旋转画面或调节外接显示器的亮度
>   - Python 脚本关联工具，可为脚本生成 `.app`，方便将其设为某类文件的「打开方式」
>   - **RDP 剪贴板图片修复工具**，解决从 Windows 复制的图片无法粘贴到 Mac 的问题
>   - **文件隔离属性清理工具**，可批量移除可信应用、安装包和压缩包的 `quarantine` 和 `provenance` 属性
> - **文件系统**
>   - **软链接与硬链接管理工具**，支持批量创建链接、递归检测死链和循环链接，也可为死链重新指定目标
>   - Windows 目录软链接修复工具，可将误建为文件软链接的目录链接改回 `SYMLINKD`
>   - **文件时间戳批量编辑器**，支持备份和还原，也可为不同文件设置随机时间偏移
>   - **长文件名批量截断工具**，保留原扩展名
>   - **文件哈希值批量计算器**
>   - 系统杂项文件清理工具，可递归清除 `Thumbs.db`、`.DS_Store` 等文件
>   - 文件占用查询工具，可列出正在使用指定文件或目录的进程
>   - **Git 可执行位批量设置工具**，可在 Windows 上将仓库中的脚本标记为可执行。提交后，Linux 和 macOS 用户拉取代码即可直接运行脚本
>   - 磁盘与分区查看器，以树状结构显示磁盘、分区、挂载点和设备 ID
> - **文档工具**
>   - **PDF 解密工具**，也可解除编辑限制
>   - **PDF 书签编辑器**，可用本地或云端视觉模型识别扫描版目录，生成多级书签
>   - **PDF 图片压缩工具**，可指定目标 DPI 和 JPEG 质量
>   - **扫描版 PDF 二值化工具**，压缩文件时保留 OCR 文字层和书签
>   - PDF 页面栅格化工具，可按指定 DPI 将每页渲染为一张位图
>   - **PDF 页面标签编辑器**，让阅读器显示的页码与书中的页码一致
>   - PDF 字体与文字颜色替换工具，批量替换时保留原有排版
>   - PDF 双页扫描拆分工具，可将左右两页拆成独立的单页
>   - PDF 元数据编辑器，可修改标题、作者等信息
>   - **扫描版 PDF 本地 OCR 工具**，可自动纠偏、清除旧文字层。识别后可搜索文字或整段复制
>   - **截图文字与公式识别工具**，可将公式转为 LaTeX 表达式，也可将图文混排的文档截图转为 Markdown 或 LaTeX
>   - **文档自动截图工具**，可自动翻页并逐页保存截图
> - **网络工具**
>   - **rclone 交互式同步工具**，支持复用配置、按卷标识别移动硬盘、双向同步和目录比较
>   - **本地 HTTP 服务器**，可通过浏览器访问指定目录或预览网页项目
> - **多媒体工具**
>   - B 站视频下载器（基于 BBDown）
>   - 网页视频下载器（基于 yt-dlp），支持 m3u8 流媒体
>   - FFmpeg 视频剪辑工具，可按起止时间截取片段
>   - **麦克风与系统声音录制工具**
> - **符号/键盘工具**
>   - **自动打字工具**，通过模拟按键向不支持粘贴的网页版 VNC 会话输入文本
>   - 屏幕键盘
>   - **文本与路径处理工具**，可从剪贴板提取文件路径、展开环境变量、转换 MSYS 路径，也可修复从 PDF 复制文字时出现的断行和连字问题，或转换花体字和全半角字符
>   - Unicode 字符查看器，逐个显示字符的码点和 UTF-8 字节，标出不可见字符
>   - **全局键盘和鼠标钩子测试器**，在 macOS 上还可查看触控板按压力度及缩放、旋转手势
> - **系统工具**
>   - **跨平台系统日志查看器**，集中查看开关机、睡眠、USB 设备弹出、故障、更新及 SSH、RDP、SMB 连接记录
>   - 预设命令执行器，可从配置文件中选择并运行常用命令
>   - Windows 网络诊断与修复工具
>   - **窗口信息查看器**，将定位图标拖到弹窗上即可找出所属进程。在 Windows 上还可调整窗口**透明度**、将窗口**置顶**、开启**鼠标穿透**，或重新启用变灰的按钮
>   - 磁盘健康信息查看器，显示累计写入量、通电时间和剩余寿命等 SMART 数据
> - **效率工具**
>   - **屏幕遮挡块**，可用实心色块遮住字幕，或用空心框圈出正在阅读的段落

大多数脚本既可按提示操作，也可直接传入命令行参数。运行 `python <脚本名>.py --help` 查看用法。

## 配置与启动指南

### 跨平台启动器与运行环境

Windows、macOS 和 Linux 均提供[图形和命令行启动器](#如何使用启动器)。两者共享配置，按平台识别可用工具，支持添加自己的脚本目录。需要管理员权限的工具会自行申请提权。

发布包可自带便携 Python 和项目依赖。启动脚本依次查找 `deps/python/` 中的 Python、Conda 环境和 `PATH` 中的 Python。Conda 默认使用 `base`，可在 `~/.config/PersonalScripts/conda-env.txt` 中指定其他环境。

### 依赖安装与平台配置

- **Conda 与 Python 环境：**

  - 如本电脑无 Conda，**建议安装体积占用较小的 Miniconda**，而不是较为庞大的 Anaconda；

  - Python 版本应为 **3.13+**

  - 需要安装的 Python 库：

    - **启动器依赖（必装！）**：

      两个启动器都需要 `PyYAML` 和 `pathspec`。GUI 启动器还需安装 `PySide6`、`filelock`，Windows 下另需 `pywin32`。

    - 各工具的依赖库见[脚本列表](#脚本列表)。

  - **统一安装启动器和所有工具（含研究脚本）的 Python 依赖。**

    ```sh
    conda run -n base python -m pip install -r requirements.txt
    ```

    `requirements-internal.txt` 仅供项目内部使用。

- **可选：打包便携 Python 环境。** 安装项目依赖，并确保能从 PATH 调用 Git 和 uv，然后在项目根目录打开菜单：

  ```sh
  conda run --no-capture-output -n base python package-project.py
  ```

  也可以用 `deps/python/` 中的 Python 运行打包脚本。`build-runtime` 原地更新依赖，`package` 检查运行时、按需更新依赖，再将当前平台的发布包写入 `BUILD/`。需要从头构建 CPython 和全部依赖再打包时，用 Conda Python 运行 `package-project.py package --refresh`。打包时可加 `--with-resources` 附带本地工具和 OCR 模型。

- **Windows：**

  - **仅支持 Windows 10 及以上版本的系统**；本文档中平台 `Windows` 均指 Windows 10 及以上版本；

  - 建议使用 **Scoop 包管理器**安装命令行工具，并使用 **WinGet 包管理器**安装图形界面工具；

    > **强烈不建议**通过手动下载可执行文件，并通过添加环境变量的方式管理命令行工具，这非常烦琐。
    > 交给包管理器可大大减少在这方面耗费的时间，还能做到自动检测更新！

  - 建议**安装 PowerShell 7**（不是系统自带的 PowerShell 5）

  - `[SUDO]` 表示脚本在 Windows 上需要管理员权限。Windows 依次尝试 `gsudo`、支持原窗口交互的 Windows sudo 和系统 UAC 授权。可通过 `scoop install gsudo` 安装 [gsudo](https://github.com/gerardog/gsudo)。

  - 如需 Bash 支持，可**安装 Git**，启动器启动时会从 `git` 命令所在路径推导出 Git Bash 的所在路径；

    - 后续可能会加入通过 Cygwin 查找 Bash 的功能，并使其优先于通过 Git 查找 Bash。

- **macOS：**

  - 建议使用 **Homebrew 包管理器**安装命令行工具（Formulae）和图形界面工具（Cask）；
  - 部分工具（如 `macos/display-manager`）仅支持配备 Apple Silicon 处理器的 Mac；

- **Linux：**

  - 如系统无图形界面，则部分涉及带图形界面、或截屏等依赖图形界面环境的工具将无法启动，启动器中也会将这些脚本进行隐藏。
  - 部分键盘钩子或截图工具仅支持 X11。在 Wayland 下，命令行启动器会隐藏这些工具，GUI 启动器会将其灰显。

- **其他：**

  - 推荐使用 **UniGetUI** 软件（[https://github.com/Devolutions/UniGetUI](https://github.com/Devolutions/UniGetUI)），以图形化方式管理系统包管理器，方便一键查找、安装、升级由包管理器安装的软件（支持 Windows 下的 Scoop/WinGet 和 macOS 下的 Homebrew）。
  - 如不清楚脚本的功能和原理，请借助 agent 来辅助使用。

- **环境变量**：

  - **建议将本路径加入到 `PATH` 环境变量中**，方便直接通过 `run-script.ps1` 或 `run-script.sh` 启动启动器；
  - 启动器个人配置请参考后面的[「如何使用启动器」](#如何使用启动器)章节。

- **各脚本所依赖的命令行工具和 Python 库：**

  - 参考后面[「脚本列表」](#脚本列表)章节中的表格，并建议通过**包管理器**安装对应的依赖工具和 Python 库。

    **参考安装命令（仅供参考，不可以直接复制粘贴运行）：**

    ```sh
    # Windows (scoop)
    scoop install ffmpeg yt-dlp aria2 smartmontools ghostscript
    
    # macOS (brew)
    brew install ffmpeg yt-dlp aria2 smartmontools ghostscript ntfs-3g
    brew install --cask macfuse
    
    # Linux (apt) 具体发行版和系统版本下，安装命令可能有差异，甚至需要添加自定义的软件源
    sudo apt install ffmpeg yt-dlp aria2 smartmontools ghostscript
    ```

### 项目结构

核心工具包：`utils/` — 提供控制台、运行环境、系统、路径、交互、PDF 和大模型 API 公共功能，由 `utils/__init__.py` 统一导出，PDF 与 GUI 依赖按需加载。

- **所有工具脚本**都在 **`./tools/` 目录**中，如 `./tools/network`、`./tools/research`、`./tools/windows` 等；

  - 但查找或执行脚本时，应忽略 `tools` 这一级；如脚本 `./tools/network/rclone-sync.py`，启动时应直接输入 `network/rclone-sync.py` 或 `rclone-sync`。

- 所有 Python 脚本**均依赖 `./utils` 中的共享工具包**，其中包含交互式文本输入/路径输入、交互式菜单选择、路径处理、提权、依赖工具检查、ANSI ESC 命令行文本颜色等功能。

  > **不可以把功能脚本单独拿出来运行**，会因找不到 `utils` 中的依赖代码而报错！

- 在 Qt Creator 中编辑并保存 PySide6 表单后，从项目根目录运行 `conda run -n base python _pyside6_uic.py`。脚本会递归编译 `tools/` 下所有 `.ui` 文件，在每个表单所在目录生成 `ui_<name>.py`。请将修改的表单和对应的生成文件一起提交。

### 如何使用启动器

从源码目录或解压后的发布目录运行下表中的入口即可。

| 平台 | GUI 启动器 | 命令行启动器 |
| --- | --- | --- |
| Windows | 双击 `run-script-gui.bat`，或在 PowerShell 中运行 `.\run-script-gui.ps1` | 双击 `run-script.bat`，或运行 `.\run-script.ps1` |
| macOS | 在 Finder 中双击 `run-script-gui.command`，或在终端运行 `./run-script-gui.sh` | 双击 `run-script.command`，或运行 `./run-script.sh` |
| Linux | 在桌面环境中运行 `./run-script-gui.sh` | 在终端运行 `./run-script.sh` |

#### GUI 启动器 `run-script-gui.py`

在 **All** 中可以浏览全部工具，也可以切换分类标签。最后一个 **platform-specified** 标签汇总 Windows、Linux 和 macOS 的专用工具。**Category** 列始终显示原分组。例如，`macos/ntfs-3g-mount-manager.py` 也能在 **Filesystem** 标签下找到，其 Category 仍为 `macos`。当前环境无法启动的工具整行灰显，悬停可查看原因。`[GUI]` 表示图形工具，`[SUDO]` 表示该工具在当前平台需要提权。

双击工具或选中后点击 **Run**，会以启动器当前的权限在新进程中运行。**Run Unelevated** 以普通用户身份启动。如果工具需要管理员权限，仍会自行申请提权。需要传参时，在 **Arguments** 中输入参数，含空格的路径用双引号括起。启动成功后，参数框会自动清空。

Windows 用户可以在 **Launcher → Prefer Windows Terminal** 中选择是否优先用 Windows Terminal 打开命令行工具，设置会自动保存。通过 **Launcher → Install Shortcut** 可以把 GUI 启动器添加到 Windows 当前用户的开始菜单，或 macOS 的 `~/Applications/`。

#### 命令行启动器 `run-script.py`

不带参数时，启动器列出当前系统、架构和桌面环境支持的工具。输入编号或脚本名即可运行，也可以在其后追加参数，例如 `15 --help`。已知脚本名时，可在命令行中直接指定，后续参数会原样传给工具。

| 用途 | Windows PowerShell | macOS / Linux |
| --- | --- | --- |
| 列出可用工具 | `.\run-script.ps1 --list` | `./run-script.sh --list` |
| 查看某个工具的帮助 | `.\run-script.ps1 http-server --help` | `./run-script.sh http-server --help` |
| 在本机预览当前目录 | `.\run-script.ps1 http-server . --bind 127.0.0.1 --port 8080` | `./run-script.sh http-server . --bind 127.0.0.1 --port 8080` |

工具名可以省略目录和扩展名。例如，`http-server` 和 `network/http-server.py` 指向同一个工具。若有重名，启动器会列出匹配项供选择。可用 `@0:` 指定项目主目录，`@1:` 指定第一个附加分组，`@test:` 指定已启用的测试分组。需要查看解释器和终端环境时，可运行 `python run-script.py --env-info --list`。

#### 两种启动器的共享配置

两个启动器从 [launcher-config.yaml](./launcher-config.yaml) 读取工具目录、平台过滤规则及 GUI、提权标记。个人覆盖项写入 `~/.config/PersonalScripts/launcher-config.patch.yaml`。其中 `category-aliases` 可让一个工具同时出现在 GUI 的其他已有目录分类下。

从 GUI 启动 `keep-terminal-after-exit` 列出的命令行工具时，终端会保留最终输出，直到按下回车。清单使用相对于脚本根目录的路径，例如 `filesystem/disk-inventory.py`。

在 `~/.config/PersonalScripts/launcher.yaml` 的 `additional-paths` 列表中可以添加自己的脚本目录，相对路径以项目根目录为准。附加目录显示为 **Additional [N]**。测试分组默认关闭，在个人覆盖配置中将 `launcher.test.enabled` 设为 `true` 即可显示 **Test**。

### 其他特性

- **交互输入相关：**

  - 多行输入使用 EOF 终止（Windows：`Ctrl+Z`、`Enter`；Linux/macOS：`Ctrl+D`）
  - **路径输入支持环境变量展开**（Linux/macOS：`$VAR`/`${VAR}`；Windows：`%VAR%`）
    （仅展开已定义的变量，未定义的变量保留原文）

  - 多路径输入提示支持通配符（`*`/`?`/`[abc]`）批量匹配文件；
    未匹配到文件的模式按原样字面路径处理
  
- **程序配置管理：**
  
  本项目中部分脚本需要保存/读取配置，配置路径在 `~/.config/PersonalScripts/` 中，格式均为 `*.yaml`。
  
  特别提示：Linux/macOS 中，如果在用户自己账户下，以 sudo 方式提权启动本项目的工具，其配置文件仍然会位于用户自己 HOME 路径下的 `~/.config/PersonalScripts/` 中；仅以 root 登录时才会使用 `/root/.config/PersonalScripts`。

---

## 脚本列表

### PDF 工具

这些工具共用打开密码的询问流程，输出均移除密码、编辑权限限制和 PDF/A 标识，另存新 PDF 并保留源文件。

| 脚本                                                         | 描述                                                         | 依赖                                                         |
| ------------------------------------------------------------ | ------------------------------------------------------------ | ------------------------------------------------------------ |
| [`tools/document-processing/ghostscript-pdf-compressor.py`](tools/document-processing/ghostscript-pdf-compressor.py) | 基于 Ghostscript 的 **PDF 压缩器**：<br />支持 Ebook（标准）和 Custom（自定义 DPI/质量）模式，可处理带打开密码的文件。 | `ghostscript`<br />**Python 库**：`PyMuPDF`                  |
| [`tools/document-processing/pdf-compressor.py`](tools/document-processing/pdf-compressor.py) | **(GUI) PDF 图片批量压缩器**<br />按目标 DPI 和 JPEG 质量压缩照片，无损压缩 1 位黑白扫描图，可合并重复图片，保留文字和矢量图形。 | **Python 库**：`PySide6`、`PyMuPDF`、`Pillow`（可选 libtiff 支持 Group 4）、`PyYAML` |
| [`tools/document-processing/pdf-font-replacer.py`](tools/document-processing/pdf-font-replacer.py) | **(GUI) PDF 字体与文字颜色替换工具**：<br />可在不改变文字排版、行距的前提下一键替换文本的颜色和字体。 | **Python 库**：`PySide6`、`PyMuPDF`、`fonttools`、`tqdm`     |
| [`tools/document-processing/image-to-text-and-formula.py`](tools/document-processing/image-to-text-and-formula.py) | **(GUI) 图片文字与公式识别工具（OCR）**：<br />支持本地图片与剪贴板图片的单张或批量识别，可离线识别文字或单个公式，也可通过视觉 API 将图文混排截图转为 Markdown 或 LaTeX，分别保留文本和公式的对话上下文。 | **Python 库**：`PySide6`、`Pillow`、`PyMuPDF`、`rapidocr`、`onnxruntime`、`numpy`、`opencv-python`、`litellm`、`openai`、`httpx`、`truststore`、`markdown-it-py`<br />**可选 Python 库**：`paddlepaddle`（CPU 版）和 `tokenizers`（离线 LaTeX 识别）<br />**可选组件**：`LaTeX_OCR_rec` 模型（离线 LaTeX 识别），Qt WebEngine 和本地 MathJax 2 资源（预览） |
| [`tools/document-processing/pdf-ocr.py`](tools/document-processing/pdf-ocr.py) | **(GUI) 扫描版 PDF 本地 OCR 工具**，可添加紧凑的文字层，支持搜索、整段选择和整页复制。可清除旧 OCR，支持自动纠偏和逐页手动调整角度。 | **Python 库**：`PySide6`、`PyMuPDF`、`pypdf`、`Pillow`、`fonttools`、`rapidocr>=3.10,<4`、`onnxruntime`、`numpy`、OpenCV；扩展语言需下载模型。 |
| [`tools/document-processing/pdf-binarizer.py`](tools/document-processing/pdf-binarizer.py) | **(GUI) 扫描版 PDF 二值化与极限压缩工具**<br />压缩扫描图并保留纠偏效果和可搜索的 OCR 文字层。支持自适应阈值，可分别处理插图、带底色的文字和矢量元素。 | **Python 库**：`PySide6`、`PyMuPDF`、`pypdf`、`Pillow`（可选 libtiff 支持 Group 4）、`numpy`、`opencv-python`、`tqdm`、`PyYAML`、`cryptography` |
| [`tools/document-processing/pdf-rasterizer.py`](tools/document-processing/pdf-rasterizer.py) | **(GUI) PDF 页面栅格化工具**<br />将带有复杂文字、矢量图形和图片的 PDF 页面合成为每页一张位图的格式。 | **Python 库**：`PySide6`、`PyMuPDF`、`Pillow`（可选 libtiff 支持 Group 4）、`PyYAML` |
| [`tools/document-processing/pdf-decryptor.py`](tools/document-processing/pdf-decryptor.py) | **(GUI) PDF 批量解密工具**<br />对 PDF 文件移除加密、编辑权限限制及 PDF/A 标识。 | **Python 库**：`PyMuPDF`、`PySide6`、`PyYAML`                |
| [`tools/document-processing/pdf-metadata-editor.py`](tools/document-processing/pdf-metadata-editor.py) | **(GUI) PDF 文档属性、自定义字段和 XMP 元数据编辑工具**：<br />另存时可设置 PDF/A 标识、权限限制或打开密码。 | **Python 库**：`PySide6`、`PyMuPDF`、`PyYAML`                |
| [`tools/document-processing/pdf-bookmark-editor.py`](tools/document-processing/pdf-bookmark-editor.py) | **(GUI) 扫描版 PDF 目录识别、书签编辑、页码标签编辑工具**：<br />框选目录图片后通过云端或本地视觉模型逐页识别，并将识别到的目录打入到 PDF 文件中。支持**页码标签**与书签树编辑。 | **Python 库**：`PySide6`、`PyMuPDF`、`PyYAML`                |
| [`tools/document-processing/pdf-page-splitter.py`](tools/document-processing/pdf-page-splitter.py) | **(GUI) 扫描版 PDF 页面裁剪工具**：<br />用于对双页扫描版 PDF 进行裁剪。 | **Python 库**：`PySide6`、`PyMuPDF`、`tqdm`                  |
| [`tools/document-processing/document-screenshot.py`](tools/document-processing/document-screenshot.py) | **(GUI) 文档自动翻页截图工具**：<br />自动翻页并保存指定屏幕区域的截图。<br />不建议用来进行绕过版权保护的行为，否则本项目概不负责由此产生的纠纷。 | **Windows/macOS/Linux X11**；不支持 Wayland<br />macOS：辅助功能、输入监控和屏幕录制权限<br />**Python 库**：`mss`、`pynput`、`Pillow` |

### 视频下载

| 脚本 | 描述 | 依赖 |
|------|------|------|
| [`tools/download/bbdown-bilibili-downloader.py`](tools/download/bbdown-bilibili-downloader.py) | **基于 BBDown 的 B 站视频下载器**：<br />（画质/仅音频/字幕/弹幕/多 API）<br />注：BBDown 已停止更新，后续会改用 yt-dlp 完成 B 站的下载 | `BBDown`、`ffmpeg`、`aria2`（可选） |
| [`tools/download/yt-dlp-video-downloader.py`](tools/download/yt-dlp-video-downloader.py)       | **基于 yt-dlp 的视频下载工具**：<br />（画质/音频/字幕/Cookies/播放列表） | `yt-dlp`、`ffmpeg`、`deno`（可选） |
| [`tools/download/yt-dlp-m3u8-downloader.py`](tools/download/yt-dlp-m3u8-downloader.py) | **基于 yt-dlp 的 m3u8/HLS 流媒体下载器**                     | `yt-dlp`、`ffmpeg`                  |

### 多媒体

| 脚本 | 描述 | 依赖 |
|------|------|------|
| [`tools/multimedia/ffmpeg-video-trimmer.py`](tools/multimedia/ffmpeg-video-trimmer.py) | **基于 FFmpeg 的视频裁剪工具**：<br />注意：并非画面裁剪，而是**按时间裁剪** | `ffmpeg`                                |
| [`tools/multimedia/audio-recorder.py`](tools/multimedia/audio-recorder.py) | **(GUI) 麦克风录制/系统声音内录工具：**<br />将麦克风或立体声系统音频直接录制为 WAV/MP3。支持先在内存中录制、试听后再保存。 | **Python 库**：`PySide6 ≥ 6.8`、`NumPy`、`PyAudioWPatch`（Windows）、`pyobjc-framework-Cocoa`（macOS）<br />支持 `fd` 的 FFmpeg（MP3 需 `libmp3lame`）。<br />系统内录在 Linux 需兼容 PulseAudio 的 `pactl` 和 `parec`，macOS 需 13 或以上版本及 Swift。 |
| [`tools/research/image-cropper.py`](tools/research/image-cropper.py) | **基于 OpenCV 的批量图片裁剪工具**：<br />按画面 ROI 区域裁剪 | **Python 库**：`opencv-python`、`numpy` |

### 文件系统/磁盘挂载

| 脚本 | 描述 | 依赖 |
|------|------|------|
| [`tools/filesystem/disk-inventory.py`](tools/filesystem/disk-inventory.py) | **磁盘与分区信息查看工具**：以设备树显示挂载点、盘符、卷标、容量和完整 ID，方便在终端中选取复制。 | Windows：`pwsh` 7；Linux：`lsblk`；macOS：`diskutil` |
| [`tools/filesystem/path-in-use.py`](tools/filesystem/path-in-use.py) | **文件/目录占用查询工具**：列出占用某文件/目录的进程的 PID、可执行文件路径。支持递归检查目录（含盘符/挂载点）。 | `psutil`；<br />**需要提权** |
| [`tools/filesystem/openssl-file-hasher.py`](tools/filesystem/openssl-file-hasher.py) | 基于 OpenSSL 的**文件哈希值计算工具**：<br />支持批量处理文件，并支持 `md5`、`sha256` 等 OpenSSL 提供的常见算法。 | `openssl` |
| [`tools/filesystem/filename-shortener.py`](tools/filesystem/filename-shortener.py) | **长文件名自动截断工具**：<br />按 UTF-8 编码统计字节长度，自动截断超过指定字节数（默认 143，适配群晖的加密文件夹限制）的文件名。<br />截断时**保留扩展名**，若发生重名则在扩展名前自动加 `_1`、`_2` 等后缀 |  |
| [`tools/filesystem/file-timestamp-editor.py`](tools/filesystem/file-timestamp-editor.py)        | **文件/文件夹时间戳修改工具**：<br />可修改创建/修改/访问时间，支持加入随机抖动，支持备份/还原指定文件夹下所有文件/文件夹的时间 |  |
| [`tools/windows/file-permission-repair.py`](tools/windows/file-permission-repair.py) | **仅 Windows，文件/文件夹权限修复工具**<br />如当前用户在**未提权状态**下缺少对指定路径的修改/访问权限时，本工具可尝试为本用户获取，也可授权给 Everyone，使其能在本用户未提权状态下能够修改/访问。支持通配符和权限变更预览，可只处理目录本身、向内一层或递归处理。 | **仅 Windows**<br/>**Python 库**：`pywin32`<br />**需要提权** |
| [`tools/macos/ntfs-3g-mount-manager.py`](tools/macos/ntfs-3g-mount-manager.py)                | **仅 macOS**，**基于 ntfs-3g-mac 的 NTFS 分区可写挂载工具**：<br />支持自动扫描 NTFS 分区，并支持卸载/弹出分区 | **仅 macOS**<br />**需要提权**<br />需在安全模式下允许来自认可开发者的内核扩展，并安装内核扩展 `macFUSE` 和挂载工具 `ntfs-3g-mac` |

### 文件系统/符号链接工具

| 脚本                                        | 描述                                                         | 依赖           |
| ------------------------------------------- | ------------------------------------------------------------ | -------------- |
| [`tools/filesystem/link-creator.py`](tools/filesystem/link-creator.py)          | **符号链接/硬链接创建工具**：<br />将输入的路径指向的文件/文件夹，批量在指定目录下创建链接。支持相对路径、镜像模式、冲突处理。（Windows 下还支持生成目录软链接 SYMLINKD 和 JUNCTION） | **需要提权** |
| [`tools/filesystem/link-scanner.py`](tools/filesystem/link-scanner.py)          | **递归检测并打印目录中所有符号链接、硬链接的工具**<br />可自动检测目标已不存在的错误链接（死链），或循环回指的链接，并提供自动修复或删除功能；<br />Windows 下还会打印目录软链接 SYMLINKD 和 JUNCTION，还可将错误指向目录的文件软链接修复回 SYMLINKD。<br /> |                |
| [`tools/windows/directory-symlink-repair.py`](tools/windows/directory-symlink-repair.py) | **仅 Windows**，将指向目录的文件软链接（SYMLINK）**修复**为正确的**目录软链接**（SYMLINKD）：<br />用于修复某些文件同步工具错误地按照 Linux 上的方法，不区分文件软链接和目录软链接，将目录软链接错误地弄成文件软链接，导致无法访问的问题。 | 仅 **Windows** |
| [`tools/filesystem/link-utils-gui.py`](tools/filesystem/link-utils-gui.py) | **(GUI)：符号链接实用工具**：（以上三个工具的 GUI 集成）<br />功能：1. 批量创建链接到指定目录下；2. 查找已失效或循环回指的链接（死链）；3. 更改失效链接的链接目标，在 Windows 中修复错误地指向文件的文件夹软链接。 | **Python 库**：`PySide6`<br />Windows 下，软件本题无需提权，但创建/扫描链接时需要提权。 |

### 文件系统/权限工具

| 脚本                                    | 描述                                                         | 依赖                     |
| --------------------------------------- | ------------------------------------------------------------ | ------------------------ |
| [`tools/filesystem/executable-bit-setter.sh`](tools/filesystem/executable-bit-setter.sh) | **仅 Linux/macOS，批量给脚本文件添加可执行权限的工具**：<br />递归查找指定扩展名（默认 `.py`/`.sh`）的文件，并通过 `chmod +x` 添加可执行权限 | **Linux/macOS**<br />**需要提权** |
| [`tools/filesystem/git-executable-bit-setter.ps1`](tools/filesystem/git-executable-bit-setter.ps1)       | **仅 Windows，给 Git 仓库中的脚本文件批量添加可执行权限的工具**：<br />将 Git 暂存区中的 `.py`/`.sh` 文件通过 `git update-index --chmod=+x` 标记为可执行，方便跨平台开发时 Windows 端提交的文件在 Linux/macOS 上克隆后自带 `+x` 权限 | **Windows**<br />`git` |
| [`tools/macos/quarantine-remover.py`](tools/macos/quarantine-remover.py)      | **仅 macOS**，**文件 quarantine 和 provenance 属性批量移除工具**（基于 `xattr` 命令） | **仅 macOS**             |

### 网络工具

| 脚本 | 描述 | 依赖 |
|------|------|------|
| [`tools/network/tailscale-refresh-routes.py`](tools/network/tailscale-refresh-routes.py) | **Tailscale Subnet Route 功能快捷重启工具**：<br />通过切换 `--accept-routes` 开关重启 Tailscale 子网路由；<br />用于解决 macOS 中 Tailscale 开启 Subnet Route 后，设备回家再离家时该功能被自动关闭的问题 | `tailscale` |
| [`tools/network/rclone-sync.py`](tools/network/rclone-sync.py) | **使用个人 YAML 配置的 rclone 任务手动运行器**：<br />通过可复用 profile 和按机器匹配的子任务，同步、复制、移动或比较多对目录/文件到云盘、U盘中。支持按卷标定位移动硬盘。 | `rclone`<br />**Python 库**：`PyYAML`<br />卷定位：Windows `pwsh` 7；Linux `lsblk`；macOS `diskutil` |
| [`tools/network/network-info-uploader.py`](tools/network/network-info-uploader.py) | **本机网卡信息收集上传工具：**<br />收集本机网卡信息，尤其是本机 IP 地址（基于 `ipconfig`/`ip addr`），并上传至 S3 存储桶，方便远程访问。<br />连接设置和加密凭据来自用户 `config.yaml` 的 `upload-ipaddress` 节<br />（后续拟直接改造为 DDNS 动态域名设置工具） | **Python 库：**`boto3` |
| [`tools/windows/firewall-app-blocker.py`](tools/windows/firewall-app-blocker.py) | **仅 Windows**，**为 `.exe`/`.com` 文件配置系统防火墙断网规则的工具：**<br />支持**递归查找某路径下所有 `.exe`/`.com` 文件**，支持增加断网规则、删除断网规则（恢复原状）。 | **仅 Windows**<br />**需要提权** |
| [`tools/network/http-server.py`](tools/network/http-server.py) | **将本地文件夹（或含 `index.html` 的网页目录）映射为本地 HTTP 服务的工具**：<br />使用基于 Python 内置 `http.server` 的多线程服务，支持交互模式（目录/绑定地址/端口）或 CLI（`--dir`、`--bind`、`--port`） |                                       |

### 打开方式

| 脚本                                | 描述                                                         | 依赖                                    |
| ----------------------------------- | ------------------------------------------------------------ | --------------------------------------- |
| [`tools/windows/file-association-manager.py`](tools/windows/file-association-manager.py) | **仅 Windows**，**为指定扩展名的文件在系统中注册指定 EXE 作为打开方式的工具**：<br />可用于给一些便携软件注册对指定扩展名的打开方式 | **仅 Windows**<br />**需要提权** |
| [`tools/others/script-to-app.py`](tools/others/script-to-app.py) |**以「应用」的方式创建 Python 脚本的启动器**的工具：（不是打包！）<br />不会打包脚本，支持绑定 conda 环境。Windows 下输出 .cmd，macOS 应用可移动或重命名，Linux 可指定 MIME 类型或尝试通用文件模式。|**需要桌面环境**<br />Linux 需 Bash 和桌面终端（`desktop-file-utils` 可选）<br />**需要提权**|

### 键盘与文本

| 脚本                            | 描述                                                         | 依赖                                 |
| ------------------------------- | ------------------------------------------------------------ | ------------------------------------ |
| [`tools/input-and-text/auto-typer.py`](tools/input-and-text/auto-typer.py) | **(GUI) 自动打字工具**：将剪贴板或手动编辑的文本，通过模拟打字的方式逐字输入到前台窗口中<br />可向**不支持粘贴的网页版 VNC 会话**中，通过模拟按键事件的方式，快速实现类似粘贴文本的效果。<br />ASCII 字符通过模拟键盘按键事件发送，其他字符尝试通过系统 Unicode 事件发送。 | **仅 Windows/macOS**；<br />**Python 库**：`PySide6`。<br />macOS 中还需要 `pyobjc-framework-Cocoa`、`pyobjc-framework-Quartz` 和辅助功能权限。 <br />**仅 Windows 下需要提权** |
| [`tools/input-and-text/screen-keyboard.py`](tools/input-and-text/screen-keyboard.py) | **(GUI) 屏幕键盘**<br />支持一次性修饰键、长按锁定和数字小键盘。<br />其中 Layer 模式会把 `CapsLock` 键改为针对 [custom-karabiner-config](https://github.com/BH2WFR/custom-karabiner-config) 和 [custom-autohotkey-config](https://github.com/BH2WFR/custom-autohotkey-config) 项目的特殊层功能键 | **仅 Windows/macOS**，<br />**Python 库**：`Tkinter`<br />macOS 中还需要 PyObjC Cocoa/Quartz 和辅助功能权限。Layer 模式下，Karabiner 还需启用 CGEventTap fallback。<br />**仅 Windows 下需要提权** |
| [`tools/input-and-text/keyboard-hook-viewer.py`](tools/input-and-text/keyboard-hook-viewer.py) | **全局键盘鼠标钩子监控器**：<br />鼠标滚动事件可显示 delta 值；macOS 下可还显示触控板的按压力度、捏合缩放和旋转事件；Linux 下使用 X11 XRecord。<br />仅限键盘测试、特殊热键、自动化操作等正当用途，否则本项目不负任何任何因异常用途产生的后果。 | 仅 **Windows/macOS/Linux X11**；不支持 Wayland<br />macOS：`pyobjc-framework-Quartz` 和输入监控权限（发送输入事件还需辅助功能权限）。<br />Linux：`python-xlib`|
| [`tools/input-and-text/text-path-processor.py`](tools/input-and-text/text-path-processor.py) | **(GUI) 文本与路径处理工具**：<br />**1.** 可从 Explorer、Finder 或 Linux 文件管理器复制或拖入文件和文件夹，提取完整路径并按行转换，支持处理路径中的环境变量，windows 中支持处理路径中的斜杠，支持转换为 MSYS 路径，支持加入/删除 `file://` 前缀。<br />**2.** 支持对从 PDF 复制的文本进行换行转空格、拆解连字等处理。<br />**3.** 支持对数字和字母转换为 Unicode 花体字，对文本调整空格和缩进，或进行全角/半角转换。 | **Python 库**：`PySide6`。<br />macOS 中可选 `pyobjc-framework-Cocoa` 以读取 Finder 原生文件名列表。 |
| [`tools/input-and-text/unicode-inspector.py`](tools/input-and-text/unicode-inspector.py) | **(GUI) Unicode 文本查看器**：显示码点、UTF-8 字节、名称与分类，标注不可见字符，并提供文本统计与可复制报告。 | **Python 库**：`PySide6` |
| [`tools/windows/keyboard-remapper.py`](tools/windows/keyboard-remapper.py) | **(GUI)** 仅 Windows，**基于注册表设置的键盘映射编辑工具：**<br />支持按键重映射或禁用，并支持可选备份及恢复映射。 | 仅 **Windows**<br />**Python 库**：`PySide6`<br />**需要提权**；保存后需重启 Windows 生效 |
| [`tools/windows/locale-launcher.py`](tools/windows/locale-launcher.py) | **(GUI)** 仅 Windows，**为单个程序按指定地区、代码页（编码）**、界面语言、时区、启动路径和参数启动的工具：<br />用于启动老旧的按本地编码显示文本的外国游戏 | 仅 **Windows**<br />**Python 库**：`PySide6`<br />启动程序时可选 UAC 提权 |

### 输入法工具

| 脚本 | 描述 | 依赖 |
| ---- | ---- | ---- |
| [`tools/IME/rime-aux-code-generator.py`](tools/IME/rime-aux-code-generator.py) | 从 Rime 形码码表提取首码或首尾码，以形成辅码方案，支持单码处理规则与字表过滤。辅码使用 [https://github.com/HowcanoeWang/rime-lua-aux-code](https://github.com/HowcanoeWang/rime-lua-aux-code) 中提供的 Lua 脚本。 | **Python 库**：`PyYAML`、`tqdm` |
| [`tools/IME/rime-userdict-to-dict.py`](tools/IME/rime-userdict-to-dict.py) | 将 Rime 用户词库的文本快照或导出文件转换为 `.dict.yaml`，排除已删除词条，支持按词频缩放。 | **Python 库**：`PyYAML`、`tqdm` |

### 显示器工具

| 脚本                                   | 描述                                                         | 依赖                                                         |
| -------------------------------------- | ------------------------------------------------------------ | ------------------------------------------------------------ |
| [`tools/windows/display-info-viewer.py`](tools/windows/display-info-viewer.py) | **仅 Windows**，**屏幕分辨率/缩放率查看工具**：<br />用于 RDP 连接中，解决设置界面中看不到当前远程电脑的屏幕分辨率和缩放率的问题。 | **仅 Windows**                                               |
| [`tools/macos/display-manager.py`](tools/macos/display-manager.py)       | **仅 Apple Silicon macOS，显示器管理工具：** — 旋转、分辨率、亮度（内建 + 外接显示器 DDC/CI）、色彩模式诊断、外接显示器强制 RGB 输出覆写。<br />**特色功能**：**MacBook 连接外接显示器时，可一键开关笔记本自带屏幕**（`--toggle-built-in`）。**支持旋转显示器方向、修改外接显示器亮度**。<br />已在 macos 26.x tahoe 中验证可以正常使用。因其会调用 macos 的**私有 API**，不保证在其他版本系统中的可用性。 | **仅 macOS**（Apple Silicon）<br />**可选 Python 库**：`pyobjc-framework-Cocoa` |

### 隐私与清理

| 脚本                                            | 描述                                                         | 依赖                                                         |
| ----------------------------------------------- | ------------------------------------------------------------ | ------------------------------------------------------------ |
| [`tools/windows/recycle-bin-cleaner.py`](tools/windows/recycle-bin-cleaner.py)          | **仅 Windows**，**回收站强力清空工具**：<br />用于解决**回收站中存在 0 KB 文件/文件夹，但是无法清空**（清空后这些文件仍然存在于回收站中）的问题。<br />遇到符号链接，仅删除链接本身，不会遍历指向的目标。 | **仅 Windows**<br />**需要提权**                             |
| [`tools/windows/event-log-cleaner.py`](tools/windows/event-log-cleaner.py)            | **仅 Windows**，**系统日志一键清空工具**<br />警告：删除后不可恢复。 | **仅 Windows**<br />**需要提权**                             |
| [`tools/windows/privacy-cleaner.py`](tools/windows/privacy-cleaner.py)              | **仅 Windows**，**隐私痕迹清除工具**：<br />（资源管理器历史、事件日志、DNS 缓存、浏览器数据、凭据、临时文件等），支持逐项确认。<br />警告：**使用风险自负。** | **仅 Windows**<br />**需要提权**                             |
| [`tools/macos/privacy-cleaner.py`](tools/macos/privacy-cleaner.py)                | 仅 macOS，**隐私痕迹清除工具**：<br />（最近项目、访达状态、Shell 历史、浏览器数据、缓存、日志等），支持逐项确认。<br />警告：**使用风险自负。** | **仅 macOS**<br />可选 `brew install trash`<br />**需要提权** |
| [`tools/filesystem/os-junk-cleaner.py`](tools/filesystem/os-junk-cleaner.py)           | **系统生成垃圾文件递归删除工具**：<br />（`.DS_Store`、`__MACOSX__`、`Thumbs.db` 等） |                                                              |
| [`tools/windows/android-rndis-record-cleaner.py`](tools/windows/android-rndis-record-cleaner.py) | 仅 Windows，**清理注册表中残留的 Android USB 网络共享/RNDIS 记录的工具**：<br />用于解决 Android 设备连接到电脑后，每次打开 USB 网络共享时，电脑中的**网络连接编号不断递增**的问题 | **仅 Windows**<br />**需要提权**                             |

### 系统工具

| 脚本                                                         | 描述                                                         | 依赖                                                         |
| ------------------------------------------------------------ | ------------------------------------------------------------ | ------------------------------------------------------------ |
| [`tools/windows/device-ejection-history.py`](tools/windows/device-ejection-history.py) | **设备弹出失败日志查看器**<br />查看 Windows 记录的进程、设备或文件系统，排查 U 盘无法安全弹出的原因。 | **仅 Windows**；<br />**需要提权**                           |
| [`tools/windows/service-restarter.py`](tools/windows/service-restarter.py) | **仅 Windows**，**系统服务强制重启工具**：<br />支持等待/不等待两种模式；内置 `Windows Audio` 预设，**可用于临时修复 RDP 远程桌面会话中，无法重定向被控方电脑声音的问题** | **仅 Windows**<br />**需要提权**                             |
| [`tools/others/power-status-viewer.py`](tools/others/power-status-viewer.py) | **充电器与电池信息查看器**：<br />**macOS 中，还能查看当前电脑的充电功率**。<br />macOS 使用 `ioreg`，Windows 使用 PowerShell CIM/WMI，Linux 使用 `/sys/class/power_supply`。部分字段可能因固件/驱动限制不可用。（**本脚本仅在 macOS 中有最佳体验**） | **macOS 中体验最佳**，也支持其他系统（数据不全）             |
| [`tools/others/window-inspector.py`](tools/others/window-inspector.py) | **(GUI) 窗口信息查看器**：拖动圆饼或查看前台窗口即可找出弹窗广告所属的进程。<br />**可查看窗口和所在进程相关信息**。可在屏幕上标出窗口位置、查看控件，或强制结束无响应窗口的进程。<br />**Windows** 中，支持对目标窗口进行**置顶**、改变**透明度**、设置为**穿透模式**（描图使用）、或解除灰色按钮（仅限 Win32 原生界面） | **Windows/macOS**；<br />**Python 库**：`PySide6`、`psutil`。macOS 另需 PyObjC Cocoa、Quartz、ApplicationServices；操作窗口和读取控件需辅助功能权限。<br />**仅 Windows 下需要提权** |
| [`tools/others/system-event-viewer.py`](tools/others/system-event-viewer.py) | **(GUI) 系统日志/事件查看器**：<br />（支持全平台）集中查看电源、登录、故障、系统活动，包括设备/网络变化、更新和资源/服务问题，含 SSH 和 Windows RDP/SMB 的连接和验证记录，和外设设备弹出受阻的相关记录。 | **macOS / Windows / 使用 systemd 的 Linux**；<br />**Python 库**：`PySide6` |
| [`tools/others/disk-smart-info-viewer.py`](tools/others/disk-smart-info-viewer.py) | 基于 smartmontools 的**磁盘健康信息查看器**：<br />列出 SMART 磁盘并显示详细属性（写入量、通电时间、剩余寿命等） | `smartmontools`；<br />**需要提权**                          |
| [`tools/macos/rdp-clipboard-image-repair.py`](tools/macos/rdp-clipboard-image-repair.py) | **仅 macOS**，**剪贴板图像修复工具**：<br />修复在 macOS 中通过 Windows App (RDP) 远程控制 Windows 设备时，从 Windows 复制到剪贴板后，无法在 macOS 中正常粘贴的图片。可将剪贴板中伪装成 png 的 tiff 图片恢复成有效的 PNG 剪贴板数据。<br /> 加 `--force` 参数时无需确认，直接恢复。 | **仅 macOS**；<br />系统内置 `osascript` 和 AppKit           |

### 效率工具

| 脚本                                                         | 描述                                                         | 依赖；                                                       |
| ------------------------------------------------------------ | ------------------------------------------------------------ | ------------------------------------------------------------ |
| [`tools/others/screen-mask.py`](tools/others/screen-mask.py) | **(GUI) 屏幕遮挡块**可用置顶色块遮挡字幕，也可用中空边框框住正在阅读的段落。 | **Windows / macOS / Linux图形** <br />**Python 库**：`PySide6`，macOS 中另需 `pyobjc-framework-Cocoa`。 |

### 软件启动

| 脚本                        | 描述                                                         | 依赖         |
| --------------------------- | ------------------------------------------------------------ | ------------ |
| [`tools/macos/run-pdf2zh.sh`](tools/macos/run-pdf2zh.sh) | 仅 macOS，**启动 pdf2zh-next**（[PDFMathTranslate-next](https://github.com/PDFMathTranslate-next/PDFMathTranslate-next)） | **仅 macOS** |

### 预设命令

| 脚本 | 描述 | 依赖 |
|------|------|------|
| [`tools/others/command-runner.py`](tools/others/command-runner.py) | **预设命令快捷执行工具**：<br />选择自己的配置文件，再通过菜单选择并执行保存的命令或脚本；[配置样例](tools/others/run-commands-schema-sample.yaml) 提供详细说明。 | **Python 库**：`PyYAML`；<br />预设命令所需的程序或解释器 |

### 科研工具

| 脚本 | 描述 | 依赖 |
|------|------|------|
| [`tools/research/matrix-viewer.py`](tools/research/matrix-viewer.py) | **(GUI) 一款非常强大的矩阵与信号查看器**：<br />一款非常好用的科研用矩阵查看与分析工具。<br />支持查看一维、二维矩阵、点云、三维模型（`npy/npz/mat/csv/txt/xls/xlsx/ply/stp/msh` 格式），可将数值表按 XYZ、XYZ 加灰度或 XYZ 加 RGB 点云打开；对于二维矩阵，支持二维、三维、切片一维视图、切片一维导数视图。支持读写带色或无色的 PLY 点云和网格、查看 STEP 几何模型和 Gmsh 网格，也可将图片文件当成二维矩阵打开，并切换显示各通道。支持按照定义域和值域裁剪矩阵，或同时打开多个矩阵后相互比较。支持打开复数矩阵，可以查看其幅值和相位。支持傅里叶变换/拉普拉斯变换，支持将值转换为分贝。支持保存矩阵、切片和图片，导出图片时可选择位深和浮点输入范围。 | **Python 库**：`numpy`、`opencv-python`、`Pillow`、`matplotlib`、`PySide6`、`pyqtgraph`、`pyvista`、`pyvistaqt`、`vtk`、`scipy`、`PyYAML`、`h5py`、`openpyxl`、`xlrd`、`gmsh`（仅 STEP 和 MSH 导入需要） |
| [`tools/research/pattern-generator.py`](tools/research/pattern-generator.py) | **条纹图案生成器**：<br />生成可选择左/上边缘、像素中心或右/下边缘采样的正弦条纹，以及标准格雷码序列。<br />非专业人员请勿使用 | **Python 库**：`opencv-python`、`numpy` |

### 测试/辅助脚本

| 脚本 | 描述 | 依赖 |
|------|------|------|
| [`test/link-fixture-generator.py`](test/link-fixture-generator.py) | 在指定目录重建包含有效链接、失效链接和循环链接的测试样例。Windows 样例还包含目录联接和链接类型错误。 | 文件系统须支持软链接和硬链接。Windows 需要 NTFS 和管理员权限。 |
| [`test/print-argv.py`](test/print-argv.py)<br>[`test/print-argv.sh`](test/print-argv.sh)<br>[`test/print-argv.ps1`](test/print-argv.ps1) | **命令行参数打印工具**：<br />可打印出所有传入脚本的 argv 参数，用于判断脚本传入参数是否正确 |  |
