"""Channel editing and visibility rules for one viewer, independent of Qt."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from .data_model import Crop, ImageMember, Limits, Selection
from .workspace import (CHANNEL_COLORS, COLORS, ChannelChoice, MatrixEntry, PlotPresentation,
                        Setting, active_channel, channel_choices, family)


@dataclass(frozen=True)
class ChannelEdits:
    """Snapshot of an editor draft; missing selection or limits retain the last applied value."""

    settings: dict[str, Setting]
    crop: Crop
    selection: Selection | None
    limits: Limits | None


@dataclass(frozen=True)
class ClosedSources:
    """Tell the window whether to refresh, activate a neighbor or clear its views."""

    changed: bool
    replacement: MatrixEntry | None = None


@dataclass
class ChannelSession:
    """Keep editing focus independent of plotted channels and highlighted tree rows."""

    entries: list[MatrixEntry] = field(default_factory=list)
    active_uid: int | None = None
    reference_uid: int | None = None
    multiple: bool = False
    presentation_uid: int | None = None
    overlay_presentation: PlotPresentation | None = None
    _last_uid: int = field(init=False, default=0, repr=False)

    def __post_init__(self) -> None:
        self._last_uid = max((entry.uid for entry in self.entries), default=0)

    def new_uid(self) -> int:
        """Allocate a channel ID that cannot collide with a pending worker's old ID."""
        self._last_uid += 1
        return self._last_uid

    def import_snapshot(self, members: Sequence[MatrixEntry]) -> None:
        """Initialize an independent session with the source window's existing channel IDs."""
        if self.entries or self._last_uid:
            raise ValueError("A channel snapshot requires a new session.")
        self.entries.extend(members)
        self._last_uid = max((entry.uid for entry in members), default=0)

    def expand_channels(self, entry: MatrixEntry) -> None:
        """Create lightweight channel states; hidden images are decoded only on use."""
        group = entry.matrix_uid or entry.uid
        entry.matrix_uid = group
        existing = {active_channel(item) for item in self.entries if (item.matrix_uid or item.uid) == group}
        for choice in channel_choices(entry):
            if choice in existing:
                continue
            uid = self.new_uid()
            color = self.default_color(uid, choice.image_key)
            clone = replace(entry, uid=uid, matrix_uid=group, visible=False, frame=None,
                            selection=replace(entry.selection, component=choice.component, channel=choice.channel),
                            color=color, settings=entry.settings.copy(), manual_ranges=entry.manual_ranges.copy(),
                            image_key=choice.image_key)
            self.entries.append(clone)

    @staticmethod
    def default_color(uid: int, image_key: str | None = None) -> str:
        """Choose an image component color or cycle through the overlay palette."""
        fallback = COLORS[(uid - 1) % len(COLORS)]
        return CHANNEL_COLORS.get(ImageMember(image_key), fallback) if image_key is not None else fallback

    def _reconcile_channels(self, entry: MatrixEntry) -> None:
        """Rebuild a numeric source's channel choices after axis/mode changes."""
        group = entry.matrix_uid or entry.uid
        members = self.groups()[group]
        selection = entry.selection
        count = entry.document.array.shape[selection.channel_axis] if selection.channel_axis is not None else 1
        kept: dict[ChannelChoice, MatrixEntry] = {active_channel(entry): entry}
        removed: set[int] = set()
        for member in members:
            if member is entry:
                continue
            member.selection = replace(selection, component=member.selection.component,
                                       channel=min(max(member.selection.channel, 0), count - 1),
                                       db_floor=member.selection.db_floor)
            choice = active_channel(member)
            if choice in kept:
                kept[choice].visible |= member.visible
                removed.add(member.uid)
                continue
            kept[choice] = member
            member.frame = None
            member.revision += 1
            member.crop = entry.crop
            member.settings.update((key, value) for key, value in entry.settings.items() if key.startswith("crop_"))
        self.entries[:] = [member for member in self.entries if member.uid not in removed]
        if self.reference_uid in removed:
            self.reference_uid = entry.uid
        self.expand_channels(entry)

    def switch_presentation(self, target: MatrixEntry | None, live: PlotPresentation,
                            default: PlotPresentation) -> PlotPresentation:
        """Store the outgoing slice and plot style, then return the incoming view settings."""
        if self.presentation_uid is None:
            self.overlay_presentation = live
        elif (previous := self.entry(self.presentation_uid)) is not None:
            previous.presentation = live
        self.presentation_uid = target.uid if target is not None else None
        if target is None:
            return self.overlay_presentation or default
        return target.presentation or default

    def entry(self, uid: int | None = None) -> MatrixEntry | None:
        """Resolve an explicit channel or the editing target."""
        wanted = self.active_uid if uid is None else uid
        return next((entry for entry in self.entries if entry.uid == wanted), None)

    def groups(self) -> dict[int, list[MatrixEntry]]:
        """Group channels by source in their display order."""
        groups: dict[int, list[MatrixEntry]] = {}
        for entry in self.entries:
            groups.setdefault(entry.matrix_uid or entry.uid, []).append(entry)
        return groups

    def clear(self) -> None:
        """Drop source-owned state while keeping the selected display mode and overlay style."""
        self.entries.clear()
        # The widgets still show the outgoing presentation until the next render.
        self.active_uid = self.reference_uid = None

    def close_sources(self, group_ids: set[int]) -> ClosedSources:
        """Close whole sources and choose the next editing channel in display order."""
        remaining = [entry for entry in self.entries if (entry.matrix_uid or entry.uid) not in group_ids]
        if len(remaining) == len(self.entries):
            return ClosedSources(False)
        if not remaining:
            self.clear()
            return ClosedSources(True)
        active = self.entry()
        index = self.entries.index(active) if active is not None else 0
        next_index = sum((entry.matrix_uid or entry.uid) not in group_ids for entry in self.entries[:index])
        self.entries[:] = remaining
        first_visible = next((entry for entry in remaining if entry.visible), None)
        if self.reference_uid is None or self.entry(self.reference_uid) is None:
            self.reference_uid = (first_visible or remaining[0]).uid
        if active in remaining:
            return ClosedSources(True)
        self.active_uid = None
        replacement = first_visible or remaining[min(next_index, len(remaining) - 1)]
        if not self.multiple:
            replacement.visible = True
        return ClosedSources(True, replacement)

    def activate(self, target: MatrixEntry, *, edits: ChannelEdits | None = None,
                 invalidate_previous: bool = False, exclusive: bool = False) -> MatrixEntry:
        """Commit the outgoing draft and select the incoming channel in one transition."""
        previous = self.entry()
        if previous is not None:
            if edits is not None and self.save(previous, edits) and target not in self.entries:
                # A changed channel axis may have merged the clicked row into a surviving sibling.
                target = next((item for item in self.entries if item.matrix_uid == previous.matrix_uid
                               and active_channel(item) == active_channel(target)), previous)
            if invalidate_previous:
                previous.frame = None
                previous.revision += 1
        if exclusive:
            self.show_only(target)
        self.active_uid = target.uid
        return target

    def save(self, entry: MatrixEntry, edits: ChannelEdits) -> bool:
        """Apply valid edits and reconcile sibling channels if the interpretation changed."""
        entry.settings = edits.settings
        entry.crop = edits.crop
        selection = edits.selection
        if selection is None:
            return False
        previous = entry.selection
        entry.selection = selection
        if edits.limits is not None:
            entry.limits = edits.limits
        changed = (entry.document.image_source is None
                   and replace(previous, component=selection.component, channel=selection.channel,
                               db_floor=selection.db_floor) != selection)
        if changed:
            self._reconcile_channels(entry)
        return changed

    def show_only(self, target: MatrixEntry) -> None:
        """Make one channel both the sole plotted source and its alignment reference."""
        for entry in self.entries:
            entry.visible = entry is target
        self.reference_uid = target.uid

    def set_checked(self, entry: MatrixEntry, checked: bool) -> str | None:
        """Validate a checkbox change before including a channel in the rendered set."""
        if checked and not self.multiple:
            self.show_only(entry)
            return None
        problem = self.compatibility_error(entry) if checked else None
        entry.visible = checked and problem is None
        return problem

    def single_target(self) -> MatrixEntry | None:
        """Choose the visible channel to retain when switching back to single mode."""
        active = self.entry()
        return active if active is not None and active.visible else next(
            (entry for entry in self.entries if entry.visible), None)

    def is_overlay(self) -> bool:
        """Select the overlay renderer when visible, edited or reference channels differ."""
        if not self.multiple:
            return False
        visible = (entry.uid for entry in self.entries if entry.visible)
        first = next(visible, None)
        return first is not None and (first != self.active_uid or self.reference_uid not in (None, first)
                                      or next(visible, None) is not None)

    def compatibility_error(self, entry: MatrixEntry) -> str | None:
        """Explain a conflict with the plotted channel family or its coordinate units."""
        other = next((item for item in self.entries if item.visible and item.uid != entry.uid), None)
        if entry.document.is_text and (other is None or other.document.is_text):
            # Raw tables are selected individually; no axes are overlaid.
            return None
        if other is not None and family(other.selection.mode) != family(entry.selection.mode):
            return (f"Cannot overlay {entry.label} ({entry.selection.mode.value}) with "
                    f"{other.label} ({other.selection.mode.value}).\nChange the selected matrix's interpretation or hide conflicting entries. "
                    "Indexed 1D and XY signals are compatible.")
        if other is not None and not self.same_domain(entry, other):
            return (f"Cannot overlay {entry.label} with {other.label}: coordinate domains or units differ. "
                    "Hide the conflicting source/frequency matrices first.")
        return None

    @staticmethod
    def _domain(entry: MatrixEntry) -> tuple[tuple[bool, str | None], ...]:
        selection, document = entry.selection, entry.document
        axes = (selection.y_axis, selection.x_axis) if selection.y_axis is not None else (selection.x_axis,)
        grids = (document.axes[axis] if document.axes and axis is not None else None for axis in axes)
        return tuple((grid.frequency, grid.unit) if grid is not None else (False, None) for grid in grids)

    @classmethod
    def same_domain(cls, first: MatrixEntry, second: MatrixEntry) -> bool:
        """Compare spatial or frequency axes, allowing unspecified source units."""
        a, b = cls._domain(first), cls._domain(second)
        return len(a) == len(b) and all(fa == fb and (ua is None or ub is None or ua == ub)
                                       for (fa, ua), (fb, ub) in zip(a, b, strict=True))
