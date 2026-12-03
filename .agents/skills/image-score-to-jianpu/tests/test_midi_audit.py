import contextlib
import importlib.util
import io
import json
import subprocess
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

import mido

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "midi_audit.py"
SPEC = importlib.util.spec_from_file_location("midi_audit", SCRIPT)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def on(pitch=60, time=0, velocity=80, channel=0):
    return mido.Message("note_on", note=pitch, time=time, velocity=velocity, channel=channel)


def off(pitch=60, time=480, velocity=0, channel=0):
    return mido.Message("note_off", note=pitch, time=time, velocity=velocity, channel=channel)


def tempo(value=500000, time=0):
    return mido.MetaMessage("set_tempo", tempo=value, time=time)


class MidiAuditTests(unittest.TestCase):
    def setUp(self):
        cache = Path.home() / ".cache" / "agents" / "midi-audit-tests"
        cache.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=cache)
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.counter = 0

    def midi(self, tracks=None, tpb=480, type=1):
        self.counter += 1
        path = self.directory / f"{self.counter}.mid"
        midi = mido.MidiFile(type=type, ticks_per_beat=tpb)
        for events in tracks if tracks is not None else [[on(), off()]]:
            midi.tracks.append(mido.MidiTrack(events))
        midi.save(path)
        return path

    def cli(self, *arguments):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = audit.main([str(argument) for argument in arguments])
        return status, json.loads(output.getvalue())

    def test_report_velocity_zero_is_raw_off(self):
        path = self.midi([[on(), on(time=480, velocity=0)]])
        status, report = self.cli("report", path)
        self.assertEqual(status, 0)
        note = report["notes"][0]
        self.assertEqual((note["start_ticks"], note["end_ticks"]), (0, 480))
        self.assertEqual(note["duration_seconds"], 0.5)
        self.assertEqual(note["duration_quarterbeats"], "1")
        self.assertEqual(report["key_events"][1]["type"], "note_on")
        self.assertEqual(report["key_events"][1]["action"], "off")
        self.assertIn("not acoustic", report["meaning"])

    def test_tie_is_one_long_event_not_guessed_or_split(self):
        tied = self.midi([[on(), off(time=960)]])
        repeated = self.midi([[on(), off(), on(), off()]])
        report = audit.audit(tied)
        self.assertEqual(len(report["notes"]), 1)
        self.assertEqual(report["notes"][0]["duration_quarterbeats"], "2")
        self.assertEqual(report["notes"][0]["duration_seconds"], 1)
        self.assertEqual(self.cli("compare", tied, repeated, "--notes-only")[0], 1)

    def test_adjacent_different_pitches_are_not_overlap(self):
        adjacent = self.midi([[on(), off(), on(62), off(62)]])
        overlap = self.midi([[on(), on(62, time=240), off(time=240), off(62)]])
        notes = audit.audit(adjacent)["notes"]
        self.assertEqual(notes[0]["end_ticks"], notes[1]["start_ticks"])
        notes = audit.audit(overlap)["notes"]
        self.assertGreater(notes[0]["end_ticks"], notes[1]["start_ticks"])
        self.assertEqual(self.cli("compare", adjacent, overlap, "--notes-only")[0], 1)

    def test_program_velocity_and_cc_are_separate_differences(self):
        def events(program, velocity, control):
            return [[mido.Message("program_change", program=program),
                     mido.Message("control_change", control=64, value=control),
                     on(velocity=velocity), off()]]
        original = self.midi(events(1, 80, 0))
        for program, velocity, control, expected in [(2, 80, 0, "program"),
                                                    (1, 90, 0, "velocity"),
                                                    (1, 80, 127, "cc")]:
            with self.subTest(expected=expected):
                changed = self.midi(events(program, velocity, control))
                status, result = self.cli("compare", original, changed)
                self.assertEqual(status, 1)
                self.assertEqual(result["differences"],
                                 [expected] if expected == "velocity"
                                 else [expected, "channel_events"])
                self.assertEqual(self.cli("compare", original, changed, "--notes-only")[0], 0)
        report = audit.audit(original)
        self.assertEqual(report["programs"][0]["program"], 1)
        self.assertEqual(report["controls"][0]["control"], 64)

    def test_off_velocity_and_channel_are_audited(self):
        original = self.midi([[on(), off()]])
        changed = self.midi([[on(), off(velocity=30)]])
        self.assertEqual(self.cli("compare", original, changed)[1]["differences"], ["velocity"])
        self.assertEqual(self.cli("compare", original, changed, "--notes-only")[0], 0)
        channel = self.midi([[on(channel=1), off(channel=1)]])
        self.assertEqual(self.cli("compare", original, channel)[1]["differences"],
                         ["notes", "channel_events"])
        self.assertEqual(self.cli("compare", original, channel, "--notes-only")[0], 1)

    def test_program_and_cc_keep_time_and_event_order(self):
        path = self.midi([[tempo(1000000),
                           mido.Message("program_change", program=3, time=240),
                           mido.Message("control_change", control=64, value=127, time=240)]])
        report = audit.audit(path)
        self.assertEqual(report["programs"][0]["quarterbeats"], "1/2")
        self.assertEqual(report["programs"][0]["seconds"], 0.5)
        self.assertEqual(report["controls"][0]["seconds"], 1)
        a = self.midi([[mido.Message("program_change", program=1),
                        mido.Message("program_change", program=2)]])
        b = self.midi([[mido.Message("program_change", program=2),
                        mido.Message("program_change", program=1)]])
        self.assertEqual(self.cli("compare", a, b)[1]["differences"],
                         ["program", "channel_events"])

    def test_cross_track_tempo_map_and_exact_seconds(self):
        path = self.midi([[tempo(), tempo(1000000, 480)],
                          [on(), off(time=960)]])
        report = audit.audit(path, track=1)
        note = report["notes"][0]
        self.assertEqual(note["end_seconds"], 1.5)
        self.assertEqual(note["end_seconds_exact"], "3/2")
        self.assertEqual(report["tempo_events"][1]["seconds"], 0.5)
        self.assertEqual(report["tempo_events"][1]["track"], 0)
        self.assertEqual(len(report["notes"]), 1)

    def test_tempo_can_be_on_later_track(self):
        path = self.midi([[on(), off(time=960)], [tempo(1000000)]])
        self.assertEqual(audit.audit(path)["notes"][0]["end_seconds"], 2)

    def test_notes_only_does_not_ignore_speed(self):
        a = self.midi([[tempo(), on(), off()]])
        b = self.midi([[tempo(1000000), on(), off()]])
        status, result = self.cli("compare", a, b, "--notes-only")
        self.assertEqual(status, 1)
        self.assertEqual(set(result["differences"]), {"notes", "tempo"})

    def test_tempo_difference_outside_notes_still_matters(self):
        a = self.midi([[on(), off(), tempo(600000, 480)]])
        b = self.midi([[on(), off(), tempo(700000, 480)]])
        self.assertEqual(self.cli("compare", a, b, "--notes-only")[1]["differences"], ["tempo"])

    def test_different_tpb_equivalent_with_fractional_positions(self):
        def events(scale):
            return [[tempo(), tempo(750000, 240 * scale)],
                    [mido.Message("program_change", program=3),
                     mido.Message("control_change", control=7, value=90),
                     on(time=160 * scale), off(time=480 * scale)]]
        a = self.midi(events(1), tpb=480)
        b = self.midi(events(2), tpb=960)
        self.assertEqual(audit.audit(a)["notes"][0]["start_quarterbeats"], "1/3")
        self.assertEqual(self.cli("compare", a, b)[0], 0)
        self.assertEqual(self.cli("compare", a, b, "--notes-only")[0], 0)
        self.assertEqual(Fraction(audit.audit(a)["notes"][0]["end_seconds_exact"]), Fraction(7, 8))

    def test_default_tempo_and_redundant_tempo_are_equivalent(self):
        a = self.midi()
        b = self.midi([[tempo(), on(), tempo(time=240), off(time=240)]])
        self.assertEqual(self.cli("compare", a, b)[0], 0)

    def test_tracks_retained_no_last_track_heuristic(self):
        a = self.midi([[on(), off()], [on(channel=1), off(channel=1)]])
        b = self.midi([[on(62), off(62)], [on(channel=1), off(channel=1)]])
        self.assertEqual([n["track"] for n in audit.audit(a)["notes"]], [0, 1])
        self.assertEqual(self.cli("compare", a, b)[0], 1)
        self.assertEqual(self.cli("compare", a, b, "--track", 1)[0], 0)
        self.assertEqual(self.cli("report", a, "--track", 0)[1]["notes"][0]["track"], 0)
        for number in [-1, 2]:
            self.assertEqual(self.cli("report", a, "--track", number)[0], 2)

    def test_same_pitch_different_channels_are_valid(self):
        path = self.midi([[on(), on(channel=1), off(), off(channel=1, time=0)]])
        self.assertEqual(len(audit.audit(path)["notes"]), 2)

    def test_illegal_note_sequences_exit_two(self):
        cases = [[off()], [on(), on(time=10), off(), off()], [on()],
                 [on(), mido.MetaMessage("end_of_track", time=480)],
                 [on(), off(channel=1)]]
        for events in cases:
            with self.subTest(events=events):
                path = self.midi([events])
                self.assertEqual(self.cli("report", path)[0], 2)
                self.assertEqual(self.cli("compare", path, path)[0], 2)

    def test_invalid_unselected_track_is_not_silently_accepted(self):
        path = self.midi([[on()], [on(), off()]])
        self.assertEqual(self.cli("report", path, "--track", 1)[0], 2)

    def test_type_zero_supported_type_two_rejected(self):
        self.assertEqual(self.cli("report", self.midi(type=0))[0], 0)
        self.assertEqual(self.cli("report", self.midi(type=2))[0], 2)

    def test_smpte_and_zero_division_rejected(self):
        for division in [-6360, 0]:
            with self.subTest(division=division):
                self.assertEqual(self.cli("report", self.midi(tpb=division))[0], 2)

    def test_invalid_tempo_and_conflicting_tempos(self):
        for tracks in [[[tempo(0)]], [[tempo()], [tempo(1000000)]]]:
            self.assertEqual(self.cli("report", self.midi(tracks))[0], 2)

    def test_invalid_delta_ticks(self):
        midi = mido.MidiFile()
        midi.tracks.append(mido.MidiTrack([on(time=-1)]))
        with patch.object(audit.mido, "MidiFile", return_value=midi):
            self.assertEqual(self.cli("report", "unused.mid")[0], 2)

    def test_missing_and_malformed_files(self):
        self.assertEqual(self.cli("report", self.directory / "absent.mid")[0], 2)
        path = self.directory / "bad.mid"
        path.write_bytes(b"not a midi file")
        self.assertEqual(self.cli("report", path)[0], 2)
        path.write_bytes(b"MThd\x00\x00\x00\x06\x00\x01\x00\x01\x01\xe0MTrk\x00\x00\x00\x04\x00\x90\xff\x00")
        self.assertEqual(self.cli("report", path)[0], 2)

    def test_unmodeled_performance_events_rejected_in_all_modes(self):
        valid = self.midi()
        for kind in ["pitchwheel", "aftertouch", "polytouch", "sysex"]:
            with self.subTest(kind=kind):
                path = self.midi([[mido.Message(kind), on(), off()]])
                with self.assertRaisesRegex(ValueError, f"unsupported performance event {kind}"):
                    audit.audit(path)
                for arguments in [("report", path), ("compare", path, valid),
                                  ("compare", valid, path),
                                  ("compare", path, path, "--notes-only")]:
                    status, result = self.cli(*arguments)
                    self.assertEqual(status, 2)
                    self.assertIn(kind, result["error"])

    def test_unmodeled_event_on_unselected_track_is_rejected(self):
        path = self.midi([[mido.Message("pitchwheel")], [on(), off()]])
        self.assertEqual(self.cli("report", path, "--track", 1)[0], 2)
        self.assertEqual(self.cli("compare", path, path, "--track", 1, "--notes-only")[0], 2)

    def test_harmless_meta_text_does_not_affect_channel_events(self):
        a = self.midi()
        b = self.midi([[mido.MetaMessage("text", text="description"), on(),
                        mido.MetaMessage("lyrics", text="word"), off()]])
        self.assertEqual(self.cli("compare", a, b)[0], 0)

    def test_channel_events_record_order_payload_and_normalized_times(self):
        path = self.midi([[mido.Message("program_change", program=3),
                           mido.Message("control_change", control=7, value=90),
                           on(time=240), off(time=240)]])
        events = audit.audit(path)["channel_events"]
        self.assertEqual([event["type"] for event in events],
                         ["program_change", "control_change", "on", "off"])
        self.assertEqual([event["ticks"] for event in events], [0, 0, 240, 480])
        self.assertEqual([event["quarterbeats"] for event in events], ["0", "0", "1/2", "1"])
        self.assertEqual([event["seconds_exact"] for event in events], ["0", "0", "1/4", "1/2"])
        self.assertEqual(events[0]["program"], 3)
        self.assertEqual((events[1]["control"], events[1]["value"]), (7, 90))
        for event in events:
            self.assertEqual((event["track"], event["channel"]), (0, 0))
            self.assertNotIn("velocity", event)
            self.assertNotIn("off_velocity", event)
        self.assertEqual([event["pitch"] for event in events[2:]], [60, 60])

    def test_same_tick_cross_type_order_differs_only_by_channel_events(self):
        program = mido.Message("program_change", program=3)
        cc = mido.Message("control_change", control=64, value=127)
        cases = [([program, on(), off()], [on(), program, off()]),
                 ([cc, on(), off()], [on(), cc, off()]),
                 ([program, cc, on(), off()], [cc, program, on(), off()]),
                 ([on(), off(), program], [on(), program.copy(time=480), off(time=0)]),
                 ([on(), off(), cc], [on(), cc.copy(time=480), off(time=0)])]
        for left, right in cases:
            with self.subTest(left=left, right=right):
                a, b = self.midi([left]), self.midi([right])
                status, result = self.cli("compare", a, b)
                self.assertEqual(status, 1)
                self.assertEqual(result["differences"], ["channel_events"])
                self.assertEqual(self.cli("compare", a, b, "--notes-only")[0], 0)

    def test_same_tick_note_order_is_retained(self):
        a = self.midi([[on(), on(62), off(), off(62, time=0)]])
        b = self.midi([[on(62), on(), off(62), off(time=0)]])
        self.assertEqual(self.cli("compare", a, b)[1]["differences"], ["channel_events"])
        self.assertEqual(self.cli("compare", a, b, "--notes-only")[0], 0)

    def test_velocity_zero_note_on_and_note_off_are_equivalent(self):
        a = self.midi([[on(), off()]])
        b = self.midi([[on(), on(time=480, velocity=0)]])
        self.assertEqual(audit.audit(a)["channel_events"], audit.audit(b)["channel_events"])
        self.assertEqual(self.cli("compare", a, b)[0], 0)
        self.assertEqual(self.cli("compare", a, b, "--notes-only")[0], 0)

    def test_shared_channel_across_tracks_is_an_unsupported_boundary(self):
        cases = [[[on(), off()], [on(), off()]],
                 [[on(), off()], [mido.Message("program_change", program=1)]],
                 [[on(), off()], [mido.Message("control_change", control=64, value=127)]],
                 [[mido.Message("program_change", program=1)],
                  [mido.Message("control_change", control=7, value=80)]],
                 [[on()], [off()]]]
        for tracks in cases:
            with self.subTest(tracks=tracks):
                path = self.midi(tracks)
                with self.assertRaisesRegex(ValueError, "unsupported shared-channel/cross-track"):
                    audit.audit(path)
                for arguments in [("report", path), ("report", path, "--track", 1),
                                  ("compare", path, path),
                                  ("compare", path, path, "--notes-only")]:
                    status, result = self.cli(*arguments)
                    self.assertEqual(status, 2)
                    self.assertIn("legal MIDI", result["error"])

    def test_distinct_channels_with_controls_and_global_tempo_are_supported(self):
        path = self.midi([[tempo(), tempo(1000000, 480)],
                          [mido.Message("program_change", program=1), on(), off(time=960)],
                          [mido.Message("control_change", channel=1, control=7, value=90),
                           on(channel=1), off(channel=1, time=960)]])
        report = audit.audit(path)
        self.assertEqual([note["track"] for note in report["notes"]], [1, 2])
        self.assertEqual([note["end_seconds_exact"] for note in report["notes"]], ["3/2", "3/2"])
        selected = audit.audit(path, track=2)
        self.assertTrue(all(event["track"] == 2 for event in selected["channel_events"]))
        self.assertEqual(self.cli("compare", path, path)[0], 0)

    def test_real_cli_exit_codes(self):
        a = self.midi()
        b = self.midi([[on(62), off(62)]])
        bad = self.midi([[on()]])
        unsupported = self.midi([[mido.Message("pitchwheel"), on(), off()]])
        shared = self.midi([[on(), off()], [on(), off()]])
        for arguments, expected in [(["report", a], 0), (["compare", a, a], 0),
                                    (["compare", a, b], 1),
                                    (["compare", a, b, "--notes-only"], 1),
                                    (["report", bad], 2), (["compare", bad, a], 2),
                                    (["report", unsupported], 2),
                                    (["compare", unsupported, unsupported, "--notes-only"], 2),
                                    (["report", shared], 2),
                                    (["compare", shared, shared, "--notes-only"], 2)]:
            result = subprocess.run([audit.sys.executable, str(SCRIPT), *map(str, arguments)],
                                    capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, expected, result.stderr)
            self.assertIsInstance(json.loads(result.stdout), dict)


if __name__ == "__main__":
    unittest.main()
