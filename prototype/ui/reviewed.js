(() => {
"use strict";

const root = document.querySelector("#reviewed-root");
if (root) setupReviewed(root);

function setupReviewed(root) {
  const sessionMeta = document.querySelector('meta[name="imperium-session"]');
  const session = sessionMeta ? sessionMeta.content : "";
  const tickets = { admit: 0, inspect: 0, read: 0, forget: 0, propose: 0 };
  let busy = false;
  let reviewId = "";
  let sourceText = "";
  let candidates = [];
  let selected = -1;

  const section = document.createElement("section");
  section.setAttribute("aria-labelledby", "reviewed-heading");
  const heading = document.createElement("h2");
  heading.id = "reviewed-heading";
  heading.textContent = "Reviewed planning admission";
  const scope = document.createElement("p");
  scope.textContent = "Current local source-fixture store. No account partition. This page does not open Gmail or Canvas, and it does not confirm signup or completion.";
  const status = document.createElement("p");
  status.id = "reviewed-status";
  status.setAttribute("role", "status");
  status.textContent = "No reviewed admission is copied on this page.";
  const sourceHeading = document.createElement("h3");
  sourceHeading.textContent = "Complete source";
  const sourceView = document.createElement("pre");
  sourceView.id = "reviewed-source";
  sourceView.textContent = "No complete source is copied on this page.";
  const candidateHeading = document.createElement("h3");
  candidateHeading.textContent = "Unverified candidates";
  const candidateNote = document.createElement("p");
  candidateNote.textContent = "Model titles and roles are not accepted. Choose one exact quote and citation. An empty list does not prove there are no obligations.";
  const candidateList = document.createElement("div");
  candidateList.id = "reviewed-candidates";

  const form = document.createElement("form");
  form.id = "reviewed-form";
  const idLine = document.createElement("p");
  idLine.id = "reviewed-id";
  idLine.textContent = "No review id yet.";
  const selectedQuote = document.createElement("p");
  selectedQuote.id = "reviewed-selected-quote";
  selectedQuote.textContent = "No candidate selected.";
  const title = textInput("reviewed-title", "title");
  const role = selectInput("reviewed-role", "role", ["", "assignment-due", "exam-sitting", "fixed-event", "registration-deadline", "reply-needed", "action-request"], "Select a role");
  const qualifierNone = document.createElement("input");
  qualifierNone.type = "radio";
  qualifierNone.name = "reviewed-qualifier-mode";
  qualifierNone.id = "reviewed-qualifier-none";
  qualifierNone.value = "none";
  qualifierNone.checked = true;
  const qualifierSubstring = document.createElement("input");
  qualifierSubstring.type = "radio";
  qualifierSubstring.name = "reviewed-qualifier-mode";
  qualifierSubstring.id = "reviewed-qualifier-substring";
  qualifierSubstring.value = "substring";
  const qualifierText = textInput("reviewed-qualifier-text", "qualifier substring of the selected quote");
  const applicability = selectInput("reviewed-applicability", "applicability", ["applicable", "contingent", "unknown"], "");
  applicability.input.value = "unknown";
  const signup = selectInput("reviewed-signup", "signup", ["not-required", "pending", "unknown"], "");
  signup.input.value = "unknown";
  const timeForm = selectInput("reviewed-time-form", "time_form", ["unresolved", "date", "instant"], "");
  timeForm.input.value = "unresolved";
  const date = textInput("reviewed-date", "date (YYYY-MM-DD, or empty)");
  const start = textInput("reviewed-start", "start (ISO seconds with Z or a numeric offset)");
  const end = textInput("reviewed-end", "end (ISO seconds with Z or a numeric offset)");
  const earliest = textInput("reviewed-earliest", "earliest (ISO seconds with Z or a numeric offset)");
  const deadline = textInput("reviewed-deadline", "deadline (ISO seconds with Z or a numeric offset, or empty)");
  const minutes = textInput("reviewed-minutes", "minutes (exact integer 1 through 2880, or empty)");
  const priority = textInput("reviewed-priority", "priority (exact integer 0 through 100)");
  const state = selectInput("reviewed-state", "state", ["", "open", "blocked", "complete"], "Select a state");
  const workKey = textInput("reviewed-work-key", "work_key (or empty)");
  const ack = document.createElement("input");
  ack.type = "checkbox";
  ack.id = "reviewed-ack";
  const ackLabel = document.createElement("label");
  ackLabel.htmlFor = "reviewed-ack";
  ackLabel.append(ack, document.createTextNode(" I reviewed the complete source and the assumptions in this form. This checkbox is not an authentication or identity proof."));
  const eligibility = document.createElement("p");
  eligibility.id = "reviewed-eligibility";
  eligibility.textContent = "Choose one candidate before admission.";
  const admitButton = button("reviewed-admit", "Admit for planning", "submit");
  const newIdButton = button("reviewed-new-id", "New review id", "button");
  const admitActions = document.createElement("div");
  admitActions.append(admitButton, newIdButton);
  form.append(idLine, selectedQuote, title.wrap, role.wrap, radioRow(qualifierNone, "No qualifier"), radioRow(qualifierSubstring, "Qualifier is an exact substring"), qualifierText.wrap, applicability.wrap, signup.wrap, timeForm.wrap, date.wrap, start.wrap, end.wrap, earliest.wrap, deadline.wrap, minutes.wrap, priority.wrap, state.wrap, workKey.wrap, ackLabel, eligibility, admitActions);

  const clearButton = button("reviewed-clear", "Clear this page", "button");
  const inspectHeading = document.createElement("h3");
  inspectHeading.textContent = "Metadata";
  const limit = textInput("reviewed-limit", "metadata limit (integer 1 through 100)");
  const inspectButton = button("reviewed-inspect", "Inspect metadata", "button");
  const itemsBox = document.createElement("div");
  itemsBox.id = "reviewed-items";
  const readButton = button("reviewed-read", "Read selected", "button");
  const forgetButton = button("reviewed-forget", "Forget selected", "button");
  const readBox = document.createElement("div");
  readBox.id = "reviewed-read-result";
  const proposeHeading = document.createElement("h3");
  proposeHeading.textContent = "Proposal for selected rows";
  const now = textInput("reviewed-now", "now (ISO seconds with Z or a numeric offset)");
  const until = textInput("reviewed-until", "until (ISO seconds with Z or a numeric offset)");
  const proposeButton = button("reviewed-propose", "Propose selected", "button");
  const proposalBox = document.createElement("div");
  proposalBox.id = "reviewed-proposal";
  const proposeNote = document.createElement("p");
  proposeNote.textContent = "A proposal covers the selected reviewed rows only. It is not a signup confirmation, a completion count, or a complete personal schedule.";

  section.append(heading, scope, status, sourceHeading, sourceView, candidateHeading, candidateNote, candidateList, form, clearButton, inspectHeading, limit.wrap, inspectButton, itemsBox, readButton, forgetButton, readBox, proposeHeading, proposeNote, now.wrap, until.wrap, proposeButton, proposalBox);
  root.append(section);
  paintControls();

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    admit();
  });
  form.addEventListener("input", () => { refreshPreview(); paintControls(); });
  form.addEventListener("change", () => { refreshPreview(); paintControls(); });
  newIdButton.addEventListener("click", () => {
    if (busy) return;
    if (!mintId()) return;
    status.textContent = "New review id. Keep it to retry this same body. Use it again only after New review id if the body changes.";
  });
  clearButton.addEventListener("click", () => wipe("Displayed review was cleared. The store was not changed."));
  inspectButton.addEventListener("click", inspect);
  readButton.addEventListener("click", readSelected);
  forgetButton.addEventListener("click", forgetSelected);
  proposeButton.addEventListener("click", proposeSelected);
  window.addEventListener("imperium-obligation-candidates", onCandidates);
  window.addEventListener("imperium-obligation-clear", () => wipe("Displayed review was cleared. The store was not changed."));

  function onCandidates(event) {
    invalidate();
    resetAdmission();
    const detail = event.detail;
    if (!detail || typeof detail !== "object" || typeof detail.complete_source !== "string" || !Array.isArray(detail.candidates)) {
      sourceText = "";
      candidates = [];
      selected = -1;
      sourceView.textContent = "No complete source is copied on this page.";
      candidateList.replaceChildren();
      status.textContent = "Candidate event was not used. No review was admitted.";
      return;
    }
    sourceText = detail.complete_source;
    sourceView.textContent = sourceText;
    candidates = [];
    detail.candidates.forEach((row) => {
      const copied = copyCandidate(row);
      if (copied) candidates.push(copied);
    });
    renderCandidates();
    const skipped = detail.candidates.length - candidates.length;
    status.textContent = candidates.length
      ? "Unverified candidates are listed. Model titles and roles were not copied into the form."
      : "No usable candidates were listed. This does not prove there are no obligations.";
    if (skipped) status.textContent += " " + skipped + " candidate rows were not shown because quote or citation was not usable.";
    refreshPreview();
  }

  function wipe(message) {
    invalidate();
    sourceText = "";
    candidates = [];
    selected = -1;
    sourceView.textContent = "No complete source is copied on this page.";
    candidateList.replaceChildren();
    itemsBox.replaceChildren();
    readBox.replaceChildren();
    proposalBox.replaceChildren();
    resetAdmission();
    limit.input.value = "";
    now.input.value = "";
    until.input.value = "";
    status.textContent = message;
  }

  function resetAdmission() {
    reviewId = "";
    selected = -1;
    selectedQuote.textContent = "No candidate selected.";
    idLine.textContent = "No review id yet.";
    title.input.value = "";
    role.input.value = "";
    qualifierNone.checked = true;
    qualifierText.input.value = "";
    applicability.input.value = "unknown";
    signup.input.value = "unknown";
    timeForm.input.value = "unresolved";
    date.input.value = "";
    start.input.value = "";
    end.input.value = "";
    earliest.input.value = "";
    deadline.input.value = "";
    minutes.input.value = "";
    priority.input.value = "";
    state.input.value = "";
    workKey.input.value = "";
    ack.checked = false;
    eligibility.textContent = "Choose one candidate before admission.";
    paintControls();
  }

  function renderCandidates() {
    candidateList.replaceChildren();
    candidates.forEach((row, index) => {
      const choice = document.createElement("label");
      const radio = document.createElement("input");
      radio.type = "radio";
      radio.name = "reviewed-candidate";
      radio.value = String(index);
      radio.addEventListener("change", () => {
        selected = index;
        selectedQuote.textContent = row.quote;
        refreshPreview();
      });
      const text = document.createElement("span");
      text.textContent = "Unverified model role " + row.modelRole + ". Unverified model title " + row.modelTitle + ". Model time text " + (row.timeText === null ? "none" : row.timeText) + ".";
      const quote = document.createElement("blockquote");
      quote.textContent = row.quote;
      choice.append(radio, text, quote);
      candidateList.append(choice);
    });
  }

  function refreshPreview() {
    const choice = currentCandidate();
    if (!choice) {
      eligibility.textContent = "Choose one candidate before admission.";
      return;
    }
    const built = buildHuman(choice.quote);
    if (built.fault) {
      eligibility.textContent = "Local check: " + built.fault + ". Nothing was sent.";
      return;
    }
    if (!citationMatches(choice)) {
      eligibility.textContent = "Citation does not match the copied source bytes. Nothing was sent.";
      return;
    }
    const reasons = ineligibleReasons(built.human);
    eligibility.textContent = reasons.length
      ? "Local schedule_eligible: no. " + reasons.join(", ") + ". An ineligible row can still be admitted. This is not a server result."
      : "Local schedule_eligible: yes. This is not a server result.";
  }

  async function admit() {
    const choice = currentCandidate();
    if (!choice) {
      status.textContent = "Choose one exact candidate before admission.";
      return;
    }
    const built = buildHuman(choice.quote);
    if (built.fault) {
      status.textContent = "Admit was not sent. Local check: " + built.fault + ".";
      refreshPreview();
      return;
    }
    if (!citationMatches(choice)) {
      status.textContent = "Admit was not sent. The citation does not match the copied source bytes.";
      return;
    }
    if (!ack.checked) {
      status.textContent = "Admit was not sent. The source acknowledgement is still unchecked.";
      return;
    }
    if (!reviewId && !mintId()) return;
    const ticket = begin("admit");
    if (!ticket) return;
    const body = { cmd: "review-admit", review_id: reviewId, citation: choice.citation, quote: choice.quote, human: built.human };
    try {
      const payload = await post(body);
      if (ticket !== tickets.admit) return;
      if (payload.status === "rejected" || payload.status === "refused") {
        status.textContent = "Admit was refused: " + reasonText(payload) + ". The review id was kept.";
        if (String(payload.reason || "").indexOf("already used") !== -1) {
          status.textContent += " Use New review id after changing the body.";
        }
        return;
      }
      const eligible = payload.schedule_eligible === true ? "yes" : "no";
      const again = payload.idempotent === true ? " The same id and body reused the stored row." : " A new row was requested.";
      status.textContent = "Admitted " + textOr(payload.id, reviewId) + ". schedule_eligible: " + eligible + ". Standing: " + textOr(payload.standing, "human-admitted-planning") + ". Authority: " + textOr(payload.authority, "proposal-only") + ". Scope: " + textOr(payload.scope, "current local source-fixture store; no account partition") + "." + again;
    } catch (_) {
      if (ticket !== tickets.admit) return;
      status.textContent = "Admit response was not read. The same review id was kept so an identical retry can be safe. Whether the store wrote a row is unknown.";
    } finally {
      finish("admit", ticket);
    }
  }

  async function inspect() {
    const parsed = exactInt(limit.input.value, 1, 100);
    if (parsed === null) {
      status.textContent = "Inspect was not sent. Enter an integer limit from 1 through 100.";
      return;
    }
    const ticket = begin("inspect");
    if (!ticket) return;
    try {
      const payload = await post({ cmd: "review-inspect", limit: parsed });
      if (ticket !== tickets.inspect) return;
      itemsBox.replaceChildren();
      if (payload.status === "rejected" || payload.status === "refused" || !Array.isArray(payload.items)) {
        status.textContent = "Metadata was not returned: " + reasonText(payload) + ".";
        return;
      }
      payload.items.forEach((item) => itemsBox.append(metadataRow(item)));
      readBox.replaceChildren();
      proposalBox.replaceChildren();
      status.textContent = payload.items.length
        ? "Metadata only. Select ids, then Read, Forget, or Propose. Forgotten rows stay listed."
        : "Metadata response had no rows. This is not a list of every obligation.";
      if (payload.truncated === true) status.textContent += " More rows exist beyond this limit; this list is truncated.";
    } catch (_) {
      if (ticket !== tickets.inspect) return;
      status.textContent = "Metadata response was not read. The store was not changed by this page.";
    } finally {
      finish("inspect", ticket);
    }
  }

  async function readSelected() {
    const ids = selectedIds();
    if (!ids) return;
    const ticket = begin("read");
    if (!ticket) return;
    try {
      const payload = await post({ cmd: "review-read", ids: ids });
      if (ticket !== tickets.read) return;
      renderRead(payload);
    } catch (_) {
      if (ticket !== tickets.read) return;
      status.textContent = "Read response was not read. No substitute rows were shown.";
      readBox.replaceChildren();
    } finally {
      finish("read", ticket);
    }
  }

  async function forgetSelected() {
    const ids = selectedIds();
    if (!ids) return;
    if (ids.length !== 1) {
      status.textContent = "Forget was not sent. Select exactly one id.";
      return;
    }
    const ticket = begin("forget");
    if (!ticket) return;
    try {
      const payload = await post({ cmd: "review-forget", id: ids[0] });
      if (ticket !== tickets.forget) return;
      if (payload.status === "rejected" || payload.status === "refused") {
        status.textContent = "Forget was refused: " + reasonText(payload) + ".";
        return;
      }
      readBox.replaceChildren();
      proposalBox.replaceChildren();
      status.textContent = "Id " + textOr(payload.id, ids[0]) + ". Retrieval: " + textOr(payload.retrieval, "excluded") + ". Purge: " + textOr(payload.purge, "not-run") + ". Inspect again for metadata.";
    } catch (_) {
      if (ticket !== tickets.forget) return;
      status.textContent = "Forget response was not read. Whether the store excluded the id is unknown. The review id for admission was not changed.";
    } finally {
      finish("forget", ticket);
    }
  }

  async function proposeSelected() {
    const ids = selectedIds();
    if (!ids) return;
    if (!validInstant(now.input.value) || !validInstant(until.input.value)) {
      status.textContent = "Propose was not sent. now and until need explicit ISO seconds with Z or a numeric offset.";
      return;
    }
    const nowMs = instantUtc(now.input.value);
    const untilMs = instantUtc(until.input.value);
    if (nowMs === null || untilMs === null || untilMs <= nowMs) {
      status.textContent = "Propose was not sent. until must be later than now. No timezone was inferred.";
      return;
    }
    const ticket = begin("propose");
    if (!ticket) return;
    try {
      const payload = await post({ cmd: "review-propose", ids: ids, now: now.input.value, until: until.input.value });
      if (ticket !== tickets.propose) return;
      renderProposal(payload);
    } catch (_) {
      if (ticket !== tickets.propose) return;
      status.textContent = "Proposal response was not read. No proposal was shown.";
      proposalBox.replaceChildren();
    } finally {
      finish("propose", ticket);
    }
  }

  function renderRead(payload) {
    readBox.replaceChildren();
    if (payload.status === "rejected" || payload.status === "refused") {
      status.textContent = "Read was refused: " + reasonText(payload) + ".";
      return;
    }
    line(readBox, "Authority: " + textOr(payload.authority, "proposal-only") + ". Scope: " + textOr(payload.scope, "current local source-fixture store; no account partition") + ".");
    const rows = Array.isArray(payload.rows) ? payload.rows : [];
    const omitted = Array.isArray(payload.omitted) ? payload.omitted : [];
    if (!rows.length) line(readBox, "No current rows were returned.");
    rows.forEach((row) => {
      const block = document.createElement("div");
      line(block, "Id " + textOr(row.id, "unavailable") + ". Standing: " + textOr(row.standing, "human-admitted-planning") + ".");
      const quote = document.createElement("blockquote");
      quote.textContent = typeof row.quote === "string" ? row.quote : "";
      block.append(quote);
      line(block, "Human: " + fieldList(row.human));
      const normalized = row.normalized || {};
      const reasons = Array.isArray(normalized.ineligible_reasons) ? normalized.ineligible_reasons.map(String) : [];
      line(block, "schedule_eligible: " + (normalized.schedule_eligible === true ? "yes" : "no") + (reasons.length ? ". " + reasons.join(", ") : "."));
      readBox.append(block);
    });
    line(readBox, omitted.length ? "Omitted:" : "Omitted: none.");
    omitted.forEach((row) => line(readBox, textOr(row.id, "unavailable") + " · " + textOr(row.reason, "unavailable")));
    status.textContent = "Read shows the selected ids only.";
  }

  function renderProposal(payload) {
    proposalBox.replaceChildren();
    if (payload.status === "rejected" || payload.status === "refused") {
      status.textContent = "Proposal was refused: " + reasonText(payload) + ".";
      return;
    }
    line(proposalBox, "Authority: " + textOr(payload.authority, "proposal-only") + ". Scope: " + textOr(payload.scope, "current local source-fixture store; no account partition") + ".");
    line(proposalBox, "Coverage: " + textOr(payload.coverage, "selected human-reviewed rows only; not a complete personal schedule") + ".");
    line(proposalBox, "Feasible for the selected reviewed inputs: " + (payload.feasible_for_selected_reviewed_inputs === true ? "yes" : "no") + ". This is not evidence that there are no obligations.");
    line(proposalBox, Array.isArray(payload.effects) && payload.effects.length === 0 ? "Effects: none." : "Effects were returned and are listed as text only.");
    if (Array.isArray(payload.effects)) payload.effects.forEach((effect) => line(proposalBox, "Effect: " + JSON.stringify(effect)));
    const omitted = Array.isArray(payload.omitted) ? payload.omitted : [];
    const conflicts = Array.isArray(payload.conflicts) ? payload.conflicts : [];
    const ineligible = Array.isArray(payload.ineligible) ? payload.ineligible : [];
    line(proposalBox, omitted.length ? "Omitted:" : "Omitted: none.");
    omitted.forEach((row) => line(proposalBox, textOr(row.id, "unavailable") + " · " + textOr(row.reason, "unavailable")));
    line(proposalBox, conflicts.length ? "Conflicts:" : "Conflicts: none. No winner is chosen.");
    conflicts.forEach((row) => line(proposalBox, (Array.isArray(row.ids) ? row.ids.map(String).join(", ") : "unavailable") + " · " + textOr(row.reason, "unavailable")));
    line(proposalBox, ineligible.length ? "Ineligible selected ids:" : "Ineligible selected ids: none.");
    ineligible.forEach((id) => line(proposalBox, String(id)));
    const proposal = payload.proposal && typeof payload.proposal === "object" ? payload.proposal : {};
    line(proposalBox, "Proposal status: " + textOr(proposal.status, "unavailable") + ". All placed: " + (proposal.all_placed === true ? "yes" : "no") + ". Optimality: " + textOr(proposal.optimality, "not-proven") + ".");
    const blocks = Array.isArray(proposal.blocks) ? proposal.blocks : [];
    line(proposalBox, blocks.length ? "Blocks:" : "Blocks: none.");
    blocks.forEach((block) => line(proposalBox, [block.kind, block.id, block.title, block.start, block.end].map((part) => part == null ? "" : String(part)).join(" · ")));
    const unmet = Array.isArray(proposal.unmet) ? proposal.unmet : [];
    line(proposalBox, unmet.length ? "Unmet:" : "Unmet: none.");
    unmet.forEach((row) => line(proposalBox, textOr(row.id, "unavailable") + " · remaining minutes " + (row.remaining_minutes == null ? "none" : String(row.remaining_minutes)) + " · " + textOr(row.reason, "unavailable")));
    const overlaps = Array.isArray(proposal.hard_conflicts) ? proposal.hard_conflicts : [];
    line(proposalBox, overlaps.length ? "Hard overlaps:" : "Hard overlaps: none.");
    overlaps.forEach((pair) => line(proposalBox, Array.isArray(pair) ? pair.map(String).join(", ") : String(pair)));
    status.textContent = "Proposal shown for the selected ids only. No signup or completion count is displayed.";
  }

  function metadataRow(item) {
    const row = document.createElement("label");
    if (!item || typeof item.id !== "string" || typeof item.source_id !== "string") {
      row.textContent = "Metadata row was not selectable.";
      return row;
    }
    const box = document.createElement("input");
    box.type = "checkbox";
    box.value = item.id;
    const text = document.createElement("span");
    let forgotten = "unspecified";
    if (item.forgotten === true || item.forgotten === 1) forgotten = "yes";
    if (item.forgotten === false || item.forgotten === 0) forgotten = "no";
    text.textContent = "id " + item.id + " · source " + item.source_id + " · forgotten " + forgotten;
    row.append(box, text);
    return row;
  }

  function selectedIds() {
    const ids = [];
    itemsBox.querySelectorAll('input[type="checkbox"]:checked').forEach((box) => ids.push(box.value));
    if (!ids.length) {
      status.textContent = "Select at least one metadata id. An empty selection is not sent.";
      return null;
    }
    if (ids.length > 100 || new Set(ids).size !== ids.length) {
      status.textContent = "Select at most 100 distinct ids.";
      return null;
    }
    return ids;
  }

  function currentCandidate() {
    return selected >= 0 && selected < candidates.length ? candidates[selected] : null;
  }

  function buildHuman(quote) {
    const human = {
      title: title.input.value,
      role: role.input.value,
      qualifier: qualifierNone.checked ? null : qualifierText.input.value,
      applicability: applicability.input.value,
      signup: signup.input.value,
      time_form: timeForm.input.value,
      date: emptyToNull(date.input.value),
      start: emptyToNull(start.input.value),
      end: emptyToNull(end.input.value),
      earliest: emptyToNull(earliest.input.value),
      deadline: emptyToNull(deadline.input.value),
      minutes: emptyToNull(minutes.input.value),
      priority: priority.input.value,
      state: state.input.value,
      work_key: emptyToNull(workKey.input.value),
    };
    if (human.minutes !== null) {
      const parsed = integerValue(human.minutes, 1, 2880);
      if (parsed.fault) return parsed;
      human.minutes = parsed.value;
    }
    const parsedPriority = integerValue(human.priority, 0, 100);
    if (parsedPriority.fault) return parsedPriority;
    human.priority = parsedPriority.value;
    return { human: human, fault: humanFault(quote, human) };
  }

  function citationMatches(choice) {
    const citation = choice.citation;
    const keys = ["source_id", "revision", "sha256", "grant_generation", "start", "end", "offset_basis"];
    if (!citation || keys.some((key) => !Object.prototype.hasOwnProperty.call(citation, key))) return false;
    if (typeof citation.source_id !== "string" || typeof citation.revision !== "string" || typeof citation.sha256 !== "string") return false;
    if (citation.offset_basis !== "utf8-bytes") return false;
    if (!Number.isInteger(citation.grant_generation) || !Number.isInteger(citation.start) || !Number.isInteger(citation.end)) return false;
    if (utf8Size(choice.quote) === null || utf8Size(sourceText) === null) return false;
    const quoteBytes = new TextEncoder().encode(choice.quote);
    if (quoteBytes.length < 1 || quoteBytes.length > 768) return false;
    if (citation.start < 0 || citation.end <= citation.start || citation.end > new TextEncoder().encode(sourceText).length) return false;
    const slice = new TextEncoder().encode(sourceText).slice(citation.start, citation.end);
    if (slice.length !== quoteBytes.length) return false;
    for (let index = 0; index < slice.length; index += 1) {
      if (slice[index] !== quoteBytes[index]) return false;
    }
    return true;
  }

  function mintId() {
    if (!window.crypto || typeof window.crypto.randomUUID !== "function") {
      status.textContent = "A review id was not created. Admission was not sent.";
      return false;
    }
    reviewId = window.crypto.randomUUID();
    idLine.textContent = reviewId;
    return true;
  }

  function begin(name) {
    if (busy) return 0;
    busy = true;
    tickets[name] += 1;
    paintControls();
    return tickets[name];
  }

  function finish(name, ticket) {
    if (tickets[name] !== ticket) return;
    busy = false;
    paintControls();
  }

  function invalidate() {
    Object.keys(tickets).forEach((name) => { tickets[name] += 1; });
    busy = false;
    paintControls();
  }

  function paintControls() {
    section.querySelectorAll("button").forEach((control) => {
      control.disabled = control.id === "reviewed-clear" ? false : busy || (control.id === "reviewed-admit" && !ack.checked);
    });
  }

  async function post(body) {
    const response = await fetch("/api", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Imperium-Session": session,
      },
      body: JSON.stringify(body),
      cache: "no-store",
      redirect: "error",
    });
    const payload = await response.json();
    if (!payload || typeof payload !== "object" || Array.isArray(payload)) throw new Error("payload");
    return payload;
  }
}

function copyCandidate(row) {
  if (!row || typeof row !== "object" || typeof row.quote !== "string" || !row.citation || typeof row.citation !== "object") return null;
  const citation = row.citation;
  return {
    modelTitle: typeof row.title === "string" ? row.title : "",
    modelRole: typeof row.role === "string" ? row.role : "",
    timeText: typeof row.time_text === "string" ? row.time_text : null,
    quote: row.quote,
    citation: {
      source_id: citation.source_id,
      revision: citation.revision,
      sha256: citation.sha256,
      grant_generation: citation.grant_generation,
      start: citation.start,
      end: citation.end,
      offset_basis: citation.offset_basis,
    },
  };
}

function humanFault(quote, human) {
  const keys = ["title", "role", "qualifier", "applicability", "signup", "time_form", "date", "start", "end", "earliest", "deadline", "minutes", "priority", "state", "work_key"];
  if (keys.some((key) => !Object.prototype.hasOwnProperty.call(human, key))) return "schema";
  if (textFault(human.title, 1, 256)) return textFault(human.title, 1, 256);
  if (!["assignment-due", "exam-sitting", "fixed-event", "registration-deadline", "reply-needed", "action-request"].includes(human.role)) return "schema";
  if (human.qualifier !== null) {
    if (typeof human.qualifier !== "string" || human.qualifier.indexOf("\u0000") !== -1 || utf8Size(human.qualifier) === null) return "schema";
    const qualifierSize = utf8Size(human.qualifier);
    if (qualifierSize === 0) return "schema";
    if (qualifierSize > 768) return "bounds";
    if (!quote.includes(human.qualifier)) return "quote";
  }
  if (!["applicable", "contingent", "unknown"].includes(human.applicability)) return "schema";
  if (!["not-required", "pending", "unknown"].includes(human.signup)) return "schema";
  if (!["unresolved", "date", "instant"].includes(human.time_form)) return "schema";
  const timeFault = timesFault(human);
  if (timeFault) return timeFault;
  if (["exam-sitting", "fixed-event"].includes(human.role) && human.time_form === "instant" && human.minutes !== null) return "schema";
  if (human.minutes !== null && !Number.isInteger(human.minutes)) return "schema";
  if (human.minutes !== null && (human.minutes < 1 || human.minutes > 2880)) return "bounds";
  if (!Number.isInteger(human.priority) || human.priority < 0 || human.priority > 100) return human.priority < 0 || human.priority > 100 ? "bounds" : "schema";
  if (!["open", "blocked", "complete"].includes(human.state)) return "schema";
  if (human.work_key !== null) {
    const keyFault = textFault(human.work_key, 1, 80);
    if (keyFault) return keyFault;
    if (human.work_key.trim() === "") return "schema";
  }
  return null;
}

function timesFault(human) {
  const instants = ["start", "end", "earliest", "deadline"];
  if (human.time_form === "unresolved") {
    if (human.date !== null || instants.some((name) => human[name] !== null)) return "schema";
    return null;
  }
  if (human.time_form === "date") {
    if (instants.some((name) => human[name] !== null)) return "schema";
    if (human.date === null) return "schema";
    if (!validDate(human.date)) return "time";
    return null;
  }
  if (human.date !== null) return "schema";
  if (["exam-sitting", "fixed-event"].includes(human.role)) {
    if (human.earliest !== null || human.deadline !== null) return "schema";
    if (!validInstant(human.start) || !validInstant(human.end)) return "time";
    const start = instantUtc(human.start);
    const end = instantUtc(human.end);
    if (start === null || end === null) return "time";
    if (end <= start) return "range";
    return null;
  }
  if (human.start !== null || human.end !== null) return "schema";
  if (!validInstant(human.earliest)) return "time";
  if (human.deadline !== null && !validInstant(human.deadline)) return "time";
  const earliest = instantUtc(human.earliest);
  const deadline = human.deadline === null ? null : instantUtc(human.deadline);
  if (earliest === null || (human.deadline !== null && deadline === null)) return "time";
  if (deadline !== null && deadline < earliest) return "range";
  return null;
}

function ineligibleReasons(human) {
  const reasons = [];
  if (human.applicability === "contingent") reasons.push("applicability-contingent");
  else if (human.applicability === "unknown") reasons.push("applicability-unknown");
  if (human.time_form === "unresolved") reasons.push("time-unresolved");
  else if (human.time_form === "date") reasons.push("time-date");
  if (human.signup === "pending") reasons.push("signup-pending");
  if (human.role === "exam-sitting" && human.signup === "unknown") reasons.push("exam-signup-unknown");
  if (human.role === "fixed-event" && human.signup === "unknown") reasons.push("event-signup-unknown");
  if (human.role === "fixed-event" && human.state !== "open") reasons.push("event-state-not-open");
  if (!["exam-sitting", "fixed-event"].includes(human.role) && human.minutes === null) reasons.push("minutes-unknown");
  return reasons;
}

function textFault(value, min, max) {
  if (typeof value !== "string" || value.indexOf("\u0000") !== -1) return "schema";
  const size = utf8Size(value);
  if (size === null) return "schema";
  if (size < min || size > max) return "bounds";
  return null;
}

function validDate(value) {
  if (typeof value !== "string" || !/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(value)) return false;
  const year = Number(value.slice(0, 4));
  const month = Number(value.slice(5, 7));
  const day = Number(value.slice(8, 10));
  if (year < 1 || year > 9999 || month < 1 || month > 12) return false;
  const utc = new Date(Date.UTC(year, month - 1, day));
  return utc.getUTCFullYear() === year && utc.getUTCMonth() === month - 1 && utc.getUTCDate() === day;
}

function validInstant(value) {
  if (typeof value !== "string" || !/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(Z|[+-][0-9]{2}:[0-9]{2})$/.test(value)) return false;
  const clock = value.slice(11, 19);
  const hour = Number(clock.slice(0, 2));
  const minute = Number(clock.slice(3, 5));
  const second = Number(clock.slice(6, 8));
  if (hour > 23 || minute > 59 || second > 59) return false;
  if (!validDate(value.slice(0, 10))) return false;
  const suffix = value.slice(19);
  if (suffix === "-00:00") return false;
  if (suffix !== "Z" && (Number(suffix.slice(1, 3)) > 23 || Number(suffix.slice(4)) > 59)) return false;
  return instantUtc(value) !== null;
}

function instantUtc(value) {
  if (!/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(Z|[+-][0-9]{2}:[0-9]{2})$/.test(value)) return null;
  const year = Number(value.slice(0, 4));
  const month = Number(value.slice(5, 7));
  const day = Number(value.slice(8, 10));
  const hour = Number(value.slice(11, 13));
  const minute = Number(value.slice(14, 16));
  const second = Number(value.slice(17, 19));
  const suffix = value.slice(19);
  let offset = 0;
  if (suffix !== "Z") offset = (suffix[0] === "-" ? -1 : 1) * (Number(suffix.slice(1, 3)) * 60 + Number(suffix.slice(4)));
  const wall = Date.UTC(year, month - 1, day, hour, minute, second);
  const check = new Date(wall);
  if (check.getUTCFullYear() !== year || check.getUTCMonth() !== month - 1 || check.getUTCDate() !== day) return null;
  return wall - offset * 60000;
}

function integerValue(value, min, max) {
  if (typeof value !== "string" || !/^-?(0|[1-9][0-9]*)$/.test(value)) return { fault: "schema" };
  const parsed = Number(value);
  if (!Number.isInteger(parsed)) return { fault: "schema" };
  if (parsed < min || parsed > max) return { fault: "bounds" };
  return { value: parsed };
}

function exactInt(value, min, max) {
  const parsed = integerValue(value, min, max);
  return parsed.fault ? null : parsed.value;
}

function emptyToNull(value) {
  return value === "" ? null : value;
}

function utf8Size(text) {
  for (let index = 0; index < text.length; index += 1) {
    const code = text.charCodeAt(index);
    const loneHigh = code >= 0xD800 && code <= 0xDBFF && (index + 1 >= text.length || text.charCodeAt(index + 1) < 0xDC00 || text.charCodeAt(index + 1) > 0xDFFF);
    const loneLow = code >= 0xDC00 && code <= 0xDFFF && (index === 0 || text.charCodeAt(index - 1) < 0xD800 || text.charCodeAt(index - 1) > 0xDBFF);
    if (loneHigh || loneLow) return null;
  }
  return new TextEncoder().encode(text).length;
}

function fieldList(human) {
  if (!human || typeof human !== "object") return "unavailable";
  return ["title", "role", "qualifier", "applicability", "signup", "time_form", "date", "start", "end", "earliest", "deadline", "minutes", "priority", "state", "work_key"]
    .map((key) => key + "=" + (human[key] == null ? "null" : String(human[key])))
    .join("; ");
}

function reasonText(payload) {
  return typeof payload.reason === "string" && payload.reason ? payload.reason : "unavailable";
}

function textOr(value, fallback) {
  return typeof value === "string" && value ? value : fallback;
}

function line(parent, text) {
  const row = document.createElement("p");
  row.textContent = text;
  parent.append(row);
}

function button(id, text, type) {
  const control = document.createElement("button");
  control.id = id;
  control.type = type;
  control.textContent = text;
  return control;
}

function textInput(id, labelText) {
  const input = document.createElement("input");
  input.type = "text";
  input.id = id;
  input.autocomplete = "off";
  return labeled(id, labelText, input);
}

function selectInput(id, labelText, values, blankLabel) {
  const input = document.createElement("select");
  input.id = id;
  values.forEach((value) => {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = value === "" ? blankLabel : value;
    input.append(option);
  });
  return labeled(id, labelText, input);
}

function labeled(id, labelText, input) {
  const wrap = document.createElement("div");
  const label = document.createElement("label");
  label.htmlFor = id;
  label.textContent = labelText;
  wrap.append(label, input);
  return { wrap: wrap, input: input };
}

function radioRow(input, text) {
  const label = document.createElement("label");
  label.append(input, document.createTextNode(" " + text));
  return label;
}

})();
