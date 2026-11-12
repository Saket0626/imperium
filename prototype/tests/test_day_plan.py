"""Deterministic day proposals. Expectations are written out, not copied from the placer."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.day_plan import DayPlanError, propose_day


UTC = timezone.utc
CHICAGO = ZoneInfo("America/Chicago")
SECRET = "SECRET-TITLE"


def utc(year, month, day, hour, minute=0, second=0, microsecond=0):
    return datetime(year, month, day, hour, minute, second, microsecond, tzinfo=UTC)


def local(year, month, day, hour, minute=0, second=0, fold=0):
    return datetime(year, month, day, hour, minute, second, tzinfo=CHICAGO, fold=fold).astimezone(UTC)


def iso(value):
    stamped = value.astimezone(UTC)
    if stamped.microsecond:
        return stamped.strftime("%Y-%m-%dT%H:%M:%S.") + f"{stamped.microsecond:06d}Z"
    return stamped.strftime("%Y-%m-%dT%H:%M:%SZ")


def hard(identifier, title, start, end):
    return {"id": identifier, "title": title, "start": start, "end": end}


def work(identifier, title, minutes, earliest, deadline, priority=0, state="open"):
    return {
        "id": identifier,
        "title": title,
        "minutes": minutes,
        "earliest": earliest,
        "deadline": deadline,
        "priority": priority,
        "state": state,
    }


def work_ids(result, identifier):
    return [block for block in result["blocks"] if block["id"] == identifier and block["kind"] == "work"]


def placed_minutes(blocks):
    total = 0
    for block in blocks:
        start = datetime.strptime(block["start"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        end = datetime.strptime(block["end"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        total += int((end - start).total_seconds() // 60)
    return total


class DayPlanTests(unittest.TestCase):
    def test_frozen_now_keeps_history_and_the_hundred_minute_remainder(self):
        now = local(2026, 12, 3, 15, 40)
        until = local(2026, 12, 3, 23, 0)
        self.assertEqual(until - now, timedelta(minutes=440))
        deadline = local(2026, 12, 4, 8, 0)
        earliest = local(2026, 12, 3, 12, 0)
        history = [
            hard("breakfast", "Breakfast", local(2026, 12, 3, 7, 40), local(2026, 12, 3, 8, 20)),
            hard("transit-am", "Transit", local(2026, 12, 3, 8, 35), local(2026, 12, 3, 9, 0)),
            hard("class-am", "Morning class", local(2026, 12, 3, 9, 0), local(2026, 12, 3, 9, 50)),
            hard("lunch", "Lunch", local(2026, 12, 3, 12, 0), local(2026, 12, 3, 12, 40)),
            hard("transit-mid", "Transit", local(2026, 12, 3, 13, 50), local(2026, 12, 3, 14, 0)),
            hard("class-pm", "Afternoon class", local(2026, 12, 3, 14, 0), local(2026, 12, 3, 15, 15)),
            hard("transit-now", "Transit", local(2026, 12, 3, 15, 15), now),
            hard("quiet", "Quiet", until, local(2026, 12, 4, 7, 30)),
        ]
        result = propose_day(
            now,
            until,
            history,
            [
                work("m-essay", "Essay", 240, earliest, deadline, priority=10),
                work("z-acct", "Accounting", 300, earliest, deadline, priority=1),
            ],
        )
        fixed = [block for block in result["blocks"] if block["kind"] == "fixed"]
        self.assertEqual(
            [(block["id"], block["start"], block["end"]) for block in fixed],
            [(row["id"], iso(row["start"]), iso(row["end"])) for row in sorted(history, key=lambda row: (row["start"], row["id"]))],
        )
        accounting = work_ids(result, "z-acct")
        essay = work_ids(result, "m-essay")
        self.assertEqual(placed_minutes(accounting), 300)
        self.assertEqual(placed_minutes(essay), 140)
        self.assertEqual(accounting[0]["start"], iso(now))
        self.assertTrue(all(block["start"] >= iso(now) for block in accounting + essay))
        self.assertTrue(all(block["end"] <= iso(until) for block in accounting + essay))
        self.assertEqual(result["unmet"], [{"id": "m-essay", "remaining_minutes": 100, "reason": "capacity"}])
        self.assertEqual(result["hard_conflicts"], [])
        self.assertFalse(result["all_placed"])
        self.assertEqual(result["status"], "proposed")
        self.assertEqual(result["policy"], "earliest-deadline-then-priority")
        self.assertEqual(result["authority"], "proposal-only")
        self.assertEqual(result["optimality"], "not-proven")

    def test_conflicts_keep_both_blocks_and_reserve_their_union(self):
        now = utc(2026, 12, 3, 10)
        until = utc(2026, 12, 3, 14)
        left = hard("zeta", "Left", utc(2026, 12, 3, 10), utc(2026, 12, 3, 12))
        right = hard("alpha", "Right", utc(2026, 12, 3, 11), utc(2026, 12, 3, 13))
        adjacent = hard("tail", "Tail", utc(2026, 12, 3, 13), utc(2026, 12, 3, 13, 30))
        result = propose_day(
            now,
            until,
            [left, right, adjacent],
            [work("job", "Job", 180, now, until, priority=0)],
        )
        self.assertEqual(result["hard_conflicts"], [["alpha", "zeta"]])
        by_id = {block["id"]: block for block in result["blocks"] if block["kind"] == "fixed"}
        self.assertEqual(by_id["zeta"]["start"], iso(left["start"]))
        self.assertEqual(by_id["zeta"]["end"], iso(left["end"]))
        self.assertEqual(by_id["alpha"]["end"], iso(right["end"]))
        self.assertEqual(by_id["tail"]["start"], iso(adjacent["start"]))
        placed = work_ids(result, "job")
        self.assertEqual(placed_minutes(placed), 30)
        self.assertEqual(placed[0]["start"], iso(utc(2026, 12, 3, 13, 30)))
        self.assertEqual(placed[0]["end"], iso(until))
        self.assertEqual(result["unmet"], [{"id": "job", "remaining_minutes": 150, "reason": "capacity"}])
        self.assertFalse(result["all_placed"])

    def test_earliest_and_deadline_change_the_usable_window(self):
        now = utc(2026, 12, 3, 10)
        until = utc(2026, 12, 3, 18)
        wide = propose_day(now, until, [], [work("slides", "Slides", 120, now, utc(2026, 12, 3, 12))])
        self.assertEqual(placed_minutes(work_ids(wide, "slides")), 120)
        self.assertEqual(wide["unmet"], [])
        self.assertTrue(wide["all_placed"])
        sooner = propose_day(now, until, [], [work("slides", "Slides", 120, now, utc(2026, 12, 3, 11))])
        self.assertEqual(placed_minutes(work_ids(sooner, "slides")), 60)
        self.assertEqual(sooner["blocks"][0]["end"], iso(utc(2026, 12, 3, 11)))
        self.assertEqual(sooner["unmet"], [{"id": "slides", "remaining_minutes": 60, "reason": "capacity"}])
        later = propose_day(
            now,
            until,
            [],
            [work("slides", "Slides", 120, utc(2026, 12, 3, 11), utc(2026, 12, 3, 14))],
        )
        self.assertEqual(later["blocks"][0]["start"], iso(utc(2026, 12, 3, 11)))
        self.assertEqual(placed_minutes(work_ids(later, "slides")), 120)
        self.assertEqual(later["unmet"], [])

    def test_same_deadline_uses_smaller_priority_then_id(self):
        now = utc(2026, 12, 3, 10)
        until = utc(2026, 12, 3, 11)
        deadline = utc(2026, 12, 3, 12)
        by_priority = propose_day(
            now,
            until,
            [],
            [
                work("a", "A", 60, now, deadline, priority=5),
                work("b", "B", 60, now, deadline, priority=1),
            ],
        )
        self.assertEqual(placed_minutes(work_ids(by_priority, "b")), 60)
        self.assertEqual(by_priority["unmet"], [{"id": "a", "remaining_minutes": 60, "reason": "capacity"}])
        by_id = propose_day(
            now,
            until,
            [],
            [
                work("b", "B", 60, now, deadline, priority=1),
                work("a", "A", 60, now, deadline, priority=1),
            ],
        )
        self.assertEqual(placed_minutes(work_ids(by_id, "a")), 60)
        self.assertEqual(by_id["unmet"], [{"id": "b", "remaining_minutes": 60, "reason": "capacity"}])

    def test_unknown_blocked_and_complete_do_not_invent_fulfillment(self):
        now = utc(2026, 12, 3, 10)
        until = utc(2026, 12, 3, 10, 30)
        result = propose_day(
            now,
            until,
            [],
            [
                work("done", "Done", 30, now, until, state="complete"),
                work("hold", "Hold", 20, now, utc(2026, 12, 3, 11), state="blocked"),
                work("mystery", "Mystery", None, now, utc(2026, 12, 3, 12), state="open"),
                work("open-task", "Open", 30, now, utc(2026, 12, 3, 13), state="open"),
                work("nodue", "No due", 15, now, None, state="open"),
            ],
        )
        self.assertEqual([block["id"] for block in result["blocks"]], ["open-task"])
        self.assertEqual(placed_minutes(result["blocks"]), 30)
        self.assertEqual(
            result["unmet"],
            [
                {"id": "hold", "remaining_minutes": 20, "reason": "blocked"},
                {"id": "mystery", "remaining_minutes": None, "reason": "unknown-duration"},
                {"id": "nodue", "remaining_minutes": 15, "reason": "unknown-deadline"},
            ],
        )
        self.assertNotIn("done", [row["id"] for row in result["unmet"]])
        self.assertFalse(result["all_placed"])

    def test_dst_boundaries_use_utc_elapsed_minutes(self):
        spring_now = local(2026, 3, 8, 1, 0)
        spring_until = local(2026, 3, 8, 4, 0)
        self.assertEqual(spring_until - spring_now, timedelta(hours=2))
        spring_hard_start = utc(2026, 3, 8, 7, 30)
        spring_hard_end = utc(2026, 3, 8, 8, 30)
        self.assertEqual(spring_hard_end - spring_hard_start, timedelta(hours=1))
        spring = propose_day(
            spring_now,
            spring_until,
            [hard("jump", "Jump", spring_hard_start, spring_hard_end)],
            [work("study", "Study", 90, spring_now, spring_until)],
        )
        self.assertEqual(placed_minutes(work_ids(spring, "study")), 60)
        self.assertEqual(spring["unmet"], [{"id": "study", "remaining_minutes": 30, "reason": "capacity"}])
        self.assertEqual(work_ids(spring, "study")[0]["start"], iso(spring_now))
        self.assertEqual(work_ids(spring, "study")[1]["start"], iso(spring_hard_end))
        fall_now = local(2026, 11, 1, 1, 30, fold=0)
        fall_until = local(2026, 11, 1, 2, 30)
        self.assertEqual(fall_until - fall_now, timedelta(hours=2))
        fall = propose_day(fall_now, fall_until, [], [work("study", "Study", 180, fall_now, fall_until)])
        self.assertEqual(placed_minutes(work_ids(fall, "study")), 120)
        self.assertEqual(fall["unmet"], [{"id": "study", "remaining_minutes": 60, "reason": "capacity"}])

    def test_nonminute_fixed_block_does_not_mint_a_minute(self):
        now = utc(2026, 12, 3, 12, 0, 0)
        until = utc(2026, 12, 3, 13, 0, 0)
        sliver = hard("sliver", "Sliver", now, utc(2026, 12, 3, 12, 0, 30))
        result = propose_day(now, until, [sliver], [work("job", "Job", 60, now, until)])
        placed = work_ids(result, "job")
        self.assertEqual(placed_minutes(placed), 59)
        self.assertEqual(placed[0]["start"], iso(utc(2026, 12, 3, 12, 0, 30)))
        self.assertEqual(placed[0]["end"], iso(utc(2026, 12, 3, 12, 59, 30)))
        self.assertEqual(result["unmet"], [{"id": "job", "remaining_minutes": 1, "reason": "capacity"}])
        split = propose_day(
            now,
            until,
            [hard("tick", "Tick", utc(2026, 12, 3, 12, 10, 0), utc(2026, 12, 3, 12, 10, 1))],
            [work("job", "Job", 60, now, until)],
        )
        pieces = work_ids(split, "job")
        self.assertEqual(placed_minutes(pieces), 59)
        self.assertEqual(len(pieces), 2)
        self.assertEqual(split["unmet"][0]["remaining_minutes"], 1)

    def test_duplicates_bounds_and_malformed_values_allocate_nothing(self):
        now = utc(2026, 12, 3, 10)
        until = utc(2026, 12, 3, 12)
        base_hard = [hard("class", "Class", now, utc(2026, 12, 3, 11))]
        base_work = [work("job", SECRET, 30, now, until)]
        cases = (
            ("schema", datetime(2026, 12, 3, 10), until, [], []),
            ("schema", now, "later", base_hard, base_work),
            ("schema", datetime(2026, 12, 3, 10, tzinfo=CHICAGO), until, base_hard, base_work),
            ("range", until, now, base_hard, base_work),
            ("bounds", now, now + timedelta(hours=48, seconds=1), [], []),
            ("schema", now, until, "class", base_work),
            ("bounds", now, until, [hard(str(index), "Class", now, until) for index in range(101)], []),
            ("schema", now, until, [{"id": "class", "title": "Class", "start": now}], []),
            ("schema", now, until, [dict(base_hard[0], extra=1)], []),
            ("range", now, until, [hard("class", "Class", until, now)], []),
            ("duplicate", now, until, [hard("job", "Class", now, until), hard("job", "Other", now, until)], []),
            ("duplicate", now, until, base_hard, [work("class", "Job", 10, now, until)]),
            ("schema", now, until, [], [work("job", SECRET, True, now, until)]),
            ("bounds", now, until, [], [work("job", SECRET, 2881, now, until)]),
            ("bounds", now, until, [], [work("job", SECRET, 0, now, until)]),
            ("schema", now, until, [], [work("job", SECRET, 30, now, until, priority=False)]),
            ("bounds", now, until, [], [work("job", SECRET, 30, now, until, priority=-1)]),
            ("bounds", now, until, [], [work("job", SECRET, 30, now, until, priority=101)]),
            ("schema", now, until, [], [work("job", SECRET, 30, now, until, state="done")]),
            ("schema", now, until, [], [work("job", SECRET, 30, None, until)]),
            ("range", now, until, [], [work("job", SECRET, 30, until, now)]),
            ("bounds", now, until, [], [work("", SECRET, 30, now, until)]),
            ("bounds", now, until, [], [work("a" * 129, SECRET, 30, now, until)]),
            ("bounds", now, until, [hard("class", "é" * 129, now, until)], []),
            ("schema", now, until, [hard("class", "\ud800", now, until)], []),
            ("schema", now, until, [hard("cl\x00ass", "Class", now, until)], []),
        )
        for reason, start, end, locked, jobs in cases:
            with self.subTest(reason=reason, sample=repr(jobs)[:80]):
                with self.assertRaises(DayPlanError) as caught:
                    propose_day(start, end, locked, jobs)
                self.assertEqual(str(caught.exception), reason)
                self.assertNotIn(SECRET, str(caught.exception))
        accepted = propose_day(now, now + timedelta(hours=48), [], [work("job", "é" * 128, 2880, now, now + timedelta(hours=48))])
        self.assertEqual(placed_minutes(work_ids(accepted, "job")), 2880)
        self.assertTrue(accepted["all_placed"])
        self.assertEqual(len(("é" * 128).encode("utf-8")), 256)

    def test_work_splits_around_a_fixed_block_without_changing_it(self):
        now = utc(2026, 12, 3, 10)
        until = utc(2026, 12, 3, 12)
        library = hard("library", "Library", utc(2026, 12, 3, 10, 30), utc(2026, 12, 3, 11))
        before = dict(library)
        result = propose_day(now, until, [library], [work("slides", "Slides", 90, now, until)])
        self.assertEqual(library, before)
        pieces = work_ids(result, "slides")
        self.assertEqual(len(pieces), 2)
        self.assertEqual(placed_minutes(pieces), 90)
        self.assertEqual(result["unmet"], [])
        self.assertTrue(result["all_placed"])
        fixed = next(block for block in result["blocks"] if block["kind"] == "fixed")
        self.assertEqual((fixed["start"], fixed["end"]), (iso(library["start"]), iso(library["end"])))
