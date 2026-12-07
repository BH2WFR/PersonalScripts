"""Semantic UI colors shared by native and Qt frontends."""

from typing import Literal

type TextColor = Literal["red", "brown", "blue", "cyan", "green", "magenta", "orange", "gray"]
type ButtonColor = Literal["blue", "red", "green", "orange", "yellow", "magenta"]
type ButtonTone = Literal["dark", "light"]
type _ThemeFills = tuple[tuple[str, str, str], tuple[str, str, str]]

_TEXT: dict[TextColor, tuple[str, str]] = {
    "red": ("#bc1431", "#ff8296"), "brown": ("#80471c", "#e4aa73"),
    "blue": ("#075bbc", "#73b6ff"), "cyan": ("#006a75", "#4edbe5"),
    "green": ("#087039", "#69dd92"), "magenta": ("#a11485", "#fa82df"),
    "orange": ("#a04700", "#ffab58"), "gray": ("#565e67", "#b9c1cb"),
}

# Each tone has normal, hover and pressed fills for light and dark windows.
_DARK_BUTTON: dict[ButtonColor, _ThemeFills] = {
    "blue": (("#116fc3", "#1985de", "#093c70"), ("#2277c9", "#318ce6", "#123f70")),
    "red": (("#c52f45", "#e24958", "#7d172a"), ("#ce3b50", "#ec5263", "#811f32")),
    "green": (("#137c48", "#169357", "#104d2e"), ("#208353", "#299962", "#145435")),
    "orange": (("#bd5307", "#d96c0f", "#793406"), ("#bf550b", "#dd6a10", "#803909")),
    "yellow": (("#806800", "#917500", "#544400"), ("#846a00", "#937700", "#584700")),
    "magenta": (("#b52e96", "#d547b2", "#72195e"), ("#be39a0", "#de50be", "#7c2068")),
}

_LIGHT_BUTTON: dict[ButtonColor, _ThemeFills] = {
    "blue": (("#a9d3ff", "#c4e3ff", "#79b5f0"), ("#92bde8", "#add3fa", "#70a3d7")),
    "red": (("#ffb3bd", "#ffccd2", "#ef8c9c"), ("#eaa1ad", "#f8b9c3", "#d58090")),
    "green": (("#a1e3bc", "#bff0d2", "#76c99a"), ("#90cda9", "#a9e0be", "#71b68d")),
    "orange": (("#ffc392", "#ffd7b3", "#eda365"), ("#e9b083", "#f6c79e", "#d29464")),
    "yellow": (("#f7d653", "#ffe78a", "#dfb937"), ("#e6c64d", "#f7dc75", "#c9a737")),
    "magenta": (("#efb3e5", "#f7cef0", "#db8bce"), ("#d6a0cc", "#e9b9df", "#c283b7")),
}

TEXT_COLORS: tuple[TextColor, ...] = tuple(_TEXT)
BUTTON_COLORS: tuple[ButtonColor, ...] = tuple(_DARK_BUTTON)


def windows_apps_use_dark_theme() -> bool:
    """Read the current Windows user's app appearance; Windows defaults to light."""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return value == 0
    except OSError:
        return False


def text_hex(color: TextColor, *, dark: bool) -> str:
    """Return a foreground for the specified light or dark surface."""
    return _TEXT[color][dark]


def button_fills(color: ButtonColor, *, dark: bool, tone: ButtonTone = "dark") -> tuple[str, str, str]:
    """Return normal, hover and pressed fills for the button tone and window theme."""
    palette = _LIGHT_BUTTON if tone == "light" else _DARK_BUTTON
    return palette[color][dark]
