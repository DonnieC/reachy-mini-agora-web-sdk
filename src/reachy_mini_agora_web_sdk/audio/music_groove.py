"""Audio-reactive full-body groove controller for music playback."""

from __future__ import annotations

import math
import os
import random
import time
from typing import Callable

import numpy as np

from reachy_mini_agora_web_sdk.moves import SecondaryFullBodyOffsets


NEUTRAL_GROOVE_OFFSETS: SecondaryFullBodyOffsets = (
    (0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
    (0.0, 0.0),
    0.0,
)

LOW_ENERGY_STYLES = ("float", "lean")
MID_ENERGY_STYLES = ("two_step", "sway")
HIGH_ENERGY_STYLES = ("bounce", "twist", "punch")


def _blend_offsets(
    source: SecondaryFullBodyOffsets,
    target: SecondaryFullBodyOffsets,
    alpha: float,
) -> SecondaryFullBodyOffsets:
    """Linearly blend two secondary full-body offset tuples."""
    alpha = min(1.0, max(0.0, float(alpha)))
    inv = 1.0 - alpha

    source_head, source_antennas, source_body = source
    target_head, target_antennas, target_body = target

    blended_head = tuple(
        float(source_head[i] * inv + target_head[i] * alpha) for i in range(6)
    )
    blended_antennas = (
        float(source_antennas[0] * inv + target_antennas[0] * alpha),
        float(source_antennas[1] * inv + target_antennas[1] * alpha),
    )
    blended_body = float(source_body * inv + target_body * alpha)
    return (blended_head, blended_antennas, blended_body)


class MusicGrooveController:
    """Turn sustained remote audio into varied dance-like head, antenna, and body motion."""

    def __init__(self, set_music_offsets: Callable[[SecondaryFullBodyOffsets], None]) -> None:
        self._apply_offsets = set_music_offsets
        self._enabled = str(os.getenv("AGORA_GROOVE_ENABLED", "true")).strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        self._entry_level = float(str(os.getenv("AGORA_GROOVE_MIN_LEVEL", "0.09")).strip() or "0.09")
        self._entry_hold_s = float(str(os.getenv("AGORA_GROOVE_ENTRY_SECONDS", "1.0")).strip() or "1.0")
        self._release_s = float(str(os.getenv("AGORA_GROOVE_RELEASE_SECONDS", "0.55")).strip() or "0.55")
        self._transition_s = 0.45
        self._last_ts = 0.0
        self._active_audio_s = 0.0
        self._last_hot_ts = 0.0
        self._groove_active = False
        self._phase_origin = time.monotonic()
        self._level_ema = 0.0
        self._energy_ema = 0.0
        self._transient_ema = 0.0
        self._rng = random.Random()
        self._current_style = "float"
        self._style_started_ts = self._phase_origin
        self._next_style_switch_ts = self._phase_origin + 2.2
        self._transition_started_ts = self._phase_origin
        self._transition_from_offsets = NEUTRAL_GROOVE_OFFSETS
        self._last_emitted = NEUTRAL_GROOVE_OFFSETS

    def feed(self, level: float, now: float | None = None) -> None:
        """Update groove offsets from the current normalized audio level."""
        if not self._enabled:
            return

        current_ts = float(now) if now is not None else time.monotonic()
        if self._last_ts <= 0.0:
            self._last_ts = current_ts
        dt = max(1e-3, min(0.1, current_ts - self._last_ts))
        self._last_ts = current_ts

        level = min(max(float(level), 0.0), 1.0)
        previous_level_ema = self._level_ema
        self._level_ema = 0.86 * self._level_ema + 0.14 * level
        instant_energy = level * level
        self._energy_ema = 0.80 * self._energy_ema + 0.20 * instant_energy
        transient = max(0.0, level - previous_level_ema)
        self._transient_ema = 0.72 * self._transient_ema + 0.28 * transient

        hot = level >= self._entry_level
        if hot:
            self._last_hot_ts = current_ts
            self._active_audio_s = min(self._entry_hold_s * 2.0, self._active_audio_s + dt)
        else:
            self._active_audio_s = max(0.0, self._active_audio_s - dt * 1.4)

        should_activate = self._active_audio_s >= self._entry_hold_s and self._level_ema >= self._entry_level
        should_release = (current_ts - self._last_hot_ts) > self._release_s

        if should_activate and not self._groove_active:
            self._groove_active = True
            self._phase_origin = current_ts
            self._start_new_style(current_ts, level=level, force=True)

        if self._groove_active and should_release:
            self._groove_active = False

        if not self._groove_active:
            self._emit_if_changed(NEUTRAL_GROOVE_OFFSETS)
            return

        self._maybe_switch_style(current_ts, level=level)
        style_t = max(0.0, current_ts - self._style_started_ts)
        current_offsets = self._build_style_offsets(self._current_style, style_t, level)
        transition_alpha = min(1.0, max(0.0, (current_ts - self._transition_started_ts) / self._transition_s))

        if transition_alpha < 1.0:
            offsets = _blend_offsets(self._transition_from_offsets, current_offsets, transition_alpha)
        else:
            offsets = current_offsets

        self._emit_if_changed(offsets)

    def reset(self) -> None:
        """Return groove state to neutral immediately."""
        now = time.monotonic()
        self._last_ts = 0.0
        self._active_audio_s = 0.0
        self._last_hot_ts = 0.0
        self._groove_active = False
        self._phase_origin = now
        self._level_ema = 0.0
        self._energy_ema = 0.0
        self._transient_ema = 0.0
        self._current_style = "float"
        self._style_started_ts = now
        self._next_style_switch_ts = now + 2.2
        self._transition_started_ts = now
        self._transition_from_offsets = NEUTRAL_GROOVE_OFFSETS
        self._emit_if_changed(NEUTRAL_GROOVE_OFFSETS)

    def _current_intensity(self) -> float:
        level_component = min(1.0, max(0.0, (self._level_ema - self._entry_level) / 0.24))
        energy_component = min(1.0, max(0.0, (self._energy_ema - self._entry_level * self._entry_level) / 0.12))
        return min(1.0, 0.6 * level_component + 0.4 * energy_component)

    def _current_accent(self, level: float) -> float:
        return min(1.0, 0.55 * self._current_intensity() + 0.25 * level + 0.70 * self._transient_ema)

    def _select_style(self) -> str:
        intensity = self._current_intensity()
        accent = min(1.0, intensity + self._transient_ema * 1.8)
        if accent >= 0.72:
            candidates = HIGH_ENERGY_STYLES
        elif intensity >= 0.35:
            candidates = MID_ENERGY_STYLES + HIGH_ENERGY_STYLES[:2]
        else:
            candidates = LOW_ENERGY_STYLES + MID_ENERGY_STYLES[:1]

        pool = [style for style in candidates if style != self._current_style]
        if not pool:
            pool = list(candidates)
        return self._rng.choice(pool)

    def _start_new_style(self, current_ts: float, level: float, force: bool = False) -> None:
        current_style_t = max(0.0, current_ts - self._style_started_ts)
        self._transition_from_offsets = (
            NEUTRAL_GROOVE_OFFSETS
            if force
            else self._build_style_offsets(self._current_style, current_style_t, level)
        )
        new_style = self._select_style()
        if not force and new_style == self._current_style:
            return
        self._current_style = new_style
        self._style_started_ts = current_ts
        self._transition_started_ts = current_ts
        intensity = self._current_intensity()
        hold_s = 2.6 - 1.2 * intensity + self._rng.uniform(-0.25, 0.35)
        self._next_style_switch_ts = current_ts + max(1.2, hold_s)

    def _maybe_switch_style(self, current_ts: float, level: float) -> None:
        if current_ts < self._next_style_switch_ts:
            return
        self._start_new_style(current_ts, level=level)

    def _build_style_offsets(self, style: str, t: float, level: float) -> SecondaryFullBodyOffsets:
        intensity = self._current_intensity()
        accent = self._current_accent(level)
        beat_hz = 1.25 + 0.65 * intensity + 0.35 * self._transient_ema
        beat = math.sin(2.0 * math.pi * beat_hz * t)
        quarter = math.sin(2.0 * math.pi * (beat_hz * 0.5) * t + 0.2)
        double = math.sin(2.0 * math.pi * (beat_hz * 2.0) * t + 0.55)
        triple = math.sin(2.0 * math.pi * (beat_hz * 3.0) * t + 1.1)
        pulse = max(0.0, math.sin(2.0 * math.pi * beat_hz * t + 0.35)) ** 2
        snap = max(0.0, math.sin(2.0 * math.pi * (beat_hz * 2.0) * t + 0.8)) ** 3

        if style == "float":
            head_offsets = (
                0.0,
                0.0,
                float(0.002 + 0.004 * accent * pulse),
                float(np.deg2rad((2.5 + 2.5 * intensity) * beat)),
                float(np.deg2rad((-1.2 - 1.8 * accent) * pulse)),
                float(np.deg2rad((2.8 + 3.2 * accent) * quarter)),
            )
            antennas = (
                float(np.deg2rad((8.0 + 7.0 * accent) * double + (3.0 + 3.5 * accent) * pulse)),
                float(np.deg2rad((-8.0 - 7.0 * accent) * double + (2.0 + 2.5 * accent) * pulse)),
            )
            body_yaw = float(np.deg2rad((3.0 + 4.0 * accent) * quarter))
            return (head_offsets, antennas, body_yaw)

        if style == "lean":
            head_offsets = (
                0.0,
                0.0,
                float(0.001 + 0.003 * accent * pulse),
                float(np.deg2rad((5.0 + 4.0 * accent) * quarter)),
                float(np.deg2rad((-1.0 - 2.0 * accent) * pulse)),
                float(np.deg2rad((3.0 + 2.5 * intensity) * beat)),
            )
            antennas = (
                float(np.deg2rad((10.0 + 9.0 * accent) * quarter + 3.0 * snap)),
                float(np.deg2rad((-6.0 - 5.0 * accent) * quarter + (5.0 + 4.0 * accent) * pulse)),
            )
            body_yaw = float(np.deg2rad((5.0 + 5.5 * accent) * quarter))
            return (head_offsets, antennas, body_yaw)

        if style == "two_step":
            step = math.copysign(1.0, beat) if abs(beat) > 0.08 else 0.0
            head_offsets = (
                0.0,
                0.0,
                float(0.002 + 0.005 * accent * pulse),
                float(np.deg2rad((3.0 + 2.0 * accent) * step)),
                float(np.deg2rad((-2.0 - 3.5 * accent) * pulse)),
                float(np.deg2rad((4.0 + 3.0 * accent) * step)),
            )
            antennas = (
                float(np.deg2rad((13.0 + 8.0 * accent) * step + (3.0 + 4.0 * accent) * snap)),
                float(np.deg2rad((-13.0 - 8.0 * accent) * step + (2.0 + 3.0 * accent) * pulse)),
            )
            body_yaw = float(np.deg2rad((6.0 + 6.0 * accent) * step))
            return (head_offsets, antennas, body_yaw)

        if style == "sway":
            head_offsets = (
                0.0,
                0.0,
                float(0.001 + 0.004 * accent * pulse),
                float(np.deg2rad((3.5 + 3.0 * accent) * beat)),
                float(np.deg2rad((-1.0 - 2.2 * accent) * pulse)),
                float(np.deg2rad((5.0 + 4.0 * accent) * beat)),
            )
            antennas = (
                float(np.deg2rad((12.0 + 10.0 * accent) * double + (3.0 + 4.0 * accent) * pulse)),
                float(np.deg2rad((-12.0 - 10.0 * accent) * double + (3.0 + 3.0 * accent) * snap)),
            )
            body_yaw = float(np.deg2rad((4.0 + 6.0 * accent) * beat))
            return (head_offsets, antennas, body_yaw)

        if style == "bounce":
            head_offsets = (
                0.0,
                0.0,
                float(0.003 + 0.009 * accent * pulse),
                float(np.deg2rad((2.5 + 2.0 * accent) * beat)),
                float(np.deg2rad((-3.0 - 5.0 * accent) * pulse)),
                float(np.deg2rad((3.0 + 2.5 * accent) * quarter)),
            )
            antennas = (
                float(np.deg2rad((7.0 + 8.0 * accent) * triple + (9.0 + 8.0 * accent) * snap)),
                float(np.deg2rad((-7.0 - 8.0 * accent) * triple + (7.0 + 6.0 * accent) * pulse)),
            )
            body_yaw = float(np.deg2rad((3.0 + 4.5 * accent) * beat))
            return (head_offsets, antennas, body_yaw)

        if style == "twist":
            head_offsets = (
                0.0,
                0.0,
                float(0.002 + 0.006 * accent * pulse),
                float(np.deg2rad((2.0 + 2.0 * accent) * double)),
                float(np.deg2rad((-1.0 - 2.5 * accent) * pulse)),
                float(np.deg2rad((6.0 + 6.0 * accent) * double)),
            )
            antennas = (
                float(np.deg2rad((10.0 + 10.0 * accent) * beat + (6.0 + 5.0 * accent) * snap)),
                float(np.deg2rad((-10.0 - 10.0 * accent) * beat + (5.0 + 4.5 * accent) * pulse)),
            )
            body_yaw = float(np.deg2rad((7.0 + 8.0 * accent) * double))
            return (head_offsets, antennas, body_yaw)

        head_offsets = (
            0.0,
            0.0,
            float(0.002 + 0.008 * accent * pulse),
            float(np.deg2rad((4.0 + 3.5 * accent) * snap)),
            float(np.deg2rad((-1.5 - 3.5 * accent) * pulse)),
            float(np.deg2rad((5.0 + 4.5 * accent) * beat)),
        )
        antennas = (
            float(np.deg2rad((14.0 + 11.0 * accent) * snap + (5.0 + 4.0 * accent) * beat)),
            float(np.deg2rad((-11.0 - 9.0 * accent) * snap + (4.0 + 3.5 * accent) * pulse)),
        )
        body_yaw = float(np.deg2rad((5.0 + 7.0 * accent) * beat))
        return (head_offsets, antennas, body_yaw)

    def _emit_if_changed(self, offsets: SecondaryFullBodyOffsets) -> None:
        if offsets == self._last_emitted:
            return
        self._last_emitted = offsets
        self._apply_offsets(offsets)
