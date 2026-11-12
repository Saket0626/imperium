"""Read-only consistency checks for decisions in a retained planning store."""
from imperium.reviewed_obligations import _decision_fields, _decision_id
from imperium.runtime import RuntimeFault
from tools.state_obligation_rows import _json
from tools.state_reviewed_followups import require_reviewed_followups
from tools.state_rows import _rows


def require_reviewed_decisions(db, expected_schema_sha256):
    """Validate retained planning links under a caller-pinned schema."""
    try:
        result = require_reviewed_followups(db, expected_schema_sha256)
        columns = {row[1] for row in _rows(db, 'PRAGMA main.table_info(reviewed_decisions)')}
        if not columns:
            return dict(result, decision_count=0)
        count, = _rows(db, 'SELECT count(*) FROM main.reviewed_decisions')[0]
        if not 0 <= count <= 100:
            raise ValueError()
        if not count:
            return dict(result, decision_count=0)
        reviews = {identity: (digest, generation, epoch) for identity, digest, generation, epoch in _rows(
            db, 'SELECT id,sha256,generation,store_epoch FROM main.reviewed_obligations')}
        decisions = {}
        parents = set()
        lineage = 'supersedes' if 'supersedes' in columns else 'NULL'
        for identity, review, digest, generation, epoch, raw, forgotten, previous in _rows(db,
                'SELECT id,review_id,source_sha256,generation,store_epoch,value,forgotten,' +
                lineage + ' FROM main.reviewed_decisions'):
            binding = (digest, generation, epoch)
            value = _json(raw, 8192)
            if (reviews.get(review) != binding or forgotten not in (0, 1) or
                    _decision_fields(value) != raw or _decision_id(epoch, review, raw, previous) != identity):
                raise ValueError()
            support = value.get('support')
            if support and (support['id'] == review or reviews.get(support['id']) != (
                    support['source_sha256'], support['generation'], epoch)):
                raise ValueError()
            if previous is not None:
                if previous in parents:
                    raise ValueError()
                parents.add(previous)
            decisions[identity] = (review, raw, previous)
        for identity, (review, raw, previous) in decisions.items():
            if previous is None:
                continue
            prior_review, prior_raw, ancestor = decisions[previous]
            if prior_review != review or prior_raw == raw:
                raise ValueError()
            visited = {identity, previous}
            while ancestor is not None:
                if ancestor in visited:
                    raise ValueError()
                visited.add(ancestor)
                ancestor = decisions[ancestor][2]
        return dict(result, decision_count=count)
    except Exception:
        raise RuntimeFault('state-reviewed-decisions-unavailable') from None
