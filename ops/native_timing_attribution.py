"""Analysis of bounded native-lab diagnostics, no PCM or textual authority."""

import math


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def attribute(turn, onset_sample):
    """Map a known source sample to entire-packet availability and planned output.

    Natural drain and a complete untruncated response are required. Planned
    AudioContext scheduling is not physical acoustic playback or human hearing.
    """
    rate = turn.get("rate")
    total = turn.get("total_arrived_samples")
    ranges = turn.get("ranges")
    if (
        turn.get("request_known") is not True
        or turn.get("truncated") is not False
        or turn.get("response_status") != "completed"
        or type(rate) is not int
        or not 8000 <= rate <= 48000
        or type(total) is not int
        or type(onset_sample) is not int
        or not 0 <= onset_sample < total
        or not isinstance(ranges, list)
        or not 1 <= len(ranges) <= 512
        or not number(turn.get("response_done_ms"))
    ):
        raise ValueError("incomplete native timing turn")
    cursor = 0
    previous = None
    selected = None
    for row in ranges:
        start, end = row.get("start"), row.get("end")
        arrival = row.get("arrival_ms")
        call = row.get("schedule_call_ms")
        planned, planned_end = row.get("planned_start_ms"), row.get("planned_end_ms")
        terminal = row.get("terminal_ms")
        if (
            type(start) is not int
            or type(end) is not int
            or start != cursor
            or not 0 < end - start <= 24000
            or row.get("state") != "drained"
            or not all(number(value) for value in (arrival, call, planned, planned_end, terminal))
            or not arrival <= call <= planned <= planned_end
            or terminal < call
            or (previous is not None and arrival < previous)
            or not math.isclose(planned_end - planned, (end - start) * 1000 / rate, abs_tol=0.01)
        ):
            raise ValueError("invalid, partial or noncontiguous native timing range")
        cursor, previous = end, arrival
        if start <= onset_sample < end:
            selected = row
    if cursor != total or selected is None:
        raise ValueError("native timing sample coverage mismatch")
    within = (onset_sample - selected["start"]) * 1000 / rate
    available = selected["arrival_ms"]
    planned = selected["planned_start_ms"] + within
    return {
        "onset_sample": onset_sample,
        "source_onset_ms": round(onset_sample * 1000 / rate, 3),
        "packet_sample_range": [selected["start"], selected["end"]],
        "first_packet_arrival_ms": round(ranges[0]["arrival_ms"], 3),
        "onset_packet_available_ms": round(available, 3),
        "onset_availability_after_first_packet_ms": round(available - ranges[0]["arrival_ms"], 3),
        "packet_schedule_wait_ms": round(selected["planned_start_ms"] - available, 3),
        "onset_within_packet_ms": round(within, 3),
        "planned_onset_ms": round(planned, 3),
        "planned_onset_after_availability_ms": round(planned - available, 3),
        "last_natural_drain_event_ms": round(max(row["terminal_ms"] for row in ranges), 3),
        "response_done_ms": round(turn["response_done_ms"], 3),
        "physical_output_verified": False,
    }
