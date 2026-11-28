"use strict";

// Relative sample-clock metadata only. Never retain text, PCM, device IDs,
// tokens, account data or absolute wall-clock timestamps. No persistence.
(() => {
  const MAX_TURNS = 8;
  const MAX_RANGES = 512;
  const finite = value => typeof value === "number" && Number.isFinite(value) && value >= 0;
  const relative = (turn, at) => finite(at) && at >= turn.origin ? at - turn.origin : null;

  function create() {
    let turns = [], current = null, pending = null, serial = 0;
    const known = ref => ref && turns.includes(ref.turn) && ref.turn.ranges.includes(ref.range);

    function submitted(at) {
      pending = finite(at) ? {at, interruption: null, cancel: null} : null;
    }

    function begin(rate, at) {
      if (!Number.isSafeInteger(rate) || rate < 8000 || rate > 48000 || !finite(at)) {
        current = pending = null;
        return;
      }
      const hasRequest = pending !== null && pending.at <= at;
      const turn = {
        sequence: ++serial,
        origin: hasRequest ? pending.at : at,
        request_known: hasRequest,
        rate,
        response_start_ms: hasRequest ? at - pending.at : 0,
        response_done_ms: null,
        response_status: null,
        interruption_ms: hasRequest && pending.interruption !== null ? pending.interruption - pending.at : null,
        cancel_sent_ms: hasRequest && pending.cancel !== null ? pending.cancel - pending.at : null,
        total_arrived_samples: 0,
        truncated: false,
        ranges: [],
      };
      pending = null;
      turns.push(turn);
      if (turns.length > MAX_TURNS) turns.shift();
      current = turn;
    }

    function arrival(count, at, discarded = false) {
      const turn = current;
      if (pending || !turn || !Number.isSafeInteger(count) || count < 1 || count > 24000 || !finite(at)) return null;
      const arrivalAt = relative(turn, at);
      if (arrivalAt === null) return null;
      const start = turn.total_arrived_samples, end = start + count;
      if (!Number.isSafeInteger(end)) { turn.truncated = true; return null; }
      turn.total_arrived_samples = end;
      if (turn.ranges.length === MAX_RANGES) { turn.truncated = true; return null; }
      const range = {
        start, end,
        arrival_ms: arrivalAt,
        schedule_call_ms: null,
        planned_start_ms: null,
        planned_end_ms: null,
        terminal_ms: null,
        state: discarded ? "discarded" : "received",
      };
      if (discarded) range.terminal_ms = arrivalAt;
      turn.ranges.push(range);
      return {turn, range};
    }

    function scheduled(ref, calledAt, plannedAt) {
      if (!known(ref) || ref.range.state !== "received" || !finite(calledAt) || !finite(plannedAt) || plannedAt < calledAt) return;
      const {turn, range} = ref;
      const called = relative(turn, calledAt), planned = relative(turn, plannedAt);
      if (called === null || planned === null || called < range.arrival_ms) return;
      range.schedule_call_ms = called;
      range.planned_start_ms = planned;
      range.planned_end_ms = range.planned_start_ms + (range.end - range.start) * 1000 / turn.rate;
      range.state = "scheduled";
    }

    function terminal(ref, at, state) {
      if (!known(ref) || !finite(at) || ref.range.state !== "scheduled") return;
      const ended = relative(ref.turn, at);
      if (ended === null || ended < ref.range.schedule_call_ms) return;
      ref.range.terminal_ms = ended;
      ref.range.state = state;
    }

    function interrupted(at) {
      if (pending) {
        if (pending.interruption === null && finite(at) && at >= pending.at) pending.interruption = at;
        return;
      }
      if (current && current.interruption_ms === null) current.interruption_ms = relative(current, at);
    }

    function cancelSent(at) {
      if (pending) {
        if (pending.cancel === null && finite(at) && at >= pending.at) pending.cancel = at;
        return;
      }
      if (current && current.cancel_sent_ms === null) current.cancel_sent_ms = relative(current, at);
    }

    function done(status, at) {
      if (!pending && current && current.response_done_ms === null) {
        current.response_done_ms = relative(current, at);
        current.response_status = status === "completed" || status === "cancelled" ? status : "other";
      }
    }

    function snapshot() {
      // Keep the private absolute performance-clock origin outside the snapshot.
      return turns.map(({origin, ranges, ...turn}) => ({...turn, ranges: ranges.map(range => ({...range}))}));
    }

    function clear() {
      turns = []; current = pending = null; serial = 0;
    }

    return Object.freeze({submitted, begin, arrival, scheduled, interrupted, cancelSent, done, snapshot, clear,
      drained: (ref, at) => terminal(ref, at, "drained"),
      retired: (ref, at) => terminal(ref, at, "retired"),
    });
  }

  window.VanceNativeTiming = Object.freeze({create});
})();
