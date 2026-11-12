"""Grant-checked hand-authored day fixture adapter; no model or live connector.

This boundary does not establish the truth of supplied obligations. The source
must be explicitly labeled as the synthetic schema. A later extraction layer
must preserve distinct fact roles and evidence rather than call this NLP.
"""
from .local_model import _parse_json, ModelError
from .planning_time import parse_instant, TimeFault


class DaySourceFault(ValueError):
    pass


class SourceDayPlanner:
    def __init__(self, broker, proposer=None):
        self.broker = broker
        self._proposer = proposer

    def propose(self, source_id):
        snapshot = self.broker.source_snapshot(source_id)
        try:
            value = _parse_json(snapshot.content.decode("utf-8"))
        except (UnicodeError, ModelError):
            raise DaySourceFault("day-source-format") from None
        if set(value) != {"schema", "now", "until", "hard", "work"} or value["schema"] != "imperium.day-fixture.v1":
            raise DaySourceFault("day-source-schema")
        try:
            now, until = parse_instant(value["now"], None), parse_instant(value["until"], None)
            hard = self._records(value["hard"], {"id", "title", "start", "end"}, ("start", "end"))
            work = self._records(value["work"], {"id", "title", "minutes", "earliest", "deadline", "priority", "state"},
                                 ("earliest", "deadline"))
        except TimeFault:
            raise DaySourceFault("day-source-time") from None
        proposer = self._proposer
        if proposer is None:
            from .day_plan import propose_day
            from .day_plan import DayPlanError
            try:
                result = propose_day(now, until, hard, work)
            except DayPlanError as error:
                self.broker.validate_source_snapshot(snapshot)
                raise DaySourceFault("day-plan-" + error.reason) from None
        else:
            result = proposer(now, until, hard, work)
        # A synchronous calculation still has a publication boundary. A grant,
        # source revision or store epoch can change while it is running.
        self.broker.validate_source_snapshot(snapshot)
        return dict(result, feasible_day=(result.get("all_placed") is True and result.get("hard_conflicts") == []),
                    source_evidence={"source_id": snapshot.source_id,
                    "revision": snapshot.revision, "sha256": snapshot.sha256,
                    "grant_generation": snapshot.generation},
                    source_semantics="hand-authored synthetic fixture; not extracted from Gmail or Canvas")

    @staticmethod
    def _records(values, keys, times):
        if type(values) is not list or len(values) > 100:
            raise DaySourceFault("day-source-records")
        records = []
        for value in values:
            if type(value) is not dict or set(value) != keys:
                raise DaySourceFault("day-source-records")
            record = dict(value)
            for key in times:
                if key == "deadline" and value[key] is None:
                    continue
                record[key] = parse_instant(value[key], None)
            records.append(record)
        return records
