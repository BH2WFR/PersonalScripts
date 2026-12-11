# macOS privacy permissions

Use `utils.macos_permissions.has_access(MacAccess.…)` for a passive check.
`require_access(access)` requests the native permission and raises
`PermissionError` with the relevant Settings pane if access is unavailable.
Pass `request=False` on refreshes or other paths that must stay passive.
Console tools can use `System.ensure_macos_permissions` to wait for the user.

| Operation | Tools | Permission handling |
| --- | --- | --- |
| Inspect or control another app's windows | Window Inspector and shared window picker | Use `ACCESSIBILITY` for AX. Window discovery can fall back to WindowServer. |
| Send keyboard or mouse events | Auto Typer, Screen Keyboard, Keyboard Hook Viewer API | Use `POST_EVENTS` for Quartz event posting (Accessibility in Settings). |
| Observe global input | Keyboard Hook Viewer, Document Screenshot hotkeys | Use `INPUT_MONITORING` for listening. Document Screenshot also needs Accessibility to intercept its selection hotkeys and turn pages. |
| Capture screen pixels | Document Screenshot | Use `SCREEN_RECORDING` and verify the screenshot backend through its direct-capture probe. |
| Capture microphone input | Audio Recorder | Declare the microphone usage key, then call `request_microphone(context, finished)` on the Qt thread. The callback receives `None` on grant or an error message. The window owns the pending action and invalidates it on a source change or close. |
| Capture system audio | Audio Recorder's Swift helper | ScreenCaptureKit handles consent in the capturing process when a test or recording starts. |
| Send Apple events | GUI launcher to Terminal, Window Inspector to Finder | The Apple event triggers target-specific Automation consent. Pass the completed `osascript` result and target name to `check_automation_result` for denial reporting. |

Protected files such as Safari data in Privacy Cleaner may require Full Disk
Access. The user grants it in System Settings. File access errors also depend
on normal filesystem permissions.

## Usage descriptions for Python entries

Call `utils.macos_permissions.ensure_usage_descriptions(__file__, name=..., bundle_id=..., descriptions=...)`
in a macOS Python entry after handling help and before starting Qt or requesting
access. Use a plain filename for the app name and supply the usage keys needed by
this process, such as `NSMicrophoneUsageDescription` for microphone capture.

If the main bundle already declares the keys, execution continues in place.
Otherwise the helper restarts the entry with the same Python environment and
arguments. It links the interpreter into a tool-specific bundle under the
user's `~/Library/Caches/PersonalScripts/` directory, leaving the installed
interpreter intact. Concurrent launches can reuse the completed bundle.

A helper process that requests its own protected resource needs its own usage
declaration where required by macOS.
