"""Fixed optional projection child. No CLI-selected path, URL, or shell action."""
import datetime as dt
import importlib.metadata
import importlib.resources
import json
import resource
import sys
import zoneinfo


class Refused(Exception):
    pass


def main():
    resource.setrlimit(resource.RLIMIT_CPU, (2, 3))
    resource.setrlimit(resource.RLIMIT_FSIZE, (262144, 262144))
    request = json.loads(sys.stdin.buffer.read(131073))
    pins = {"icalendar": "7.3.0", "recurring-ical-events": "3.8.2",
            "python-dateutil": "2.9.0.post0", "x-wr-timezone": "2.0.1",
            "six": "1.17.0", "tzdata": "2026.5", "click": "8.3.0"}
    if any(importlib.metadata.version(k) != v for k, v in pins.items()):
        raise Refused("unavailable")
    # Use the reviewed tzdata package, rather than whichever system tzdb happens
    # to be installed. This is a reproducibility choice, not a provider oracle.
    zoneinfo.reset_tzpath(())
    zoneinfo.ZoneInfo.clear_cache()
    names = set(importlib.resources.files("tzdata").joinpath("zones").read_text().splitlines())
    if any(type(name) is not str or name not in names for name in request["tzids"]):
        raise Refused("temporal")
    import icalendar
    import recurring_ical_events
    from dateutil.rrule import rrulestr
    utc = dt.timezone.utc
    parse = lambda s: dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=utc)
    start, stop = parse(request["start"]), parse(request["end"])
    calendar = icalendar.Calendar.from_ical(request["content"].encode("utf-8"))
    identities = set()
    for event in calendar.walk("VEVENT"):
        a, z = event["DTSTART"].dt, event["DTEND"].dt
        if not all(isinstance(x, dt.datetime) and x.tzinfo is not None for x in (a, z)):
            raise Refused("temporal")
        rid = event.get("RECURRENCE-ID")
        key = (str(event["UID"]), None if rid is None else rid.dt.astimezone(utc))
        if key in identities:
            raise Refused("temporal")
        identities.add(key)
        if "RRULE" in event:
            rule = rrulestr(event["RRULE"].to_ical().decode("ascii"), dtstart=a, cache=False)
            first = next(iter(rule), None)
            if first is None or first.astimezone(utc) != a.astimezone(utc):
                raise Refused("temporal")
    events = recurring_ical_events.of(calendar).between(start, stop)
    if len(events) > 100:
        raise Refused("projection-bound")
    rows, omitted = [], []
    for event in events:
        uid = str(event["UID"])
        local_a, local_z = event["DTSTART"].dt, event["DTEND"].dt
        a, z = local_a.astimezone(utc), local_z.astimezone(utc)
        original = event.get("RECURRENCE-ID")
        original = a if original is None else original.dt.astimezone(utc)
        fmt = lambda x: x.strftime("%Y-%m-%dT%H:%M:%SZ")
        nominal = int((local_z.replace(tzinfo=None)-local_a.replace(tzinfo=None)).total_seconds())
        elapsed = int((z-a).total_seconds())
        row = {"uid": uid, "original_start": fmt(original), "start": fmt(a), "end": fmt(z),
               "summary": str(event.get("SUMMARY", "")), "status": str(event.get("STATUS", "")).upper(),
               "nominal_seconds": nominal, "elapsed_seconds": elapsed, "temporal_review": nominal != elapsed}
        if row["status"] == "CANCELLED":
            row["reason"] = "cancelled"
            omitted.append(row)
        elif z <= a:
            row["reason"] = "nonpositive-interval"
            omitted.append(row)
        # Library range boundaries are not treated as our host contract.
        elif z > start and a < stop:
            rows.append(row)
    rows.sort(key=lambda r: (r["start"], r["uid"], r["original_start"]))
    raw = json.dumps({"status": "projection-preview", "occurrences": rows, "omitted": omitted}).encode()
    if len(raw) > 262144:
        raise ValueError("output")
    sys.stdout.buffer.write(raw)


if __name__ == "__main__":
    try:
        main()
    except Refused as caught:
        sys.stdout.write(json.dumps({"status": "projection-refused", "reason": str(caught)}))
    except Exception:
        # No raw source, filename, URL, or library exception goes into logs.
        sys.exit(1)
