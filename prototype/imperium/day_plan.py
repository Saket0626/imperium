"""Deterministic day-feasibility proposal over caller-admitted records.

This module does not read mail, school data, calendars, or a model. It does
not grant an action or claim an optimum. Hard intervals are copied through
unchanged. Work is placed only in whole UTC minutes that remain inside the
horizon and each item's own window.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re


_ERROR_REASONS = frozenset({"schema", "bounds", "range", "duplicate"})
_UNMET_REASONS = frozenset({"blocked", "unknown-duration", "unknown-deadline", "capacity"})
_STATES = frozenset({"open", "blocked", "complete"})
_HARD_KEYS = frozenset({"id", "title", "start", "end"})
_WORK_KEYS = frozenset({"id", "title", "minutes", "earliest", "deadline", "priority", "state"})
_ID_CAP = 128
_TITLE_CAP = 256
_LIST_CAP = 100
_MINUTE = 60_000_000
_HORIZON_CAP = timedelta(hours=48)
_MINUTE_SPAN = timedelta(minutes=1)


class DayPlanError(Exception):
    """Bounded reason. The message is the reason and nothing else."""

    def __init__(self, reason):
        if reason not in _ERROR_REASONS:
            raise ValueError("unknown day-plan reason")
        self.reason = reason
        super().__init__(reason)


def propose_day(now, until, hard, work):
    """Propose one split of admitted work around immovable hard blocks."""
    start, end = _horizon(now, until)
    hard_rows = _rows(hard, _hard)
    work_rows = _rows(work, _work)
    _duplicates(hard_rows, work_rows)
    return _allocate(start, end, hard_rows, work_rows)



def propose_two_day_span(now, boundary, until, hard, work):
    """Use one work budget across two adjacent local days, including clock changes."""
    start, end = _horizon(now, until, limit=timedelta(hours=52))
    middle = _utc(boundary, allow_none=False)
    if not start < middle < end or max(middle-start, end-middle) > timedelta(hours=26):
        raise DayPlanError('range')
    hard_rows = _rows(hard, _hard)
    work_rows = _rows(work, _work)
    _duplicates(hard_rows, work_rows)
    return _allocate(start, end, hard_rows, work_rows)


def parse_work_exclusion(value, now=None, until=None):
    """Explicit UTC minute fields only; never interpreted from a caller note."""
    if type(value) is not dict or set(value) != {'start', 'end'}:
        raise DayPlanError('schema')
    dates = []
    for key in ('start', 'end'):
        raw = value[key]
        if type(raw) is not str or re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:00Z', raw) is None:
            raise DayPlanError('schema')
        try:
            dates.append(datetime.strptime(raw, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc))
        except ValueError:
            raise DayPlanError('range') from None
    start, end = dates
    if end <= start or end-start > _HORIZON_CAP:
        raise DayPlanError('range')
    if now is not None or until is not None:
        first, last = _horizon(now, until)
        if start < first or end > last:
            raise DayPlanError('range')
    return start, end


def propose_day_with_exclusion(now, until, hard, work, exclusion):
    """Apply one explicit flexible-work exclusion, preserving fixed events."""
    start, end = _horizon(now, until)
    left, right = parse_work_exclusion(exclusion, start, end)
    hard_rows, work_rows = _rows(hard, _hard), _rows(work, _work)
    _duplicates(hard_rows, work_rows)
    result = _allocate(start, end, hard_rows, work_rows, [(left, right)])
    result['work_exclusion'] = dict(exclusion)
    return result


def _check_transition_minutes(minutes):
    if type(minutes) is not int:
        raise DayPlanError('schema')
    if not 1<=minutes<=60:
        raise DayPlanError('bounds')


def _fixed_transitions(start,end,hard_rows,minutes,prior_ends=()):
    duration=timedelta(minutes=minutes)
    exclusions=[]
    ends = [row['end'] for row in hard_rows]
    for instant in prior_ends:
        finish = _utc(instant,allow_none=False)
        if finish > start:
            raise DayPlanError('range')
        ends.append(finish)
    for finish in ends:
        if finish>=end:
            continue
        # Limit before adding to avoid overflowing at the datetime boundary.
        tail=finish+min(duration,end-finish)
        if tail>start:
            exclusions.append((max(finish,start),tail))
    return exclusions


def _transition_carry(start, exclusions):
    ends = [last for first,last in exclusions if first == start]
    if ends:
        return {'start':_iso(start),'end':_iso(max(ends))}
    return None


def propose_day_with_fixed_buffer(now, until, hard, work, buffer_minutes, *, prior_ends=()):
    """Keep flexible work out of one chosen transition after each fixed block."""
    _check_transition_minutes(buffer_minutes)
    start, end = _horizon(now, until)
    hard_rows, work_rows = _rows(hard, _hard), _rows(work, _work)
    _duplicates(hard_rows, work_rows)
    exclusions=_fixed_transitions(start,end,hard_rows,buffer_minutes,prior_ends)
    result = _allocate(start, end, hard_rows, work_rows, exclusions)
    standard = _allocate(start, end, hard_rows, work_rows) if exclusions else result
    result["fixed_buffer_minutes"] = buffer_minutes
    result["fixed_buffers_considered"] = len(exclusions)
    result["transition_impact"] = compare_work_placement(standard, result)
    carry = _transition_carry(start,exclusions) if prior_ends else None
    if carry:
        result['transition_carry'] = carry
    return result


def focus_break_choice(value):
    if type(value) is not dict or value.keys() not in ({'after','minutes'},{'after','minutes','transition'}):
        raise DayPlanError('schema')
    if type(value['after']) is not int or type(value['minutes']) is not int:
        raise DayPlanError('schema')
    if not 15 <= value['after'] <= 180 or not 5 <= value['minutes'] <= 60:
        raise DayPlanError('bounds')
    if 'transition' in value:
        _check_transition_minutes(value['transition'])
    return dict(value)


def propose_day_with_focus_break(now, until, hard, work, choice, *, prior_ends=()):
    """Try one short pause inside a continuous proposed work run."""
    start, end = _horizon(now, until)
    choice = focus_break_choice(choice)
    hard_rows, work_rows = _rows(hard, _hard), _rows(work, _work)
    _duplicates(hard_rows, work_rows)
    transitions = (_fixed_transitions(start,end,hard_rows,choice['transition'],prior_ends)
                   if 'transition' in choice else [])
    if prior_ends and 'transition' not in choice:
        raise DayPlanError('schema')
    baseline = _allocate(start,end,hard_rows,work_rows,transitions)
    def work_runs(proposal):
        return _merge([(datetime.fromisoformat(block['start'].replace('Z','+00:00')),
                        datetime.fromisoformat(block['end'].replace('Z','+00:00')))
                       for block in proposal['blocks'] if block['kind']=='work'])
    threshold, duration = (timedelta(minutes=choice[key]) for key in ('after','minutes'))
    result, window = baseline, None
    for first, last in work_runs(baseline):
        if last-first <= threshold:
            continue
        left = first + threshold
        if duration > end-left:
            continue
        right = left+duration
        if (any(row['start'] < right and row['end'] > left for row in hard_rows) or
                any(first < right and last > left for first,last in transitions)):
            continue
        candidate = _allocate(start,end,hard_rows,work_rows,[*transitions,(left,right)])
        # A break must follow enough work and leave some work afterward.
        revised_runs = work_runs(candidate)
        if (not any(run_end == left and run_end-run_start >= threshold
                    for run_start,run_end in revised_runs) or
                not any(run_start >= right for run_start,_ in revised_runs)):
            continue
        result = candidate
        window = {'start':_iso(left),'end':_iso(right)}
        break
    result['focus_break'] = dict(choice,window=window)
    before, after = _work_placements(baseline), _work_placements(result)
    result['focus_break_impact'] = _placement_impact(before,after)
    changed = _changed_placements(before,after)
    result['focus_break_changes'] = {'items':changed[:8],'omitted':max(0,len(changed)-8)}
    carry = _transition_carry(start,transitions) if prior_ends else None
    if carry:
        result['transition_carry'] = carry
    return result


def _work_placements(proposal):
    placements = {}
    for block in proposal['blocks']:
        if block['kind'] != 'work':
            continue
        start = datetime.fromisoformat(block['start'].replace('Z','+00:00'))
        end = datetime.fromisoformat(block['end'].replace('Z','+00:00'))
        identifier = block['id']
        total, first = placements.get(identifier,(0,start))
        placements[identifier] = (total+_whole_minutes(start,end),min(first,start))
    return placements


def _placement_impact(before,after):
    return {
        'standard_work_minutes': sum(minutes for minutes,_ in before.values()),
        'buffered_work_minutes': sum(minutes for minutes,_ in after.values()),
        'work_items_starting_later': sum(
            start > before[item][1] for item,(_,start) in after.items() if item in before),
        'work_items_without_a_block': len(before.keys()-after.keys()),
    }


def work_minutes_for(proposal, identifier):
    """Return work placed for one reviewed item, excluding fixed commitments."""
    return _work_placements(proposal).get(identifier,(0,None))[0]


def compare_work_placement(standard, adjusted):
    """Summarize how two proposals over the same reviewed inputs place flexible work."""
    return _placement_impact(_work_placements(standard),_work_placements(adjusted))


def _changed_placements(before,after):
    changes = []
    for identifier in before.keys()|after.keys():
        old_minutes,old_start = before.get(identifier,(0,None))
        new_minutes,new_start = after.get(identifier,(0,None))
        if (old_minutes,old_start)==(new_minutes,new_start):
            continue
        changes.append(dict(id=identifier,before_minutes=old_minutes,after_minutes=new_minutes,
            before_start=_iso(old_start) if old_start is not None else None,
            after_start=_iso(new_start) if new_start is not None else None))
    # Prioritize missing/reduced work; keep equal effects in deterministic order.
    return sorted(changes,key=lambda row:(row['after_minutes']!=0,
        row['after_minutes']-row['before_minutes'],
        row['before_start'] or row['after_start'],row['id']))


def _rows(value, parse):
    if type(value) is not list:
        raise DayPlanError("schema")
    if len(value) > _LIST_CAP:
        raise DayPlanError("bounds")
    return [parse(item) for item in value]


def _horizon(now, until, *, limit=_HORIZON_CAP):
    start = _utc(now, allow_none=False)
    end = _utc(until, allow_none=False)
    if end <= start:
        raise DayPlanError("range")
    if end - start > limit:
        raise DayPlanError("bounds")
    return start, end


def _hard(item):
    _exact(item, _HARD_KEYS)
    start = _utc(item["start"], allow_none=False)
    end = _utc(item["end"], allow_none=False)
    if end <= start:
        raise DayPlanError("range")
    return {
        "id": _text(item["id"], _ID_CAP),
        "title": _text(item["title"], _TITLE_CAP),
        "start": start,
        "end": end,
    }


def _work(item):
    _exact(item, _WORK_KEYS)
    minutes = _minutes(item["minutes"])
    earliest = _utc(item["earliest"], allow_none=False)
    deadline = _utc(item["deadline"], allow_none=True)
    if deadline is not None and earliest >= deadline:
        raise DayPlanError("range")
    state = item["state"]
    if type(state) is not str or state not in _STATES:
        raise DayPlanError("schema")
    return {
        "id": _text(item["id"], _ID_CAP),
        "title": _text(item["title"], _TITLE_CAP),
        "minutes": minutes,
        "earliest": earliest,
        "deadline": deadline,
        "priority": _priority(item["priority"]),
        "state": state,
    }


def _exact(item, keys):
    if type(item) is not dict or set(item) != keys:
        raise DayPlanError("schema")


def _text(value, cap):
    if type(value) is not str or "\x00" in value:
        raise DayPlanError("schema")
    try:
        size = len(value.encode("utf-8"))
    except UnicodeError:
        raise DayPlanError("schema")
    if not 1 <= size <= cap:
        raise DayPlanError("bounds")
    return value


def _minutes(value):
    if value is None:
        return None
    if type(value) is not int:
        raise DayPlanError("schema")
    if not 1 <= value <= 2880:
        raise DayPlanError("bounds")
    return value


def _priority(value):
    if type(value) is not int:
        raise DayPlanError("schema")
    if not 0 <= value <= 100:
        raise DayPlanError("bounds")
    return value


def _utc(value, allow_none):
    if value is None and allow_none:
        return None
    if type(value) is not datetime or value.tzinfo is None:
        raise DayPlanError("schema")
    offset = value.utcoffset()
    if offset != timedelta(0):
        raise DayPlanError("schema")
    return value.astimezone(timezone.utc)


def _duplicates(hard_rows, work_rows):
    seen = set()
    for row in hard_rows + work_rows:
        if row["id"] in seen:
            raise DayPlanError("duplicate")
        seen.add(row["id"])


def _allocate(now, until, hard_rows, work_rows, exclusions=()):
    reserved = _merge([*((row["start"], row["end"]) for row in hard_rows), *exclusions])
    blocks = [_fixed(row) for row in hard_rows]
    unmet = []
    order = sorted(work_rows, key=lambda row: (_deadline_key(row), row["priority"], row["id"]))
    for row in order:
        if row["state"] == "complete":
            continue
        if row["state"] == "blocked":
            unmet.append(_unmet(row["id"], row["minutes"], "blocked"))
            continue
        if row["minutes"] is None:
            unmet.append(_unmet(row["id"], None, "unknown-duration"))
            continue
        if row["deadline"] is None:
            unmet.append(_unmet(row["id"], row["minutes"], "unknown-deadline"))
            continue
        window_start = max(now, row["earliest"])
        window_end = min(until, row["deadline"])
        remaining = row["minutes"]
        if window_start < window_end:
            for gap_start, gap_end in _gaps(window_start, window_end, reserved):
                if remaining == 0:
                    break
                take = min(remaining, _whole_minutes(gap_start, gap_end))
                if take <= 0:
                    continue
                placed_end = gap_start + take * _MINUTE_SPAN
                blocks.append(_work_block(row, gap_start, placed_end))
                reserved = _merge([*reserved, (gap_start, placed_end)])
                remaining -= take
        if remaining:
            unmet.append(_unmet(row["id"], remaining, "capacity"))
    blocks.sort(key=lambda block: (block["start"], 0 if block["kind"] == "fixed" else 1, block["id"], block["end"]))
    published = [_publish(block) for block in blocks]
    return {
        "status": "proposed",
        "policy": "earliest-deadline-then-priority",
        "blocks": published,
        "unmet": unmet,
        "hard_conflicts": _conflicts(hard_rows),
        "all_placed": not unmet,
        "authority": "proposal-only",
        "optimality": "not-proven",
    }


def _deadline_key(row):
    if row["deadline"] is None:
        return datetime.max.replace(tzinfo=timezone.utc)
    return row["deadline"]


def _fixed(row):
    return {
        "id": row["id"],
        "title": row["title"],
        "start": row["start"],
        "end": row["end"],
        "kind": "fixed",
    }


def _work_block(row, start, end):
    return {
        "id": row["id"],
        "title": row["title"],
        "start": start,
        "end": end,
        "kind": "work",
    }


def _publish(block):
    return {
        "id": block["id"],
        "title": block["title"],
        "start": _iso(block["start"]),
        "end": _iso(block["end"]),
        "kind": block["kind"],
    }


def _unmet(identifier, remaining, reason):
    if reason not in _UNMET_REASONS:
        raise ValueError("unknown unmet reason")
    return {"id": identifier, "remaining_minutes": remaining, "reason": reason}


def _conflicts(hard_rows):
    pairs = []
    for left in range(len(hard_rows)):
        for right in range(left + 1, len(hard_rows)):
            first = hard_rows[left]
            second = hard_rows[right]
            if first["start"] < second["end"] and second["start"] < first["end"]:
                pairs.append(sorted((first["id"], second["id"])))
    pairs.sort()
    return pairs


def _merge(intervals):
    merged = []
    for start, end in sorted(intervals):
        if not merged or start > merged[-1][1]:
            merged.append([start, end])
        elif end > merged[-1][1]:
            merged[-1][1] = end
    return [(start, end) for start, end in merged]


def _gaps(window_start, window_end, reserved):
    cursor = window_start
    gaps = []
    for start, end in reserved:
        if end <= cursor:
            continue
        if start >= window_end:
            break
        if start > cursor:
            gaps.append((cursor, min(start, window_end)))
        cursor = max(cursor, end)
        if cursor >= window_end:
            return gaps
    if cursor < window_end:
        gaps.append((cursor, window_end))
    return gaps


def _whole_minutes(start, end):
    span = end - start
    micros = (span.days * 86400 + span.seconds) * 1_000_000 + span.microseconds
    if micros <= 0:
        return 0
    return micros // _MINUTE


def _iso(value):
    stamped = value.astimezone(timezone.utc)
    if stamped.microsecond:
        return stamped.strftime("%Y-%m-%dT%H:%M:%S.") + f"{stamped.microsecond:06d}Z"
    return stamped.strftime("%Y-%m-%dT%H:%M:%SZ")
