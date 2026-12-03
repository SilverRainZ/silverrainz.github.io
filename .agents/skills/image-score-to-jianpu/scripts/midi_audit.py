#!/usr/bin/env python3
"""Audit MIDI key events, not acoustic envelopes or pedal-extended durations.

MIDI cannot recover written slurs. A tied pitch may be one long key event;
check its expected duration or compare rendered MIDI rather than guessing ties.
Track numbers are zero-based. Pairing is local to each track and channel.
Only note, program and CC channel events are modeled; other performance events
are unsupported. Each channel must belong to a single track. Legal shared-channel
or cross-track note pairing MIDI is outside this auditor's supported subset.
Tempo-only tracks do not own channels; global cross-track tempos are supported.
"""

import argparse
import json
import struct
import sys
from bisect import bisect_right
from fractions import Fraction
from pathlib import Path

import mido


def audit(path, track=None):
    midi = mido.MidiFile(path)
    if midi.type not in (0, 1):
        raise ValueError(f"unsupported MIDI type {midi.type}; expected type 0 or 1")
    tpb = midi.ticks_per_beat
    if tpb <= 0 or tpb & 0x8000:
        raise ValueError("SMPTE time division is unsupported (positive PPQN required)")
    if track is not None and not 0 <= track < len(midi.tracks):
        raise ValueError(f"track {track} out of range (zero-based)")

    # Validate the whole file, even when only one track is selected.
    owners = {}
    for number, messages in enumerate(midi.tracks):
        for message in messages:
            if message.is_meta:
                continue
            if message.type not in ("note_on", "note_off", "program_change", "control_change"):
                raise ValueError(
                    f"track {number}: unsupported performance event {message.type}"
                )
            owner = owners.setdefault(message.channel, number)
            if owner != number:
                raise ValueError(
                    f"unsupported shared-channel/cross-track MIDI: channel {message.channel} "
                    f"belongs to tracks {owner} and {number}; legal MIDI, but this auditor "
                    "requires each channel to belong to one track and pairs notes within it"
                )

    notes, key_events, programs, controls, tempos = [], [], [], [], []
    channel_events = []
    for number, messages in enumerate(midi.tracks):
        tick = 0
        active = {}
        for message in messages:
            if not isinstance(message.time, int) or message.time < 0:
                raise ValueError(f"track {number}: invalid delta ticks {message.time}")
            tick += message.time
            base = {"track": number, "ticks": tick}
            selected = track is None or number == track
            if message.type == "set_tempo":
                if not 0 < message.tempo <= 0xFFFFFF:
                    raise ValueError(f"track {number}: invalid tempo {message.tempo}")
                tempos.append({**base, "tempo": message.tempo})
            elif message.type in ("note_on", "note_off"):
                key = (message.channel, message.note)
                on = message.type == "note_on" and message.velocity != 0
                event = {
                    **base, "type": message.type, "action": "on" if on else "off",
                    "channel": message.channel, "pitch": message.note,
                    "velocity": message.velocity,
                }
                if selected:
                    key_events.append(event)
                    channel_events.append({
                        **base, "channel": message.channel,
                        "type": "on" if on else "off", "pitch": message.note,
                    })
                if on:
                    if key in active:
                        raise ValueError(
                            f"track {number}, tick {tick}: overlapping unpaired note_on {key}"
                        )
                    active[key] = event
                else:
                    if key not in active:
                        raise ValueError(
                            f"track {number}, tick {tick}: orphan note_off {key}"
                        )
                    start = active.pop(key)
                    if selected:
                        notes.append({
                            "track": number, "channel": message.channel,
                            "pitch": message.note, "velocity": start["velocity"],
                            "off_velocity": message.velocity,
                            "start_ticks": start["ticks"], "end_ticks": tick,
                        })
            elif message.type == "program_change" and selected:
                programs.append({**base, "channel": message.channel,
                                 "program": message.program})
                channel_events.append({**programs[-1], "type": "program_change"})
            elif message.type == "control_change" and selected:
                controls.append({**base, "channel": message.channel,
                                 "control": message.control, "value": message.value})
                channel_events.append({**controls[-1], "type": "control_change"})
            elif message.type == "end_of_track" and active:
                raise ValueError(f"track {number}: unclosed notes at EOT: {sorted(active)}")
        if active:
            raise ValueError(f"track {number}: unclosed notes at track end: {sorted(active)}")

    # A tempo track affects every musical track, including an explicitly selected one.
    tempo_by_tick = {}
    for event in tempos:
        tick, tempo = event["ticks"], event["tempo"]
        if tick in tempo_by_tick and tempo_by_tick[tick] != tempo:
            raise ValueError(f"conflicting simultaneous global tempos at tick {tick}")
        tempo_by_tick[tick] = tempo
    tempo_by_tick.setdefault(0, 500000)
    ticks, elapsed, speeds = [], [], []
    seconds = Fraction(0)
    previous_tick, previous_tempo = 0, 500000
    for tick, tempo in sorted(tempo_by_tick.items()):
        seconds += Fraction((tick - previous_tick) * previous_tempo, tpb * 1000000)
        if not speeds or tempo != speeds[-1]:
            ticks.append(tick)
            elapsed.append(seconds)
            speeds.append(tempo)
        previous_tick, previous_tempo = tick, tempo

    def seconds_at(tick):
        index = bisect_right(ticks, tick) - 1
        return elapsed[index] + Fraction((tick - ticks[index]) * speeds[index], tpb * 1000000)

    def timing(event, prefix=""):
        tick = event[prefix + "ticks"]
        event[prefix + "quarterbeats"] = str(Fraction(tick, tpb))
        exact = seconds_at(tick)
        event[prefix + "seconds"] = float(exact)
        event[prefix + "seconds_exact"] = str(exact)

    for event in key_events + programs + controls + tempos + channel_events:
        timing(event)
    for note in notes:
        timing(note, "start_")
        timing(note, "end_")
        note["duration_quarterbeats"] = str(
            Fraction(note["end_ticks"] - note["start_ticks"], tpb)
        )
        note["duration_seconds"] = float(
            seconds_at(note["end_ticks"]) - seconds_at(note["start_ticks"])
        )
    tempo_map = [{"ticks": tick, "tempo": tempo} for tick, tempo in zip(ticks, speeds)]
    for event in tempo_map:
        timing(event)
    return {
        "file": str(path), "type": midi.type, "ticks_per_beat": tpb,
        "track_count": len(midi.tracks), "selected_track": track,
        "meaning": "Raw MIDI key events, not acoustic envelopes or pedal-extended sounding durations. MIDI does not reconstruct written slurs or infer ties.",
        "notes": sorted(notes, key=lambda n: (n["track"], n["start_ticks"], n["channel"], n["pitch"])),
        "key_events": key_events, "programs": programs, "controls": controls,
        "channel_events": channel_events,
        "tempo_events": tempos, "tempo_map": tempo_map,
    }


def compare(a, b, notes_only=False):
    """Compare normalized timings exactly, retaining track identity."""
    fields = ["track", "channel", "pitch", "start_quarterbeats", "end_quarterbeats",
              "start_seconds_exact", "end_seconds_exact"]
    def rows(report, name, keys):
        # Fraction sorting is numeric; it also canonicalizes fraction spellings.
        values = [tuple(Fraction(row[key]) if key.endswith(("quarterbeats", "exact"))
                        else row.get(key) for key in keys) for row in report[name]]
        return values if name in ("programs", "controls", "channel_events") else sorted(values)

    categories = {
        "notes": ("notes", fields),
        "tempo": ("tempo_map", ["quarterbeats", "tempo"]),
    }
    if not notes_only:
        categories.update({
            "program": ("programs", ["track", "channel", "quarterbeats", "program"]),
            "cc": ("controls", ["track", "channel", "quarterbeats", "control", "value"]),
            "channel_events": ("channel_events", ["track", "channel", "quarterbeats",
                                                  "type", "pitch", "program", "control", "value"]),
        })
    differences = [name for name, (source, keys) in categories.items()
                   if rows(a, source, keys) != rows(b, source, keys)]
    if not notes_only:
        velocity_fields = fields + ["velocity", "off_velocity"]
        velocities_a = [row[-2:] for row in rows(a, "notes", velocity_fields)]
        velocities_b = [row[-2:] for row in rows(b, "notes", velocity_fields)]
        if velocities_a != velocities_b:
            differences.append("velocity")
    return {"equal": not differences, "notes_only": notes_only, "differences": differences}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    report_parser = subparsers.add_parser("report")
    report_parser.add_argument("file", type=Path)
    compare_parser = subparsers.add_parser("compare")
    compare_parser.add_argument("file_a", type=Path)
    compare_parser.add_argument("file_b", type=Path)
    compare_parser.add_argument("--notes-only", action="store_true")
    for subparser in (report_parser, compare_parser):
        subparser.add_argument("--track", type=int, help="zero-based track index (default: all)")
    args = parser.parse_args(argv)
    try:
        if args.command == "report":
            result = audit(args.file, args.track)
            status = 0
        else:
            result = compare(audit(args.file_a, args.track), audit(args.file_b, args.track),
                             args.notes_only)
            status = 0 if result["equal"] else 1
    except (OSError, ValueError, EOFError, TypeError, struct.error) as error:
        result = {"error": str(error) or type(error).__name__}
        status = 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return status


if __name__ == "__main__":
    sys.exit(main())
