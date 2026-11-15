const CANNED_INTENT = {
  venue: "Synthetic Tea Room",
  date: "2030-06-12",
  time: "18:00",
  timezone: "America/Chicago",
  party_size: 2,
  valid_seconds: 900,
};

const chatTheme = document.querySelector("#chat-theme");
const chatThemeRoot = document.querySelector("html");
const chatThemeStatus = document.querySelector("#chat-theme-status");
let savedChatTheme = chatThemeRoot.getAttribute("data-chat-theme") === "light" ? "light" : "dark";
chatTheme.value = savedChatTheme;

chatTheme.addEventListener("change", async () => {
  const theme = chatTheme.value;
  chatTheme.disabled = true;
  chatThemeStatus.textContent = "";
  try {
    const saved = await request({ cmd: "chat-appearance-set", theme });
    if (saved.status !== "saved" || saved.theme !== theme) throw new Error("appearance");
    savedChatTheme = theme;
    chatThemeRoot.setAttribute("data-chat-theme", theme);
  } catch {
    chatThemeStatus.textContent = "Could not save appearance.";
  } finally {
    chatTheme.value = savedChatTheme;
    chatTheme.disabled = false;
  }
});

const sessionMeta = document.querySelector('meta[name="imperium-session"]');
const session = sessionMeta ? sessionMeta.content : "";
const stateLabel = document.querySelector("#state-label");
const result = document.querySelector("#result");
const taskId = document.querySelector("#task-id");
const grantId = document.querySelector("#grant-id");
const grantCapability = document.querySelector("#grant-capability");
const checkValue = document.querySelector("#check-value");
const modelBadge = document.querySelector("#model-badge");
const modelStart = document.querySelector("#model-start");
const modelStop = document.querySelector("#model-stop");
const chatForm = document.querySelector("#chat-form");
const composerAdd = document.querySelector("#composer-add");
const composerAddSummary = document.querySelector("#composer-add-summary");
let pendingComposerPicker = null;

function openAttachmentPicker(input, fromComposer = false) {
  pendingComposerPicker = fromComposer ? {input, ticket: chatTicket} : null;
  if (fromComposer) composerAdd.open = false;
  input.click();
}

function bindComposerPicker(buttonId, input, onChange) {
  document.querySelector("#" + buttonId).addEventListener("click", () => openAttachmentPicker(input, true));
  input.addEventListener("change", () => {
    if (pendingComposerPicker?.input === input) pendingComposerPicker = null;
    return onChange();
  });
  input.addEventListener("cancel", () => {
    const picker = pendingComposerPicker;
    if (picker?.input !== input) return;
    pendingComposerPicker = null;
    if (picker.ticket === chatTicket) composerAddSummary.focus();
  });
}

composerAdd.addEventListener("keydown", event => {
  if (event.defaultPrevented || event.key !== "Escape" || !composerAdd.open) return;
  event.preventDefault();
  composerAdd.open = false;
  composerAddSummary.focus();
});
const chatActivity = document.querySelector("#chat-activity");
const pendingReviewPanel = document.querySelector("#chat-pending-reviews");
const pendingReviewStatus = document.querySelector("#chat-pending-review-status");
const pendingReviewList = document.querySelector("#chat-pending-review-list");
pendingReviewPanel.addEventListener("toggle", renderPendingChatReviewPanel);
const cancelInstructorButton = document.querySelector("#chat-cancel-instructor");
cancelInstructorButton.addEventListener("click", () => {
  if (!cancelInstructorButton.hidden) cancelInstructorLookup();
});
const chatText = document.querySelector("#chat-text");
const chatSend = document.querySelector("#chat-send");
const chatClear = document.querySelector("#chat-clear");
const transcript = document.querySelector("#chat-transcript");
let pendingReviewFocus = null;
transcript.addEventListener("keydown", event => {
  const route = pendingReviewFocus;
  if (event.defaultPrevented || event.key !== "Escape" || !route || event.target !== route.control ||
      !route.jump.isConnected || !currentPendingReviewControl(route.control)) return;
  event.preventDefault();
  pendingReviewFocus = null;
  route.jump.focus();
});
const accountSetup = document.querySelector("#account-setup");
const openAccountSetup = document.querySelector("#open-account-setup");
const setupCanvas = document.querySelector("#setup-canvas");
const setupCanvasStatus = document.querySelector("#setup-canvas-status");
const setupCanvasInstructor = document.querySelector("#setup-canvas-instructor");
const setupGmail = document.querySelector("#setup-gmail");
const setupGmailStatus = document.querySelector("#setup-gmail-status");
const setupGmailDisconnect = document.querySelector("#setup-gmail-disconnect");
let gmailSetupPendingGeneration = null;
const setupGmailSave = document.querySelector("#setup-gmail-save");
const setupGmailSaved = document.querySelector("#setup-gmail-saved");
const setupAccountStatus = document.querySelector("#setup-account-status");
const setupInboxPreview = document.querySelector("#setup-inbox-preview");
const gmailInboxButtons = Object.fromEntries(["connect", "status", "read", "read-label", "disconnect"]
  .map(action => [action, document.querySelector("#inbox-" + action)]));
const googleCalendarButtons = Object.fromEntries(["connect", "status", "read", "disconnect"]
  .map(action => [action, document.querySelector("#calendar-" + action)]));
const pendingGoogleReaderReturns = new Map();
const setupCalendarPlan = document.querySelector("#setup-calendar-plan");
const setupCalendar = document.querySelector("#setup-calendar");
const setupBrowserText = document.querySelector("#setup-browser-text-review");
const foregroundReview = document.querySelector("#foreground-review");
const setupForeground = document.querySelector("#setup-foreground");
const setupForegroundApp = document.querySelector("#setup-foreground-app");
const setupForegroundReview = document.querySelector("#setup-foreground-review");
const foregroundAppNames = Object.freeze({chrome:"Google Chrome",finder:"Finder",terminal:"Terminal",xcode:"Xcode"});
const skipAccountSetup = document.querySelector("#skip-account-setup");
let profileTicket = 0;
let speechTicket = 0;
let speechBusy = false;
let speechURL = null;
let profileFindTicket = 0;
let profileFindBusy = false;
let profileEdit = "";
let profileBusy = false;
let obligationTicket = 0;
let obligationLoaded = false;
let obligationBusy = false;
let dayTicket = 0;
let sourceTicket = 0;
let sourceBusy = false;
let sourceLoaded = false;
let grantedId = "";
let selectedTask = "";
let selectedGrant = "";
let modelState = "unknown";
let modelTicket = 0;
let chatTicket = 0;
let pendingProfessorWording = null;
let assignmentProfessorDraft = null;
let lastCanvasDeadlineReview = null;
let currentCanvasQuestions = null;
let pendingProfessorCourse = null;
let setAsideProfessorWording = null;
let pendingProfessorLookup = null;
let pendingProfessorRecovery = null;
let localMemoryView = 0;
let localMemoryEdit = null;
let activeLocalMemoryList = null;
let workflowDemo = null;
let workflowDemoPreview = null;
const localMemoryButtons = new Set();
let chatBusy = false;
let chatWork = null;
let smsInboxRequest = null;
let startBusy = false;
let pollTimer = null;
let asrTicket = 0;
let asrBusy = false;
let asrCancelPromise = Promise.resolve();
let pendingASR = null;
let composerRevision = 0;
let pendingSMSChatDraft = null;
let checkingSMSChatDraft = null;
const microphone = window.ImperiumMicrophone ? new window.ImperiumMicrophone.Controller({
  onState: microphoneState,
  onReady: bytes => offerASR({name:"microphone.wav",size:bytes.byteLength,arrayBuffer:async () => bytes}, true),
}) : null;
document.querySelector("#mic-record").addEventListener("click", recordMicrophone);
document.querySelector("#mic-stop").addEventListener("click", () => { if (microphone) microphone.stop(); });
document.querySelector("#mic-discard").addEventListener("click", () => clearASR(true));
const asrFile = document.querySelector("#asr-file");
bindComposerPicker("asr-pick", asrFile, chooseASR);
document.querySelector("#asr-confirm").addEventListener("click", confirmASR);
document.querySelector("#asr-cancel").addEventListener("click", () => clearASR(true));
chatText.addEventListener("input", () => {
  composerRevision++;
  if (!chatText.value) pendingSMSChatDraft = null;
  if (microphone && microphone.active) clearASR(true);
  updateCompanionControls();
});
let attachmentTicket = 0;
let attachmentBusy = false;
let browserSelectionView = null;
let browserConsentView = null;
let planningBatch = null;
let planningDraft = null;
let pendingAttachment = null;
let courseFlow = null, rosterStaging = null, courseSerial = 0;
let courseButtons = [];
let activeAttachment = null;
let tutorContext = null; // metadata only; host owns expiry, source freshness and one-shot consumption
document.querySelector("#mic-record").addEventListener("click", () => { composerAdd.open = false; });
const conversationFile = document.querySelector("#conversation-preview-file");
const conversationPreview = document.querySelector("#conversation-preview-start");
const conversationStatus = document.querySelector("#conversation-preview-status");
const conversationList = document.querySelector("#conversation-preview-list");
let conversationPreviewRevision = 0;

function clearConversationPreview() {
  conversationPreviewRevision++;
  conversationStatus.textContent = "";
  conversationList.replaceChildren();
  conversationPreview.disabled = false;
}

async function requestConversationPreview(file, revision, selection = {}) {
  const bytes = await file.arrayBuffer();
  if (revision !== conversationPreviewRevision) return null;
  if (bytes.byteLength !== file.size) throw new Error("file size changed");
  const response = await fetch("/api/conversation-preview", {method:"POST", headers:{
    "Content-Type":"application/json", "X-Imperium-Session":session, ...selection,
  }, body:bytes});
  if (!response.ok) throw new Error("conversation preview refused");
  return response.json();
}

function showConversationReview(item, file, revision, digest, index) {
  const review = document.createElement("button");
  review.type = "button";
  review.textContent = "Review messages";
  review.setAttribute("aria-label", "Review messages in " + item.textContent);
  const details = document.createElement("div");
  details.setAttribute("aria-live", "polite");
  let reviewRevision = 0;

  function offerLocalSave(proof, opened, kind) {
    const save = document.createElement("button");
    save.type = "button";
    const extending = kind === "extended";
    const initialLabel = extending ? "Update saved conversation" : "Save conversation locally";
    save.textContent = initialLabel;
    const feedback = document.createElement("p");
    const current = () => revision === conversationPreviewRevision && opened === reviewRevision;
    save.addEventListener("click", async () => {
      if (!current() || save.disabled) return;
      if (save.textContent === initialLabel) {
        feedback.textContent = extending ? "Add the newer messages to the saved conversation on this Mac?"
          : "Save the reviewed text as historical context on this Mac?";
        save.textContent = extending ? "Confirm local update" : "Confirm local save";
        return;
      }
      save.disabled = true;
      review.disabled = true;
      try {
        const result = await requestConversationPreview(file, revision, {
          "X-Imperium-Conversation-Index":String(index), "X-Imperium-Conversation-Digest":digest,
          "X-Imperium-Conversation-Save":proof,
        });
        if (!current()) return;
        if (!["retained","already-retained","extended"].includes(result?.status)) throw new Error("save refused");
        feedback.textContent = result.status === "retained" ? "Conversation saved locally."
          : result.status === "extended" ? "Saved conversation updated." : "This conversation is already saved locally.";
        save.remove();
      } catch {
        if (current()) feedback.textContent = "Save could not be confirmed. Review the conversation again.";
      } finally {
        if (current()) {
          save.disabled = false;
          review.disabled = false;
        }
      }
    });
    details.append(save, feedback);
  }

  async function loadMessages(offset) {
    if (revision !== conversationPreviewRevision || review.disabled) return;
    const opened = ++reviewRevision;
    review.disabled = true;
    details.textContent = "Loading selected messages…";
    try {
      const result = await requestConversationPreview(file, revision, {
        "X-Imperium-Conversation-Index":String(index), "X-Imperium-Conversation-Digest":digest,
        "X-Imperium-Conversation-Offset":String(offset),
      });
      if (revision !== conversationPreviewRevision) return;
      if (result?.status !== "conversation-review" || !Array.isArray(result.messages) ||
          !Number.isSafeInteger(result.message_count) || result.message_count < 0 ||
          result.offset !== offset || (offset !== 0 && offset >= result.message_count) ||
          result.messages.length !== Math.min(50, result.message_count - offset) ||
          result.messages.some(msg => !["user","assistant"].includes(msg?.role) || typeof msg.text !== "string" ||
            typeof msg.truncated !== "boolean" ||
            !(msg.created_at === null || (typeof msg.created_at === "number" && Number.isFinite(msg.created_at))))) {
        throw new Error("invalid message review");
      }
      const end = offset + result.messages.length;
      details.textContent = result.message_count > 50
        ? "Messages " + (offset + 1) + "–" + end + " of " + result.message_count + "."
        : result.message_count === 0 ? "No supported text messages." : "";
      const messages = document.createElement("ol");
      for (const msg of result.messages) {
        const line = document.createElement("li");
        const date = msg.created_at === null ? "" : " · " + new Date(msg.created_at * 1000).toLocaleString();
        line.textContent = (msg.role === "user" ? "User" : "Assistant") + date + ": " + msg.text +
          (msg.truncated ? " [Preview truncated]" : "");
        messages.append(line);
      }
      details.append(messages);
      for (const [available, label, nextOffset] of [
        [offset > 0, "Previous messages", offset - 50],
        [end < result.message_count, "Next messages", offset + 50],
      ]) {
        if (!available) continue;
        const page = document.createElement("button");
        page.type = "button";
        page.textContent = label;
        page.addEventListener("click", () => loadMessages(nextOffset));
        details.append(page);
      }
      if (offset === 0 && result.message_count > 0 && end === result.message_count &&
          typeof result.save_proof === "string" && /^[a-f0-9]{64}$/.test(result.save_proof)) {
        offerLocalSave(result.save_proof, opened, result.save_kind);
      } else if (offset === 0 && ["excluded","conflict"].includes(result.save_kind)) {
        const notice = document.createElement("p");
        notice.textContent = result.save_kind === "excluded" ?
          "This conversation was excluded from saved history." :
          "This export conflicts with the saved conversation or is older. The saved version is unchanged.";
        details.append(notice);
      }
      review.textContent = "Hide messages";
    } catch {
      if (revision === conversationPreviewRevision) details.textContent = "The selected messages could not be previewed. Preview the file again if it changed.";
    } finally {
      if (revision === conversationPreviewRevision) review.disabled = false;
    }
  }
  review.addEventListener("click", () => {
    if (revision !== conversationPreviewRevision || review.disabled) return;
    if (!details.children.length) return loadMessages(0);
    reviewRevision++;
    details.textContent = "";
    review.textContent = "Review messages";
  });
  item.append(review, details);
}

conversationFile.addEventListener("change", clearConversationPreview);
conversationPreview.addEventListener("click", async () => {
  if (conversationPreview.disabled) return;
  clearConversationPreview();
  const file = conversationFile.files?.[0];
  if (!file?.size || file.size > 16 * 1024 * 1024) {
    conversationStatus.textContent = "Select a conversation JSON file up to 16 MB.";
    return;
  }
  const revision = conversationPreviewRevision;
  conversationPreview.disabled = true;
  conversationStatus.textContent = "Preparing local preview…";
  try {
    const preview = await requestConversationPreview(file, revision);
    if (revision !== conversationPreviewRevision) return;
    if (preview?.status !== "conversation-preview" || !Array.isArray(preview.conversations) ||
        typeof preview.digest !== "string" || !/^[a-f0-9]{64}$/.test(preview.digest) ||
        !Number.isSafeInteger(preview.count) || preview.count < 0 ||
        preview.conversations.length !== Math.min(preview.count, 50) ||
        preview.conversations.some(row => typeof row?.title !== "string" ||
          !(row.created_at === null || (typeof row.created_at === "number" && Number.isFinite(row.created_at))) ||
          !Number.isSafeInteger(row.message_count) || row.message_count < 0)) throw new Error("preview unavailable");
    for (const [index, row] of preview.conversations.entries()) {
      const item = document.createElement("li");
      const date = row.created_at === null ? "" : " · " + new Date(row.created_at * 1000).toLocaleDateString();
      item.textContent = row.title + date + " · " + row.message_count + " messages";
      showConversationReview(item, file, revision, preview.digest, index);
      conversationList.append(item);
    }
    conversationStatus.textContent = preview.count > 50 ? "Showing the first 50 of " + preview.count + " conversations."
      : preview.count + " conversations in this file.";
  } catch {
    if (revision === conversationPreviewRevision) conversationStatus.textContent = "This conversation JSON could not be previewed.";
  } finally {
    if (revision === conversationPreviewRevision) conversationPreview.disabled = false;
  }
});

const historyDrawer = document.querySelector("#chat-history");
const workspaceTools = document.querySelector("#workspace-tools");
const trackedGoals = document.querySelector("#tracked-goals");
const trackedGoalTitle = document.querySelector("#tracked-goal-title");
const trackedGoalCriteria = document.querySelector("#tracked-goal-criteria");
const trackedGoalDate = document.querySelector("#tracked-goal-date");
const trackedGoalAdd = document.querySelector("#tracked-goal-add");
const trackedGoalRefresh = document.querySelector("#tracked-goal-refresh");
const trackedGoalStatus = document.querySelector("#tracked-goal-status");
const trackedGoalRows = document.querySelector("#tracked-goal-rows");
const goalActions = {
  active: [["paused", "Pause"], ["completed", "Mark complete"], ["cancelled", "Cancel goal"]],
  paused: [["active", "Resume"], ["cancelled", "Cancel goal"]],
  completed: [],
  cancelled: [],
};
let goalRequestPending = false;
let goalViewGeneration = 0;

function clearTrackedGoals() {
  goalViewGeneration += 1;
  trackedGoals.open = false;
  trackedGoalRows.replaceChildren();
  trackedGoalTitle.value = trackedGoalCriteria.value = trackedGoalDate.value = "";
  trackedGoalStatus.textContent = "";
}

function milestoneTitleForm(selection, goalTitle, detailsSaved, milestone = null) {
  const form = document.createElement("form");
  const input = document.createElement("input");
  input.type = "text";
  input.required = true;
  input.maxLength = 512;
  input.value = milestone?.title ?? "";
  input.setAttribute("aria-label", milestone
    ? "Rename milestone: " + milestone.title + " (" + goalTitle + ")"
    : "New milestone: " + goalTitle);
  const save = document.createElement("button");
  save.type = "submit";
  save.textContent = milestone ? "Save title" : "Add milestone";
  save.setAttribute("aria-label", milestone
    ? "Save title: " + milestone.title + " (" + goalTitle + ")"
    : "Add milestone: " + goalTitle);
  form.append(input, save);
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (!detailsSaved()) return;
    const title = input.value.trim();
    const size = utf8Size(title);
    if (!title || size === null || size > 512) {
      trackedGoalStatus.textContent = "Enter a milestone title within 512 UTF-8 bytes.";
      return;
    }
    if (milestone) {
      return loadTrackedGoals({cmd: "tracked-goal-milestone-rename", ...selection,
        milestone_id: milestone.id, milestone_title: title});
    }
    return loadTrackedGoals({cmd: "tracked-goal-milestone-add", ...selection, milestone_title: title});
  });
  return form;
}

function appendGoalMilestones(item, goal, selection, editable, savePendingDetails) {
  const milestones = goal.milestones ?? [];
  const progress = document.createElement("p");
  progress.textContent = milestones.length
    ? milestones.filter(milestone => milestone.done).length + " of " + milestones.length + " milestones complete"
    : "No milestones.";
  item.append(progress);
  const list = document.createElement("ul");
  for (const milestone of milestones) {
    const row = document.createElement("li");
    const label = document.createElement("span");
    label.textContent = milestone.title + (milestone.done ? " · Complete" : " · Open");
    row.append(label);
    if (editable) {
      const toggle = document.createElement("button");
      const action = milestone.done ? "Reopen milestone" : "Complete milestone";
      toggle.type = "button";
      toggle.textContent = action;
      toggle.setAttribute("aria-label", action + ": " + milestone.title + " (" + goal.title + ")");
      toggle.addEventListener("click", () => {
        if (!savePendingDetails()) return;
        return loadTrackedGoals({cmd: "tracked-goal-milestone-check", ...selection,
          milestone_id: milestone.id, done: !milestone.done});
      });
      const edit = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = "Edit milestone";
      summary.setAttribute("aria-label", "Edit milestone: " + milestone.title + " (" + goal.title + ")");
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "Remove from goal";
      remove.setAttribute("aria-label", "Remove milestone: " + milestone.title + " (" + goal.title + ")");
      remove.addEventListener("click", () => {
        if (!savePendingDetails()) return;
        return loadTrackedGoals({cmd: "tracked-goal-milestone-remove", ...selection, milestone_id: milestone.id});
      });
      edit.append(summary, milestoneTitleForm(selection, goal.title, savePendingDetails, milestone), remove);
      row.append(toggle, edit);
    }
    list.append(row);
  }
  if (milestones.length) item.append(list);
  if (!editable || milestones.length >= 12) return;
  item.append(milestoneTitleForm(selection, goal.title, savePendingDetails));
}

function appendGoalDependencies(item, goal, goals, selection, editable, detailsSaved) {
  const dependencies = goal.dependencies ?? [];
  const prerequisites = goals.filter(candidate => dependencies.includes(candidate.id));
  const outstanding = prerequisites.filter(candidate => candidate.state !== "completed");
  const change = (dependency_id, linked) => {
    if (!detailsSaved()) return;
    return loadTrackedGoals({cmd: "tracked-goal-dependency", ...selection, dependency_id, linked});
  };
  if (prerequisites.length) {
    const title = document.createElement("p");
    title.textContent = outstanding.length ? "Waiting for prerequisites" : "Prerequisites complete";
    const list = document.createElement("ul");
    for (const prerequisite of prerequisites) {
      const row = document.createElement("li");
      row.textContent = prerequisite.title + " · " + prerequisite.state;
      if (editable) {
        const remove = document.createElement("button");
        remove.type = "button";
        remove.textContent = "Unlink";
        remove.setAttribute("aria-label", "Unlink prerequisite " + prerequisite.title + " from " + goal.title);
        remove.addEventListener("click", () => change(prerequisite.id, false));
        row.append(remove);
      }
      list.append(row);
    }
    item.append(title, list);
  }
  const options = goals.filter(candidate => candidate.id !== goal.id && candidate.state !== "cancelled" &&
    !dependencies.includes(candidate.id));
  if (editable && options.length) {
    const label = document.createElement("label");
    label.textContent = "Prerequisite goal";
    const select = document.createElement("select");
    select.setAttribute("aria-label", "Prerequisite goal: " + goal.title);
    for (const candidate of options) {
      const option = document.createElement("option");
      option.value = candidate.id;
      option.textContent = candidate.title;
      select.append(option);
    }
    label.append(select);
    const add = document.createElement("button");
    add.type = "button";
    add.textContent = "Link prerequisite";
    add.setAttribute("aria-label", "Link prerequisite for " + goal.title);
    add.addEventListener("click", () => change(select.value, true));
    item.append(label, add);
  }
  return outstanding;
}

function goalNextAction(goal, outstanding) {
  if (goal.state === "completed" || goal.state === "cancelled") return "";
  const cancelled = outstanding.find(prerequisite => prerequisite.state === "cancelled");
  if (cancelled) return "Review the cancelled prerequisite “" + cancelled.title + "” before continuing.";
  if (outstanding.length) return "Finish prerequisite “" + outstanding[0].title + "”.";
  if (goal.state === "paused") return "Resume this goal when you’re ready.";
  const milestone = goal.milestones?.find(item => !item.done);
  if (milestone) return "Work on “" + milestone.title + "”.";
  if (goal.criteria) return "Review whether the saved success criteria have been met.";
  return "Define success criteria or add a milestone.";
}

async function loadTrackedGoals(command = {cmd: "tracked-goals-list"}) {
  if (goalRequestPending || !trackedGoals.open || !workspaceTools.open) return;
  goalRequestPending = true;
  const generation = ++goalViewGeneration;
  const isCurrentView = () => generation === goalViewGeneration && trackedGoals.open && workspaceTools.open;
  const editing = command.cmd !== "tracked-goals-list";
  trackedGoalAdd.disabled = trackedGoalRefresh.disabled = trackedGoalTitle.disabled = trackedGoalCriteria.disabled = trackedGoalDate.disabled = true;
  trackedGoalRows.replaceChildren();
  trackedGoalStatus.textContent = editing ? "Saving goal." : "Loading goals.";
  try {
    const result = await request(command);
    if (!isCurrentView()) return;
    if (result?.status !== "tracked-goals" || typeof result.epoch !== "string" ||
        !Array.isArray(result.goals) || result.goals.length > 50) {
      if (result?.reason === "tracked-goal-dependency-invalid") {
        trackedGoalStatus.textContent = "Could not link that prerequisite. Refresh before choosing another goal.";
        return;
      }
      if (result?.reason === "tracked-goal-prerequisites-incomplete") {
        trackedGoalStatus.textContent = "Complete or unlink the outstanding prerequisites first. Refresh to see them.";
        return;
      }
      trackedGoalStatus.textContent = ["tracked-goal-limit", "tracked-goal-storage-limit"].includes(result?.reason)
        ? "This profile has reached its goal storage limit."
        : "Goals could not be confirmed. Refresh to check the current state.";
      return;
    }
    const now = new Date();
    const today = [String(now.getFullYear()).padStart(4, "0"), String(now.getMonth() + 1).padStart(2, "0"),
      String(now.getDate()).padStart(2, "0")].join("-");
    for (const goal of result.goals) {
      const item = document.createElement("li");
      const title = document.createElement("strong");
      title.textContent = goal.title;
      const status = document.createElement("p");
      status.textContent = goal.state[0].toUpperCase() + goal.state.slice(1);
      item.append(title, status);
      const selection = {id: goal.id, epoch: result.epoch, revision: goal.revision};
      const savedCriteria = goal.criteria ?? "";
      const savedDate = goal.target_date ?? "";
      const open = goalActions[goal.state].length > 0;
      if (savedDate) {
        const target = document.createElement("p");
        target.textContent = "Target date: " + savedDate + (open && savedDate < today ? " · Overdue" : "");
        item.append(target);
      }
      let criteriaInput, dateInput;
      if (open) {
        const label = document.createElement("label");
        label.textContent = "Success criteria";
        criteriaInput = document.createElement("input");
        criteriaInput.type = "text";
        criteriaInput.maxLength = 512;
        criteriaInput.value = savedCriteria;
        criteriaInput.setAttribute("aria-label", "Success criteria: " + goal.title);
        label.append(criteriaInput);
        const dateLabel = document.createElement("label");
        dateLabel.textContent = "Target date";
        dateInput = document.createElement("input");
        dateInput.type = "date";
        dateInput.max = "9999-12-31";
        dateInput.value = savedDate;
        dateInput.setAttribute("aria-label", "Target date: " + goal.title);
        dateLabel.append(dateInput);
        const save = document.createElement("button");
        save.type = "button";
        save.textContent = "Save goal details";
        save.setAttribute("aria-label", "Save goal details: " + goal.title);
        save.addEventListener("click", () => {
          if (!isCurrentView()) return;
          const criteria = criteriaInput.value.trim();
          if (!validGoalCriteria(criteria) || !dateInput.reportValidity()) return;
          return loadTrackedGoals({cmd: "tracked-goal-details", ...selection, criteria, target_date: dateInput.value});
        });
        item.append(label, dateLabel, save);
      } else {
        const criteria = document.createElement("p");
        criteria.textContent = savedCriteria ? "Success criteria: " + savedCriteria : "No success criteria saved.";
        item.append(criteria);
      }
      const detailsSaved = () => {
        if (!isCurrentView()) return false;
        if (criteriaInput.value === savedCriteria && dateInput.value === savedDate && dateInput.reportValidity()) return true;
        trackedGoalStatus.textContent = "Save or revert the goal details before changing its status.";
        return false;
      };
      appendGoalMilestones(item, goal, selection, open, detailsSaved);
      const outstanding = appendGoalDependencies(item, goal, result.goals, selection, open, detailsSaved);
      const nextAction = goalNextAction(goal, outstanding);
      if (nextAction) {
        const guidance = document.createElement("p");
        guidance.textContent = "Suggested next step: " + nextAction;
        item.append(guidance);
      }
      for (const [state, label] of goalActions[goal.state]) {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = label;
        button.disabled = outstanding.length > 0 && state === "completed";
        button.setAttribute("aria-label", label + ": " + goal.title);
        button.addEventListener("click", () => {
          if (!detailsSaved()) return;
          return loadTrackedGoals({cmd: "tracked-goal-transition", ...selection, state});
        });
        item.append(button);
      }
      trackedGoalRows.append(item);
    }
    if (command.cmd === "tracked-goal-create") trackedGoalTitle.value = trackedGoalCriteria.value = trackedGoalDate.value = "";
    trackedGoalStatus.textContent = result.goals.length
      ? (editing ? "Goal saved." : "")
      : "No tracked goals.";
  } catch {
    if (isCurrentView()) {
      trackedGoalRows.replaceChildren();
      trackedGoalStatus.textContent = "Goals could not be confirmed. Refresh to check the current state.";
    }
  } finally {
    goalRequestPending = false;
    trackedGoalAdd.disabled = trackedGoalRefresh.disabled = trackedGoalTitle.disabled = trackedGoalCriteria.disabled = trackedGoalDate.disabled = false;
    if (generation !== goalViewGeneration && trackedGoals.open && workspaceTools.open) {
      // A write may have committed while the view was closed. Read the current state.
      await loadTrackedGoals();
    }
  }
}

function validGoalCriteria(criteria) {
  const size = utf8Size(criteria);
  if (size !== null && size <= 512) return true;
  trackedGoalStatus.textContent = "Enter success criteria within 512 UTF-8 bytes.";
  return false;
}

trackedGoals.addEventListener("toggle", () => {
  if (trackedGoals.open) return loadTrackedGoals();
  clearTrackedGoals();
});
trackedGoalRefresh.addEventListener("click", () => loadTrackedGoals());
document.querySelector("#tracked-goal-form").addEventListener("submit", event => {
  event.preventDefault();
  const title = trackedGoalTitle.value.trim();
  if (!title || utf8Size(title) === null || utf8Size(title) > 512) {
    trackedGoalStatus.textContent = "Enter a goal title within 512 UTF-8 bytes.";
    return;
  }
  const criteria = trackedGoalCriteria.value.trim();
  if (validGoalCriteria(criteria)) return loadTrackedGoals({cmd: "tracked-goal-create", title, criteria, target_date: trackedGoalDate.value});
});
const personalMemory = document.querySelector("#personal-memory");
const personalMemoryRefresh = document.querySelector("#personal-memory-refresh");
const personalMemoryStatus = document.querySelector("#personal-memory-status");
const personalMemoryRows = document.querySelector("#personal-memory-rows");
let personalMemoryRevision = 0;

function clearPersonalMemory() {
  personalMemoryRevision += 1;
  personalMemoryRows.replaceChildren();
  personalMemoryStatus.textContent = "";
  personalMemoryRefresh.disabled = false;
}

async function showPersonalMemory() {
  if (!workspaceTools.open || !personalMemory.open || personalMemoryRefresh.disabled) return;
  clearPersonalMemory();
  const revision = personalMemoryRevision;
  const current = () => revision === personalMemoryRevision && workspaceTools.open && personalMemory.open;
  personalMemoryRefresh.disabled = true;
  personalMemoryStatus.textContent = "Loading saved statements.";
  try {
    const payload = await request({cmd: "local-memory-list"});
    if (!current()) return;
    if (!validLocalMemory(payload, "local-memory-list")) throw new Error("memory unavailable");
    for (const row of payload.records) {
      const item = document.createElement("li");
      const kind = document.createElement("strong");
      kind.textContent = row.kind === "goal" ? "Goal · Completion not tracked" : "Preference";
      const statement = document.createElement("p");
      statement.textContent = row.text;
      item.append(kind, statement);
      personalMemoryRows.append(item);
    }
    personalMemoryStatus.textContent = payload.records.length
      ? payload.records.length + (payload.records.length === 1 ? " saved statement." : " saved statements.")
      : "No saved statements.";
  } catch {
    if (current()) personalMemoryStatus.textContent = "Saved statements are unavailable. Try Refresh.";
  } finally {
    if (current()) personalMemoryRefresh.disabled = false;
  }
}

personalMemory.addEventListener("toggle", () => {
  if (personalMemory.open) return showPersonalMemory();
  clearPersonalMemory();
});
personalMemoryRefresh.addEventListener("click", showPersonalMemory);
document.querySelector("#personal-memory-manage").addEventListener("click", () => {
  if (chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy ||
      Boolean(microphone && microphone.active)) {
    personalMemoryStatus.textContent = "Finish the current chat activity before managing memory.";
    return;
  }
  workspaceTools.open = false;
  personalMemory.open = false;
  clearPersonalMemory();
  return localMemoryChat(null, null);
});

const historyOpen = document.querySelector("#conversation-history-list");
const historyQuery = document.querySelector("#conversation-history-query");
const historySearch = document.querySelector("#conversation-history-search-button");
const historyStatus = document.querySelector("#conversation-history-status");
const historyRows = document.querySelector("#conversation-history-rows");
let historyRevision = 0;

function clearConversationHistory() {
  historyRevision++;
  historyRows.replaceChildren();
  historyStatus.textContent = "";
  historyOpen.disabled = historySearch.disabled = false;
}

async function showConversationHistory(query = null) {
  if (historyOpen.disabled) return;
  clearConversationHistory();
  const revision = historyRevision;
  historyOpen.disabled = historySearch.disabled = true;
  historyStatus.textContent = query === null ? "Reading saved conversation titles…" : "Searching saved conversations…";
  try {
    const result = await request(query === null ? {cmd:"conversation-history-list"} : {cmd:"conversation-history-search", query});
    if (revision !== historyRevision) return;
    if (result?.status !== "conversation-history" || !Array.isArray(result.entries) ||
        result.entries.length > 50 || result.entries.some(entry =>
          typeof entry?.title !== "string" || typeof entry.source_id !== "string" ||
          typeof entry.digest !== "string" || typeof entry.selection_proof !== "string" ||
          (query !== null && entry.matching_index !== null &&
            (!Number.isSafeInteger(entry.matching_index) || entry.matching_index < 0 ||
              !Number.isSafeInteger(entry.message_count) || entry.matching_index >= entry.message_count))) ||
        (result.entries.length && typeof result.epoch !== "string")) throw new Error("history unavailable");
    historyStatus.textContent = query !== null
      ? (result.entries.length ? (result.more ? "Showing the 50 most recent matches." : "Matching saved conversations.")
        : "No matching saved conversations.")
      : result.entries.length
        ? (result.more ? "Showing the 50 most recently saved conversations." : "Saved conversations on this Mac.")
        : "No saved conversations.";
    for (const entry of result.entries) {
      const row = document.createElement("li");
      row.textContent = entry.title;
      const exclude = document.createElement("button");
      exclude.type = "button";
      exclude.textContent = "Exclude conversation";
      exclude.setAttribute("aria-label", "Exclude " + entry.title);
      const feedback = document.createElement("p");
      const details = document.createElement("div");
      const open = document.createElement("button");
      open.type = "button";
      const matchingIndex = query === null ? null : entry.matching_index;
      const reviewLabel = matchingIndex === null ? "Review saved messages" : "Review matching message";
      open.textContent = reviewLabel;
      const transcript = document.createElement("button");
      transcript.type = "button";
      transcript.textContent = "Open transcript";
      let messageRevision = 0;
      let excluded = false;
      const selection = {epoch:result.epoch, source_id:entry.source_id, digest:entry.digest,
        selection_proof:entry.selection_proof};
      async function reviewMessage(index) {
        if (revision !== historyRevision || excluded || historyOpen.disabled) return;
        const view = ++messageRevision;
        details.textContent = "Reading one historical message…";
        try {
          const answer = await request({cmd:"conversation-history-review", ...selection, index});
          if (revision !== historyRevision || view !== messageRevision || excluded) return;
          const msg = answer?.message;
          if (answer?.status !== "historical-message-review" || answer.source_id !== entry.source_id ||
              answer.index !== index || !/^[0-9a-f]{64}$/.test(answer.message_proof) ||
              !Number.isSafeInteger(answer.count) || answer.count <= index ||
              !["user","assistant"].includes(msg?.role) || typeof msg.text !== "string" ||
              !(msg.created_at === null || (typeof msg.created_at === "number" && Number.isFinite(msg.created_at)))) {
            throw new Error("message unavailable");
          }
          const role = msg.role === "user" ? "User" : "Assistant";
          const date = msg.created_at === null ? "" : " · " + new Date(msg.created_at * 1000).toLocaleString();
          details.textContent = "Historical message " + (index + 1) + " of " + answer.count + " · " + role + date;
          const excerpt = document.createElement("p");
          excerpt.textContent = msg.text;
          details.append(excerpt);
          const current = () => revision === historyRevision && view === messageRevision && !excluded;
          if (msg.role === "user" && answer.preference_candidate === true &&
              typeof answer.preference_text === "string" && answer.preference_text.length &&
              msg.text.includes(answer.preference_text)) {
            const candidate = document.createElement("p");
            candidate.className = "meta";
            candidate.textContent = "Possible historical preference. Review whether it still applies.";
            const save = document.createElement("button");
            save.type = "button";
            save.textContent = "Use as current preference";
            const confirmation = document.createElement("p");
            confirmation.setAttribute("role", "status");
            let confirming = false;
            save.addEventListener("click", async () => {
              if (!current() || save.disabled) return;
              if (!confirming) {
                confirming = true;
                confirmation.textContent = "Save this wording to Local memory: " + answer.preference_text +
                  " Excluding this conversation later leaves the confirmed preference in Local memory.";
                save.textContent = "Confirm current preference";
                return;
              }
              save.disabled = true;
              try {
                const result = await request({cmd:"conversation-history-reaffirm-preference", ...selection, index,
                  message_proof:answer.message_proof, human_confirmed:true});
                if (!current()) return;
                if (result?.status === "local-memory-saved" || result?.status === "local-memory-already-saved") {
                  confirmation.textContent = "Current preference saved in Local memory.";
                  const openMemory = document.createElement("button");
                  openMemory.type = "button";
                  openMemory.textContent = "Review saved preferences in chat";
                  const ticket = chatTicket;
                  openMemory.addEventListener("click", async () => {
                    if (!current() || ticket !== chatTicket || openMemory.disabled || chatBusy ||
                        startBusy || obligationBusy || attachmentBusy || asrBusy || microphone?.active) return;
                    openMemory.disabled = true;
                    try {
                      await localMemoryChat(null, null, null, "preference");
                      if (current() && ticket === chatTicket) {
                        transcript.scrollIntoView?.({block:"nearest"});
                        transcript.focus?.({preventScroll:true});
                      }
                    } finally {
                      openMemory.disabled = false;
                    }
                  });
                  details.append(openMemory);
                  return;
                }
                throw new Error("preference save unavailable");
              } catch {
                if (!current()) return;
                confirmation.textContent = "Could not verify the save. Check Local memory or review this message again.";
                save.disabled = false;
                confirming = false;
                save.textContent = "Use as current preference";
              }
            });
            details.append(candidate, save, confirmation);
          }
          const question = document.createElement("input");
          question.type = "text";
          question.maxLength = 512;
          question.setAttribute("aria-label", "Question about this historical message");
          const ask = document.createElement("button");
          ask.type = "button";
          ask.textContent = "Ask locally using this message";
          const response = document.createElement("p");
          response.setAttribute("role", "status");
          question.addEventListener("input", () => {
            if (current() && !ask.disabled) response.textContent = "";
          });
          ask.addEventListener("click", async () => {
            if (!current() || ask.disabled) return;
            const wording = question.value.trim();
            if (!wording || utf8Size(wording) > 512) {
              response.textContent = "Enter a question up to 512 bytes.";
              return;
            }
            ask.disabled = question.disabled = true;
            response.textContent = "Checking this historical message locally…";
            try {
              const result = await request({cmd:"conversation-history-answer", ...selection, index,
                message_proof:answer.message_proof, human_confirmed:true, question:wording});
              if (!current()) return;
              if (result?.status !== "historical-message-answer" || result.source_id !== entry.source_id ||
                  result.index !== index || typeof result.answer !== "string" ||
                  !(result.quote === null || (typeof result.quote === "string" && msg.text.includes(result.quote)))) {
                throw new Error("historical answer unavailable");
              }
              response.textContent = result.answer;
              if (result.quote !== null) {
                const quote = document.createElement("q");
                quote.textContent = result.quote;
                const citation = document.createElement("span");
                citation.textContent = " Historical message " + (index + 1) + " · " + role + date + " ";
                response.append(citation, quote);
              }
            } catch {
              if (current()) response.textContent = "A local answer from this saved message is unavailable.";
            } finally {
              if (current()) ask.disabled = question.disabled = false;
            }
          });
          details.append(question, ask, response);

          for (const [available, label, destination] of [
            [index > 0, "Previous saved message", index - 1],
            [index + 1 < answer.count, "Next saved message", index + 1],
          ]) {
            if (!available) continue;
            const move = document.createElement("button");
            move.type = "button";
            move.textContent = label;
            move.addEventListener("click", () => reviewMessage(destination));
            details.append(move);
          }
        } catch {
          if (revision === historyRevision && view === messageRevision && !excluded) {
            details.textContent = "This saved message could not be reviewed.";
          }
        }
      }
      open.addEventListener("click", () => {
        if (revision !== historyRevision || excluded || historyOpen.disabled) return;
        if (open.textContent === "Hide saved messages") {
          messageRevision++;
          details.textContent = "";
          open.textContent = reviewLabel;
          return;
        }
        transcript.textContent = "Open transcript";
        open.textContent = "Hide saved messages";
        return reviewMessage(matchingIndex ?? 0);
      });
      transcript.addEventListener("click", async () => {
        if (revision !== historyRevision || excluded || historyOpen.disabled) return;
        const view = ++messageRevision;
        if (transcript.textContent === "Hide transcript") {
          details.textContent = "";
          transcript.textContent = "Open transcript";
          return;
        }
        open.textContent = reviewLabel;
        transcript.textContent = "Hide transcript";
        details.textContent = "Reading saved transcript…";
        try {
          const result = await request({cmd:"conversation-history-transcript", ...selection});
          if (revision !== historyRevision || view !== messageRevision || excluded) return;
          if (result?.status !== "conversation-history-transcript" || result.source_id !== entry.source_id ||
              !Array.isArray(result.messages) || !result.messages.length || result.messages.some(message =>
                !["user","assistant"].includes(message?.role) || typeof message.text !== "string" ||
                !(message.created_at === null || (typeof message.created_at === "number" && Number.isFinite(message.created_at))))) {
            throw new Error("Transcript unavailable");
          }
          const messages = document.createElement("ol");
          messages.className = "saved-transcript";
          for (const message of result.messages) {
            const line = document.createElement("li");
            const date = message.created_at === null ? "" : " · " + new Date(message.created_at * 1000).toLocaleString();
            line.textContent = (message.role === "user" ? "User" : "Assistant") + date + ": " + message.text;
            messages.append(line);
          }
          details.replaceChildren(messages);
        } catch {
          if (revision === historyRevision && view === messageRevision && !excluded) {
            details.textContent = "This saved transcript could not be opened.";
            transcript.textContent = "Open transcript";
          }
        }
      });
      exclude.addEventListener("click", async () => {
        if (revision !== historyRevision || historyOpen.disabled || exclude.disabled) return;
        if (exclude.textContent === "Exclude conversation") {
          exclude.textContent = "Confirm exclusion";
          exclude.setAttribute("aria-label", "Confirm exclusion of " + entry.title);
          feedback.textContent = "Remove this conversation from saved history on this Mac?";
          return;
        }
        exclude.disabled = true;
        messageRevision++;
        details.textContent = "";
        open.textContent = reviewLabel;
        transcript.textContent = "Open transcript";
        historyOpen.disabled = historySearch.disabled = true;
        try {
          const response = await request({cmd:"conversation-history-exclude", ...selection, human_confirmed:true});
          if (revision !== historyRevision) return;
          if (response?.status !== "conversation-excluded") throw new Error("exclusion unavailable");
          excluded = true;
          row.remove();
          historyStatus.textContent = "Conversation excluded from saved history.";
        } catch {
          if (revision === historyRevision) feedback.textContent = "Exclusion could not be confirmed. Refresh saved conversations.";
        } finally {
          if (revision === historyRevision) {
            historyOpen.disabled = historySearch.disabled = false;
            exclude.disabled = false;
          }
        }
      });
      row.append(exclude, feedback, transcript, open, details);
      historyRows.append(row);
    }
  } catch {
    if (revision === historyRevision) historyStatus.textContent = "Saved conversations could not be listed.";
  } finally {
    if (revision === historyRevision) historyOpen.disabled = historySearch.disabled = false;
  }
}
historyDrawer.addEventListener("toggle", () => {
  if (!historyDrawer.open) {
    clearConversationHistory();
    historyQuery.value = "";
    return;
  }
  workspaceTools.open = false;
  return showConversationHistory();
});
workspaceTools.addEventListener("toggle", () => {
  if (workspaceTools.open) {
    historyDrawer.open = false;
  } else {
    personalMemory.open = false;
    clearPersonalMemory();
    clearTrackedGoals();
  }
});
historyOpen.addEventListener("click", () => showConversationHistory());
document.querySelector("#conversation-history-search").addEventListener("submit", event => {
  event.preventDefault();
  const query = historyQuery.value.trim();
  if (!query || query.length > 128 || historySearch.disabled) return;
  return showConversationHistory(query);
});

const attachmentFile = document.querySelector("#attachment-file");
bindComposerPicker("attachment-pick", attachmentFile, () => chooseAttachment("text"));
const canvasCoursesFile=document.querySelector("#canvas-courses-file");
const canvasRosterFile=document.querySelector("#canvas-roster-file");
bindComposerPicker("canvas-courses-pick", canvasCoursesFile, () => chooseAttachment("canvas-courses"));
canvasRosterFile.addEventListener("change",readRosterPart);
const canvasFile = document.querySelector("#canvas-file");
bindComposerPicker("canvas-pick", canvasFile, () => chooseAttachment("canvas"));
const messageFile = document.querySelector("#message-file");
bindComposerPicker("message-pick", messageFile, () => chooseAttachment("message"));
const calendarFile = document.querySelector("#calendar-file");
bindComposerPicker("calendar-pick", calendarFile, () => chooseAttachment("calendar"));
document.querySelector("#attachment-confirm").addEventListener("click", confirmAttachment);
document.querySelector("#attachment-cancel").addEventListener("click", () => clearAttachmentView(false));
document.querySelector("#attachment-detach").addEventListener("click", () => { clearAttachmentView(true); chatTicket++; chatBusy = false; updateCompanionControls(); });
document.querySelector("#attachment-forget").addEventListener("click", () => forgetAttachment(activeAttachment));

document.querySelector("#source-load").addEventListener("click", loadStudySource);
document.querySelector("#source-form").addEventListener("submit", askStudySource);
document.querySelector("#source-revoke").addEventListener("click", revokeStudySource);
document.querySelector("#day-build").addEventListener("click", buildDay);
document.querySelector("#day-revoke").addEventListener("click", revokeDay);
document.querySelector("#obligation-load").addEventListener("click", loadObligations);
document.querySelector("#obligation-extract").addEventListener("click", extractObligations);
document.querySelector("#obligation-revoke").addEventListener("click", revokeObligations);
document.querySelector("#profile-open").addEventListener("click", openProfile);
document.querySelector("#speech-form").addEventListener("submit", generateSpeech);
document.querySelector("#speech-stop").addEventListener("click", stopSpeech);
window.addEventListener("pagehide", () => {
  clearASR(false);
  speechTicket += 1;
  speechBusy = false;
  clearSpeechClip();
  speechControls();
  document.querySelector("#speech-status").textContent = "Page left; clip discarded. Server cancellation was not requested.";
});
document.querySelector("#profile-read").addEventListener("click", readProfile);
document.querySelector("#profile-revoke").addEventListener("click", revokeProfile);
document.querySelector("#profile-form").addEventListener("submit", saveProfile);
document.querySelector("#profile-new").addEventListener("click", () => { editProfile(null); document.querySelector("#profile-editor").open = true; });
document.querySelector("#profile-find-form").addEventListener("submit", findProfile);
document.querySelector("#profile-find-clear").addEventListener("click", () => clearProfileFind("Lookup cleared."));
document.querySelector("#profile-as-of").addEventListener("change", () => {
  profileTicket += 1;
  profileBusy = false;
  clearProfile("Date changed; read saved profile again for the selected date.");
  profileControls();
});
renderCannedIntent();
document.querySelector("#status-button").addEventListener("click", () => post({cmd: "status"}));
document.querySelector("#inspect-button").addEventListener("click", () => post({cmd: "inspect"}));
document.querySelector("#demo-button").addEventListener("click", () => post({cmd: "demo"}));
document.querySelector("#recall-button").addEventListener("click", () => post({cmd: "recall"}));
document.querySelector("#grant-button").addEventListener("click", grantFixture);
document.querySelector("#prepare-button").addEventListener("click", prepareTask);
document.querySelector("#admit-button").addEventListener("click", () => taskStep("admit"));
document.querySelector("#issue-button").addEventListener("click", () => taskStep("issue"));
document.querySelector("#revoke-button").addEventListener("click", revokeGrant);
document.querySelector("#reconcile-button").addEventListener("click", () => taskStep("reconcile", false));
document.querySelector("#show-button").addEventListener("click", () => taskStep("show", false));
document.querySelector("#load-button").addEventListener("click", () => post({cmd: "load-syllabus"}));
document.querySelector("#plan-button").addEventListener("click", () => post({cmd: "plan", id: "fixture:syllabus"}));
document.querySelector("#check-form").addEventListener("submit", checkScalar);
modelStart.addEventListener("click", startModel);
modelStop.addEventListener("click", stopModel);
chatForm.addEventListener("submit", sendChat);
chatText.addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!chatSend.disabled) sendChat(event);
  }
});
chatClear.addEventListener("click", clearChat);
updateCompanionControls();
const hasNativeAccountSetup = Boolean(canvasAssignmentBridge());
const setupAccounts = (document.querySelector('meta[name="imperium-setup-accounts"]')?.content || "").split(" ");
const canSetUpCanvas = setupAccounts.includes("canvas");
const messagesCalendarButton = document.querySelector("#chat-messages-calendar");
if (messagesCalendarButton) {
  messagesCalendarButton.hidden = !(hasNativeAccountSetup && setupAccounts.includes("messages-calendar"));
  if (!messagesCalendarButton.hidden) messagesCalendarButton.addEventListener("click", reviewMessagesCalendarRequest);
}
const messagesProfessorButton = document.querySelector("#chat-messages-professor");
if (messagesProfessorButton) {
  messagesProfessorButton.hidden = !(hasNativeAccountSetup && canSetUpCanvas && setupAccounts.includes("messages-professor"));
  if (!messagesProfessorButton.hidden) {
    messagesProfessorButton.addEventListener("click", reviewMessagesProfessorRequest);
  }
}
const canSetUpSMS = hasNativeAccountSetup && setupAccounts.includes("sms");
document.querySelector("#setup-sms-group").hidden = !canSetUpSMS;
const smsInboxButton = document.querySelector("#chat-sms-inbox");
smsInboxButton.hidden = !canSetUpSMS;
let smsConsentRevision = 0;
let smsInboxRevision = 0;
const smsEntries = new Set();
const smsReceiptEntries = new Map();
const smsInboxCards = new Map();
let smsInboxEmpty = null;
let smsInboxSetup = null;
const smsConsentEnabled = "Texting is enabled for the verified phone. This confirms local consent. " +
  "Check carrier delivery separately for each reply.";
const smsOffRetention = "VANCE keeps receipt IDs and reply status records to prevent duplicates. These records have no automatic expiry.";
const smsFirstUse = "Text HELP or Show my daily briefing to the number you verified with. " +
  "Open the SMS inbox in VANCE to review requests. Text STOP to turn off texting.";
let activeSMSAnswer = null;
if (canSetUpSMS) smsInboxButton.addEventListener("click", showSMSInbox);
const canSetUpBrowserText = document.querySelector('meta[name="imperium-browser-text"]')?.content === "available";
const hasSourceSetup = hasNativeAccountSetup || canSetUpBrowserText;
document.querySelector("#setup-browser-text").hidden = !canSetUpBrowserText;
const canSetUpGmail = setupAccounts.includes("gmail");
const canSetUpGmailInbox = setupAccounts.includes("gmail-inbox");
document.querySelector("#setup-gmail-inbox").hidden = !canSetUpGmailInbox;
const canSetUpGoogleCalendar = setupAccounts.includes("google-calendar");
document.querySelector("#setup-google-calendar").hidden = !canSetUpGoogleCalendar;
const canSaveGmail = canSetUpGmail && setupAccounts.includes("gmail-saved");
const canSetUpWorkspace = hasNativeAccountSetup && setupAccounts.includes("google-workspace");
const canReviewProfessorSend = canSetUpGmail || setupAccounts.includes("workspace-gmail-send");
const canSetUpGoogle = canSetUpWorkspace || canSetUpGmail || canSetUpGmailInbox || canSetUpGoogleCalendar;
document.querySelector("#setup-google-group").hidden = !canSetUpGoogle;
document.querySelector("#setup-workspace").hidden = !canSetUpWorkspace;
if (canSetUpWorkspace) {
  document.querySelector("#setup-google-description").textContent =
    "Choose one Google account for Workspace. Google shows the requested permissions during sign-in.";
}
let refreshDiscordOnFocus = null;
let refreshDiscordOnOpen = null;
const canSetUpDiscord = hasNativeAccountSetup &&
  document.querySelector('meta[name="imperium-discord-oauth"]')?.content === "available";
const discordConnectButton = document.querySelector("#setup-discord-connect");
discordConnectButton.hidden = !canSetUpDiscord;
document.querySelector("#setup-discord-scope").hidden = !canSetUpDiscord;
if (canSetUpDiscord) {
  const button = discordConnectButton;
  const check = document.querySelector("#setup-discord-check");
  const cancel = document.querySelector("#setup-discord-cancel");
  const install = document.querySelector("#setup-discord-install");
  const canVerifyInstallation = document.querySelector('meta[name="imperium-discord-signed-installation"]')?.content === "available";
  const feedback = document.querySelector("#setup-discord-status");
  let pendingGeneration = null;
  let activeRequest = null;
  let unseenOutcome = null;
  let installationRequested = false;
  let installation = false;
  let installationCode = null;
  const retryCheckMessage = () => {
    if (installationCode) return "Could not check Discord installation. Use this setup code in Discord, then retry the check: " + installationCode;
    if (installation) return "Could not check Discord installation. Check again to retry, or cancel setup.";
    if (installationRequested) return "Could not start Discord installation verification. Check again to retry, or cancel setup.";
    return "Could not check Discord authorization. Choose Check Discord authorization to retry, or cancel setup.";
  };
  const retryCancelMessage = "Could not confirm Discord setup cancellation. Check authorization or try canceling again.";
  function discordSetup(action, verifyInstallation = false) {
    if (button.disabled || accountSetup.hidden ||
        (action !== "begin" && pendingGeneration !== accountSetupGeneration)) return;
    if (action === "begin") installationRequested = verifyInstallation;
    const request = {generation: accountSetupGeneration};
    activeRequest = request;
    request.done = finishDiscordSetup(action, request);
    return request.done;
  }
  async function finishDiscordSetup(action, request) {
    button.disabled = check.disabled = cancel.disabled = install.disabled = true;
    if (action === "begin") {
      pendingGeneration = null;
      unseenOutcome = null;
      installation = false;
      installationCode = null;
      install.hidden = check.hidden = cancel.hidden = true;
      feedback.textContent = "Starting Discord authorization…";
    }
    try {
      const result = await canvasAssignmentBridge().postMessage({discord_action: action});
      const unavailable = !result?.phase && action !== "begin";
      const pending = unavailable || ["awaiting-consent", "awaiting-installation", "check-unavailable"].includes(result?.phase);
      if (action === "install-begin" && result?.phase === "awaiting-installation") {
        installation = true;
        if (/^[A-Za-z0-9_-]{24}$/.test(result.setup_code ?? "")) installationCode = result.setup_code;
      }
      if (!pending) {
        installation = false;
        installationCode = null;
      }
      const restart = installationRequested ? "Verify Discord installation" : "Connect Discord";
      const terminalFeedback = {
        canceled: "Discord setup canceled on this Mac.",
        failed: "Discord authorization could not be verified. Choose " + restart + " to try again.",
        declined: "Discord authorization was declined. Choose " + restart + " to try again.",
        "receipt-unavailable": "The Discord publisher could not recover this setup. Choose " + restart + " to start again.",
        expired: "Discord setup expired. Choose " + restart + " to start again.",
        disconnected: installationRequested ?
          "Discord installation verification ended. Choose " + restart + " to start again." :
          "Start a new Discord connection.",
      }[result?.phase];
      pendingGeneration = pending ? request.generation : null;
      if (request.generation !== accountSetupGeneration || accountSetup.hidden) {
        unseenOutcome = {
          authorized: "Discord approved the previous setup attempt. VANCE has no ongoing Discord access.",
          "installation-verified": "Discord installation verified for the previous setup attempt.",
        }[result?.phase] ?? terminalFeedback ?? null;
        return;
      }
      check.hidden = cancel.hidden = pendingGeneration === null;
      install.hidden = !canVerifyInstallation || pendingGeneration !== null;
      if (result?.phase === "installation-verified") {
        feedback.textContent = "Discord installation verified for this setup.";
      } else if (result?.phase === "awaiting-installation") {
        feedback.textContent = installationCode ?
          "In Discord, run the VANCE verification command with this setup code: " + installationCode :
          "Finish the verification command in Discord, then check again.";
      } else if (unavailable && action === "cancel") {
        feedback.textContent = retryCancelMessage;
      } else if (unavailable || result?.phase === "check-unavailable") feedback.textContent = retryCheckMessage();
      else if (pendingGeneration !== null) feedback.textContent = action === "begin" ?
        "Finish Discord authorization in your browser." :
        "Discord authorization is still pending. Finish in your browser, then check again.";
      else if (result?.phase === "authorized") feedback.textContent = "Discord approved this setup. VANCE has no ongoing Discord access.";
      else if (terminalFeedback) feedback.textContent = terminalFeedback;
      else feedback.textContent = result?.message || "Discord setup is unavailable.";
    } catch {
      if (request.generation === accountSetupGeneration && !accountSetup.hidden) {
        check.hidden = cancel.hidden = pendingGeneration !== accountSetupGeneration;
        install.hidden = !canVerifyInstallation || !check.hidden;
        if (action === "cancel") feedback.textContent = retryCancelMessage;
        else if (action !== "begin") feedback.textContent = retryCheckMessage();
        else feedback.textContent = "Discord setup is unavailable.";
      }
    } finally {
      activeRequest = null;
      button.disabled = check.disabled = cancel.disabled = install.disabled = false;
    }
  }
  button.addEventListener("click", () => discordSetup("begin"));
  install.hidden = !canVerifyInstallation;
  if (canVerifyInstallation) install.addEventListener("click", () => discordSetup("begin", true));
  const checkAction = () => installation ? "install-check" : installationRequested ? "install-begin" : "check";
  check.addEventListener("click", () => discordSetup(checkAction()));
  cancel.addEventListener("click", () => discordSetup("cancel"));
  refreshDiscordOnFocus = () => {
    if (pendingGeneration === accountSetupGeneration) return discordSetup(checkAction());
  };
  refreshDiscordOnOpen = () => {
    if (activeRequest) {
      activeRequest.generation = accountSetupGeneration;
      return activeRequest.done;
    }
    if (unseenOutcome) {
      feedback.textContent = unseenOutcome;
      unseenOutcome = null;
    }
    if (pendingGeneration === null) {
      install.hidden = !canVerifyInstallation;
      return;
    }
    pendingGeneration = accountSetupGeneration;
    return discordSetup(checkAction());
  };
}
function validWorkspaceAccount(email) {
  return typeof email === "string" && email.length <= 254 && !/[^!-~]/.test(email) &&
    /^[^@]+@[^@]+$/.test(email);
}

const configuredWorkspacePurposes = new Set(
  ["gmail-inbox", "gmail-send", "calendar-read"].filter(purpose => setupAccounts.includes("workspace-" + purpose))
);
if (setupAccounts.includes("workspace-consent-gmail-send")) configuredWorkspacePurposes.add("gmail-send");

function validWorkspacePurposes(purposes) {
  return Array.isArray(purposes) && new Set(purposes).size === purposes.length &&
    purposes.every(purpose => configuredWorkspacePurposes.has(purpose));
}

function validGmailHeaderRow(row) {
  return [row.from_header, row.subject_header].every(value => {
    if (value === null) return true;
    if (typeof value !== "string") return false;
    const bytes = utf8Size(value);
    return bytes !== null && bytes <= 400 && !/[\p{Cc}\p{Cf}\u2028\u2029]/u.test(value);
  });
}

function validGmailHeaderRows(rows) {
  if (!Array.isArray(rows) || rows.length > 5) return false;
  let previous = null;
  return rows.every(row => {
    if (!localPlanKeys(row, ["internal_date", "from_header", "subject_header"]) ||
        typeof row.internal_date !== "string" || !/(?:Z|\+00:00)$/.test(row.internal_date) ||
        row.internal_date.trim() !== row.internal_date || !validGmailHeaderRow(row)) return false;
    const received = calendarInstantMicros(row.internal_date);
    if (received === null || (previous !== null && received > previous)) return false;
    previous = received;
    return true;
  });
}

function validGmailHeaderPreview(result, labelRead) {
  const fields = ["profile", "account_label", "usable_complete", "rows"];
  if (labelRead) fields.push("label_name");
  return localPlanKeys(result, fields) &&
    result.profile === (labelRead ? "gmail-label-header-preview-v1" : "gmail-inbox-header-preview-v1") &&
    typeof result.account_label === "string" && typeof result.usable_complete === "boolean" &&
    validGmailHeaderRows(result.rows) &&
    (!labelRead || (typeof result.label_name === "string" && result.label_name.length <= 120 && result.label_name.trim()));
}

function renderWorkspaceInboxPreview(target, result, account) {
  if (!validGmailHeaderPreview(result, false) || result.account_label !== account) return false;
  const summary = document.createElement("p");
  summary.textContent = result.account_label + (result.usable_complete ?
    " · Gmail inbox preview" : " · Partial Gmail inbox preview");
  target.append(summary);
  const coverage = document.createElement("p");
  coverage.textContent = "Up to five inbox headers. Other messages may be present.";
  target.append(coverage);
  const list = document.createElement("ul");
  for (const row of result.rows) {
    const item = document.createElement("li");
    const received = new Date(row.internal_date);
    item.textContent = received.toLocaleString() + " · " +
      (row.from_header || "Sender unavailable") + " · " + (row.subject_header || "Subject unavailable");
    list.append(item);
  }
  if (result.rows.length) target.append(list);
  else {
    const empty = document.createElement("p");
    empty.textContent = result.usable_complete ?
      "No headers were returned for this inbox sample." : "No headers were returned on this partial page.";
    target.append(empty);
  }
  return true;
}

function validCalendarPreviewRow(row, {standalone=false, planning=false} = {}) {
  if (!row) return false;
  const keys = ["title", "timing"];
  if (Object.hasOwn(row, "status")) {
    if (!["confirmed", "tentative"].includes(row.status)) return false;
    keys.push("status");
  }
  if (standalone && typeof row.blocks_time !== "boolean") return false;
  if ((standalone || planning) && Object.hasOwn(row, "blocks_time")) {
    if (typeof row.blocks_time !== "boolean") return false;
    keys.push("blocks_time");
  }
  if (standalone && Object.hasOwn(row, "event_id")) {
    if (typeof row.event_id !== "string" || !/^[A-Za-z0-9_-]{1,1024}$/.test(row.event_id)) return false;
    keys.push("event_id");
  }
  if (!localPlanKeys(row, keys) || (row.title !== null &&
      (typeof row.title !== "string" || !row.title.trim() || utf8Size(row.title) > 256 ||
        /\p{C}/u.test(row.title)))) return false;
  const timing = row.timing;
  if (timing?.kind === "all-day") {
    const dayKeys = ["kind", "start", "end_exclusive", "zone"];
    const withInstants = localPlanKeys(timing, [...dayKeys, "start_instant", "end_instant"]);
    if ((!withInstants && (planning || !localPlanKeys(timing, dayKeys))) ||
        [timing.start, timing.end_exclusive, timing.zone].some(value => typeof value !== "string") ||
        !validReviewedDateChoice(timing.start, timing.zone) ||
        !validReviewedDateChoice(timing.end_exclusive, timing.zone) ||
        timing.start >= timing.end_exclusive) return false;
    if (!withInstants) return true;
    const start = calendarInstantMicros(timing.start_instant), end = calendarInstantMicros(timing.end_instant);
    if (start === null || end === null || start >= end || start % 1000000n || end % 1000000n) return false;
    const formatter = new Intl.DateTimeFormat("en-CA", {timeZone:timing.zone, calendar:"gregory",
      numberingSystem:"latn", year:"numeric", month:"2-digit", day:"2-digit", hourCycle:"h23",
      hour:"2-digit", minute:"2-digit", second:"2-digit"});
    const isMidnight = (value, day) => {
      const parts = Object.fromEntries(formatter.formatToParts(new Date(value)).map(part => [part.type, part.value]));
      return parts.year.padStart(4,"0") + "-" + parts.month + "-" + parts.day === day &&
        parts.hour === "00" && parts.minute === "00" && parts.second === "00";
    };
    return isMidnight(timing.start_instant, timing.start) && isMidnight(timing.end_instant, timing.end_exclusive);
  }
  if (timing?.kind !== "instant" || !localPlanKeys(timing, ["kind", "start", "end"])) return false;
  const start = calendarInstantMicros(timing.start), end = calendarInstantMicros(timing.end);
  return start !== null && end !== null && start < end;
}

function validStandaloneCalendarPreview(result) {
  if (result.candidates.length > 50 || typeof result.usable_complete !== "boolean" ||
      !validReviewedTimeZone(result.calendar_zone) ||
      !result.candidates.every(row => validCalendarPreviewRow(row, {standalone:true}))) return false;
  if (result.start === undefined && result.end === undefined) return true;
  const lower = calendarInstantMicros(result.start), upper = calendarInstantMicros(result.end);
  return lower !== null && upper !== null && lower < upper && result.candidates.every(({timing}) => {
    const from = calendarInstantMicros(timing.kind === "all-day" ? timing.start_instant : timing.start);
    const until = calendarInstantMicros(timing.kind === "all-day" ? timing.end_instant : timing.end);
    return from !== null && until !== null && from < upper && until > lower;
  });
}

function renderWorkspaceCalendarPreview(target, result, account, day = null, agenda = null) {
  const fields = ["profile", "account_label", "usable_complete", "rows"];
  if (day) fields.push("requested_day", "day_zone");
  if (agenda) fields.push("start", "end");
  if (!localPlanKeys(result, fields) || result.profile !== "workspace-calendar-preview-v1" || result.account_label !== account ||
      typeof result.usable_complete !== "boolean" || !Array.isArray(result.rows) || result.rows.length > 50) return false;
  if (day && (result.requested_day !== day || typeof result.day_zone !== "string" ||
      !validReviewedDateChoice(day, result.day_zone))) return false;
  if (!result.rows.every(row => validCalendarPreviewRow(row, {planning:Boolean(agenda)}))) return false;
  const summary = document.createElement("p");
  summary.textContent = result.account_label + (result.usable_complete ?
    " · Primary calendar" : " · Partial primary calendar preview") +
    (day ? " · " + day + " in " + result.day_zone : " · next 24 hours");
  target.append(summary);
  const coverage = document.createElement("p");
  coverage.textContent = (result.usable_complete ? "" : "Availability is unconfirmed. ") +
    "Other calendars were outside this review.";
  target.append(coverage);
  const list = document.createElement("ul");
  const formatInstant = timestamp => day ? calendarTimeLabel(timestamp, result.day_zone) :
    new Date(timestamp).toLocaleString();
  for (const {title, timing, status} of result.rows) {
    const item = document.createElement("li");
    const times = timing.kind === "all-day" ?
      timing.start + " until " + timing.end_exclusive + " (all day, end exclusive, " + timing.zone + ")" :
      formatInstant(timing.start) + " to " + formatInstant(timing.end);
    item.textContent = (title || "Untitled event") + " · " + times +
      (status === "tentative" ? " · Tentative" : "");
    agenda?.push(item.textContent);
    list.append(item);
  }
  if (result.rows.length) target.append(list);
  else {
    const empty = document.createElement("p");
    empty.textContent = result.usable_complete ?
      "No events were returned for the reviewed window." : "No events were returned on this partial page.";
    target.append(empty);
  }
  return true;
}

let refreshWorkspaceOnFocus = null;
let refreshWorkspaceOnOpen = null;
let refreshWorkspaceControls = null;
if (canSetUpWorkspace) {
  const actions = ["status", "connect", "disconnect", "preview-inbox", "read-calendar", "read-calendar-day"];
  const buttons = actions.map(action => document.querySelector("#setup-workspace-" + action));
  const dayInput = document.querySelector("#setup-workspace-calendar-day");
  const dayButton = buttons[actions.indexOf("read-calendar-day")];
  document.querySelector("#setup-workspace-dated-calendar").hidden = !configuredWorkspacePurposes.has("calendar-read");
  const feedback = document.querySelector("#setup-workspace-feedback");
  const labels = new Map([["gmail-inbox", "Gmail inbox previews"], ["gmail-send", "Gmail sending"],
    ["calendar-read", "Calendar reading"]]);
  let awaitingReturn = false;
  let reviewedGrants = null;
  let disconnectNeedsStatus = false;
  const readPurposes = new Map([["preview-inbox", "gmail-inbox"], ["read-calendar", "calendar-read"],
    ["read-calendar-day", "calendar-read"]]);
  let workspaceBusy = false;
  let pendingSetupRefresh = null;
  for (const id of ["#workspace-calendar-retained-status","#workspace-calendar-delete-saved"])
    document.querySelector(id).hidden = !configuredWorkspacePurposes.has("calendar-read");
  function refreshWorkspaceButtons() {
    buttons[actions.indexOf("disconnect")].textContent = awaitingReturn
      ? "Cancel Google Workspace sign-in" : "Disconnect Google Workspace";
    buttons.forEach((control, index) => {
      const purpose = readPurposes.get(actions[index]);
      const grants = reviewedGrants && reviewedGrants.generation === accountSetupGeneration ? reviewedGrants.purposes : null;
      control.disabled = workspaceBusy ||
        (awaitingReturn && (actions[index] === "connect" || Boolean(purpose))) ||
        Boolean(actions[index] === "connect" && grants?.length) ||
        (actions[index] === "disconnect" && disconnectNeedsStatus && !awaitingReturn) ||
        Boolean(purpose && !grants?.includes(purpose));
    });
    dayInput.disabled = dayButton.disabled;
  }
  refreshWorkspaceControls = refreshWorkspaceButtons;
  refreshWorkspaceOnOpen = () => {
    if (workspaceBusy) pendingSetupRefresh = accountSetupGeneration;
    else return runWorkspaceAction(0);
  };
  refreshWorkspaceOnFocus = async () => {
    if (!awaitingReturn || accountSetup.hidden) return false;
    if (workspaceBusy) pendingSetupRefresh = accountSetupGeneration;
    else await runWorkspaceAction(0);
    return true;
  };
  async function runWorkspaceAction(index) {
    const button = buttons[index];
    if (button.hidden || button.disabled || accountSetup.hidden) return;
    const generation = accountSetupGeneration;
    const action = actions[index];
    const purpose = readPurposes.get(action);
    const dated = action === "read-calendar-day";
    const day = dated ? dayInput.value : null;
    if (dated && (!/^\d{4}-\d{2}-\d{2}$/.test(day) || resolveGoogleCalendarDay(day) !== day)) {
      feedback.textContent = "Choose a valid date first. Nothing was read.";
      return;
    }
    const binding = reviewedGrants?.generation === generation ? reviewedGrants : null;
    const bindDisconnect = action === "disconnect" && !awaitingReturn && Boolean(binding?.email);
    const reviewedAccount = purpose || bindDisconnect ? binding?.email : null;
    const setupCurrent = () => generation === accountSetupGeneration && !accountSetup.hidden;
    const current = () => setupCurrent() && (!dated || dayInput.value === day);
    if (!purpose) reviewedGrants = {generation, purposes: []};
    if (bindDisconnect) disconnectNeedsStatus = true;
    workspaceBusy = true;
    refreshWorkspaceButtons();
    feedback.textContent = "";
    const returnedFromConsent = awaitingReturn && actions[index] === "status";
    const statusUnavailable = returnedFromConsent ?
      "Could not confirm Google sign-in. Choose Check Google Workspace connection to retry." :
      "Google Workspace status is unavailable.";
    try {
      const request = {workspace_action: action === "disconnect" && awaitingReturn ? "cancel-sign-in" : action};
      if (purpose || bindDisconnect) {
        request.workspace_account = reviewedAccount;
        request.workspace_generation = binding.connectionGeneration;
      }
      if (dated) request.day = day;
      const result = await canvasAssignmentBridge().postMessage(request);
      const consentPending = !purpose && ["awaiting-consent", "exchanging"].includes(result?.phase);
      // Preserve an explicit sign-in acknowledgment across the Setup transition.
      // A passive status result belongs to the visit that requested it.
      if (consentPending && (action === "connect" || setupCurrent())) awaitingReturn = true;
      if (setupCurrent() && (purpose || bindDisconnect) && (result?.phase === "account-changed" ||
          (purpose && typeof result?.account_label === "string" && result.account_label !== reviewedAccount))) {
        reviewedGrants = null;
        feedback.textContent = bindDisconnect ?
          "The Google Workspace connection changed. Check the account before reviewing disconnect again." :
          "The Google Workspace account or connection changed. Check Google Workspace connection before opening a preview.";
        return;
      }
      if (!current()) return;
      if (consentPending) {
        feedback.textContent = result.phase === "exchanging" ? "Verifying your Google authorization…" :
          "Finish Google sign-in and authorization in your browser.";
        return;
      }
      if (result?.phase === "sign-in-changed") {
        feedback.textContent = "Google sign-in changed. Check Google Workspace connection for the current status.";
      } else if (purpose && result?.phase === "preview-unavailable") {
        reviewedGrants = null;
        feedback.textContent = "The Google Workspace preview is unavailable. Check Google Workspace connection before trying again.";
      } else if (dated && result?.phase === "invalid-day") {
        feedback.textContent = "Choose a Calendar date from today through the next six days on this Mac.";
      } else if (purpose && result?.phase === "preview-canceled") {
        feedback.textContent = purpose === "calendar-read" ? "Calendar review canceled." : "Gmail preview canceled.";
      } else if (result?.profile === "canvas-connection-message-v1" && typeof result.message === "string") {
        feedback.textContent = returnedFromConsent ? statusUnavailable : result.message;
      } else if (actions[index] === "preview-inbox" && renderWorkspaceInboxPreview(feedback, result, reviewedAccount)) {
        return;
      } else if (purpose === "calendar-read" && renderWorkspaceCalendarPreview(feedback, result, reviewedAccount, day)) {
        return;
      } else if (purpose) {
        reviewedGrants = null;
        feedback.textContent = "Could not confirm Google Workspace access. Check Google Workspace connection before trying again.";
      } else if (result?.phase === "connected" && validWorkspaceAccount(result.email) &&
          Number.isSafeInteger(result.generation) && result.generation >= 0 &&
          validWorkspacePurposes(result.granted_purposes) && result.granted_purposes.length &&
          (result.requested_purposes === undefined || (validWorkspacePurposes(result.requested_purposes) &&
            result.granted_purposes.every(grant => result.requested_purposes.includes(grant))))) {
        awaitingReturn = false;
        pendingSetupRefresh = null;
        disconnectNeedsStatus = false;
        reviewedGrants = {generation, email: result.email, connectionGeneration: result.generation, purposes: result.granted_purposes};
        feedback.textContent = "Connected as " + result.email + " · " +
          result.granted_purposes.map(purpose => labels.get(purpose)).join(", ");
        if (validWorkspacePurposes(result.requested_purposes)) {
          const missing = result.requested_purposes.filter(purpose => !result.granted_purposes.includes(purpose));
          if (missing.length) feedback.textContent += " · Access not granted: " +
            missing.map(purpose => labels.get(purpose)).join(", ") +
            ". To review those permissions, disconnect this Workspace session, then connect again. Disconnecting pauses all Workspace access.";
        }
      } else if (["disconnected", "expired", "consent-declined", "browser-unavailable"].includes(result?.phase)) {
        awaitingReturn = false;
        pendingSetupRefresh = null;
        disconnectNeedsStatus = false;
        reviewedGrants = {generation, purposes: []};
        const recovery = {
          "browser-unavailable": "Could not open Google sign-in. Choose Connect Google Workspace to try again.",
          disconnected: returnedFromConsent ?
            "Google sign-in did not complete. Choose Connect Google Workspace to try again." :
            "Google Workspace is disconnected.",
          expired: "Google Workspace access expired. Choose Connect Google Workspace to sign in again.",
          "consent-declined": "Google Workspace consent was declined. Choose Connect Google Workspace to try again.",
        };
        feedback.textContent = recovery[result.phase];
      } else feedback.textContent = statusUnavailable;
    } catch {
      if (current()) {
        if (purpose) {
          reviewedGrants = null;
          feedback.textContent = "Could not confirm Google Workspace access. Check Google Workspace connection before trying again.";
        } else feedback.textContent = statusUnavailable;
      }
    } finally {
      workspaceBusy = false;
      refreshWorkspaceButtons();
      const refresh = pendingSetupRefresh === accountSetupGeneration && !accountSetup.hidden;
      pendingSetupRefresh = null;
      if (refresh) await runWorkspaceAction(0);
    }
  }
  for (const [action, purpose] of readPurposes) {
    buttons[actions.indexOf(action)].hidden = !setupAccounts.includes("workspace-" + purpose);
  }
  buttons.forEach((button, index) => button.addEventListener("click", () => runWorkspaceAction(index)));
  refreshWorkspaceButtons();
}
document.querySelector("#setup-canvas-group").hidden = !canSetUpCanvas;
setupGmailSave.hidden = setupGmailSaved.hidden = !canSaveGmail;
setupCanvas.hidden = !canSetUpCanvas;
const canvasInstructorUnavailable = canSetUpCanvas &&
  document.querySelector('meta[name="imperium-canvas-instructor"]')?.content === "";
const canvasInstructorUnavailableMessage =
  "This school's Canvas configuration does not include all permissions needed to find instructors.";
function validCanvasInstitutionOrigin(value) {
  if (typeof value !== "string" || value.length > 261 || !/^https:\/\/(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/.test(value)) return false;
  try { return new URL(value).origin === value; }
  catch { return false; }
}

const advertisedCanvasOrigin = document.querySelector('meta[name="imperium-canvas-origin"]')?.content;
const selectedCanvasOrigin = validCanvasInstitutionOrigin(advertisedCanvasOrigin) ? advertisedCanvasOrigin : null;
if (canSetUpCanvas && selectedCanvasOrigin) {
  setupCanvas.textContent = "Connect Canvas · " + selectedCanvasOrigin.slice(8);
}
document.querySelector("#setup-gmail-controls").hidden = !canSetUpGmail;
const canSetUpMessages = hasNativeAccountSetup && setupAccounts.includes("messages-route");
const setupScope = document.querySelector("#setup-account-scope");
setupScope.textContent = (hasNativeAccountSetup && (canSetUpCanvas || canSetUpGoogle || canSetUpMessages || canSetUpSMS)) ||
  canSetUpDiscord || canSetUpBrowserText ?
  "Choose which sources to set up. Each opens its own review, and you can continue to chat at any time." :
  "No account connections are available in this build. You can still continue to chat.";
const setupNeeds = document.querySelector("#setup-needs");
setupNeeds.hidden = !hasNativeAccountSetup || !(canSetUpCanvas || canSetUpGoogle || canSetUpDiscord || canSetUpMessages || canSetUpSMS);
if (!setupNeeds.hidden) {
  const need = document.querySelector("#setup-need");
  const guidance = document.querySelector("#setup-need-guidance");
  const workspaceChoice = (purpose, name) => [configuredWorkspacePurposes.has(purpose), "#setup-workspace-status", name, "Go to Google Workspace setup"];
  const planningSources = [
    [canSetUpGoogleCalendar || (canSetUpWorkspace && setupAccounts.includes("workspace-calendar-read")),
      "Google Calendar supplies availability from your primary calendar."],
    [canSetUpCanvas, "Canvas supplies reviewed course deadlines."],
  ];
  const tasks = new Map([
    ["professor", {
      description: (canvasInstructorUnavailable ? canvasInstructorUnavailableMessage + " " :
        canSetUpCanvas ? "Canvas helps find your course and instructor. " :
        "Connect Canvas with instructor access before reviewing a professor email. ") +
        (setupAccounts.includes("workspace-consent-gmail-send") ?
          "You can approve Gmail sending access in Google Workspace now. " : "") +
        "Gmail sending uses the sender you connect, and you approve the exact email.",
      choices: [
        [canSetUpCanvas && !canvasInstructorUnavailable, "#setup-canvas", "Canvas instructor access", "Go to Canvas setup"],
        canSetUpWorkspace ? workspaceChoice("gmail-send", "Gmail sending") :
          [canSetUpGmail, "#setup-gmail", "Gmail sending", "Go to Gmail sending setup"],
      ],
    }],
    ["day", {
      description: planningSources.filter(([available]) => available).map(([, description]) => description).join(" ") ||
        "This build has no connected planning sources to set up.",
      choices: [
        canSetUpWorkspace ? workspaceChoice("calendar-read", "Google Calendar") :
          [canSetUpGoogleCalendar, "#calendar-connect", "Google Calendar", "Go to Google Calendar setup"],
        [canSetUpCanvas, "#setup-canvas", "Canvas", "Go to Canvas setup"],
      ],
    }],
    ["inbox", {
      description: "Gmail inbox access previews sender and subject headers. Its permission is separate from Gmail sending.",
      choices: [canSetUpWorkspace ? workspaceChoice("gmail-inbox", "Gmail inbox") :
        [canSetUpGmailInbox, "#inbox-connect", "Gmail inbox", "Go to Gmail inbox setup"]],
    }],
    ["discord", {
      description: "Review the Discord connection in VANCE, then authorize it in your browser.",
      choices: [[canSetUpDiscord, "#setup-discord-connect", "Discord", "Go to Discord setup"]],
    }],
    ["messages", {
      description: canSetUpMessages
        ? "Check local reply permission for the configured iMessage conversation."
        : "This build needs a verified iMessage transport before it can receive requests or send replies.",
      choices: [[canSetUpMessages, "#setup-messages-status", "Apple Messages", "Go to Apple Messages setup"]],
    }],
    ["sms", {
      description: "Verify your phone, then review carrier texts in the SMS pilot inbox. You approve each reply.",
      choices: [[canSetUpSMS, "#setup-sms", "SMS", "Go to phone setup"]],
    }],
  ]);
  need.addEventListener("change", () => {
    guidance.replaceChildren();
    const selected = need.value;
    const task = tasks.get(selected);
    if (!task) return;
    const unavailable = task.choices.filter(([enabled]) => !enabled).map(([, , name]) => name);
    const description = task.description + (unavailable.length ? " Unavailable in this build: " + unavailable.join(", ") + "." : "");
    const note = document.createElement("p");
    note.textContent = description;
    guidance.append(note);
    for (const [enabled, selector, , label] of task.choices) {
      if (!enabled) continue;
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      button.addEventListener("click", () => {
        if (accountSetup.hidden || need.value !== selected) return;
        const target = document.querySelector(selector);
        if (!target || target.disabled || target.hidden || target.closest?.("[hidden]")) {
          note.textContent = description + " That setup control is currently unavailable.";
          return;
        }
        note.textContent = description;
        target.focus();
      });
      guidance.append(button);
    }
  });
}
let setupAccountStatusPurpose = null;
const setupFeedback = Object.fromEntries(["canvas", "gmail", "inbox", "calendar", "sms"].map(purpose => {
  const field = document.querySelector("#setup-" + purpose + "-feedback");
  return [purpose, {
    set textContent(message) {
      field.textContent = message;
      setupAccountStatusPurpose = purpose;
      setupAccountStatus.textContent = message;
    },
    clearIfCurrent(message) {
      if (field.textContent !== message) return;
      field.textContent = "";
      if (setupAccountStatusPurpose === purpose && setupAccountStatus.textContent === message) {
        setupAccountStatusPurpose = null;
        setupAccountStatus.textContent = "";
      }
    },
  }];
}));
let setupCalendarComparison = null;

function clearSetupCalendarComparison() {
  setupCalendarComparison = null;
  setupCalendarPlan.hidden = true;
}

setupCalendarPlan.addEventListener("click", () => {
  const handoff = setupCalendarComparison;
  if (!handoff || accountSetup.hidden || chatSend.disabled || !handoff.current()) return;
  continueFromAccountSetup();
  handoff.returnToChat();
  handoff.compare.focus();
});

let setupInboxHandoff = null;

function clearSetupInboxHandoff() {
  setupInboxHandoff = null;
  setupInboxPreview.hidden = true;
}

setupInboxPreview.addEventListener("click", () => {
  const handoff = setupInboxHandoff;
  if (!handoff || accountSetup.hidden || chatSend.disabled ||
      currentGmailHeaderPreview() !== handoff.preview) return;
  continueFromAccountSetup();
  handoff.preview.setupGeneration = accountSetupGeneration;
  handoff.card.focus();
});

let accountSetupGeneration = 0;
const leadReviewSetup = document.querySelector("#setup-lead-review");
if (leadReviewSetup) {
  leadReviewSetup.hidden = !(hasNativeAccountSetup && setupAccounts.includes("lead-review"));
  if (!leadReviewSetup.hidden) {
    const button = document.querySelector("#setup-lead-review-open");
    const feedback = document.querySelector("#setup-lead-review-feedback");
    button.addEventListener("click", async () => {
      if (button.disabled || accountSetup.hidden) return;
      const generation = accountSetupGeneration;
      const current = () => generation === accountSetupGeneration && !accountSetup.hidden;
      button.disabled = true;
      feedback.textContent = "";
      try {
        const result = await canvasAssignmentBridge().postMessage({lead_review: "open"});
        if (!current()) return;
        if (result?.status === "applied") feedback.textContent = "Lead priority updated.";
        else if (result?.status === "duplicate-applied") feedback.textContent = "This change was already applied.";
        else if (result?.status === "stale-record") feedback.textContent = "The lead changed. Review the current record.";
        else if (["outcome-unknown", "duplicate-outcome-unknown"].includes(result?.status))
          feedback.textContent = "The update could not be confirmed. Check the lead before trying again.";
        else feedback.textContent = "No lead priority change was confirmed.";
      } catch {
        if (current()) feedback.textContent = "Lead priority review is unavailable.";
      } finally {
        button.disabled = false;
      }
    });
  }
}
const messagesVoiceSetup = document.querySelector("#setup-messages-voice");
if (messagesVoiceSetup) {
  messagesVoiceSetup.hidden = !(hasNativeAccountSetup && setupAccounts.includes("messages-voice"));
  if (!messagesVoiceSetup.hidden) {
    const actions = ["status", "review", "revoke"];
    const buttons = actions.map(action => document.querySelector("#setup-messages-voice-" + action));
    const feedback = document.querySelector("#setup-messages-voice-feedback");
    const phases = {
      disabled: "Voice handoff is off.",
      expired: "Voice handoff access expired.",
      "review-required": "Authorization changed. Review access again.",
      canceled: "Review canceled.",
    };
    buttons.forEach((button, index) => button.addEventListener("click", async () => {
      if (button.disabled || accountSetup.hidden) return;
      const generation = accountSetupGeneration;
      const current = () => generation === accountSetupGeneration && !accountSetup.hidden;
      buttons.forEach(control => { control.disabled = true; });
      feedback.textContent = "";
      try {
        const result = await canvasAssignmentBridge().postMessage({messages_route: "voice-" + actions[index]});
        if (!current()) return;
        feedback.textContent = result?.phase === "enabled" && Number.isSafeInteger(result.expires)
          ? "Voice handoff is enabled until " + new Date(result.expires * 1000).toLocaleString() + "."
          : phases[result?.phase] || "Voice handoff status is unavailable.";
      } catch {
        if (current()) feedback.textContent = "Voice handoff status is unavailable.";
      } finally {
        buttons.forEach(control => { control.disabled = false; });
      }
    }));
  }
}
const messagesRouteSetup = document.querySelector("#setup-messages-route");
if (messagesRouteSetup) {
  messagesRouteSetup.hidden = !canSetUpMessages;
  if (!messagesRouteSetup.hidden) {
    const status = document.querySelector("#setup-messages-status");
    const pause = document.querySelector("#setup-messages-pause");
    const manage = document.querySelector("#setup-messages-manage");
    const feedback = document.querySelector("#setup-messages-feedback");
    const review = async action => {
      if (status.disabled || accountSetup.hidden) return;
      const generation = accountSetupGeneration;
      const current = () => generation === accountSetupGeneration && !accountSetup.hidden;
      status.disabled = pause.disabled = manage.disabled = true;
      feedback.textContent = "";
      try {
        const result = await canvasAssignmentBridge().postMessage({messages_route: action});
        if (!current()) return;
        if (result?.phase === "enabled") feedback.textContent =
          "Local reply permission is enabled for the configured conversation. This status does not verify a live iMessage connection.";
        else if (result?.phase === "opted-out") feedback.textContent = result.can_resume === true
          ? "Replies are paused. Choose Review resumption to review the new local grant."
          : "Replies are paused. A new local grant for this conversation is required before you can review resumption.";
        else feedback.textContent = "Messages status is unavailable.";
        if (action === "manage" && result?.phase === "opted-out" && result.resume_refused === true)
          feedback.textContent = "Resumption was refused. " + feedback.textContent;
        const latestReply = result?.latest_reply;
        if (["enabled", "opted-out"].includes(result?.phase) &&
            localPlanKeys(latestReply, ["submission", "delivery"]) &&
            ["accepted", "outcome-unknown"].includes(latestReply.submission) &&
            ["unconfirmed", "delivered", "undelivered"].includes(latestReply.delivery)) {
          const {submission, delivery} = latestReply;
          feedback.textContent += submission === "accepted"
            ? " The transport accepted the latest reply."
            : " Submission of the latest reply is uncertain.";
          const deliveryText = {
            delivered: " Delivery was confirmed.",
            undelivered: " The transport reported that delivery failed.",
            unconfirmed: " Delivery is unconfirmed.",
          };
          feedback.textContent += deliveryText[delivery] || "";
          if (submission === "outcome-unknown" && delivery === "unconfirmed")
            feedback.textContent += " " + messagesReplyUncertainNextStep;
        }
        if (result?.phase === "enabled" && validMessagesCalendarReceipt(result.latest_calendar_reply)) {
          const {submission, delivery} = result.latest_calendar_reply;
          if (delivery === "delivered") feedback.textContent += " The latest Calendar reply was delivered.";
          else if (delivery === "undelivered") feedback.textContent += " Delivery failed for the latest Calendar reply.";
          else if (submission === "accepted") feedback.textContent += " The latest Calendar reply was accepted. Delivery is unconfirmed.";
          else if (submission === "refused") feedback.textContent += " The latest Calendar reply was not submitted. " + calendarReplyRefusedNextStep;
          else if (submission === "outcome-unknown") feedback.textContent += " Submission of the latest Calendar reply is uncertain. " + messagesReplyUncertainNextStep;
        }
      } catch {
        if (current()) feedback.textContent = "Messages status is unavailable.";
      } finally {
        status.disabled = pause.disabled = manage.disabled = false;
      }
    };
    status.addEventListener("click", () => review("status"));
    pause.addEventListener("click", () => review("pause"));
    manage.addEventListener("click", () => review("manage"));
  }
}
const smsSetupHandoff = document.querySelector("#setup-open-sms-inbox");
function hideSMSSetupHandoff() {
  smsSetupHandoff.hidden = true;
}
hideSMSSetupHandoff();
if (canSetUpSMS) {
  const setupSMS = document.querySelector("#setup-sms");
  const setupSMSStatus = document.querySelector("#setup-sms-status");
  let managementRevision = 0;
  let startedWithFocus = false;
  const retention = document.querySelector("#setup-sms-retention-feedback");
  wireSMSRetention(document.querySelector("#setup-sms-retention"), retention,
    () => accountSetup.hidden || setupSMS.disabled ? null : `${accountSetupGeneration}:${managementRevision}`);

  localSourceAction(setupSMSStatus, async () => {
    if (accountSetup.hidden || setupSMS.disabled) return;
    const ticket = chatTicket;
    const generation = accountSetupGeneration;
    const revision = managementRevision;
    const current = () => !accountSetup.hidden && ticket === chatTicket &&
      generation === accountSetupGeneration && revision === managementRevision;
    hideSMSSetupHandoff();
    const status = await checkSMSStatus({
      set textContent(message) {
        if (current()) setupFeedback.sms.textContent = message;
      },
    }, current, {setup:true});
    if (current() && status === "texting-enabled") smsSetupHandoff.hidden = false;
  }, () => true);
  wireSMSSetup(setupSMS, canvasAssignmentBridge(),
    () => !accountSetup.hidden && !chatBusy ? `${chatTicket}:${accountSetupGeneration}` : null,
    (message, status) => {
      setupFeedback.sms.textContent = message;
      smsSetupHandoff.hidden = status !== "texting-enabled";
      if (smsSetupHandoff.hidden) return;
      setupAccountStatus.textContent = message + " Open SMS inbox is available.";
      const focused = document.activeElement;
      if (startedWithFocus && (focused === setupSMS || focused === document.body)) smsSetupHandoff.focus?.();
    }, () => {
      managementRevision++;
      retention.textContent = "";
      startedWithFocus = document.activeElement === setupSMS;
      hideSMSSetupHandoff();
    });
  smsSetupHandoff.addEventListener("click", async () => {
    if (accountSetup.hidden || smsSetupHandoff.hidden || chatBusy || smsInboxRequest) return;
    continueFromAccountSetup();
    await showSMSInbox();
  });
}
accountSetup.hidden = !hasSourceSetup;
openAccountSetup.hidden = !hasSourceSetup;
if (canSetUpBrowserText) openAccountSetup.textContent = "Set up sources";
let retireCombinedBriefing = null;
let retireCombinedBriefingPrompt = null;

function clearCombinedBriefing() {
  retireCombinedBriefingPrompt?.();
  retireCombinedBriefing?.();
}
let pendingWorkspacePreviewReturn = null;
let activeWorkspacePreviewResume = null;
let workspaceCalendarPreviewRequest = 0;
const workspacePreviewReviews = new Map();

function retireWorkspacePreviewReview(purpose = null) {
  for (const [key, review] of workspacePreviewReviews) {
    if (purpose === null || purpose === key) {
      workspacePreviewReviews.delete(key);
      review.button.disabled = true;
      review.retireComparison?.();
    }
  }
}

function retireWorkspacePreviewResume(purpose = null) {
  const resume = activeWorkspacePreviewResume;
  if (!resume || (purpose && purpose !== resume.purpose)) return;
  resume.button.disabled = true;
  activeWorkspacePreviewResume = null;
}

function showAccountSetup() {
  retireSavedCalendarReviews();
  pendingWorkspacePreviewReturn = null;
  retireWorkspacePreviewResume();
  retireWorkspacePreviewReview();
  clearCombinedBriefing();
  accountSetupGeneration++;
  retireWorkspaceInboxReview(true);
  retireCanvasAssignmentPlanning();
  activeSavedBrowserList?.retire();
  if (pendingProfessorLookup?.assignmentLookup) retireProfessorLookup();
  clearAccountAccessStatus?.();
  if (browserConsentView?.canvasConnectionOptions) clearBrowserConsentView();
  if (browserSelectionView?.setupBound) clearBrowserSelectionView();
  retireCanvasBriefingReminders();
  clearSetupConnectorFeedback();
  refreshWorkspaceControls?.();
  clearSetupCalendarComparison();
  clearSetupInboxHandoff();
  retireClosedGoogleReaderReturns();
  document.querySelector("#setup-sms-retention-feedback").textContent = "";
  hideSMSSetupHandoff();
  accountSetup.hidden = false;
  updateCompanionControls();
  if (workspaceTools.open) {
    workspaceTools.open = false;
    personalMemory.open = false;
    clearPersonalMemory();
    clearTrackedGoals();
  }
  if (historyDrawer.open) {
    historyDrawer.open = false;
    clearConversationHistory();
    historyQuery.value = "";
  }
  document.querySelector("#account-setup-heading").focus?.();
  const generation = accountSetupGeneration;
  const refreshWorkspace = () => {
    if (generation === accountSetupGeneration && !accountSetup.hidden) return refreshWorkspaceOnOpen?.();
  };
  const discordRefresh = refreshDiscordOnOpen?.();
  return discordRefresh ? discordRefresh.then(refreshWorkspace) : refreshWorkspace();
}
openAccountSetup.addEventListener("click", showAccountSetup);

async function checkSMSStatus(field, current, {setup = false} = {}) {
  const consentRevision = smsConsentRevision;
  const inboxRevision = smsInboxRevision;
  const labels = new Map([
    ["texting-enabled", smsConsentEnabled],
    ["texting-disabled", "Texting is off for this phone. " + smsOffRetention +
      " Open Manage SMS to verify the phone and enable texting."],
    ["texting-link-pending", "Texting is off. Send the verification code from your phone, then open Manage SMS."],
    ["texting-link-proved", "Phone verified. Texting is still off. Open Manage SMS to review and enable texting."],
    ["texting-link-expired", "Texting is off and the verification expired. Open Manage SMS for a new code."],
    ["texting-unavailable", "SMS requires a configured phone connection."],
  ]);
  let status = null;
  try {
    const result = await request({cmd: setup ? "texting-setup-status" : "texting-status"});
    if (localPlanKeys(result, ["status"]) && labels.has(result.status)) status = result.status;
  } catch {
    // Keep the fallback when the local status request fails.
  }
  if (!current()) return null;
  if (consentRevision !== smsConsentRevision || inboxRevision !== smsInboxRevision) {
    field.textContent = "SMS status changed while checking. Check again.";
    return null;
  }
  if (status && status !== "texting-enabled") retireSMSContext();
  field.textContent = labels.get(status) || "SMS status could not be confirmed.";
  return status;
}

function wireSMSRetention(button, feedback, view) {
  localSourceAction(button, async () => {
    const initial = view();
    const consent = smsConsentRevision;
    const current = () => initial !== null && initial === view() && consent === smsConsentRevision;
    feedback.textContent = "Checking local SMS storage…";
    try {
      const result = await request({cmd:"texting-retention"});
      if (!current()) return;
      if (localPlanKeys(result, ["status"]) && result.status === "texting-unavailable") {
        retireSMSContext();
        feedback.textContent = textReplyOutcome(result.status);
        return;
      }
      if (!localPlanKeys(result, ["status","message_bodies"]) || result.status !== "texting-retention" ||
          !Number.isInteger(result.message_bodies) || result.message_bodies < 0 || result.message_bodies > 30) {
        throw new Error("SMS retention unavailable");
      }
      feedback.textContent = "Stored incoming SMS bodies: " + result.message_bodies + " of 30. " + smsOffRetention;
    } catch {
      if (current()) feedback.textContent = "Local SMS retention could not be checked.";
    } finally {
      if (!current() && feedback.textContent === "Checking local SMS storage…") feedback.textContent = "";
    }
  }, () => view() !== null);
}

let activeAccountAccess = null;
let clearAccountAccessStatus = null;
let smsAccountRetentionFeedback = null;

async function checkWorkspacePurpose(purpose, label, feedback, onGranted, isCurrent = () => true) {
  const inboxReview = workspaceInboxReview;
  const previews = [...workspacePreviewReviews];
  let result;
  try {
    result = await canvasAssignmentBridge().postMessage({workspace_action: "status"});
  } catch {
    result = null;
  }
  if (!isCurrent()) return;
  const verified = result?.phase === "connected" && validWorkspaceAccount(result.email) &&
      Number.isSafeInteger(result.generation) && result.generation >= 0 &&
      validWorkspacePurposes(result.requested_purposes) &&
      validWorkspacePurposes(result.granted_purposes) && result.granted_purposes.length &&
      result.granted_purposes.every(grant => result.requested_purposes.includes(grant));
  if (inboxReview && inboxReview === workspaceInboxReview &&
      (!verified || result.email !== inboxReview.account || result.generation !== inboxReview.generation ||
       !result.granted_purposes.includes("gmail-inbox"))) retireWorkspaceInboxReview();
  for (const [key, review] of previews) {
    if (workspacePreviewReviews.get(key) === review &&
        (!verified || result.email !== review.account || result.generation !== review.generation ||
         !result.granted_purposes.includes(key))) retireWorkspacePreviewReview(key);
  }
  if (verified && result.requested_purposes.includes(purpose)) {
    const granted = result.granted_purposes.includes(purpose);
    if (granted) onGranted?.(result.email, result.generation);
    const account = " for " + result.email;
    feedback.textContent = granted ? label + " access granted" + account + "." :
      label + " access was not granted" + account +
      ". Disconnect and reconnect Google Workspace to review consent again.";
    return !granted;
  } else if (["disconnected", "expired", "consent-declined", "awaiting-consent", "exchanging"].includes(result?.phase)) {
    feedback.textContent = "Google Workspace is " + result.phase.replace("-", " ") + ".";
    return ["disconnected", "expired", "consent-declined"].includes(result.phase);
  } else feedback.textContent = label + " status is unavailable.";
}

function appendWorkspaceSetupButton(entry, current, onOpen = null) {
  const setup = document.createElement("button");
  setup.type = "button";
  setup.textContent = "Open Google Workspace setup";
  localSourceAction(setup, () => {
    const opened = showAccountSetup();
    onOpen?.(accountSetupGeneration);
    document.querySelector("#setup-workspace-status").focus?.();
    return opened;
  }, current);
  entry.append(setup);
  return setup;
}

function showWorkspaceConnectionReview(purpose, label, operation) {
  const configured = configuredWorkspacePurposes.has(purpose);
  const message = !configured ? label + " access is unavailable in this Workspace build." :
    operation === "disconnect" ?
      "Review the Workspace connection in Account Setup. Disconnecting also ends access for other Workspace purposes." :
      "Review Google Workspace setup for " + label + ". Google shows the requested permissions during sign-in.";
  const entry = addEntry("chat-note", "Google Workspace", message, "");
  if (configured) {
    const ticket = chatTicket, generation = accountSetupGeneration;
    appendWorkspaceSetupButton(entry, () => ticket === chatTicket && generation === accountSetupGeneration);
  }
}

async function checkWorkspacePurposeInChat(purpose, label, requestPreview = false, day = null, planMode = null,
    labelPreview = null) {
  const calendar = purpose === "calendar-read";
  const previewLabel = calendar ? "Calendar" : "Gmail inbox";
  if (requestPreview) {
    retireWorkspacePreviewResume(purpose);
    retireWorkspacePreviewReview(purpose);
  }
  const ticket = chatTicket, generation = accountSetupGeneration;
  const inboxRevision = purpose === "gmail-inbox" && requestPreview ? ++gmailInboxRevision : null;
  const calendarRequest = calendar && requestPreview ? ++workspaceCalendarPreviewRequest : null;
  if (inboxRevision !== null) retireGmailHeaderPreview();
  const currentRequest = () => ticket === chatTicket &&
    (inboxRevision === null || inboxRevision === gmailInboxRevision) &&
    (calendarRequest === null || calendarRequest === workspaceCalendarPreviewRequest);
  const current = () => currentRequest() && generation === accountSetupGeneration;
  chatBusy = true;
  updateCompanionControls();
  try {
    let message = "", access;
    const needsConsent = await checkWorkspacePurpose(purpose, label, {
      set textContent(value) { message = value; },
    }, (account, generation) => {
      access = {workspace_account: account, workspace_generation: generation};
    }, current);
    if (!current()) return;
    const binding = requestPreview ? access : null;
    const entry = addEntry("chat-note", "Status", message, "");
    if (needsConsent) {
      const calendarRevision = googleCalendarRevision;
      appendWorkspaceSetupButton(entry, current, requestPreview ? setupGeneration => {
        pendingWorkspacePreviewReturn = {
          setupGeneration, purpose,
          current:() => currentRequest() && (!calendar || calendarRevision === googleCalendarRevision),
          label:calendar ? "Calendar" : "Gmail",
          resume:() => checkWorkspacePurposeInChat(purpose,label,true,day,planMode,labelPreview)
        };
      } : null);
    } else if (binding) {
      const preview = document.createElement("button");
      preview.type = "button";
      preview.textContent = day ? "Review Calendar for " + day :
        calendar ? "Review the next 24 hours" :
        labelPreview ? "Review Gmail label selection" : "Review Gmail inbox headers";
      let inboxReview;
      if (!calendar) {
        inboxReview = {entry, account:binding.workspace_account, generation:binding.workspace_generation,
          cards:[], pending:false, label:Boolean(labelPreview)};
        workspaceInboxReview = inboxReview;
        expireWorkspaceInboxReview(inboxReview);
      }
      const review = {button:preview, entry, account:binding.workspace_account,
        generation:binding.workspace_generation};
      workspacePreviewReviews.set(purpose, review);
      preview.addEventListener("click", async () => {
        if (!current() || chatBusy || preview.disabled || workspacePreviewReviews.get(purpose) !== review ||
            (inboxReview && workspaceInboxReview !== inboxReview)) return;
        preview.disabled = true;
        const currentRead = () => current() && workspacePreviewReviews.get(purpose) === review &&
          (!inboxReview || workspaceInboxReview === inboxReview);
        if (inboxReview) {
          clearTimeout(inboxReview.timer);
          inboxReview.pending = true;
        }
        chatBusy = true;
        updateCompanionControls();
        let followUp;
        if (calendar) {
          clearCombinedBriefing();
          activeCalendarComparison = null;
        }
        const revision = calendar ? ++googleCalendarRevision : null;
        try {
          const action = calendar ? (day ? "read-calendar-day" : "read-calendar") :
            labelPreview ? "preview-inbox-label" : "preview-inbox";
          const request = {...binding, workspace_action: planMode ? action + "-for-plan" : action};
          if (day) request.day = day;
          if (labelPreview?.name) request.requested_label = labelPreview.name;
          const result = await canvasAssignmentBridge().postMessage(request);
          if (!currentRead()) return;
          if (result?.phase === "preview-canceled") {
            addNote((calendar ? "Calendar" : "Gmail") + " preview canceled.");
          } else if (day && result?.phase === "invalid-day") {
            addNote("Choose a Calendar date from today through the next six days on this Mac.");
          } else if (inboxReview) {
            const exact = result?.account_label === binding.workspace_account;
            const view = exact && showGmailHeaderPreview(result, inboxReview.label, ticket, generation, null, inboxReview);
            if (!view) addNote("The Workspace Gmail review did not return a confirmed preview.");
            else {
              inboxReview.preview = view;
              expireWorkspaceInboxReview(inboxReview);
            }
            if (view && labelPreview?.term) {
              if (view.label === labelPreview.name) filterCurrentGmailHeaders(labelPreview.term);
              else addNote("A different label was approved. Its headers were shown without applying this filter.");
            }
          } else {
            const agenda = planMode ? [] : null;
            if (!renderWorkspaceCalendarPreview(entry, result, binding.workspace_account, day, agenda)) {
              addNote("The " + previewLabel +
                " preview could not be confirmed. Check the current Workspace connection.");
            } else if (planMode && revision === googleCalendarRevision) {
              const start = calendarInstantMicros(result.start), end = calendarInstantMicros(result.end);
              if (start === null || end === null || start >= end ||
                  (day ? end - start > 26n * 3600000000n : end - start !== 24n * 3600000000n) ||
                  result.rows.some(row => typeof row.blocks_time !== "boolean")) {
                addNote("The reviewed Calendar window could not be matched to the local plan.");
              } else {
                const snapshot = {
                  start: result.start, end: result.end, requested_day: result.requested_day, day_zone: result.day_zone,
                  candidates: result.rows, calendar_zone: result.day_zone || "UTC",
                  usable_complete: result.usable_complete, account_label: binding.workspace_account,
                };
                const comparison = offerCalendarComparison(entry, snapshot, agenda,
                  (result.usable_complete ? "Returned events from the primary calendar. " : "Partial primary calendar coverage. ") +
                  "Account " + binding.workspace_account + ".", ticket, revision, Date.now(), generation, {readOnly:true, changeConnector:"workspace"});
                review.retireComparison = comparison.retire;
                followUp = activeCalendarComparison[planMode];
              }
            } else if (day && !planMode) {
              const observed = Date.now();
              const button = offerCalendarChangeStart(entry, result, "workspace", () => {
                const age = Date.now() - observed;
                return currentRead() && revision === googleCalendarRevision && age >= 0 && age <= 5 * 60 * 1000;
              });
              if (button) review.retireComparison = () => { button.disabled = true; };
            }
          }
        } catch {
          if (currentRead()) addNote("The " + previewLabel +
            " preview was unavailable. Check the current Workspace connection.");
        } finally {
          if (workspacePreviewReviews.get(purpose) === review && !review.retireComparison)
            retireWorkspacePreviewReview(purpose);
          if (inboxReview) {
            inboxReview.pending = false;
            if (workspaceInboxReview === inboxReview && !inboxReview.preview) retireWorkspaceInboxReview();
          }
          if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
        }
        await followUp?.();
      });
      entry.append(preview);
    }
  } finally {
    if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
  }
}

function showAccountAccessInChat() {
  activeAccountAccess?.remove();
  smsAccountRetentionFeedback = null;
  const workspaceSend = canSetUpWorkspace && configuredWorkspacePurposes.has("gmail-send");
  const workspaceInbox = canSetUpWorkspace && setupAccounts.includes("workspace-gmail-inbox");
  const workspaceCalendar = canSetUpWorkspace && setupAccounts.includes("workspace-calendar-read");
  const available = [
    [canSetUpCanvas, "Canvas", (canvasInstructorUnavailable
      ? "Review course and assignment information. "
      : "Review course, syllabus, instructor and assignment information. ") +
      "Try “Read Canvas assignment 11 in course 82 for planning” with your course and assignment IDs.",
      field => checkCanvasStatus(message => {field.textContent = message;})],
    [canReviewProfessorSend || workspaceSend, "Gmail sending", canReviewProfessorSend
      ? "Review the exact account and message before sending."
      : "Approve sending access in Google Workspace. This setup cannot review or send a professor email.",
      workspaceSend ? (field, current) => checkWorkspacePurpose("gmail-send", "Gmail sending", field, null, current) :
        field => connectCanvasFromChat(canvasAssignmentBridge(), "status", message => {field.textContent = message;})],
    [canSetUpGmailInbox || workspaceInbox, "Gmail inbox",
      "Preview a small header sample from the inbox or one selected label. Message bodies and attachments are outside this access.",
      workspaceInbox ? (field, current) => checkWorkspacePurpose("gmail-inbox", "Gmail inbox", field, null, current) :
        field => gmailInboxFromChat("status", field)],
    [canSetUpGoogleCalendar || workspaceCalendar, "Google Calendar", workspaceCalendar ? "Review a time window on the primary calendar." :
      "Read the next 24 hours or a selected day on the primary calendar.",
      workspaceCalendar ? (field, current) => checkWorkspacePurpose("calendar-read", "Google Calendar", field, null, current) :
        field => googleCalendarFromChat("status", field)],
    [canSetUpSMS, "SMS", "Check whether texting is enabled for this phone without opening the inbox.",
      checkSMSStatus],
  ];
  const item = addEntry("chat-assistant", "Account access",
    hasNativeAccountSetup ? "These are the connections this window can request. Check each connection separately." :
      "Open the native VANCE window for account connections.",
    "Each connection has its own account and purpose.");
  const list = document.createElement("ul");
  const ticket = chatTicket;
  activeAccountAccess = item;
  const current = () => ticket === chatTicket && activeAccountAccess === item;
  const clearStatuses = [];
  clearAccountAccessStatus = () => {
    for (const clear of clearStatuses) clear();
  };
  for (const [configured, name, description, checkStatus] of available) {
    const line = document.createElement("li");
    line.textContent = (hasNativeAccountSetup && configured ? "Available to connect · " : "Unavailable here · ") +
      name + " · " + description;
    if (hasNativeAccountSetup && configured) {
      const check = document.createElement("button");
      check.type = "button";
      check.textContent = "Check " + name + " status";
      const status = document.createElement("p");
      status.setAttribute("role", "status");
      let setup;
      const clearStatus = () => {
        status.textContent = "";
        setup?.remove();
        setup = null;
      };
      clearStatuses.push(clearStatus);
      localSourceAction(check, async () => {
        clearStatus();
        const generation = accountSetupGeneration;
        const fresh = () => current() && generation === accountSetupGeneration;
        status.textContent = "Checking…";
        try {
          if (name==="Canvas" && pendingProfessorWording?.ticket===chatTicket) {
            await pendingProfessorWording.checkConnection(message=>{
              if (fresh()) status.textContent="Checked at "+new Date().toLocaleTimeString()+" · "+message;
            });
            return;
          }
          const needsConsent = await checkStatus({
            set textContent(message) {
              if (fresh()) status.textContent = "Checked at " + new Date().toLocaleTimeString() + " · " + message;
            },
          }, fresh);
          if (needsConsent !== true || !fresh()) return;
          const recovery = document.createElement("button");
          recovery.type = "button";
          recovery.textContent = "Open Workspace setup for " + name;
          setup = recovery;
          localSourceAction(recovery, () => {
            const opened = showAccountSetup();
            document.querySelector("#setup-workspace-status").focus?.();
            return opened;
          }, () => fresh() && setup === recovery);
          line.append(recovery);
        } finally {
          if (current() && !fresh()) status.textContent = "";
        }
      }, current);
      line.append(check, status);
      if (name === "Gmail sending" && canReviewProfessorSend) {
        const activity = document.createElement("button");
        activity.type = "button";
        activity.textContent = "Show Gmail send activity";
        localSourceAction(activity, () => showGmailSendActivity(current), current);
        line.append(activity);
      }
      if (name === "SMS") {
        const retention = document.createElement("button");
        retention.type = "button";
        retention.textContent = "Check SMS retention";
        const feedback = document.createElement("p");
        feedback.setAttribute("role", "status");
        smsAccountRetentionFeedback = feedback;
        wireSMSRetention(retention, feedback, () => current() ? item : null);
        const activity = document.createElement("button");
        activity.type = "button";
        activity.textContent = "Show SMS reply activity";
        localSourceAction(activity, showSMSReplyActivity, current);
        line.append(activity);
        line.append(retention, feedback);
      }
    }
    list.append(line);
  }
  item.append(list);
  if (canSetUpBrowserText || canSetUpDiscord || canSetUpMessages || canSetUpWorkspace ||
      (hasNativeAccountSetup && available.some(([configured]) => configured))) {
    const open = document.createElement("button");
    open.type = "button";
    open.textContent = canSetUpBrowserText ? "Open source setup" : "Open account setup";
    open.addEventListener("click", () => {
      if (current() && !chatBusy) showAccountSetup();
    });
    item.append(open);
  }
  const local = document.createElement("button");
  local.type = "button";
  local.textContent = "Show local source access";
  localSourceAction(local, showLocalSourceAccess, current);
  item.append(local);
}

let retireLocalSourceAccess = null;

function localSourceAction(button, run, isCurrent) {
  button.addEventListener("click", async () => {
    if (!isCurrent() || button.disabled || chatBusy || startBusy || obligationBusy ||
        attachmentBusy || asrBusy || microphone?.active) return;
    button.disabled = true;
    try { await run(); }
    catch { if (isCurrent()) addNote("The local review could not be opened."); }
    finally { if (isCurrent()) button.disabled = false; }
  });
}

function showLocalSourceAccess() {
  retireLocalSourceAccess?.();
  const ticket = chatTicket, generation = accountSetupGeneration;
  const item = addEntry("chat-assistant", "Local source access",
    "Choose a review to check what is available. Opening this card does not read content.",
    "Account connections and approval to send a message are separate.");
  const sources = [
    ["Selected browser text", canSetUpBrowserText ?
      "Allow one site for five minutes. Preview a selection before deciding whether to save it." :
      "New browser previews are unavailable in this window.",
      canSetUpBrowserText ? ["Review browser text permission", () => showBrowserTextConsent()] : null],
    ["Saved browser selections",
      "See previously saved selections. Preview, use in chat, and forget are separate choices.",
      ["Show saved browser selections", () => showSavedBrowserSources()]],
    ["App activity", hasNativeAccountSetup ?
      "The native app can review foreground time for one app after you approve a short session." :
      "Open the native app to review foreground time.",
      hasNativeAccountSetup ? ["Check app activity session", () => reviewForegroundContext("status")] : null],
    ["Local memory",
      "Review the preferences and goals you chose to save. You can replace them or exclude them from use.",
      ["Show local memory", () => localMemoryChat(null, null)]],
  ];
  const controls = [];
  const retire = () => controls.forEach(button => { button.disabled = true; });
  retireLocalSourceAccess = retire;
  const current = () => chatTicket === ticket && generation === accountSetupGeneration &&
    retireLocalSourceAccess === retire;
  const list = document.createElement("ul");
  for (const [title, detail, action] of sources) {
    const row = document.createElement("li");
    row.textContent = title + " · " + detail;
    if (action) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = action[0];
      localSourceAction(button, async () => {
        try { await action[1](); }
        finally { if (!current()) retire(); }
      }, current);
      controls.push(button);
      row.append(button);
    }
    list.append(row);
  }
  item.append(list);
}

function showChatHelp() {
  const item = addEntry("chat-assistant", "Ways to use VANCE",
    "Start with one request in chat.", "");
  const prompts = [
    ["Organize my day", "Get a proposal from your reviewed planning inputs."],
    ['Find saved source named "notes.txt"', "Find an exact filename in saved local snapshots."],
    ["Show my weekly briefing", "Summarize reviewed commitments and conflicts across the next seven local dates."],
    ["Show my reviewed week", "See fixed commitments and review counts across seven local dates."],
    ["Show reviewed decisions", "Revisit decisions you saved with reviewed evidence."],
    ["Show reviewed planning coverage", "See which local sources contributed to the plan."],
    ["Show my planning review queue", "See planning gaps and open the reviewed evidence for each item."],
    ['Find reviewed planning titles containing "Exam"', "Search titles you reviewed for planning without opening a provider."],
    ["Show my reviewed replies and requests", "See replies and actions you marked in local planning."],
    ["Show pending chat reviews", "See the choices and confirmations waiting in this chat."],
    ["Start workflow demonstration", "Practice a short workflow using supported local planning views."],
    ["What’s due tomorrow?", "See deadlines from your current reviewed inputs without building a schedule."],
    ["What’s my next reviewed meeting?", "See the next fixed commitment in the next 24 hours from reviewed inputs."],
    ["Show reviewed deadlines for the next seven days", "See applicable deadlines grouped by local date."],
    ["Plan my day with transition time: 10 minutes", "Leave time after fixed commitments before flexible work in this proposal."],
    ["Draft an email to my professor", "Choose the course and review a local draft."],
  ];
  if (hasNativeAccountSetup && canSetUpCanvas && !canvasInstructorUnavailable && canReviewProfessorSend) prompts.push(
    ["Email my professor", "Review the sender, recipient and exact message before a Gmail send."]);
  if (hasNativeAccountSetup && canSetUpCanvas) prompts.push(
    ["Show saved Canvas assignments", "Review one saved assignment for a day proposal."]);
  const workspaceCalendar = canSetUpWorkspace && configuredWorkspacePurposes.has("calendar-read");
  const workspaceInbox = canSetUpWorkspace && configuredWorkspacePurposes.has("gmail-inbox");
  if (hasNativeAccountSetup && (canSetUpGoogleCalendar || workspaceCalendar)) prompts.push(
    ["Read Google Calendar", "Review a window on your primary calendar."]);
  if (workspaceInbox && !canSetUpGmailInbox) prompts.push(
    ["Preview my Gmail inbox", "Review up to five recent inbox headers."],
    ["Choose a Gmail label", "Review label names, then choose whether to preview one label."]);
  if (hasNativeAccountSetup) prompts.push(
    ["Watch Chrome activity", "Review foreground timing for one app for up to ten minutes. Say “Watch Chrome activity for two minutes” to request a shorter window."]);
  if (canSetUpBrowserText) prompts.push(
    ["Show browser text permission", "Review local previews for the configured site."]);
  const list = document.createElement("ul");
  for (const [command, explanation] of prompts) {
    const row = document.createElement("li");
    row.textContent = "“" + command + "” · " + explanation;
    list.append(row);
  }
  item.append(list);
  const ticket = chatTicket;
  const examples = [
    [canSetUpCanvas, "Insert professor draft example",
      "Draft an email to my professor with subject “Office hours” and message “Could we meet to discuss class?”"],
    [canSetUpCanvas, "Insert saved Canvas assignments example", "Show saved Canvas assignments"],
    [canSetUpGmailInbox || workspaceInbox, "Insert Gmail label search example", "Find in my Gmail label “Course work”: exam"],
    [canSetUpGoogleCalendar, "Insert Calendar briefing example", "Show my daily briefing with Google Calendar tomorrow"],
    [workspaceInbox && !canSetUpGmailInbox, "Insert Gmail inbox preview example", "Preview my Gmail inbox"],
    [workspaceCalendar && !canSetUpGoogleCalendar, "Insert Calendar preview example", "Show my Google Calendar tomorrow"],
  ];
  if (hasNativeAccountSetup && examples.some(([available]) => available)) {
    const exampleHint = document.createElement("p");
    exampleHint.textContent = "Insert an example, edit it, then submit it when ready.";
    item.append(exampleHint);
    for (const [available,label,example] of examples) {
      if (!available) continue;
      const insert = document.createElement("button");
      insert.type = "button";
      insert.textContent = label;
      insert.addEventListener("click", () => {
        if (ticket !== chatTicket || chatBusy || startBusy || obligationBusy ||
            attachmentBusy || asrBusy || microphone?.active) return;
        if (chatText.value.trim()) addNote("Keep or clear the text already in the message box before inserting an example.");
        else chatText.value = example;
        chatText.focus?.();
      });
      item.append(insert);
    }
  }
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Show account access";
  button.addEventListener("click", () => {
    if (ticket !== chatTicket || chatBusy || button.disabled) return;
    button.disabled = true;
    showAccountAccessInChat();
  });
  item.append(button);
}

function clearSetupConnectorFeedback() {
  for (const purpose of ["canvas", "gmail", "inbox", "calendar"]) {
    const field = document.querySelector("#setup-" + purpose + "-feedback");
    setupFeedback[purpose].clearIfCurrent(field.textContent);
  }
}

function closeAccountSetup() {
  retireSavedCalendarReviews();
  pendingWorkspacePreviewReturn = null;
  clearCombinedBriefing();
  accountSetupGeneration++;
  if (pendingProfessorLookup?.assignmentLookup) retireProfessorLookup();
  clearSetupConnectorFeedback();
  clearAccountAccessStatus?.();
  if (browserConsentView?.canvasConnectionOptions) clearBrowserConsentView();
  if (browserSelectionView?.setupBound) clearBrowserSelectionView();
  retireCanvasBriefingReminders();
  accountSetup.hidden = true;
  const leadFeedback = document.querySelector("#setup-lead-review-feedback");
  if (leadFeedback) leadFeedback.textContent = "";
  document.querySelector("#setup-messages-feedback").textContent = "";
  document.querySelector("#setup-messages-voice-feedback").textContent = "";
  document.querySelector("#setup-discord-status").textContent = "";
  document.querySelector("#setup-discord-check").hidden = true;
  document.querySelector("#setup-discord-cancel").hidden = true;
  document.querySelector("#setup-workspace-feedback").textContent = "";
  clearSetupCalendarComparison();
  clearSetupInboxHandoff();
  retireClosedGoogleReaderReturns();
  hideSMSSetupHandoff();
  updateCompanionControls();
}

function continueFromAccountSetup() {
  const pending = pendingWorkspacePreviewReturn;
  const canResume = !accountSetup.hidden && pending?.setupGeneration === accountSetupGeneration && pending.current();
  closeAccountSetup();
  chatText.focus?.();
  if (!canResume) return;
  const generation = accountSetupGeneration;
  const item = addEntry("chat-note", "Google Workspace",
    "Recheck access for your requested preview when ready.", "");
  const resume = document.createElement("button");
  resume.type = "button";
  resume.textContent = "Resume " + pending.label + " preview";
  const view = {purpose:pending.purpose, button:resume};
  activeWorkspacePreviewResume = view;
  localSourceAction(resume, () => {
    retireWorkspacePreviewResume();
    return pending.resume();
  }, () => activeWorkspacePreviewResume === view && pending.current() && generation === accountSetupGeneration);
  item.append(resume);
}
skipAccountSetup.addEventListener("click", continueFromAccountSetup);
setupBrowserText.addEventListener("click", async () => {
  if (!canSetUpBrowserText || accountSetup.hidden || setupBrowserText.disabled) return;
  closeAccountSetup();
  await showBrowserTextConsent();
  chatText.focus?.();
});
setupForeground.hidden = !hasNativeAccountSetup;
setupForegroundApp.addEventListener("change", updateCompanionControls);
foregroundReview.addEventListener("click", () => reviewForegroundContext("status"));
setupForegroundReview.addEventListener("click", async () => {
  const app = setupForegroundApp.value;
  if (!hasNativeAccountSetup || accountSetup.hidden || setupForegroundReview.disabled ||
      !Object.hasOwn(foregroundAppNames, app)) return;
  closeAccountSetup();
  await reviewForegroundContext("start", app);
  chatText.focus?.();
});
setupCanvas.addEventListener("click", () => beginAccountSetup());
setupCanvasStatus.addEventListener("click", () => {
  if (accountSetup.hidden || setupCanvasStatus.disabled || !canSetUpCanvas || !canvasAssignmentBridge()) return;
  const generation = accountSetupGeneration;
  setupFeedback.canvas.textContent = "";
  return checkCanvasStatus(message => {
    if (!accountSetup.hidden && generation === accountSetupGeneration) setupFeedback.canvas.textContent = message;
  });
});
setupCanvasInstructor.addEventListener("click", () => {
  if (accountSetup.hidden || setupCanvasInstructor.disabled || !hasNativeAccountSetup ||
      !canSetUpCanvas || !canvasAssignmentBridge()) return;
  if (canvasInstructorUnavailable) {
    setupFeedback.canvas.textContent = canvasInstructorUnavailableMessage;
    return;
  }
  const course = pendingProfessorCourse;
  const lookup = pendingProfessorLookup;
  const canReplaceCourse = staleLocalInstructorPrompt(course);
  const canReplaceLookup = staleLocalInstructorLookup(lookup);
  if ((course?.ticket === chatTicket && !canReplaceCourse) ||
      (lookup?.ticket === chatTicket && !canReplaceLookup) ||
      pendingProfessorWording?.ticket === chatTicket) {
    addNote("Finish or cancel the current Canvas review before starting another instructor lookup.");
    return;
  }
  if (course?.ticket === chatTicket || lookup?.ticket === chatTicket) retireProfessorWording();
  continueFromAccountSetup();
  return startCanvasInstructorLookup(null, {needsCourse:true});
});
setupGmail.addEventListener("click", () => beginAccountSetup("connect"));
setupGmailStatus.addEventListener("click", () => beginAccountSetup("status"));
setupGmailDisconnect.addEventListener("click", () => beginAccountSetup("disconnect"));
setupGmailSave.addEventListener("click", () => beginAccountSetup("save"));
setupGmailSaved.addEventListener("click", () => beginAccountSetup("saved"));
function pendingSetupGoogleReader(reader, purpose) {
  const pending = pendingGoogleReaderReturns.get(reader);
  return pending?.status && pending.status === setupFeedback[purpose] &&
    pending.ticket === chatTicket && pending.isOpen();
}
function setupReaderAction(button, run, action, feedback) {
  if (accountSetup.hidden || button.disabled) return;
  if (action !== "status") retireProfessorWording();
  return run(action, feedback);
}
for (const [action, button] of Object.entries(gmailInboxButtons)) {
  button.addEventListener("click", () => {
    const generation = accountSetupGeneration;
    return setupReaderAction(button, (operation, feedback) =>
      gmailInboxFromChat(operation, feedback, null, () =>
        !accountSetup.hidden && generation === accountSetupGeneration),
      action === "disconnect" && pendingSetupGoogleReader("Gmail inbox", "inbox") ? "cancel-sign-in" : action,
      setupFeedback.inbox);
  });
}
for (const [action, button] of Object.entries(googleCalendarButtons)) {
  button.addEventListener("click", () => {
    const generation = accountSetupGeneration;
    return setupReaderAction(button, (operation, feedback) =>
      googleCalendarFromChat(operation, feedback, null, () =>
        !accountSetup.hidden && generation === accountSetupGeneration),
      action === "disconnect" && pendingSetupGoogleReader("Google Calendar", "calendar") ? "cancel-sign-in" : action,
      setupFeedback.calendar);
  });
}
const calendarDayInput = document.querySelector("#calendar-day");
const calendarDayButton = document.querySelector("#calendar-read-day");
calendarDayButton.addEventListener("click", () => {
  if (accountSetup.hidden || calendarDayButton.disabled || chatBusy || !canSetUpGoogleCalendar) return;
  const day = calendarDayInput.value;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || resolveGoogleCalendarDay(day) !== day) {
    setupFeedback.calendar.textContent = "Choose a valid date first. Nothing was read.";
    return;
  }
  const generation = accountSetupGeneration;
  return setupReaderAction(calendarDayButton, (action, feedback) =>
    googleCalendarFromChat(action, feedback, day, () =>
      !accountSetup.hidden && generation === accountSetupGeneration && calendarDayInput.value === day),
  "read-day", setupFeedback.calendar);
});
for (const [id, connector, action] of [
  ["#calendar-retained-status","standalone","retained-status"],
  ["#workspace-calendar-retained-status","workspace","retained-status"],
  ["#calendar-delete-saved","standalone","delete-saved"],
  ["#workspace-calendar-delete-saved","workspace","delete-saved"]
]) {
  const button = document.querySelector(id);
  button.addEventListener("click", () => {
    const configured = connector === "workspace" ?
      canSetUpWorkspace && configuredWorkspacePurposes.has("calendar-read") : canSetUpGoogleCalendar;
    if (!configured || accountSetup.hidden || button.disabled || chatBusy) return;
    continueFromAccountSetup();
    return reviewCalendarChanges({action, connector});
  });
}
setupCalendar.addEventListener("click", () => {
  if (hasNativeAccountSetup && !accountSetup.hidden && !setupCalendar.disabled) openAttachmentPicker(calendarFile);
});
refreshStatus(false);

function renderCannedIntent() {
  const host = document.querySelector("#canned-intent");
  host.replaceChildren();
  for (const [name, value] of Object.entries(CANNED_INTENT)) {
    const row = document.createElement("div");
    const term = document.createElement("dt");
    const detail = document.createElement("dd");
    term.textContent = name;
    detail.textContent = String(value);
    row.append(term, detail);
    host.append(row);
  }
}

function grantFixture() {
  post({cmd: "grant", id: grantId.value, capability: grantCapability.value});
}

function prepareTask() {
  if (!grantReady(grantId.value)) {
    return;
  }
  post({
    cmd: "prepare",
    venue: CANNED_INTENT.venue,
    date: CANNED_INTENT.date,
    time: CANNED_INTENT.time,
    timezone: CANNED_INTENT.timezone,
    party_size: CANNED_INTENT.party_size,
    grant: grantId.value,
    valid_seconds: CANNED_INTENT.valid_seconds,
  });
}

function taskStep(cmd, needsGrant) {
  if (needsGrant !== false && !grantReady(grantId.value)) {
    return;
  }
  if (!taskId.value) {
    show({status: "refused", reason: "task"}, "Select a synthetic task id first.");
    return;
  }
  post({cmd: cmd, id: taskId.value});
}

function revokeGrant() {
  if (!selectedTask || taskId.value !== selectedTask || !selectedGrant) {
    show({status: "refused", reason: "task"}, "Show the selected synthetic task before revoking its fixture grant.");
    return;
  }
  post({cmd: "revoke", id: selectedGrant});
}

function checkScalar(event) {
  event.preventDefault();
  post({cmd: "check", value: checkValue.value});
}

function grantReady(id) {
  if (!id || id !== grantedId) {
    show({status: "refused", reason: "grant"}, "Grant this fixture capability before prepare, admit, or issue.");
    return false;
  }
  return true;
}

async function post(body) {
  stateLabel.textContent = "Sending " + body.cmd + ".";
  try {
    const payload = await request(body);
    if (body.cmd === "grant" && payload && payload.active === true && payload.id === body.id) {
      grantedId = payload.id;
    }
    if (body.cmd === "revoke" && payload && payload.state === "applied" && payload.id === grantedId) {
      grantedId = "";
    }
    show(payload, labelFor(payload, body.cmd));
  } catch (error) {
    show({status: "refused", reason: "unavailable"}, "The shell could not read a response.");
  }
}

function labelFor(payload, cmd) {
  if (!payload || typeof payload !== "object") {
    return "Response received for " + cmd + ".";
  }
  if (payload.status === "refused" || payload.status === "rejected") {
    return "Refused. " + (payload.reason || cmd) + ".";
  }
  if (cmd === "inspect" && payload.adapter === "synthetic-metadata") {
    return "Fixture metadata only. Limit " + payload.limit + ". Stored outcomes are historical, not selected task evidence.";
  }
  if (cmd === "check" && typeof payload.status === "string") {
    return "Checker status " + payload.status + ".";
  }
  const task = selectedTaskPayload(payload);
  if (task) {
    return "Selected task outcome " + task.outcome + ". Desired " + (task.desired || "none") + ".";
  }
  if (payload.mode) {
    return "Broker mode " + payload.mode + ".";
  }
  if (Array.isArray(payload)) {
    return "Recall returned " + payload.length + " canaries.";
  }
  return "Command " + cmd + " completed.";
}

function selectedTaskPayload(payload) {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    return null;
  }
  const task = payload.task && typeof payload.task === "object" && !Array.isArray(payload.task) ? payload.task : payload;
  if (!task || Array.isArray(task) || typeof task.outcome !== "string" || typeof task.id !== "string") {
    return null;
  }
  return task;
}

function show(payload, label) {
  stateLabel.textContent = label;
  const task = selectedTaskPayload(payload);
  if (task) {
    setText("#show-outcome", task.outcome);
    setText("#show-desired", task.desired);
    setText("#show-receipt", task.receipt ? JSON.stringify(task.receipt) : "");
    setText("#show-freshness", task.evidence_freshness);
    if (typeof task.id === "string") {
      taskId.value = task.id;
      selectedTask = task.id;
    }
    if (typeof task.grant_id === "string") {
      selectedGrant = task.grant_id;
      setText("#show-grant", task.grant_id);
    }
  }
  result.textContent = JSON.stringify(payload, null, 2);
}

function setText(selector, value) {
  document.querySelector(selector).textContent = value ? String(value) : "None";
}

function updateCompanionControls() {
  if (localMemoryEdit && (localMemoryEdit.ticket!==chatTicket || localMemoryEdit.view!==localMemoryView)) localMemoryEdit=null;
  for (const item of localMemoryButtons) {
    if (item.ticket!==chatTicket || item.view!==localMemoryView) {item.button.disabled=true;localMemoryButtons.delete(item);}
  }
  const ready = modelState === "ready" && !chatBusy && !startBusy && !obligationBusy;
  document.querySelector("#obligation-load").disabled = obligationBusy;
  document.querySelector("#obligation-extract").disabled = !ready || !obligationLoaded || sourceBusy;
  modelStart.disabled = chatBusy || startBusy || modelState !== "stopped";
  chatSend.disabled = chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy || Boolean(microphone && microphone.active);
  const smsDraft = pendingSMSChatDraft !== null;
  chatSend.textContent = smsDraft ? "Answer SMS locally" : "Send";
  document.querySelector("#chat-input-hint").textContent = smsDraft ?
    "Enter to ask local AI. Review and approve a reply separately." :
    "Enter to send · Shift+Enter for a new line.";
  setupCanvas.disabled = setupCanvasStatus.disabled = setupCanvasInstructor.disabled = chatSend.disabled;
  setupGmail.disabled = chatSend.disabled;
  setupGmailStatus.disabled = chatSend.disabled;
  setupGmailDisconnect.disabled = chatSend.disabled;
  setupGmailDisconnect.textContent = gmailSetupPendingGeneration !== null &&
    gmailSetupPendingGeneration === accountSetupGeneration ? "Cancel Gmail sign-in" : "Disconnect Gmail";
  setupGmailSave.disabled = setupGmailSaved.disabled = chatSend.disabled;
  setupCalendar.disabled = chatSend.disabled;
  setupBrowserText.disabled = chatSend.disabled;
  setupForegroundReview.disabled = chatSend.disabled || !Object.hasOwn(foregroundAppNames, setupForegroundApp.value);
  foregroundReview.disabled = chatSend.disabled;
  for (const button of Object.values(gmailInboxButtons)) button.disabled = chatSend.disabled;
  setupInboxPreview.disabled = chatSend.disabled;
  for (const button of Object.values(googleCalendarButtons)) button.disabled = chatSend.disabled;
  gmailInboxButtons.disconnect.textContent = pendingSetupGoogleReader("Gmail inbox", "inbox") ?
    "Cancel Gmail inbox sign-in" : "Disconnect Gmail inbox";
  googleCalendarButtons.disconnect.textContent = pendingSetupGoogleReader("Google Calendar", "calendar") ?
    "Cancel Google Calendar sign-in" : "Disconnect Google Calendar";
  document.querySelector("#calendar-retained-status").disabled =
    document.querySelector("#workspace-calendar-retained-status").disabled =
    document.querySelector("#calendar-delete-saved").disabled =
    document.querySelector("#workspace-calendar-delete-saved").disabled = chatSend.disabled;
  document.querySelector("#calendar-read-day").disabled = setupCalendarPlan.disabled = chatSend.disabled;
  skipAccountSetup.disabled = chatBusy;
  document.querySelector("#mic-record").disabled = !microphone || microphone.active || chatBusy || startBusy || attachmentBusy || asrBusy || Boolean(chatText.value.trim());
  document.querySelector("#attachment-pick").disabled = chatBusy || attachmentBusy;
  document.querySelector("#canvas-pick").disabled = chatBusy || attachmentBusy;
  document.querySelector("#message-pick").disabled = chatBusy || attachmentBusy;
  document.querySelector("#calendar-pick").disabled = chatBusy || attachmentBusy;
  document.querySelector("#attachment-confirm").disabled = attachmentBusy;
  document.querySelector("#source-ask").disabled = !ready || !sourceLoaded || sourceBusy;
  document.querySelector("#source-load").disabled = sourceBusy;
  chatText.disabled = chatBusy;
  modelStop.disabled = false;
  chatClear.disabled = false;
  chatForm.setAttribute("aria-busy", chatBusy ? "true" : "false");
  const lookup = currentProfessorLookup();
  const courseChoicePending = lookup?.course?.some(option => !option.control.disabled);
  const instructorChoicePending = lookup?.instructor?.some(option => !option.control.disabled);
  const activity = asrBusy ? "Transcribing audio locally…" :
    attachmentBusy ? "Reading attachment…" :
    startBusy ? "Starting local AI…" :
    chatBusy ? (chatWork?.current() ? chatWork.label : "Working on your request…") :
    obligationBusy ? "Reviewing obligations…" :
    smsInboxRequest ? "Reading the SMS inbox…" :
    courseChoicePending ? "Choose a Canvas course to continue." :
    instructorChoicePending ? "Choose a Canvas instructor to continue." : "";
  if (chatActivity.textContent !== activity) chatActivity.textContent = activity;
  if (pendingReviewPanel.open) renderPendingChatReviewPanel();
  cancelInstructorButton.hidden = !(chatBusy && pendingProfessorLookup?.ticket===chatTicket &&
    pendingProfessorLookup.instructorOnly && pendingProfessorLookup.busy);
}

async function withChatActivity(label, current, operation) {
  const work = {label, current};
  chatWork = work;
  updateCompanionControls();
  try {
    return await operation();
  } finally {
    if (chatWork === work) {
      chatWork = null;
      updateCompanionControls();
    }
  }
}

function setBadge(text) {
  modelBadge.textContent = text;
}

function reportField(selector, value) {
  document.querySelector(selector).textContent = typeof value === "string" && value ? value : "Not reported.";
}

function stopPoll() {
  if (pollTimer !== null) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

function startPoll() {
  if (pollTimer !== null) {
    return;
  }
  pollTimer = setInterval(() => {
    refreshStatus(true);
  }, 1000);
}

function applyStatus(payload) {
  if (!payload || typeof payload.state !== "string" || payload.provider_key_required !== false) {
    modelState = "error";
    setBadge("Local AI status was not a usable local report.");
    stopPoll();
    updateCompanionControls();
    return;
  }
  if (payload.state !== "stopped" && payload.state !== "loading" && payload.state !== "ready" && payload.state !== "error" && payload.state !== "stopping") {
    modelState = "error";
    setBadge("Local AI reported an unknown state.");
    stopPoll();
    updateCompanionControls();
    return;
  }
  modelState = payload.state;
  const labels = {
    stopped: "Local AI stopped.",
    stopping: "Local AI stopping.",
    loading: "Local AI loading.",
    ready: "Local AI ready.",
    error: "Local AI error.",
  };
  let text = labels[payload.state];
  if (typeof payload.reason === "string" && payload.reason) {
    text += " " + payload.reason + ".";
  }
  setBadge(text);
  reportField("#model-name", payload.model);
  reportField("#model-destination", payload.destination);
  reportField("#model-authority", payload.authority);
  document.querySelector("#model-key").textContent = "No provider key is required.";
  if (payload.state === "loading") {
    startPoll();
  } else {
    stopPoll();
  }
  updateCompanionControls();
}

async function refreshStatus(fromPoll) {
  const ticket = modelTicket;
  try {
    const payload = await request({cmd: "model-status"});
    if (ticket !== modelTicket) {
      return;
    }
    applyStatus(payload);
  } catch (error) {
    if (ticket !== modelTicket) {
      return;
    }
    if (!fromPoll) {
      modelState = "error";
      setBadge("Local AI status could not be read.");
      updateCompanionControls();
    }
  }
}

async function startModel() {
  if (modelStart.disabled) {
    return;
  }
  startBusy = true;
  updateCompanionControls();
  const ticket = modelTicket;
  try {
    const payload = await request({cmd: "model-start"});
    if (ticket !== modelTicket) {
      return;
    }
    applyStatus(payload);
  } catch (error) {
    if (ticket !== modelTicket) {
      return;
    }
    modelState = "error";
    setBadge("Local AI did not start. No retry was sent.");
    stopPoll();
    updateCompanionControls();
  } finally {
    if (ticket === modelTicket) {
      startBusy = false;
      updateCompanionControls();
    }
  }
}

async function stopModel() {
  cancelCanvasAssignment();
  clearBrowserSelectionView();
  clearASR(false);
  const interruptedUpload = attachmentBusy;
  clearAttachmentView(false);
  if (interruptedUpload) document.querySelector("#attachment-status").textContent = "Transfer stopped. A source already committed remains saved; list saved texts to inspect or forget it.";
  clearProfileFind("Local AI stopped; pending profile selection discarded.");
  obligationTicket += 1;
  obligationBusy = false;
  clearObligations("Local AI stopped; pending candidates discarded.");
  sourceTicket += 1;
  sourceBusy = false;
  clearSourceAnswer("Model stopped; any pending source answer was discarded.");
  chatTicket += 1;
  modelTicket += 1;
  chatBusy = false;
  startBusy = false;
  stopPoll();
  clearTranscript();
  modelState = "stopping";
  setBadge("Stopping local AI.");
  updateCompanionControls();
  const ticket = modelTicket;
  const conversationTicket = chatTicket;
  try {
    const payload = await request({cmd: "model-stop"});
    if (ticket !== modelTicket) {
      return;
    }
    applyStatus(payload);
    if (conversationTicket === chatTicket) addNote("Stopped. Pending replies were discarded. Unsent browser requests were canceled; a dispatched browser action may already have opened a tab." + (payload?.browser_text_consent === "revoked" ? " Local browser text permission was revoked and pending text discarded. Previously saved sources remain until forgotten." : ""));
  } catch (error) {
    if (ticket !== modelTicket) {
      return;
    }
    modelState = "error";
    setBadge("Local AI stop could not be read.");
    updateCompanionControls();
  }
}

function canvasAssignmentBridge() {
  return window.webkit?.messageHandlers?.canvasAssignment;
}

let foregroundContextStarted = false;
let foregroundContextCard = null;
let pendingForegroundComparison = null;

function clearForegroundChat() {
  pendingForegroundComparison = null;
  foregroundReview.hidden = true;
  foregroundContextCard?.retire();
  foregroundContextCard = null;
  if (!foregroundContextStarted) return;
  foregroundContextStarted = false;
  try {
    void Promise.resolve(canvasAssignmentBridge()?.postMessage({foreground_context:"clear"})).catch(() => {});
  } catch {}
}

function validForegroundStatus(result,{action=null,app=null,minutes=null}={}) {
  if (!result || typeof result!=="object") return false;
  const fields = ["profile","session_id","phase","app","sample","reason","foreground_minutes","observed_minutes","remaining_seconds"];
  const validReason = result.phase === "active" ? result.reason === null && result.remaining_seconds > 0 :
      result.sample === "unknown" && result.remaining_seconds === 0 &&
      (result.phase === "expired" ? result.reason === "time-limit" :
        ["user","clock-unavailable","session-inactive","screen-sleep","system-sleep","workspace-changed","system-wake","session-return"].includes(result.reason));
  return !(result.profile!=="foreground-context-v1" || !contactUUID(result.session_id) ||
      Object.keys(result).length !== fields.length || !fields.every(key => Object.hasOwn(result,key)) ||
        !["active","paused","expired"].includes(result.phase) || !Object.values(foregroundAppNames).includes(result.app) ||
        (action === "start" && result.app !== foregroundAppNames[app]) ||
        (["pause","clear"].includes(action) && result.phase === "active") || action === "clear" || !validReason ||
        !["unknown","foreground","other"].includes(result.sample) ||
        !Number.isInteger(result.foreground_minutes) || !Number.isInteger(result.observed_minutes) ||
        result.foreground_minutes < 0 || result.observed_minutes < result.foreground_minutes ||
        result.observed_minutes > 10 || !Number.isInteger(result.remaining_seconds) ||
        result.remaining_seconds < 0 || result.remaining_seconds > (minutes ?? 10)*60 ||
        (minutes !== null && result.observed_minutes>minutes));
}

function foregroundPlanReview(entry,activityAtOpen,card) {
  const app=activityAtOpen.app;
  const setupGeneration=accountSetupGeneration;
  const current=()=>foregroundContextCard===card && setupGeneration===accountSetupGeneration;
  let comparison=null;
  const showComparison=async(date=null,isOpen=current)=>{
    const ticket=chatTicket;
    const open=()=>ticket===chatTicket && current() && isOpen();
    if (!open()) {
      if (foregroundContextCard === card && setupGeneration !== accountSetupGeneration)
        addNote("Check app activity again after changing account setup.");
      return;
    }
    comparison?.remove();
    comparison=null;
    const bridge=canvasAssignmentBridge();
    if (!bridge) return;
    pendingForegroundComparison=card;
    chatBusy=true;
    updateCompanionControls();
    try {
      const activity=await bridge.postMessage({foreground_context:"status"});
      if (!open()) return;
      if (!validForegroundStatus(activity) || activity.session_id!==activityAtOpen.session_id ||
          activity.app!==app || !activity.observed_minutes) {
        addNote("A current observation for this app is unavailable.");
        return;
      }
      const query=date ? {cmd:"reviewed-plan-on-date",day:date.day,zone:date.zone} : {cmd:"reviewed-day-plan"};
      const plan=await request(query);
      if (!open()) return;
      if (!validReviewedDayPlan(plan) || !Array.isArray(plan.effects) || plan.effects.length ||
          !Array.isArray(plan.data?.effects) || plan.data.effects.length ||
          (date && !standardReviewedDateScope(plan.data,date))) {
        addNote("A current reviewed plan was unavailable.");
        return;
      }
      const fresh=await bridge.postMessage({foreground_context:"status"});
      if (!open()) return;
      if (!validForegroundStatus(fresh) || fresh.session_id!==activityAtOpen.session_id || fresh.app!==app ||
          fresh.observed_minutes<activity.observed_minutes || fresh.foreground_minutes<activity.foreground_minutes ||
          fresh.remaining_seconds>activity.remaining_seconds) {
        addNote("The app activity observation changed. Check app activity and try again.");
        return;
      }
      comparison=document.createElement("section");
      const heading=document.createElement("h4"), timing=document.createElement("p"), proposal=document.createElement("p");
      heading.textContent="App activity beside the reviewed plan"+(date ? " · "+date.day+" · "+date.zone : "");
      const foreground=fresh.foreground_minutes, observed=fresh.observed_minutes;
      timing.textContent=(date ? "Current observation session · " : "")+activity.app+" · "+foreground+" foreground "+(foreground===1?"minute":"minutes")+
        " in "+observed+" observed "+(observed===1?"minute":"minutes")+".";
      proposal.className="bubble";
      proposal.textContent=reviewedPlanReply(plan);
      comparison.append(heading,timing,proposal);
      entry.append(comparison);
    } catch {
      if (open()) addNote("The activity and plan comparison could not be opened.");
    } finally {
      if (pendingForegroundComparison===card) {
        pendingForegroundComparison=null;
        if (ticket===chatTicket) {chatBusy=false;updateCompanionControls();}
      }
    }
  };
  if (activityAtOpen.observed_minutes) {
    const button=document.createElement("button");
    button.type="button";
    button.textContent="Show activity beside my reviewed plan";
    localSourceAction(button,()=>showComparison(),current);
    entry.append(button);
    offerReviewedDatePicker(entry,current,{label:"Compare activity with a specific date",preview:showComparison});
  }
  return showComparison;
}

async function reviewForegroundContext(action, app = null, card = null, minutes = null) {
  const interruptsComparison=action==="clear" && card!==null && pendingForegroundComparison===card;
  if ((chatBusy && !interruptsComparison) || startBusy || obligationBusy || attachmentBusy || asrBusy ||
      microphone?.active) return;
  const bridge = canvasAssignmentBridge();
  if (!bridge) { addNote("Open the native VANCE window to review app activity."); return; }
  if (card && foregroundContextCard !== card) return;
  if (interruptsComparison) pendingForegroundComparison=null;
  const ticket = chatTicket;
  chatBusy = true;
  if (action === "start") foregroundContextStarted = true;
  const retire = () => {
    foregroundContextCard?.retire();
    foregroundContextCard = null;
  };
  if (action !== "start") retire();
  updateCompanionControls();
  try {
    const request = app ? {foreground_context:action,app} : {foreground_context:action};
    if (minutes !== null) request.minutes=minutes;
    const result = await bridge.postMessage(request);
    if (ticket !== chatTicket) return;
    if (action === "start" && result === null) {
      addNote("The app activity review was canceled.");
      return;
    }
    retire();
    if (result?.profile !== "foreground-context-v1") {
      addNote(action === "start" ? "The app activity review was canceled or unavailable." : "App activity status was unavailable.");
      return;
    }
    if (result.phase === "idle" && Object.keys(result).length === 2) {
      foregroundContextStarted = false;
      foregroundReview.hidden = true;
      addNote(action === "clear" ? "App activity cleared." : "No app activity session is open.");
      return;
    }
    if (!validForegroundStatus(result,{action,app,minutes})) {
      addNote("App activity status was unavailable.");
      return;
    }
    foregroundContextStarted = true;
    foregroundReview.hidden = false;
    const description = result.phase === "active" ?
      (result.sample === "foreground" ? "In front at this check. " :
        result.sample === "other" ? "In the background at this check. " : "Foreground state was unavailable at this check. ") +
      "Up to " + result.remaining_seconds + " seconds remain." :
      result.phase === "expired" ? "The observation window ended." :
      result.reason === "workspace-changed" ? "Observation paused when the app state changed without an observed transition." :
      ["session-inactive","screen-sleep","system-sleep","system-wake","session-return"].includes(result.reason) ?
        "Observation paused when your session or screen became inactive." : "Observation is paused.";
    const entry = addEntry("chat-assistant", result.app + " activity",
      description + " Foreground time observed: " + result.foreground_minutes +
      " whole minutes across " + result.observed_minutes + " observed minutes.",
      "App activity is local to this session and does not show what you worked on.");
    const buttons = [];
    const current = {retire() {
      for (const button of buttons) button.disabled = true;
      entry.remove();
    }};
    foregroundContextCard = current;
    current.compare=foregroundPlanReview(entry,result,current);
    const actions = result.phase === "active" ? [
      ["Refresh activity", "status"], ["Pause activity", "pause"], ["Clear activity", "clear"],
    ] : [["Clear activity", "clear"]];
    for (const [label, command] of actions) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      button.addEventListener("click", () => {
        if (foregroundContextCard===current && !button.disabled) return reviewForegroundContext(command, null, current);
      });
      buttons.push(button);
      entry.append(button);
    }
  } catch {
    if (ticket === chatTicket) {
      retire();
      addNote("App activity status was unavailable.");
    }
  } finally {
    if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
  }
}

function cancelCanvasAssignment() {
  assignmentProfessorDraft?.retire();
  assignmentProfessorDraft = null;
  retireCanvasQuestionReview();
  const bridge = canvasAssignmentBridge();
  if (!bridge) return;
  try {
    return Promise.resolve(bridge.postMessage({cancel: true})).catch(() => {});
  } catch {
    // Local Stop/New chat still retire their pending reply.
  }
}

function beginAccountSetup(gmailAction = null) {
  const bridge = canvasAssignmentBridge();
  const available = (gmailAction === "save" || gmailAction === "saved") ? canSaveGmail :
    (gmailAction ? canSetUpGmail : canSetUpCanvas);
  if (!bridge || !available || accountSetup.hidden || chatSend.disabled) return;
  const feedback = gmailAction ? setupFeedback.gmail : setupFeedback.canvas;
  feedback.textContent = "";
  const generation = accountSetupGeneration;
  const action = gmailAction === "disconnect" && gmailSetupPendingGeneration === generation ?
    "cancel-sign-in" : gmailAction;
  return connectCanvasFromChat(bridge, action, (message, phase) => {
    if (accountSetup.hidden || generation !== accountSetupGeneration) return;
    feedback.textContent = message;
    if (phase) gmailSetupPendingGeneration = ["awaiting-consent", "exchanging"].includes(phase) ? generation : null;
  });
}

function validGoogleReaderMessage(message, limit) {
  if (typeof message !== "string" || !message.trim() || /[\p{Cc}\p{Cf}\u2028\u2029]/u.test(message)) return false;
  const size = utf8Size(message);
  return size !== null && size <= limit;
}

function validGoogleReaderStatus(result, profile, action) {
  return localPlanKeys(result, ["profile", "phase", "message"]) && result.profile === profile &&
    validGoogleReaderMessage(result.message, 320) &&
    (["unconfigured", "disconnected", "awaiting-consent", "exchanging", "connected",
      "expired", "consent-declined"].includes(result.phase) ||
      (action === "connect" && result.phase === "browser-unavailable"));
}

function validGoogleReaderNotice(result) {
  return localPlanKeys(result, ["profile", "message"]) &&
    result.profile === "canvas-connection-message-v1" && validGoogleReaderMessage(result.message, 256);
}

function settleGoogleReaderReturn(reader, pending, manualRetry) {
  if (pendingGoogleReaderReturns.get(reader) !== pending) return;
  if (manualRetry && pending?.isOpen()) {
    pending.manualOnly = true;
    addNote("Check " + reader + " status again to continue the requested review.");
    return;
  }
  pendingGoogleReaderReturns.delete(reader);
}

function checkGoogleReaderStatus(reader, check) {
  const pending = pendingGoogleReaderReturns.get(reader);
  if (pending && !pending.status && pending.ticket === chatTicket && pending.isOpen()) {
    return pending.refresh("status", null);
  }
  return check("status");
}

function retireClosedGoogleReaderReturns() {
  let changed = false;
  for (const [reader, pending] of pendingGoogleReaderReturns) {
    if (pending.isOpen()) continue;
    pending.status?.clearIfCurrent?.(pending.message);
    pendingGoogleReaderReturns.delete(reader);
    changed = true;
  }
  if (changed && pendingReviewPanel.open) renderPendingChatReviewPanel();
}

window.addEventListener("focus", async () => {
  const checkedWorkspace = await refreshWorkspaceOnFocus?.();
  await refreshDiscordOnFocus?.();
  retireClosedGoogleReaderReturns();
  let checkedReader = checkedWorkspace === true;
  for (const [reader, pending] of [...pendingGoogleReaderReturns]) {
    if (chatBusy) break;
    if (pendingGoogleReaderReturns.get(reader) === pending && !pending.manualOnly &&
        pending.ticket === chatTicket && pending.isOpen()) {
      checkedReader = true;
      await pending.refresh("status", pending.status);
    }
  }
  refreshBriefingOnFocus(checkedReader);
});

let googleCalendarRevision = 0;
let activeCalendarComparison = null;
let activeCalendarExclusion = null;
let activeDatedCalendarOptions = null;
let activeDatedPlanComparison = null;

function calendarTimeLabel(timestamp, zone) {
  const time = new Date(timestamp);
  if (!Number.isFinite(time.getTime())) return timestamp;
  try {
    return new Intl.DateTimeFormat(undefined, {
      timeZone: zone, dateStyle: "medium", timeStyle: "short"
    }).format(time);
  } catch {
    return timestamp;
  }
}

function suggestCalendarTime(result) {
  const step = 300000000n;
  const duration = 1800000000n;
  const lower = calendarInstantMicros(result.start);
  const upper = calendarInstantMicros(result.end);
  const spans = result.candidates.filter(event => event.blocks_time).map(({timing}) => timing.kind === "all-day" ?
    [calendarInstantMicros(timing.start_instant), calendarInstantMicros(timing.end_instant)] :
    [calendarInstantMicros(timing.start), calendarInstantMicros(timing.end)]);
  if (lower === null || upper === null || lower >= upper ||
      spans.some(([start, end]) => start === null || end === null || start >= end)) return null;
  const round = value => {
    const remainder = value % step;
    return remainder > 0n ? value - remainder + step : value - remainder;
  };
  const now = BigInt(Date.now()) * 1000n;
  let cursor = round(now > lower ? now : lower);
  spans.sort(([left], [right]) => left < right ? -1 : left > right ? 1 : 0);
  for (const [start, end] of spans) {
    if (cursor + duration <= start) break;
    if (end > cursor) cursor = round(end);
  }
  if (cursor + duration > upper) return null;
  return calendarTimeLabel(Number(cursor / 1000n), result.calendar_zone) + " to " +
    calendarTimeLabel(Number((cursor + duration) / 1000n), result.calendar_zone) + " (" + result.calendar_zone + ")";
}

let activeGmailHeaderPreview = null;

function gmailHeaderPhrase(value) {
  const phrase=value.trim().normalize("NFC"), bytes=utf8Size(phrase);
  return bytes && bytes<=120 && !/[\p{Cc}\p{Cf}\u2028\u2029]/u.test(phrase) ? phrase : null;
}

let workspaceInboxReview = null;

function expireWorkspaceInboxReview(review) {
  review.timer = setTimeout(() => {
    if (workspaceInboxReview === review) retireWorkspaceInboxReview();
  }, 5 * 60 * 1000);
}

function retireWorkspaceInboxReview(cancel = false) {
  const review = workspaceInboxReview;
  if (!review) return;
  if (review.preview === activeGmailHeaderPreview) clearCombinedBriefing();
  workspaceInboxReview = null;
  clearTimeout(review.timer);
  review.entry.remove();
  if (workspacePreviewReviews.get("gmail-inbox")?.entry === review.entry)
    retireWorkspacePreviewReview("gmail-inbox");
  for (const card of review.cards) card.remove();
  if (review.preview && activeGmailHeaderPreview === review.preview) {
    for (const control of review.preview.planningControls) control.disabled = true;
    activeGmailHeaderPreview = null;
  }
  if (cancel && review.pending && review.label) {
    const bridge = canvasAssignmentBridge();
    try {
      Promise.resolve(bridge?.postMessage({workspace_action:"cancel-label-review",
        workspace_account:review.account, workspace_generation:review.generation})).catch(() => {});
    }
    catch { /* The local review is already retired. */ }
  }
}

function retireGmailHeaderPreview() {
  clearCombinedBriefing();
  retireWorkspaceInboxReview();
  if (activeGmailHeaderPreview) {
    for (const control of activeGmailHeaderPreview.planningControls) control.disabled = true;
    activeGmailHeaderPreview = null;
  }
  clearSetupInboxHandoff();
}

function currentGmailHeaderPreview() {
  const view = activeGmailHeaderPreview;
  if (!view || view.ticket !== chatTicket || view.setupGeneration !== accountSetupGeneration) return null;
  const age = Date.now() - view.observed;
  return age >= 0 && age <= 5 * 60 * 1000 ? view : null;
}

function filterCurrentGmailHeaders(phrase) {
  const term=gmailHeaderPhrase(phrase);
  if (!term) {
    addNote("Enter a short sender name or subject phrase to find in this Gmail preview.");
    return;
  }
  const view = currentGmailHeaderPreview();
  if (!view) {
    addNote("Review a Gmail inbox or label preview first.");
    return;
  }
  const needle=term.toLowerCase();
  const hits=view.rows.filter(row=>[row.from,row.subject].some(value=>
    value.normalize("NFC").toLowerCase().includes(needle)));
  const card = addEntry("chat-assistant","Matching Gmail headers",
    hits.map(row=>row.display).join("\n") || "No sender or subject matched in this preview.",
    view.scope+" · "+hits.length+" of "+view.rows.length+" returned headers · This preview only");
  view.workspaceReview?.cards.push(card);
}

function gmailInboxReadIntent(text) {
  return /^(?:preview (?:my )?gmail inbox|show my gmail inbox)[.!?]*$/i.test(text.trim());
}

let gmailInboxRevision = 0;

function showGmailHeaderPreview(result, labelRead, ticket, setupGeneration, status = null, workspaceReview = null) {
  if (!validGmailHeaderPreview(result, labelRead)) return null;
  const coverage = labelRead ?
    (result.usable_complete ? "Selected label only. Headers, no bodies." :
      "Partial preview of the selected label. More messages or omitted headers may exist.") :
    (result.usable_complete ? "Inbox metadata only." : "Partial inbox preview. More messages or omitted headers may exist.");
  const headers = result.rows.map(row => {
    const received = new Date(row.internal_date);
    const time = Number.isFinite(received.getTime()) ? received.toLocaleString() : "Receipt time unavailable";
    const from=typeof row.from_header==="string" ? row.from_header : "";
    const subject=typeof row.subject_header==="string" ? row.subject_header : "";
    return {from,subject,display:time+" · "+(from || "Sender header unavailable")+
      " · "+(subject || "Subject unavailable")};
  });
  const scope=(labelRead ? "Gmail label: "+result.label_name : "Gmail inbox preview")+" · "+result.account_label;
  const preview = {ticket, setupGeneration, observed:Date.now(), scope, rows:headers,
    label:labelRead ? result.label_name : null, coverage, planningControls:[], workspaceReview};
  activeGmailHeaderPreview=preview;
  const card=addEntry("chat-assistant",scope,headers.map(row=>row.display).join("\n") ||
    (result.usable_complete === true ? "No headers were returned." :
      "No headers were returned on this partial page."),coverage);
  workspaceReview?.cards.push(card);
  if (headers.length) {
    const hint=document.createElement("p");
    hint.textContent="To filter these returned headers, submit ‘Find in Gmail preview:’ and a sender or subject phrase.";
    card.append(hint);
    const planButton = document.createElement("button");
    planButton.type = "button";
    planButton.textContent = "Show my reviewed plan";
    const current = () => currentGmailHeaderPreview() === preview;
    localSourceAction(planButton, async () => {
      chatBusy = true;
      updateCompanionControls();
      try {
        const plan = await request({cmd:"reviewed-day-plan"});
        if (!current()) return;
        if (!validReviewedDayPlan(plan) || !Array.isArray(plan.effects) || plan.effects.length ||
            !Array.isArray(plan.data?.effects) || plan.data.effects.length) {
          addNote("A current reviewed plan was unavailable.");
          return;
        }
        const entry = addEntry("chat-assistant", "Reviewed plan", reviewedPlanReply(plan),
          "Uses your saved planning inputs. Gmail headers are shown separately above.");
        appendEvidence(entry, plan.data, "Plan inputs & evidence");
        preview.planningControls.push(offerReviewedPlanningInputs(entry, current, ticket));
      } finally {
        if (ticket === chatTicket) {
          chatBusy = false;
          updateCompanionControls();
        }
      }
    }, current);
    preview.planningControls.push(planButton);
    card.append(planButton);
  }
  if (status === setupFeedback.inbox) {
    card.tabIndex = -1;
    setupInboxHandoff = {card, preview};
    setupInboxPreview.hidden = false;
  }
  if (status) status.textContent = coverage;
  offerCombinedBriefingPrompt(card, preview, calendarComparisonFromChat());
  return preview;
}

async function gmailInboxFromChat(action, status = null, requestedLabel = null, isOpen = () => true, resumeLabel = null, resumeAction = null) {
  const bridge = canvasAssignmentBridge();
  if (!bridge || !canSetUpGmailInbox || chatBusy || !isOpen()) return;
  retireGmailHeaderPreview();
  const ticket = chatTicket;
  const setupGeneration = accountSetupGeneration;
  const revision = ++gmailInboxRevision;
  const previousReturn = pendingGoogleReaderReturns.get("Gmail inbox");
  const ownsReturn = !previousReturn || previousReturn.status === status;
  if (action !== "status" && action !== "cancel-sign-in") pendingGoogleReaderReturns.delete("Gmail inbox");
  const report = message => { if (status) status.textContent = message; else addNote(message); };
  const labelRead = action === "read-label";
  const reading = action === "read" || labelRead;
  const viewIsOpen = () => isOpen() && setupGeneration === accountSetupGeneration;
  const viewCurrent = () => ticket === chatTicket && viewIsOpen();
  const scopedStatus = action === "status" && !status && (resumeLabel || resumeAction);
  let retryStatusManually = false;
  chatBusy = true;
  updateCompanionControls();
  try {
    const result = await bridge.postMessage(labelRead && requestedLabel ?
      {inbox_action:action,requested_label:requestedLabel} : {inbox_action:action});
    if (!viewCurrent()) return;
    const inboxStatus = validGoogleReaderStatus(result, "inbox-connection-status-v1", action);
    if (action === "cancel-sign-in" && inboxStatus &&
        !["awaiting-consent", "exchanging"].includes(result.phase)) {
      settleGoogleReaderReturn("Gmail inbox", previousReturn, false);
    }
    retryStatusManually = scopedStatus && !inboxStatus;
    if (retryStatusManually) {
      report("Gmail inbox status could not be confirmed.");
      return;
    }
    if (inboxStatus || validGoogleReaderNotice(result)) {
      const connectedInSetup = status === setupFeedback.inbox &&
        result.profile === "inbox-connection-status-v1" && result.phase === "connected";
      report(connectedInSetup ? result.message.trimEnd().replace(/\.$/, "") + ". Choose Preview inbox headers or Preview one Gmail label to review a read." : result.message);
      const retryConnect = (action === "connect" && result.phase === "browser-unavailable") ||
        (action === "status" && ownsReturn && previousReturn && ["disconnected", "consent-declined", "expired"].includes(result.phase));
      if (!status && result.profile === "inbox-connection-status-v1" &&
          (retryConnect || ((action === "read" || labelRead) &&
            ["disconnected", "consent-declined", "expired"].includes(result.phase)))) {
        const entry = addEntry("chat-assistant", "Gmail inbox access",
          requestedLabel || resumeLabel ? "Connect inbox access to review “" + (requestedLabel || resumeLabel) + "”." :
            "Connect inbox access to continue this preview.", "");
        const connect = document.createElement("button");
        connect.type = "button";
        connect.textContent = "Connect Gmail inbox";
        connect.addEventListener("click", () => {
          if (connect.disabled || chatBusy || ticket !== chatTicket || revision !== gmailInboxRevision || !isOpen()) return;
          if (setupGeneration !== accountSetupGeneration) {
            connect.disabled = true;
            addNote("Request a fresh Gmail preview after changing account setup.");
            return;
          }
          connect.disabled = true;
          return gmailInboxFromChat("connect", null, null, isOpen, labelRead ? requestedLabel : resumeLabel,
            action === "read" || labelRead ? action : resumeAction);
        });
        entry.append(connect);
      }
      if ((resumeLabel || resumeAction) && result.profile === "inbox-connection-status-v1" &&
          result.phase === "connected" && (action === "connect" || action === "status")) {
        const nextAction = resumeLabel ? "read-label" : resumeAction;
        const entry = addEntry("chat-assistant", "Gmail inbox preview",
          "Continue the preview in the connected inbox.", "");
        const preview = document.createElement("button");
        preview.type = "button";
        preview.textContent = resumeLabel ? "Review Gmail label “" + resumeLabel + "”" :
          nextAction === "read-label" ? "Choose a Gmail label" : "Preview inbox headers";
        preview.addEventListener("click", () => {
          if (preview.disabled || chatBusy || ticket !== chatTicket || revision !== gmailInboxRevision || !isOpen()) return;
          if (setupGeneration !== accountSetupGeneration) {
            preview.disabled = true;
            addNote("Request a fresh Gmail preview after changing account setup.");
            return;
          }
          preview.disabled = true;
          return gmailInboxFromChat(nextAction, null, resumeLabel, isOpen);
        });
        entry.append(preview);
      }
      if ((action === "connect" || (action === "status" && ownsReturn) || (reading && !status)) &&
          result.profile === "inbox-connection-status-v1" &&
          ["awaiting-consent", "exchanging"].includes(result.phase)) {
        pendingGoogleReaderReturns.set("Gmail inbox", {ticket, status, isOpen: viewIsOpen, message: result.message,
          manualOnly: action === "status" && previousReturn?.manualOnly === true,
          refresh: (operation, feedback) => viewIsOpen() &&
            gmailInboxFromChat(operation, feedback, null, isOpen,
              labelRead ? requestedLabel : resumeLabel, reading ? action : resumeAction)});
      }
    } else if (action === "read" || labelRead) {
      const preview = showGmailHeaderPreview(result, labelRead, ticket, setupGeneration, status);
      if (preview) return preview;
      report("Gmail inbox request did not complete.");
    } else report("Gmail inbox request did not complete.");
  } catch {
    retryStatusManually = scopedStatus;
    if (viewCurrent()) report("Gmail inbox request was unavailable.");
  } finally {
    if (ticket === chatTicket) {
      if (action === "status" && ownsReturn) settleGoogleReaderReturn("Gmail inbox", previousReturn, retryStatusManually);
      chatBusy = false;
      updateCompanionControls();
    }
  }
}

function reviewedPlanHorizon(plan) {
  const scope = plan?.data?.planning_window;
  if (!localPlanKeys(scope,["start","end"]) ||
      !localWindowTime(scope.start,false) || !localWindowTime(scope.end,false)) return null;
  const start = Date.parse(scope.start), end = Date.parse(scope.end);
  return end - start === 86400000 ? {start,end} : null;
}

function calendarInstantMicros(value) {
  const parts = typeof value === "string" &&
    /^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,6}))?(Z|[+-]\d{2}:\d{2})$/.exec(value);
  if (!parts || parts[3] === "-00:00" || parts[1].startsWith("0000")) return null;
  const civil = Date.parse(parts[1] + "Z");
  if (!Number.isSafeInteger(civil) || new Date(civil).toISOString().slice(0, 19) !== parts[1]) return null;
  const seconds = parts[3] === "Z" ? civil : Date.parse(parts[1] + parts[3]);
  // Retain sub-millisecond precision at half-open overlap boundaries.
  return Number.isSafeInteger(seconds) ?
    BigInt(seconds) * 1000n + BigInt((parts[2] || "").padEnd(6,"0")) : null;
}

function matchedCalendarDate(snapshot, plan) {
  const date = plan?.data?.selected_day;
  if (!date || date.day !== snapshot.requested_day || date.zone !== snapshot.day_zone ||
      !validReviewedDateChoice(date.day,date.zone) || !Array.isArray(plan.effects) || plan.effects.length ||
      !Array.isArray(plan.data.effects) || plan.data.effects.length) return null;
  const midnight = calendarInstantMicros(date.day_start), start = calendarInstantMicros(date.start);
  const end = calendarInstantMicros(date.end);
  if (midnight === null || start === null || end === null || !(midnight <= start && start < end) ||
      end - midnight > 26n * 3600000000n || date.today_remaining !== (start > midnight) ||
      midnight !== calendarInstantMicros(snapshot.start) || end !== calendarInstantMicros(snapshot.end)) return null;
  return {start,end};
}

function calendarDayPlanRequest(snapshot, rollingCommand) {
  return snapshot.requested_day ? {cmd:"reviewed-plan-on-date",day:snapshot.requested_day,zone:snapshot.day_zone} :
    {cmd:rollingCommand};
}

function calendarPlanEffectFree(plan) {
  return Array.isArray(plan.effects) && !plan.effects.length &&
    [plan.data, plan.data?.proposal].every(value => !value || !Object.hasOwn(value, "effects") ||
      (Array.isArray(value.effects) && !value.effects.length));
}

function compareCalendarPlan(snapshot, plan, {readOnly = false} = {}) {
  if (plan?.status !== "answered" || plan.tool !== "day.reviewed" || plan.authority !== "read-only-tools" ||
      plan.history_scope !== "explicit host plan; no model or history mutation" ||
      !calendarPlanEffectFree(plan)) return null;
  const dateScope = snapshot.requested_day ? matchedCalendarDate(snapshot,plan) : null;
  if (snapshot.requested_day && !dateScope) return null;
  if (plan.data?.coverage === "no reviewed rows selected" && !plan.data.proposal)
    return {comparable:0, total:0, lines:[], windows:[], workOverlap:false};
  const blocks = plan.data?.proposal?.blocks;
  if (!Array.isArray(blocks) || blocks.length > 256 || plan.data.proposal.authority !== "proposal-only") return null;
  const lower = calendarInstantMicros(snapshot.start), upper = calendarInstantMicros(snapshot.end);
  if (lower === null || upper === null || !(lower < upper) ||
      !Array.isArray(snapshot.candidates) || snapshot.candidates.length > 50) return null;
  const comparisonStart = dateScope ? dateScope.start : lower;
  const exactMinute = value => value % 60000000n === 0n;
  const datedApproval = dateScope && snapshot.usable_complete === true &&
    /^[a-f0-9]{32}$/.test(snapshot.calendar_receipt || "");
  const horizon = dateScope ? null : reviewedPlanHorizon(plan);
  const spans = [];
  for (const entry of snapshot.candidates) {
    if (typeof entry?.blocks_time !== "boolean" || !entry.timing) return null;
    if (!entry.blocks_time) continue;
    const timing = entry.timing;
    if (!["instant", "all-day"].includes(timing.kind)) return null;
    const rawStart = timing.kind === "all-day" ? timing.start_instant : timing.start;
    const rawEnd = timing.kind === "all-day" ? timing.end_instant : timing.end;
    const start = calendarInstantMicros(rawStart), end = calendarInstantMicros(rawEnd);
    if (start === null || end === null || !(start < end) || !(start < upper && end > lower) ||
        (entry.title !== null && (typeof entry.title !== "string" || !entry.title.trim() || entry.title.length > 256)))
      return null;
    spans.push({start, end, title:entry.title || "Untitled calendar event",
      exact: start >= lower && end <= upper && exactMinute(start) && exactMinute(end) &&
        (dateScope ? datedApproval && timing.kind === "instant" && entry.status === "confirmed" &&
          start >= comparisonStart : horizon && start >= BigInt(horizon.start)*1000n &&
          end <= BigInt(horizon.end)*1000n)});
  }
  let comparable = 0, total = 0, workOverlap = false;
  const lines = [], windows = new Map();
  for (const block of blocks) {
    const start = calendarInstantMicros(block?.start), end = calendarInstantMicros(block?.end);
    if (start === null || end === null || !(start < end) || !["fixed", "work"].includes(block?.kind) ||
        typeof block.title !== "string" || !block.title.trim() || block.title.length > 256) return null;
    if (dateScope && block.kind === "work" && (start < comparisonStart || end > upper)) return null;
    if (!(start < upper && end > comparisonStart)) continue;
    comparable++;
    for (const entry of spans) {
      const left = [comparisonStart,start,entry.start].reduce((a,b) => a>b ? a:b);
      const right = [upper,end,entry.end].reduce((a,b) => a<b ? a:b);
      if (!(left < right)) continue;
      total++;
      if (block.kind === "work") workOverlap = true;
      let option = "";
      if (!readOnly && lines.length < 10 && block.kind === "work" && entry.exact) {
        const stamp = time => new Date(Number(time/1000n)).toISOString().replace(".000Z","Z");
        const window = {start:stamp(entry.start),end:stamp(entry.end)};
        const key = window.start + "/" + window.end;
        if (!windows.has(key)) windows.set(key,{...window,index:windows.size + 1});
        option = " · Review option " + windows.get(key).index;
      }
      if (lines.length < 10) lines.push(
        (block.kind === "work" ? "Proposed work: " : "Reviewed fixed block: ") + block.title + "\n" +
        "Calendar: " + entry.title + " · " + calendarTimeLabel(Number(left/1000n),snapshot.calendar_zone) +
        " to " + calendarTimeLabel(Number(right/1000n),snapshot.calendar_zone) + option);
    }
  }
  return {comparable, total, lines, windows:[...windows.values()], workOverlap};
}

function matchesReviewedExclusion(plan, window) {
  if (plan?.status !== "answered" || plan.tool !== "day.reviewed" ||
      plan.authority !== "read-only-tools" ||
      plan.history_scope !== "explicit host plan; no model or history mutation" ||
      !calendarPlanEffectFree(plan) || typeof plan.reply !== "string") return false;
  const matches = value => localPlanKeys(value,["start","end"]) &&
    value.start === window.start && value.end === window.end;
  const proposal = plan.data?.proposal, horizon = reviewedPlanHorizon(plan);
  return horizon && Date.parse(window.start) >= horizon.start && Date.parse(window.end) <= horizon.end &&
    matches(plan.data?.work_exclusion) && proposal?.authority === "proposal-only" &&
    matches(proposal.work_exclusion) && Array.isArray(proposal.blocks) &&
    proposal.blocks.every(b => b && ["fixed","work"].includes(b.kind) &&
      localWindowTime(b.start,false) && localWindowTime(b.end,false) && b.start < b.end &&
      (b.kind === "fixed" || b.end <= window.start || b.start >= window.end));
}

function offerCalendarExclusion(entry, windows, current, ticket, zone) {
  activeCalendarExclusion = null;
  if (!windows.length) return;
  const review = document.createElement("div");
  const panel = document.createElement("div");
  let choice = null, consumed = false;
  const state = {ticket, options:[], hasSelection() {
    return choice !== null && !consumed && current();
  }, dismiss() {
    const hadChoice = choice !== null;
    choice = null;
    panel.replaceChildren();
    return hadChoice;
  }, apply() { return choice?.apply(); }};
  activeCalendarExclusion = state;
  const help = document.createElement("p");
  help.textContent = "Type or dictate “Review Calendar overlap one” and submit it to review option 1.";
  review.append(help);
  for (const [index, window] of windows.entries()) {
    const choose = document.createElement("button");
    choose.type = "button";
    choose.textContent = "Review exclusion: " + window.start + " to " + window.end + " · Option " + (index + 1);
    const select = () => {
      if (chatBusy || consumed || ticket !== chatTicket || activeCalendarExclusion !== state) return;
      if (!current()) { addNote("Read Google Calendar again before reviewing an exclusion."); return; }
      const selected = {};
      choice = selected;
      const notice = document.createElement("p");
      notice.textContent = "Exclude " + calendarTimeLabel(Date.parse(window.start),zone) + " to " +
        calendarTimeLabel(Date.parse(window.end),zone) + " (" + zone + "). Exact UTC interval: " +
        window.start + " to " + window.end + ". Recompute one local proposal using only these times. " +
        "Fixed blocks stay unchanged; nothing is saved or written. " +
        "You can also type or dictate “Apply this Calendar exclusion” or “Cancel this Calendar exclusion” and submit it.";
      const approve = document.createElement("button"), cancel = document.createElement("button");
      approve.type = cancel.type = "button";
      approve.textContent = "Apply to one proposal";
      cancel.textContent = "Cancel exclusion";
      cancel.addEventListener("click", () => {
        if (choice === selected) state.dismiss();
      });
      selected.apply = async () => {
        if (chatBusy || consumed || choice !== selected || ticket !== chatTicket || activeCalendarExclusion !== state) return;
        if (!current()) { choice = null; panel.replaceChildren(); addNote("Read Google Calendar again before applying an exclusion."); return; }
        consumed = true;
        choice = null;
        review.replaceChildren();
        chatBusy = true;
        updateCompanionControls();
        try {
          const plan = await request({cmd:"reviewed-day-exclusion",start:window.start,end:window.end,human_confirmed:true});
          if (!current()) return;
          if (!matchesReviewedExclusion(plan,window)) {
            addNote("The one-time proposal was unavailable. The exact interval must fit inside the next 24 hours.");
            return;
          }
          addEntry("chat-assistant","Reviewed plan · one-time work exclusion",plan.reply,
            "Time-only proposal. No calendar changes, saving or sending.");
        } catch {
          if (current()) addNote("The one-time proposal was unavailable. Nothing was changed.");
        } finally {
          if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
        }
      };
      approve.addEventListener("click", selected.apply);
      panel.replaceChildren(notice,approve,cancel);
    };
    choose.addEventListener("click", select);
    state.options.push(select);
    review.append(choose);
  }
  review.append(panel);
  entry.append(review);
}

function offerDatedCalendarExclusion(entry, windows, snapshot, current, ticket, observed) {
  if (!windows.length) return;
  const state = {ticket, options:[]};
  activeDatedCalendarOptions = state;
  const help = document.createElement("p");
  help.textContent = "You can also say “Review dated Calendar option one” to open the native review for option 1.";
  entry.append(help);
  const controls = [];
  let used = false;
  const fresh = () => {
    const age = Date.now() - observed;
    return current() && age >= 0 && age < 120000;
  };
  for (const {start,end,index} of windows) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Review busy time for this date · Option " + index + " · " +
      calendarTimeLabel(start,snapshot.day_zone) + " to " + calendarTimeLabel(end,snapshot.day_zone);
    const review = async () => {
      if (used || activeDatedCalendarOptions !== state || ticket !== chatTicket || chatBusy || startBusy || obligationBusy || attachmentBusy ||
          asrBusy || microphone?.active) return;
      if (!fresh()) { addNote("Read Google Calendar again before using a busy time in a proposal."); return; }
      const bridge = canvasAssignmentBridge();
      if (!bridge) return;
      used = true;
      activeDatedCalendarOptions = null;
      for (const control of controls) control.disabled = true;
      chatBusy = true;
      updateCompanionControls();
      try {
        const value = await bridge.postMessage({calendar_date_receipt:snapshot.calendar_receipt,
          work_exclusion:{start,end}});
        if (!fresh()) return;
        const summary = value?.summary;
        if (!localPlanKeys(value,["profile","generation","day","zone","calendar_window","work_exclusion","summary","work_windows","fixed_overlap_windows"]) ||
            value.profile !== "calendar-date-exclusion-v1" || value.generation !== snapshot.generation ||
            value.day !== snapshot.requested_day || value.zone !== snapshot.day_zone ||
            !localPlanKeys(value.calendar_window,["start","end"]) ||
            value.calendar_window.start !== snapshot.start || value.calendar_window.end !== snapshot.end ||
            !localPlanKeys(value.work_exclusion,["start","end"]) ||
            value.work_exclusion.start !== start || value.work_exclusion.end !== end ||
            !localPlanKeys(summary,["planned_work_minutes","unplaced_work_minutes","fixed_overlap_count","work_block_count",
              "standard_work_minutes","work_items_starting_later","work_items_without_a_block"]) ||
            [[summary.planned_work_minutes,1560],[summary.unplaced_work_minutes,288000],
              [summary.fixed_overlap_count,100],[summary.work_block_count,1560],
              [summary.standard_work_minutes,1560],[summary.work_items_starting_later,100],
              [summary.work_items_without_a_block,100]].some(
                ([n,limit]) => !Number.isInteger(n) || n < 0 || n > limit)) {
          addNote("The Calendar plan review was canceled or unavailable.");
          return;
        }
        const detail = summary.planned_work_minutes + " minutes of flexible work placed. " +
          summary.unplaced_work_minutes + " minutes unplaced." +
          (summary.fixed_overlap_count ? " " + summary.fixed_overlap_count +
            (summary.fixed_overlap_count === 1 ? " fixed commitment still overlaps." : " fixed commitments still overlap.") : "");
        const impact = summary.standard_work_minutes + " minutes fit using the same inputs before applying this busy time. " +
          (summary.work_items_starting_later ? summary.work_items_starting_later +
            (summary.work_items_starting_later === 1 ? " item starts later. " : " items start later. ") : "") +
          (summary.work_items_without_a_block ? summary.work_items_without_a_block +
            (summary.work_items_without_a_block === 1 ? " item loses its proposed slot." : " items lose their proposed slots.") : "");
        const windows = value.work_windows;
        const low = calendarInstantMicros(snapshot.start), high = calendarInstantMicros(snapshot.end);
        const blockedFrom = calendarInstantMicros(start), blockedTo = calendarInstantMicros(end);
        const minute = value => {
          if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00Z$/.test(value)) return null;
          const parsed = new Date(value);
          return Number.isFinite(parsed.getTime()) && parsed.toISOString() === value.replace(/Z$/, ".000Z") ?
            calendarInstantMicros(value) : null;
        };
        const fixed = value.fixed_overlap_windows;
        let previousFixedStart = blockedFrom, previousFixedEnd = blockedFrom;
        if (!Array.isArray(fixed) || fixed.length !== Math.min(summary.fixed_overlap_count,8) ||
            fixed.some(window => {
              if (!localPlanKeys(window,["start","end"])) return true;
              const first = minute(window.start), last = minute(window.end);
              if (first === null || last === null || blockedFrom === null || blockedTo === null ||
                  !(blockedFrom <= first && first < last && last <= blockedTo) ||
                  first < previousFixedStart || (first === previousFixedStart && last < previousFixedEnd)) return true;
              previousFixedStart = first;
              previousFixedEnd = last;
              return false;
            })) {
          addNote("The Calendar proposal returned an invalid fixed overlap.");
          return;
        }
        const workInstant = value => {
          const parts = typeof value === "string" &&
            /^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})Z$/.exec(value);
          if (!parts) return null;
          const whole = new Date(parts[1] + "Z");
          return Number.isFinite(whole.getTime()) && whole.toISOString() === parts[1] + ".000Z" ?
            calendarInstantMicros(value) : null;
        };
        let previous = low, visibleMinutes = 0;
        if (!Array.isArray(windows) || windows.length !== Math.min(summary.work_block_count,8) ||
            windows.some(window => {
              if (!localPlanKeys(window,["start","end"])) return true;
              const first = workInstant(window.start), last = workInstant(window.end);
              if (first === null || last === null || previous === null || high === null ||
                  blockedFrom === null || blockedTo === null || !(previous <= first && first < last && last <= high) ||
                  (first < blockedTo && last > blockedFrom) || (last - first) % 60000000n !== 0n) return true;
              previous = last;
              visibleMinutes += Number((last - first) / 60000000n);
              return false;
            }) || visibleMinutes + summary.work_block_count - windows.length > summary.planned_work_minutes ||
            (windows.length === summary.work_block_count && visibleMinutes !== summary.planned_work_minutes)) {
          addNote("The Calendar proposal returned an invalid work window.");
          return;
        }
        const proposal = addEntry("chat-assistant","Calendar busy time · " + value.day,detail,
          calendarTimeLabel(start,value.zone) + " to " + calendarTimeLabel(end,value.zone) +
          " · " + value.zone + " · One proposal from reviewed inputs");
        const comparison = document.createElement("p");
        comparison.textContent = impact.trim();
        proposal.append(comparison);
        if (windows.length) {
          const list = document.createElement("ul");
          list.setAttribute("aria-label","Proposed flexible work");
          for (const window of windows) {
            const row = document.createElement("li");
            const exact = window.start.endsWith(":00Z") && window.end.endsWith(":00Z") ? "" :
              " · Exact UTC: " + window.start + " to " + window.end;
            row.textContent = calendarTimeLabel(window.start,value.zone) + " to " + calendarTimeLabel(window.end,value.zone) + exact;
            list.append(row);
          }
          proposal.append(list);
        }
        if (fixed.length) {
          const heading = document.createElement("p");
          heading.textContent = "Time that still overlaps fixed commitments (rounded outward to the minute):";
          proposal.append(heading);
          const list = document.createElement("ul");
          list.setAttribute("aria-label","Remaining fixed overlaps");
          for (const window of fixed) {
            const row = document.createElement("li");
            row.textContent = calendarTimeLabel(window.start,value.zone) + " to " + calendarTimeLabel(window.end,value.zone);
            list.append(row);
          }
          proposal.append(list);
          const extra = summary.fixed_overlap_count - fixed.length;
          if (extra) {
            const note = document.createElement("p");
            note.textContent = extra + (extra === 1 ? " additional fixed overlap." : " additional fixed overlaps.");
            proposal.append(note);
          }
        }
        const omitted = summary.work_block_count - windows.length;
        if (omitted) {
          const note = document.createElement("p");
          note.textContent = omitted + (omitted === 1 ? " additional work block." : " additional work blocks.");
          proposal.append(note);
        }
      } catch {
        if (fresh()) addNote("The Calendar plan review was canceled or unavailable.");
      } finally {
        if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
      }
    };
    state.options[index - 1] = review;
    button.addEventListener("click",review);
    controls.push(button);
    entry.append(button);
  }
}

function assignmentOverlapWithCalendar(snapshot, blocks) {
  const instant = calendarInstantMicros;
  const windows = blocks.map(block => [instant(block.start),instant(block.end)]);
  const first = instant(snapshot.start), last = instant(snapshot.end);
  if (!windows.length || first === null || last === null || !(first < last) ||
      windows.some(([from,to]) => from === null || to === null || !(from < to)) ||
      typeof snapshot.usable_complete !== "boolean" ||
      !Array.isArray(snapshot.candidates) || snapshot.candidates.length > 50 ||
      typeof snapshot.account_label !== "string" || !snapshot.account_label.trim() ||
      utf8Size(snapshot.account_label) > 320) return null;
  if (windows.some(([from,to]) => from < first || to > last)) return {outside:true};
  let count = 0;
  for (const candidate of snapshot.candidates) {
    const timing = candidate?.timing;
    if (typeof candidate?.blocks_time !== "boolean" || !timing ||
        !["instant","all-day"].includes(timing.kind)) return null;
    const left = instant(timing.kind === "all-day" ? timing.start_instant : timing.start);
    const right = instant(timing.kind === "all-day" ? timing.end_instant : timing.end);
    if (left === null || right === null || !(left < right && left < last && right > first)) return null;
    if (candidate.blocks_time && windows.some(([from,to]) => left < to && right > from)) count++;
  }
  return {count, partial:!snapshot.usable_complete, account:snapshot.account_label,
    day:snapshot.requested_day || null};
}

function offerCombinedBriefingPrompt(target, gmail, calendar) {
  const current = () => gmail && calendar?.current() && currentGmailHeaderPreview() === gmail;
  if (!current()) return;
  retireCombinedBriefingPrompt?.();
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Show briefing with reviewed Gmail and Calendar";
  const expires = Math.min(gmail.observed, calendar.observed) + 5 * 60 * 1000;
  const retire = () => {
    clearTimeout(timer);
    button.disabled = true;
    button.remove();
    if (retireCombinedBriefingPrompt === retire) retireCombinedBriefingPrompt = null;
    if (calendar.retireBriefingPrompt === retire) calendar.retireBriefingPrompt = null;
  };
  const timer = setTimeout(retire, Math.max(0, expires - Date.now()));
  retireCombinedBriefingPrompt = retire;
  calendar.retireBriefingPrompt = retire;
  localSourceAction(button, () => calendar.briefing(gmail), current);
  target.append(button);
}

function offerCalendarChangeStart(item, result, connector, current) {
  if (!connector || !validReviewedDateChoice(result.requested_day, result.day_zone)) return null;
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Start a Calendar change review";
  localSourceAction(button, () => reviewCalendarChanges({action:"begin", connector,
    date:result.requested_day, zone:result.day_zone}), () => accountSetup.hidden && current());
  item.append(button);
  return button;
}

function offerCalendarComparison(item, result, agenda, coverage, ticket, revision, observed, setupGeneration, {readOnly = false, changeConnector = null} = {}) {
  let retirePairedView = null;
  const compare = document.createElement("button");
  compare.type = "button";
  compare.textContent = "Compare with my reviewed plan";
  const comparisonControls = [compare];
  let compared = false, retired = false;
  const current = () => {
    const age = Date.now() - observed;
    return !retired && ticket === chatTicket && setupGeneration === accountSetupGeneration && revision === googleCalendarRevision && age >= 0 && age <= 5 * 60 * 1000;
  };
  const compareCurrent = async () => {
    if (ticket !== chatTicket || chatBusy || startBusy || attachmentBusy ||
        obligationBusy || asrBusy || microphone?.active) return;
    if (compared) { addNote("This snapshot was already compared in chat. Read a new Calendar window to compare again."); return; }
    if (!current()) { addNote("Read Google Calendar again for a current comparison."); return; }
    for (const control of comparisonControls) control.disabled = true;
    activeCalendarExclusion?.dismiss();
    activeCalendarExclusion = null;
    activeDatedCalendarOptions = null;
    chatBusy = true;
    updateCompanionControls();
    try {
      const plan = await request(calendarDayPlanRequest(result,"reviewed-calendar-comparison"));
      if (!current()) return;
      const view = compareCalendarPlan(result, plan, {readOnly});
      if (!view) { addNote("A current reviewed plan could not be compared. Nothing was changed."); return; }
      const body = view.lines.length ? view.lines.join("\n\n") +
        (view.total > view.lines.length ? "\n\nAdditional overlaps were omitted." : "") :
        view.comparable ? "No overlap appeared in these returned records." :
          "No reviewed plan block falls within this calendar window.";
      const comparison = addEntry("chat-assistant", "Calendar and reviewed plan · possible overlaps", body,
        (result.usable_complete === true ? "" : "Calendar coverage is partial. ") +
        (result.requested_day ? "Selected date " + result.requested_day + " in " + result.day_zone + ". " : "") +
        "This compares only this primary calendar snapshot and current reviewed blocks. " +
        "The same commitment may appear in both. Nothing was changed or scheduled.");
      compared = true;
      if (!readOnly) {
        if (result.requested_day) offerDatedCalendarExclusion(comparison,view.windows,result,current,ticket,observed);
        else offerCalendarExclusion(comparison,view.windows,current,ticket,result.calendar_zone);
        if (view.workOverlap && !view.windows.length) {
          const limit = document.createElement("p");
          limit.textContent = result.requested_day ?
            (result.usable_complete !== true ?
              "Busy time from a partial Calendar read can be compared, but it is unavailable for a new proposal." :
              "To use busy time in a proposal, the reviewed Calendar event must be confirmed and have exact whole-minute times inside the selected planning window.") :
            "None of the shown work overlaps can use an exact whole-minute interval inside both reviewed windows.";
          comparison.append(limit);
        }
      }
    } catch {
      if (current()) addNote("The plan comparison was unavailable. Nothing was changed.");
    } finally {
      if (current() && !compared) {
        for (const control of comparisonControls) control.disabled = false;
      }
      if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
    }
  };
  const briefing = document.createElement("button");
  briefing.type = "button";
  briefing.textContent = "Show beside my daily briefing";
  const showBriefing = async (gmail = null) => {
    if (ticket !== chatTicket || chatBusy || startBusy || attachmentBusy || asrBusy || microphone?.active) return;
    if (!current()) { addNote("Read Google Calendar again before using its window in a briefing."); return; }
    const sourcesCurrent = () => current() && (!gmail || currentGmailHeaderPreview() === gmail);
    if (!sourcesCurrent()) { addNote("Review Gmail headers again before using them in the briefing."); return; }
    chatBusy = true;
    updateCompanionControls();
    try {
      const plan = await request(calendarDayPlanRequest(result,"reviewed-day-plan"));
      if (!sourcesCurrent()) return;
      const dated = Boolean(result.requested_day);
      if (!readOnlyBriefing(plan) || (dated && !matchedCalendarDate(result,plan))) {
        addNote("A current reviewed briefing was not available for this Calendar window.");
        return;
      }
      const entry = addEntry("chat-assistant", gmail ?
        "Daily briefing with reviewed Gmail and Calendar" : dated ?
        "Briefing with Google Calendar · " + result.requested_day : "Daily briefing with Google Calendar",
        dailyBriefing(plan.data, reviewedPlanReply(plan)),
        gmail ? "The plan uses current saved planning inputs. Reviewed Gmail headers and Calendar events are displayed alongside." :
          "Plan based on current reviewed planning inputs. Calendar is shown alongside for context.");
      const events = document.createElement("p");
      events.textContent = "Previously reviewed Calendar window · " +
        (result.requested_day || "next 24 hours as of " + new Date(observed).toISOString()) + ". " + coverage;
      entry.append(events);
      if (agenda.length) {
        const list = document.createElement("ul");
        for (const description of agenda.slice(0, 8)) {
          const line = document.createElement("li");
          line.textContent = description;
          list.append(line);
        }
        entry.append(list);
      }
      if (!agenda.length || agenda.length > 8) {
        const note = document.createElement("p");
        const remaining = agenda.length - 8;
        note.textContent = remaining > 1 ? remaining + " more events are in the original review." :
          remaining === 1 ? "One more event is in the original review." : "No eligible events were returned.";
        entry.append(note);
      }
      if (gmail) {
        retireCombinedBriefing?.();
        const expires = Math.min(observed, gmail.observed) + 5 * 60 * 1000;
        const retire = () => {
          clearTimeout(timer);
          entry.remove();
          if (retireCombinedBriefing === retire) retireCombinedBriefing = null;
          if (retirePairedView === retire) retirePairedView = null;
        };
        const timer = setTimeout(retire, Math.max(0, expires - Date.now()));
        retireCombinedBriefing = retire;
        retirePairedView = retire;
        const source = document.createElement("p");
        source.textContent = "Previously reviewed " + gmail.scope + " · " + gmail.coverage;
        entry.append(source);
        if (gmail.rows.length) {
          const list = document.createElement("ul");
          for (const row of gmail.rows) {
            const item = document.createElement("li");
            item.textContent = row.display;
            list.append(item);
          }
          entry.append(list);
        } else {
          const empty = document.createElement("p");
          empty.textContent = "No headers were returned in the selected Gmail preview.";
          entry.append(empty);
        }
      }
      appendEvidence(entry, plan.data, "Reviewed plan inputs & evidence");
      if (dated) {
        if (!compared) {
          const overlaps = document.createElement("button");
          overlaps.type = "button";
          overlaps.textContent = "Check overlaps for this date";
          overlaps.addEventListener("click", compareCurrent);
          comparisonControls.push(overlaps);
          entry.append(overlaps);
        }
      } else if (!readOnly) offerSavedPlanningWindows(entry, current);
    } catch {
      if (sourcesCurrent()) addNote("A current reviewed briefing was not available.");
    } finally {
      if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
    }
  };
  let availableForAssignment = !readOnly;
  const reviewedWindows = () => {
    const age = Date.now() - observed;
    if (!availableForAssignment || !current() || age >= 120000 ||
        result.usable_complete !== true || !/^[a-f0-9]{32}$/.test(result.calendar_receipt || "")) return [];
    const lower = calendarInstantMicros(result.start), upper = calendarInstantMicros(result.end);
    if (lower === null || upper === null || lower >= upper) return [];
    const windows = new Map();
    for (const row of result.candidates) {
      if (row.status !== "confirmed" || row.blocks_time !== true || row.timing?.kind !== "instant") continue;
      const start = calendarInstantMicros(row.timing.start), end = calendarInstantMicros(row.timing.end);
      if (start === null || end === null || start % 60000000n !== 0n || end % 60000000n !== 0n ||
          !(lower <= start && start < end && end <= upper)) continue;
      const stamp = t => new Date(Number(t / 1000n)).toISOString().replace(".000Z","Z");
      const interval = {start:stamp(start),end:stamp(end)};
      windows.set(interval.start+"/"+interval.end,interval);
    }
    return [...windows.values()];
  };
  activeCalendarComparison = {ticket, current, readOnly, observed, compare:compareCurrent, briefing:showBriefing,
    reviewedWindows, receipt:result.calendar_receipt,
    retireAssignmentReview() { availableForAssignment = false; },
    assignmentOverlap:blocks => !readOnly && current() ? assignmentOverlapWithCalendar(result, blocks) : null};
  briefing.addEventListener("click", () => showBriefing());
  compare.addEventListener("click", compareCurrent);
  item.append(compare, briefing);
  const change = offerCalendarChangeStart(item, result, changeConnector, current);
  if (change) comparisonControls.push(change);
  const comparison = activeCalendarComparison;
  offerCombinedBriefingPrompt(item, currentGmailHeaderPreview(), comparison);
  return {compare, current, returnToChat() { setupGeneration = accountSetupGeneration; }, retire() {
    retired = true;
    comparison.retireBriefingPrompt?.();
    retirePairedView?.();
    briefing.disabled = true;
    for (const control of comparisonControls) control.disabled = true;
    if (activeCalendarComparison === comparison) activeCalendarComparison = null;
  }};
}

function calendarComparisonFromChat() {
  const comparison = activeCalendarComparison;
  if (comparison?.ticket !== chatTicket || (comparison.readOnly && !comparison.current())) return null;
  return comparison;
}

function calendarChangeIntent(text) {
  const raw = text.trim().replace(/[.!?]$/, "");
  const command = raw.toLowerCase();
  const begin = /^review (?:(workspace|standalone) )?calendar changes on (\d{4}-\d{2}-\d{2}|today|tomorrow)(?: in (.+))?$/i.exec(raw);
  if (begin) return {action:"begin", connector:begin[1]?.toLowerCase(), date:begin[2].toLowerCase(), zone:begin[3]};
  const saved = /^(?:show|check) (?:(?:my|the) )?(?:retained|saved) (?:(workspace|standalone) )?calendar review$/.exec(command);
  if (saved) return {action:"retained-status", connector:saved[1]};
  const restoreSaved = /^resume (?:my )?saved (?:(workspace|standalone) )?calendar review$/.exec(command);
  if (restoreSaved) return {action:"restore-saved", connector:restoreSaved[1]};
  const removeSaved = /^delete (?:my )?saved (?:(workspace|standalone) )?calendar review$/.exec(command);
  if (removeSaved) return {action:"delete-saved", connector:removeSaved[1]};
  const retained = /^(resume|delete) retained (?:(workspace|standalone) )?calendar review on (\d{4}-\d{2}-\d{2}|today|tomorrow|yesterday)(?: in (.+))?$/i.exec(raw);
  if (retained) return {action:retained[1].toLowerCase() === "resume" ? "restore" : "delete-retained",
    connector:retained[2]?.toLowerCase(), date:retained[3].toLowerCase(), zone:retained[4]};
  const control = /^(compare|pause|resume|clear|keep) (?:(?:my|the) )?(?:(workspace|standalone) )?calendar change review$/.exec(command);
  if (control) return {action:control[1] === "compare" ? "refresh" : control[1] === "keep" ? "retain" : control[1], connector:control[2]};
  return null;
}

const calendarChangeCardVersions = new Map();
const savedCalendarReviewCards = new Map();

function retireSavedCalendarReviews() {
  for (const retire of savedCalendarReviewCards.values()) retire();
}

function offerSavedCalendarResume(entry, connector, expiresAt, current) {
  const resume = document.createElement("button");
  resume.type = "button";
  resume.textContent = "Resume saved review";
  let timer;
  const retire = (expired = false) => {
    clearTimeout(timer);
    resume.disabled = true;
    if (expired) resume.textContent = "Saved review expired";
    else resume.remove();
    if (savedCalendarReviewCards.get(connector) === retire) savedCalendarReviewCards.delete(connector);
  };
  const checkExpiry = () => {
    if (savedCalendarReviewCards.get(connector) !== retire) return;
    const delay = expiresAt - Date.now();
    if (delay <= 0) retire(true);
    else timer = setTimeout(checkExpiry, Math.min(delay, 0x7fffffff));
  };
  savedCalendarReviewCards.set(connector, retire);
  localSourceAction(resume, () => reviewCalendarChanges({action:"restore-saved", connector}), () =>
    current() && accountSetup.hidden && savedCalendarReviewCards.get(connector) === retire && Date.now() < expiresAt);
  entry.append(resume);
  checkExpiry();
}

function offerCalendarChangeControls(entry, phase, connector, current) {
  const compare = ["refresh", "Read this window again and compare"];
  const keep = ["retain", "Review saving this baseline"];
  const controls = {
    reviewed:[compare, keep], compared:[compare, keep], resumed:[compare, keep], restored:[compare, keep],
    retained:[compare], paused:[["resume", "Resume the temporary review"]],
  }[phase] || [];
  return controls.map(([action, label]) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    localSourceAction(button, () => reviewCalendarChanges({action, connector}), current);
    entry.append(button);
    return button;
  });
}

async function reviewCalendarChanges(intent) {
  const bridge = canvasAssignmentBridge();
  const workspaceAvailable = canSetUpWorkspace && configuredWorkspacePurposes.has("calendar-read");
  const workspace = intent.connector ? intent.connector === "workspace" : !canSetUpGoogleCalendar && workspaceAvailable;
  if (!bridge || (workspace ? !workspaceAvailable : !canSetUpGoogleCalendar)) {
    addNote(workspace ? "Workspace Calendar change review is unavailable in this build." :
      "The temporary Calendar change review requires a configured Google Calendar connection.");
    return;
  }
  const action = intent.action;
  const connector = workspace ? "workspace" : "standalone";
  const zone = intent.zone || new Intl.DateTimeFormat().resolvedOptions().timeZone;
  if (intent.zone && !validReviewedTimeZone(intent.zone)) {
    addNote("Choose a valid named time zone for this Calendar date.");
    return;
  }
  const day = intent.date && reviewedDeadlineDay(intent.date, zone);
  if (intent.date && !day) {
    addNote("Choose a valid date for the temporary Calendar review.");
    return;
  }
  const ticket = chatTicket, setupGeneration = accountSetupGeneration;
  const current = () => ticket === chatTicket && setupGeneration === accountSetupGeneration;
  const previousCard = calendarChangeCardVersions.get(connector);
  const card = {buttons:[]};
  if (action !== "retained-status") calendarChangeCardVersions.set(connector, card);
  chatBusy = true;
  updateCompanionControls();
  try {
    const packet = await bridge.postMessage({calendar_action:"change-" + action,
      ...(day ? {day} : {}), ...(intent.zone ? {day_zone:intent.zone} : {}), ...(workspace ? {calendar_change_workspace:true} : {})});
    if (!current()) return;
    if (action === "refresh" && packet?.phase === "change-review-busy" && localPlanKeys(packet, ["phase"])) {
      calendarChangeCardVersions.set(connector, previousCard);
      addNote("Calendar comparison is busy. Try the review again.");
      return;
    }
    if (packet?.phase === "preview-canceled" || packet?.phase === "invalid-day") {
      if (action !== "retained-status") calendarChangeCardVersions.set(connector, previousCard);
      addNote(packet.phase === "preview-canceled" ? "Calendar change review canceled." :
        "Choose a Calendar date from today through the next six days.");
      return;
    }
    if (action === "delete-saved") {
      if (!localPlanKeys(packet, ["profile","status","account_label","existed"]) ||
          packet.profile !== "calendar-change-review-v1" || packet.status !== "deleted-retained" ||
          packet.account_label !== "This local profile" || typeof packet.existed !== "boolean") {
        addNote("The saved Calendar review deletion could not be confirmed.");
        return;
      }
      savedCalendarReviewCards.get(connector)?.();
      addEntry("chat-assistant", "Saved Calendar review",
        packet.existed ? "The saved baseline was removed from active local state." : "There was no saved baseline in this profile.",
        workspace ? "Workspace Calendar" : "Standalone Calendar");
      return;
    }
    if (action === "retained-status") {
      const saved = packet?.status === "retained-status";
      const fields = ["profile","status","account_label",...(saved ? ["start","end","expires"] : [])];
      const start = saved ? calendarInstantMicros(packet.start) : null;
      const end = saved ? calendarInstantMicros(packet.end) : null;
      const expiry = new Date(packet?.expires * 1000);
      if (!localPlanKeys(packet, fields) || packet.profile !== "calendar-change-review-v1" ||
          !validWorkspaceAccount(packet.account_label) ||
          (!saved && packet.status !== "not-retained") ||
          (saved && (start === null || end === null || start >= end || end-start > 604800000000n ||
            !Number.isSafeInteger(packet.expires) || packet.expires <= 0 || !Number.isFinite(expiry.getTime())))) {
        addNote("The saved Calendar review status is unavailable. Check the connected account.");
        return;
      }
      const source = workspace ? "Workspace" : "Standalone";
      const expired = saved && Date.now() >= expiry.getTime();
      savedCalendarReviewCards.get(connector)?.();
      const entry = addEntry("chat-assistant", "Saved Calendar review",
        expired ? "Saved review expired. Review Calendar again to create a new baseline." :
          saved ? "Saved window " + new Date(packet.start).toISOString() + " to " +
            new Date(packet.end).toISOString() + ". Available to resume until " + expiry.toLocaleString() + "." :
            "No saved baseline is available for this account.",
        packet.account_label + " · " + source + " primary calendar · Saved status only");
      if (saved && !expired) offerSavedCalendarResume(entry, connector, expiry.getTime(), current);
      return;
    }
    const phase = packet?.status;
    const expected = {begin:["reviewed","incomplete"],refresh:["compared","incomplete"],
      pause:["paused"],resume:["resumed"],clear:["cleared"],retain:["retained"],
      restore:["restored"],"restore-saved":["restored"],"delete-retained":["deleted-retained"]}[action];
    const counts = phase === "reviewed" ? ["count"] : phase === "compared" ? ["added","removed","changed"] : [];
    const retainedFields = phase === "retained" || phase === "restored" ? ["expires"] :
      phase === "deleted-retained" ? ["existed"] : [];
    const expiry = new Date(packet?.expires * 1000);
    const utcWindow = Object.hasOwn(packet || {}, "window_start");
    const start = utcWindow ? calendarInstantMicros(packet.window_start) : null;
    const end = utcWindow ? calendarInstantMicros(packet.window_end) : null;
    const windowValid = utcWindow ?
      !day && !intent.zone && start !== null && end !== null && start < end && end - start <= 604800000000n :
      action !== "restore-saved" && validReviewedDateChoice(packet?.requested_day, packet?.day_zone);
    const windowFields = utcWindow ? ["window_start","window_end"] : ["requested_day","day_zone"];
    if (!expected?.includes(phase) ||
        !localPlanKeys(packet, ["profile","status",...windowFields,"account_label",...counts,...retainedFields]) ||
        packet.profile !== "calendar-change-review-v1" || !windowValid ||
        (day && day !== packet.requested_day) || (intent.zone && packet.day_zone !== intent.zone) ||
        (phase === "deleted-retained" ? packet.account_label !== "This local profile" : !validWorkspaceAccount(packet.account_label)) ||
        ((phase === "retained" || phase === "restored") &&
          (!Number.isSafeInteger(packet.expires) || packet.expires <= 0 || !Number.isFinite(expiry.getTime()))) ||
        (phase === "deleted-retained" && typeof packet.existed !== "boolean") ||
        counts.some(key => !Number.isInteger(packet[key]) || packet[key] < 0 || packet[key] > 50) ||
        (phase === "compared" && Math.max(packet.added, packet.removed) + packet.changed > 50)) {
      addNote(action === "restore-saved" ?
        "The saved Calendar review could not be resumed. Check its current status and approve the saved window again." :
        "The Calendar change review is unavailable. Check the connected account or start a new date review.");
      return;
    }
    if (phase === "retained" || (phase === "deleted-retained" && packet.existed)) {
      savedCalendarReviewCards.get(connector)?.();
    }
    const message = {
      reviewed:phase === "reviewed" ? "Temporary baseline for " + packet.count + " occurrences." : "",
      compared:phase === "compared" ? packet.added + " added, " + packet.removed + " removed, " + packet.changed + " changed." : "",
      incomplete:"This read had incomplete coverage. No changes were inferred.",
      paused:"The Calendar change review is paused.",
      resumed:"The Calendar change review is ready for another approved comparison.",
      cleared:"The temporary Calendar baseline was cleared.",
      retained:"Calendar fingerprints saved on this Mac. They can be resumed until " + expiry.toLocaleString() + ".",
      restored:"The retained baseline is ready for another approved Calendar read.",
      "deleted-retained":packet.existed ? "The retained Calendar baseline was removed from active local state." :
        "There was no retained baseline for this Calendar date.",
    };
    const entry = addEntry("chat-assistant", "Calendar change review", message[phase],
      packet.account_label + (workspace ? " · Workspace primary calendar · " : " · Standalone primary calendar · ") +
      (utcWindow ? packet.window_start + " to " + packet.window_end : packet.requested_day + " in " + packet.day_zone));
    const observed = Date.now();
    card.buttons = offerCalendarChangeControls(entry, phase, connector, () => {
      const age = Date.now() - observed;
      return current() && accountSetup.hidden && calendarChangeCardVersions.get(connector) === card &&
        age >= 0 && age <= 5 * 60 * 1000;
    });
  } catch {
    if (current()) addNote("The Calendar change review is unavailable.");
  } finally {
    if (calendarChangeCardVersions.get(connector) === card) {
      for (const button of previousCard?.buttons || []) button.disabled = true;
    }
    if (ticket === chatTicket) {
      chatBusy = false;
      updateCompanionControls();
    }
  }
}

function googleCalendarDayIntent(text) {
  const request = text.trim().replace(/^(?:please|(?:can|could|would|will) you(?: please)?)\s+/i, "");
  const match = /^(?:(?:show|read|check) (?:my )?google calendar|what(?:['’]s| is) on my google calendar) (?:(?:on|for) )?([0-9]{4}-[0-9]{2}-[0-9]{2}|today|tomorrow)[.!?]?$/i.exec(request) ||
    /^show (today|tomorrow) on (?:my )?google calendar[.!?]?$/i.exec(request);
  return match?.[1] ?? null;
}

function resolveGoogleCalendarDay(value) {
  const zone=new Intl.DateTimeFormat().resolvedOptions().timeZone;
  return zone ? reviewedDeadlineDay(value.toLowerCase(),zone) : null;
}

const calendarReplyRefusedNextStep = "Check your iMessage connection, then request a new Calendar review in Apple Messages.";
const messagesReplyUncertainNextStep = "Check the Messages conversation before retrying.";

async function googleCalendarFromChat(action, status = null, day = null, isOpen = () => true, resumeDay = null, messagesToken = null, resumeWindow = false) {
  const bridge = canvasAssignmentBridge();
  if (!bridge || !(canSetUpGoogleCalendar || (messagesToken && canSetUpWorkspace)) || chatBusy || !isOpen()) return;
  clearSetupCalendarComparison();
  const ticket = chatTicket;
  const setupGeneration = accountSetupGeneration;
  clearCombinedBriefing();
  const revision = ++googleCalendarRevision;
  activeCalendarComparison = null;
  activeCalendarExclusion?.dismiss();
  activeCalendarExclusion = null;
  activeDatedCalendarOptions = null;
  const previousReturn = pendingGoogleReaderReturns.get("Google Calendar");
  const ownsReturn = !previousReturn || previousReturn.status === status;
  if (action !== "status" && action !== "cancel-sign-in") pendingGoogleReaderReturns.delete("Google Calendar");
  const report = message => { if (status) status.textContent = message; else addNote(message); };
  const dated = action === "read-day";
  if (dated && (typeof day !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(day))) {
    report("Choose a date first. Nothing was read.");
    return;
  }
  const reading = action === "read" || dated;
  const readFromMessages = messagesToken && reading;
  const viewIsOpen = () => isOpen() && setupGeneration === accountSetupGeneration;
  const current = () => ticket === chatTicket && viewIsOpen();
  const scopedStatus = action === "status" && !status && !messagesToken && (resumeDay || resumeWindow);
  let retryStatusManually = false;
  chatBusy = true;
  updateCompanionControls();
  try {
    const request = dated ? {calendar_action: action, day} : {calendar_action: action};
    if (readFromMessages) request.messages_calendar_token = messagesToken;
    const result = await bridge.postMessage(request);
    if (!current()) return;
    const calendarStatus = validGoogleReaderStatus(result, "calendar-connection-status-v1", action);
    if (action === "cancel-sign-in" && calendarStatus &&
        !["awaiting-consent", "exchanging"].includes(result.phase)) {
      settleGoogleReaderReturn("Google Calendar", previousReturn, false);
    }
    retryStatusManually = scopedStatus && !calendarStatus;
    if (retryStatusManually) {
      report("Google Calendar status could not be confirmed.");
      return;
    }
    if (calendarStatus) {
      const connectedInSetup = status === setupFeedback.calendar &&
        result.profile === "calendar-connection-status-v1" && result.phase === "connected";
      report(connectedInSetup ? result.message.trimEnd().replace(/\.$/, "") + ". Choose Read next 24 hours or select a day to review a read." : result.message);

      const retryConnect = (action === "connect" && result.phase === "browser-unavailable") ||
        (action === "status" && ownsReturn && previousReturn && ["disconnected", "consent-declined", "expired"].includes(result.phase));
      if (!status && (retryConnect || ((action === "read" || dated) &&
          ["disconnected", "consent-declined", "expired"].includes(result.phase)))) {
        const entry = addEntry("chat-assistant", "Google Calendar access",
          !canSetUpGoogleCalendar ? "Grant Calendar access in Google Workspace setup, then return to review this request again." :
            day || resumeDay ? "Connect Google Calendar to review " + (day || resumeDay) + "." :
            messagesToken || reading || resumeWindow ? "Connect Google Calendar to review the next 24 hours." :
            "Connect Google Calendar to continue.", "");
        const connect = document.createElement("button");
        connect.type = "button";
        connect.textContent = canSetUpGoogleCalendar ? "Connect Google Calendar" : "Open Google Workspace setup";
        connect.addEventListener("click", () => {
          if (connect.disabled || chatBusy || ticket !== chatTicket || revision !== googleCalendarRevision || !isOpen()) return;
          if (setupGeneration !== accountSetupGeneration) {
            connect.disabled = true;
            addNote("Request a fresh Calendar review after changing account setup.");
            return;
          }
          connect.disabled = true;
          if (!canSetUpGoogleCalendar) {
            const retry = document.createElement("button");
            retry.type = "button";
            retry.textContent = "Review Calendar request again";
            // Opening setup and returning to chat each advance the generation once.
            const returnGeneration = accountSetupGeneration + 2;
            const sameSetupReturn = () => accountSetup.hidden &&
              accountSetupGeneration === returnGeneration && isOpen();
            wireMessagesCalendarRead(retry, bridge, messagesToken, dated ? day : null,
              () => sameSetupReturn() && ticket === chatTicket &&
                revision === googleCalendarRevision, sameSetupReturn, returnGeneration);
            entry.append(retry);
            return showAccountSetup();
          }
          return googleCalendarFromChat("connect", null, null, isOpen, dated ? day : resumeDay, messagesToken, action === "read" || resumeWindow);
        });
        entry.append(connect);
      }

      if ((resumeDay || messagesToken || resumeWindow) && result.phase === "connected" &&
          (action === "connect" || action === "status")) {
        const entry = addEntry("chat-assistant", "Google Calendar read",
          "Review the requested window on the connected primary calendar.", "");
        const read = document.createElement("button");
        read.type = "button";
        read.textContent = "Review Calendar for " + (resumeDay || "the next 24 hours");
        const current = () => ticket === chatTicket && revision === googleCalendarRevision && isOpen();
        if (messagesToken) {
          wireMessagesCalendarRead(read, bridge, messagesToken, resumeDay, current, isOpen, setupGeneration);
        } else {
          read.addEventListener("click", () => {
            if (read.disabled || chatBusy || !current()) return;
            if (setupGeneration !== accountSetupGeneration) {
              read.disabled = true;
              addNote("Request a fresh Calendar review after changing account setup.");
              return;
            }
            read.disabled = true;
            return googleCalendarFromChat(resumeDay ? "read-day" : "read", null, resumeDay, isOpen);
          });
        }
        entry.append(read);
      }

      if ((action === "connect" || (action === "status" && ownsReturn) || (reading && !status && !messagesToken)) &&
          ["awaiting-consent", "exchanging"].includes(result.phase)) {
        pendingGoogleReaderReturns.set("Google Calendar", {ticket, status, isOpen: viewIsOpen, message: result.message,
          manualOnly: action === "status" && previousReturn?.manualOnly === true,
          refresh: (operation, feedback) => viewIsOpen() &&
            googleCalendarFromChat(operation, feedback, null, isOpen,
              dated ? day : resumeDay, messagesToken, action === "read" || resumeWindow)});
      }
    } else if (validGoogleReaderNotice(result)) {
      report(result.message);
    } else if ((action === "read" || dated) && result?.profile === "calendar-primary-window-v1" &&
               Array.isArray(result.candidates) &&
               (messagesToken || validStandaloneCalendarPreview(result)) && (dated ?
                 result.requested_day === day && (messagesToken ?
                   typeof result.day_zone === "string" && result.day_zone.length <= 80 : validReviewedTimeZone(result.day_zone)) :
                 result.requested_day === undefined && result.day_zone === undefined)) {
      const account = typeof result.account_label === "string" ? " Account " + result.account_label + "." : "";
      const coverage = (result.usable_complete ? "Returned event types on the primary calendar." :
        "Partial results for the selected event types on the primary calendar.") + account +
        (dated ? " Date selected in " + result.day_zone + "." : "") +
        (dated ? " Event times shown in " : " Times shown in ") + result.calendar_zone + ".";
      const agenda = result.candidates.map(({title, timing, status, blocks_time}) => {
        const window = timing.kind === "all-day" ?
          `${timing.start} until ${timing.end_exclusive} (end exclusive, ${timing.zone})` :
          `${calendarTimeLabel(timing.start, result.calendar_zone)} to ${calendarTimeLabel(timing.end, result.calendar_zone)}`;
        return `${window} · ${title ?? "Untitled event"}${status === "tentative" ? " · tentative" : ""}${blocks_time ? "" : " · non-blocking"}`;
      });
      const entry = addEntry("chat-assistant", "Google Calendar · " + (dated ? day : "next 24 hours"),
        agenda.join("\n") || (result.usable_complete === true
          ? "No eligible events were returned."
          : "No eligible events were returned on this partial page. Availability is unconfirmed."), coverage);
      if (messagesToken && result.messages_reply_available === true && result.usable_complete === true) {
        const review = document.createElement("button");
        review.type = "button";
        review.textContent = "Review reply in Apple Messages";
        const current = () => ticket === chatTicket && revision === googleCalendarRevision && isOpen();
        const messagesCalendarRefused = "This Calendar reply was not submitted. " + calendarReplyRefusedNextStep;
        const messagesCalendarOutcomeUnknown = "Calendar reply outcome is uncertain. " + messagesReplyUncertainNextStep;
        const outcome = document.createElement("button");
        outcome.type = "button";
        outcome.textContent = "Check this Calendar reply";
        outcome.hidden = true;
        const feedback = document.createElement("p");
        feedback.setAttribute("role", "status");
        wireMessagesCalendarOutcome(outcome, feedback, bridge, messagesToken, current, ticket);
        const showOutcomeCheck = message => {
          outcome.hidden = false;
          feedback.textContent = setupGeneration === accountSetupGeneration ? message :
            "Check this Calendar reply for its recorded outcome.";
        };
        review.addEventListener("click", async () => {
          if (chatBusy || review.disabled || !current()) return;
          if (setupGeneration !== accountSetupGeneration) {
            review.disabled = true;
            feedback.textContent = "Read Google Calendar again before reviewing a reply.";
            return;
          }
          review.disabled = true;
          chatBusy = true;
          updateCompanionControls();
          try {
            const reply = await bridge.postMessage({messages_route: "calendar-reply", messages_calendar_token: messagesToken});
            if (!current()) return;
            if (setupGeneration !== accountSetupGeneration) {
              showOutcomeCheck();
              return;
            }
            const messages = {
              accepted: "The Messages transport accepted the Calendar reply.",
              canceled: "Calendar reply canceled.",
              duplicate: "A Calendar reply was already attempted for this request.",
              refused: messagesCalendarRefused,
              "receipt-unavailable": "Calendar reply could not be recorded.",
              "outcome-unknown": messagesCalendarOutcomeUnknown,
            };
            feedback.textContent = messages[reply?.status] || messages["outcome-unknown"];
            if (reply?.status === "canceled") review.disabled = false;
            else outcome.hidden = false;
          } catch {
            if (current()) showOutcomeCheck(messagesCalendarOutcomeUnknown);
          } finally {
            if (ticket === chatTicket) {
              chatBusy = false;
              updateCompanionControls();
            }
          }
        });
        entry.append(review, outcome, feedback);
      }
      const observed = Date.now();
      const comparison = offerCalendarComparison(entry, result, agenda, coverage, ticket, revision, observed, setupGeneration,
        {changeConnector:messagesToken ? null : "standalone"});
      if (status === setupFeedback.calendar) {
        setupCalendarComparison = comparison;
        setupCalendarPlan.hidden = false;
      }
      if (result.usable_complete === true) {
        const suggest = document.createElement("button");
        suggest.type = "button";
        suggest.textContent = "Suggest a 30-minute window";
        suggest.addEventListener("click", () => {
          if (chatBusy || ticket !== chatTicket) return;
          const age = Date.now() - observed;
          if (setupGeneration !== accountSetupGeneration || revision !== googleCalendarRevision ||
              age < 0 || age > 5 * 60 * 1000) {
            addNote("Read Google Calendar again for a current suggestion.");
            return;
          }
          const suggestion = suggestCalendarTime(result);
          addEntry("chat-assistant", "Calendar planning suggestion",
            suggestion || "No 30-minute window fits this snapshot.",
            "Based on returned event types from this primary calendar only. Check other commitments before using it.");
        });
        entry.append(suggest);
      }
      if (status) report(coverage);
    } else report("Google Calendar request did not complete.");
  } catch {
    retryStatusManually = scopedStatus;
    if (current()) report("Google Calendar request was unavailable.");
  } finally {
    if (ticket === chatTicket) {
      if (action === "status" && ownsReturn) settleGoogleReaderReturn("Google Calendar", previousReturn, retryStatusManually);
      chatBusy = false;
      updateCompanionControls();
    }
  }
}

async function checkCanvasStatus(show = addNote) {
  const bridge = canvasAssignmentBridge();
  if (!bridge || !canSetUpCanvas || chatBusy) return;
  retireCanvasAssignmentPlanning();
  retireCanvasBriefingReminders();
  const ticket = chatTicket, generation = accountSetupGeneration;
  const current = () => ticket === chatTicket && generation === accountSetupGeneration;
  chatBusy = true;
  updateCompanionControls();
  try {
    const result = await bridge.postMessage({canvas_action:"status"});
    if (!current()) return;
    const valid = result?.profile === "canvas-connection-message-v1" && typeof result.message === "string" &&
      result.message.trim() && utf8Size(result.message) <= 384;
    show(valid ? result.message : "Canvas status is unavailable.");
  } catch {
    if (current()) show("Canvas status is unavailable.");
  } finally {
    if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
  }
}

async function connectCanvasFromChat(bridge, gmailAction = null, show = addNote, smsOrigin = null, canvasSignInOrigin = null) {
  if (!gmailAction) {
    retireCanvasAssignmentPlanning();
    retireCanvasBriefingReminders();
  }
  if (gmailAction !== "status") retireProfessorWording({keepDraftText:true});
  const ticket = chatTicket;
  const generation = accountSetupGeneration;
  const current = () => ticket === chatTicket &&
    (gmailAction !== "status" || generation === accountSetupGeneration);
  chatBusy = true;
  updateCompanionControls();
  try {
    const fields = gmailAction ? {gmail_action: gmailAction} :
      canvasSignInOrigin ? {canvas_sign_in_origin: canvasSignInOrigin} : {connect: true};
    if (smsOrigin && gmailAction === "connect") Object.assign(fields, professorOriginFields(smsOrigin));
    const result = await bridge.postMessage(fields);
    if (!current()) return;
    if (result?.profile === "canvas-connection-message-v1" && typeof result.message === "string" &&
        utf8Size(result.message) <= 256) {
      const phase = gmailAction && localPlanKeys(result, ["profile", "message", "phase"]) &&
        ["unconfigured", "disconnected", "awaiting-consent", "exchanging", "connected", "expired",
          "consent-declined", "browser-unavailable"].includes(result.phase) ? result.phase : null;
      await show(result.message, phase);
    } else await show(gmailAction ? "Gmail account action did not complete." : "Canvas sign-in did not complete.");
  } catch {
    if (current()) await show(gmailAction ? "Gmail account action was unavailable." : "Canvas sign-in was unavailable.");
  } finally {
    if (ticket === chatTicket) {
      chatBusy = false;
      updateCompanionControls();
    }
  }
}

function rememberProfessorControl(ticket, control) {
  if (pendingProfessorLookup?.ticket === ticket) pendingProfessorLookup.controls.add(control);
}

function staleLocalInstructorPrompt(course) {
  return course?.ticket === chatTicket && course.instructorOnly && !course.smsOrigin &&
    course.setupGeneration !== accountSetupGeneration;
}

function staleLocalInstructorLookup(lookup) {
  return lookup?.ticket === chatTicket && lookup.instructorOnly && !lookup.smsOrigin && lookup.setupChanged?.();
}

function currentProfessorLookup() {
  const lookup = pendingProfessorLookup;
  return lookup?.ticket === chatTicket && !lookup.setupChanged?.() ? lookup : null;
}

function retireProfessorLookup() {
  const lookup = pendingProfessorLookup;
  pendingProfessorLookup = null;
  if (lookup?.ticket === chatTicket)
    for (const control of lookup.controls) control.disabled = true;
}

function cancelInstructorLookup() {
  if (pendingProfessorLookup?.ticket===chatTicket && pendingProfessorLookup.instructorOnly) {
    retireProfessorWording();
    chatBusy=false;
    updateCompanionControls();
  } else if (pendingProfessorCourse?.ticket===chatTicket && pendingProfessorCourse.instructorOnly) {
    pendingProfessorCourse=null;
  } else return false;
  addNote("Instructor lookup canceled.");
  return true;
}

function retireProfessorWording({keepDraftText=false, keepCoursePrompt=false}={}) {
  const course = pendingProfessorCourse;
  const pending = pendingProfessorWording;
  pendingProfessorWording = null;
  const ownsDraft = pending?.ticket === chatTicket;
  const ownsLookup = pendingProfessorLookup?.ticket === chatTicket;
  const retainPrompt = keepCoursePrompt && !ownsDraft && !ownsLookup &&
    course?.ticket === chatTicket && course.setupGeneration === accountSetupGeneration &&
    !course.smsOrigin && (course.draftOnly === true || course.draftOnly?.type === "outcome");
  if (!retainPrompt) pendingProfessorCourse = null;
  if (!ownsDraft && !ownsLookup) return;
  if (ownsDraft) pending.retire();
  retireProfessorLookup();
  chatTicket++;
  const canceled = cancelCanvasAssignment();
  if (ownsDraft && keepDraftText) pending.offerWordingRecovery(chatTicket);
  return canceled;
}

function professorChoiceList(item, type) {
  const hint = document.createElement("p");
  hint.textContent = "Pick an option below, or type or dictate and submit “Choose Canvas " + type + " one.”" +
    (type==="instructor" ? " You can say “Choose Canvas instructor named” with the full name, or “Choose Canvas instructor section” with the listed section ID." :
      type==="course" ? " If the listing shows a course ID, you can say “Choose Canvas course ID” followed by that number." : "");
  const list = document.createElement("ol");
  item.append(hint,list);
  return list;
}

function addProfessorChoice(list, control, pick, type, ticket, {name=null, courseId=null, sectionId=null}={}) {
  const state = pendingProfessorLookup;
  if (state?.ticket !== ticket) return;
  const choices = state[type];
  choices.push({control,pick,name,courseId,sectionId});
  const row = document.createElement("li");
  row.append(control);
  list.append(row);
  rememberProfessorControl(ticket,control);
  return row;
}

function professorRecipientEvidence(syllabus, teacher) {
  const section = teacher.section_id;
  const sectionEvidence = !section ? "The instructor record has no section." :
    syllabus.student_sections.includes(section) ? "Section " + section + " matches your returned enrollment." :
      "Section " + section + " has no matching enrollment in the returned records.";
  const matches = syllabus.contacts.filter(contact => contact.address === teacher.address &&
    Number.isInteger(contact.line) && contact.line >= 1 && contact.line <= 16384);
  const line = matches.length ? Math.min(...matches.map(contact => contact.line)) : null;
  const syllabusEvidence = line !== null ? "The address appears in the Canvas syllabus at line " + line + "." :
    syllabus.syllabus_unavailable === true ? "Canvas supplied no syllabus text." :
      syllabus.contacts.length ? "The reviewed Canvas syllabus lists other addresses. This address was not found." :
        "No email address was found in the reviewed Canvas syllabus.";
  return {description: sectionEvidence + " " + syllabusEvidence, line};
}

function professorRelativeDate(text) {
  const weekdays="Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday";
  const references=[...text.matchAll(new RegExp("\\b(?:(?:next|this) ("+weekdays+")|(today|tomorrow))\\b","gi"))];
  if (references.length!==1) return null;
  const match=references[0];
  if (match[2] && !/\b(?:class|lecture|lab|seminar|meeting|session|attend|come)\s*$/i.test(text.slice(0,match.index))) return null;
  return match;
}

function professorCourseToday(zone) {
  if (typeof zone!=="string") return null;
  try {
    const parts=new Intl.DateTimeFormat("en-CA",{timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit"})
      .formatToParts(new Date());
    const fields=Object.fromEntries(parts.map(part=>[part.type,part.value]));
    return new Date(fields.year+"-"+fields.month+"-"+fields.day+"T12:00:00Z");
  } catch { return null; }
}

function professorRelativeCourseDates(match,zone) {
  if (!match) return [];
  const today=professorCourseToday(zone);
  if (!today) return [];
  const weekdays=["sunday","monday","tuesday","wednesday","thursday","friday","saturday"];
  const next=match[1] ? (weekdays.indexOf(match[1].toLowerCase())-today.getUTCDay()+7)%7 :
    match[2].toLowerCase()==="tomorrow" ? 1 : 0;
  return (match[1] ? [next,next+7] : [next]).map(delta=>{
    const date=new Date(today);
    date.setUTCDate(date.getUTCDate()+delta);
    return date.toISOString().slice(0,10);
  });
}

function offerProfessorSignoff(container, field, current, updateBody, smsOrigin=null, guard = action => action) {
  const inspect = document.createElement("button");
  inspect.type = "button";
  inspect.textContent = "Review saved professor email sign-off";
  const preview = document.createElement("p");
  preview.setAttribute("aria-live", "polite");
  const apply = document.createElement("button");
  apply.type = "button";
  apply.textContent = "Add this sign-off";
  apply.hidden = true;
  const resolve = document.createElement("button");
  resolve.type = "button";
  resolve.textContent = "Review competing sign-offs";
  resolve.hidden = true;
  const checkOrigin = smsOrigin ? async active => {
    try {
      const matched = await matchesCurrentProfessorOrigin(smsOrigin, active);
      if (!active()) return false;
      if (!matched) {
        retireBoundProfessorDraft();
        addNote(smsOrigin?.messagesOrigin ? "This Apple Messages request is no longer available for the professor email." : "This SMS is no longer available for the professor email.");
      }
      return matched;
    } catch {
      if (active()) addNote(smsOrigin?.messagesOrigin ? "The Apple Messages request could not be checked. Try again." : "The SMS could not be checked. Try again.");
      return false;
    }
  } : null;
  const reviewCompeting = async () => {
    if (!current() || chatBusy || busy || startBusy || obligationBusy ||
        attachmentBusy || asrBusy || microphone?.active) return;
    if (resolve.hidden) {
      preview.textContent = "Review the saved professor email sign-off to check for competing preferences.";
      return;
    }
    busy = true;
    try {
      await localMemoryChat(null, null, null, "professor-signoff", current, checkOrigin);
    } finally { busy = false; }
  };
  resolve.addEventListener("click", guard(reviewCompeting));
  container.append(inspect, preview, apply, resolve);
  let selected = null, applied = null, busy = false;

  const valid = value => {
    const size = typeof value?.text === "string" ? utf8Size(value.text) : null;
    return value?.status === "professor-signoff" && contactUUID(value.id) &&
      contactUUID(value.store_epoch) && size > 0 && size <= 80;
  };
  const matches = (value, expected) => valid(value) && value.id === expected.id &&
    value.store_epoch === expected.store_epoch && value.text === expected.text;
  const absent = value => ["professor-signoff-missing", "professor-signoff-ambiguous"].includes(value?.status);

  const removeApplied = body => {
    const end = body.trimEnd().length;
    updateBody(body.slice(0, end - applied.suffix.length) + body.slice(end));
    applied = null;
  };

  const reviewSaved = async () => {
    if (!current() || chatBusy || busy) return;
    busy = true;
    selected = null;
    apply.hidden = resolve.hidden = true;
    try {
      if (checkOrigin && (!await checkOrigin(current) || !current() || chatBusy)) return;
      const result = await request({cmd:"professor-email-signoff"});
      if (!current() || chatBusy || (checkOrigin && (!await checkOrigin(current) || !current() || chatBusy))) return;
      if (valid(result)) {
        selected = {id:result.id, store_epoch:result.store_epoch, text:result.text};
        preview.textContent = "Saved sign-off · " + result.text;
        apply.hidden = false;
      } else if (absent(result)) {
        resolve.hidden = result.status !== "professor-signoff-ambiguous";
        preview.textContent = !resolve.hidden ?
          "More than one saved professor email sign-off matches. Review the competing preferences, then check the draft again." :
          "No saved sign-off. You can save a preference such as ‘Professor email sign-off: Best, Alex’.";
      } else {
        preview.textContent = "The saved sign-off could not be checked.";
      }
    } catch {
      if (current()) preview.textContent = "The saved sign-off could not be checked.";
    } finally { busy = false; }
  };

  const addReviewed = async () => {
    if (!current() || chatBusy || busy) return;
    if (!selected) {
      preview.textContent = "Review the saved professor email sign-off before adding it.";
      return;
    }
    const before = field.value;
    if (!before.trim()) {
      preview.textContent = "Add your message before adding a sign-off.";
      return;
    }
    const suffix = "\n\n" + selected.text;
    if (before.trimEnd().endsWith(suffix) || before.trim() === selected.text) {
      preview.textContent = "This sign-off is already present.";
      return;
    }
    if (applied && before.trimEnd().endsWith(applied.suffix)) {
      preview.textContent = "Remove the existing sign-off from the draft before adding another.";
      return;
    }
    const proposed = before + suffix;
    if (!utf8Size(proposed) || utf8Size(proposed) > 512) {
      preview.textContent = "The sign-off would exceed the draft length limit.";
      return;
    }
    busy = true;
    try {
      if (checkOrigin && (!await checkOrigin(current) || !current() || chatBusy)) return;
      const fresh = await request({cmd:"professor-email-signoff"});
      if (!current() || chatBusy || (checkOrigin && (!await checkOrigin(current) || !current() || chatBusy))) return;
      if (field.value !== before) {
        preview.textContent = "Your edited wording was kept. Review the sign-off again.";
        return;
      }
      if (!matches(fresh, selected)) {
        preview.textContent = "The saved sign-off changed. Review it again.";
        selected = null;
        apply.hidden = true;
        return;
      }
      updateBody(proposed);
      applied = {...selected, suffix};
      apply.hidden = true;
      preview.textContent = "Saved sign-off added to the editable draft.";
    } catch {
      if (current()) preview.textContent = "The saved sign-off could not be rechecked.";
    } finally { busy = false; }
  };
  const correctReviewed = async text => {
    if (!current() || chatBusy || busy) return;
    if (!selected) {
      preview.textContent = "Review the saved sign-off before replacing it.";
      return;
    }
    const size = utf8Size(text);
    if (!size || size > 80 || /[\p{C}\u2028\u2029]/u.test(text)) {
      preview.textContent = "Enter one sign-off line within 80 UTF-8 bytes.";
      return;
    }
    const expected = selected, ticket = chatTicket;
    selected = null;
    apply.hidden = true;
    busy = true;
    chatBusy = true;
    updateCompanionControls();
    try {
      if (checkOrigin && (!await checkOrigin(current) || !current())) return;
      const result = await request({cmd:"professor-email-signoff-correct", ...expected, new_text:text});
      if (!current() || (checkOrigin && (!await checkOrigin(current) || !current()))) return;
      if (result?.status === "professor-signoff-replaced" && result.text === text) {
        if (applied?.id === expected.id && applied.store_epoch === expected.store_epoch &&
            field.value.trimEnd().endsWith(applied.suffix)) removeApplied(field.value);
        preview.textContent = "Saved the replacement locally. Review it before adding it to the draft.";
      } else if (result?.status === "professor-signoff-unchanged") {
        preview.textContent = "The sign-off was already saved with that wording.";
      } else {
        preview.textContent = "The replacement could not be confirmed. Review the current saved sign-off.";
      }
    } catch {
      if (current()) preview.textContent = "The replacement could not be confirmed. Review the current saved sign-off.";
    } finally {
      busy = false;
      if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
    }
  };
  inspect.addEventListener("click", guard(reviewSaved));
  apply.addEventListener("click", guard(addReviewed));

  return {
    reviewSaved: guard(reviewSaved),
    reviewCompeting: guard(reviewCompeting),
    addReviewed: guard(addReviewed),
    correctReviewed: guard(correctReviewed),
    appliesTo(body) { return Boolean(applied && body.trimEnd().endsWith(applied.suffix)); },
    async checkBeforeReview(body) {
      const used = applied;
      try {
        const fresh = await request({cmd:"professor-email-signoff"});
        if (!current() || (checkOrigin && (!await checkOrigin(current) || !current())) ||
            field.value !== body) return false;
        if (matches(fresh, used)) return true;
        if (!valid(fresh) && !absent(fresh)) {
          preview.textContent = "The saved sign-off could not be verified. Review it again.";
          return false;
        }
        removeApplied(body);
        preview.textContent = "The saved sign-off changed and was removed. Review the remaining wording.";
      } catch {
        if (current()) preview.textContent = "The saved sign-off could not be verified. Review it again.";
      }
      return false;
    },
    retire() { inspect.disabled = apply.disabled = true; },
  };
}

function offerProfessorDraft(item, syllabus, bridge, ticket, wording, getReviewedPDF, draftMode, topic, refreshWording) {
  const outcomeOnly = draftMode?.type === "outcome";
  const draftOnly = draftMode === true;
  const outcomeWording = outcomeOnly ? copyProfessorWording(topic, wording) : null;
  if (outcomeOnly && !outcomeWording) return;
  if (!/^[a-f0-9]{32}$/.test(syllabus.draft_ticket || "")) return;
  const lookup = pendingProfessorLookup;
  const smsOrigin = lookup?.ticket === ticket ? lookup.smsOrigin : null;
  const currentLookup = () => ticket === chatTicket && pendingProfessorLookup === lookup;
  const confirmSMS = async () => {
    const current = () => currentLookup() && !lookup?.setupChanged?.();
    chatBusy = true;
    updateCompanionControls();
    try {
      const matched = await matchesCurrentProfessorOrigin(smsOrigin, current);
      if (!current()) return false;
      if (!matched) {
        retireBoundProfessorDraft();
        retireProfessorLookup();
        addNote(smsOrigin?.messagesOrigin ? "This Apple Messages request is no longer available for the professor email." : "This SMS is no longer available for the professor email.");
      }
      return matched;
    } catch {
      if (current()) addNote(smsOrigin?.messagesOrigin ? "The Apple Messages request could not be checked. Try again." : "The SMS could not be checked. Try again.");
      return false;
    } finally {
      if (ticket === chatTicket) {
        chatBusy = false;
        updateCompanionControls();
      }
    }
  };
  const buttons = [];
  let list, draftSeed=refreshWording || null;
  for (const [index, teacher] of syllabus.teachers.entries()) {
    if (typeof teacher.address !== "string" || !teacher.address ||
        (outcomeOnly && teacher.address !== draftMode.recipient)) continue;
    const choose = document.createElement("button");
    choose.type = "button";
    choose.textContent = (outcomeOnly ? "Check outcome for " : "Draft to ") + teacher.name + " <" + teacher.address + ">" +
      (teacher.section_id ? " · Section " + teacher.section_id : "");
    const recipientEvidence = professorRecipientEvidence(syllabus, teacher);
    const pick = async () => {
      if (ticket !== chatTicket || chatBusy || choose.disabled) return;
      if (lookup?.setupChanged?.()) {
        await lookup.releaseStaleLookup();
        return;
      }
      const currentRecipient = () => currentLookup() && !lookup?.setupChanged?.();
      if (smsOrigin && !await confirmProfessorOriginContinuation(smsOrigin, currentRecipient, ticket)) {
        await lookup?.releaseStaleLookup?.();
        return;
      }
      if (smsOrigin && !currentRecipient()) return;
      for (const button of buttons) button.disabled = true;
      const seed=draftSeed;
      draftSeed=null;
      const hasWording=Boolean(seed ? seed.body.trim() : wording);
      const question = addEntry("chat-assistant", outcomeOnly ? "Saved Gmail outcome" : "Email draft",
        outcomeOnly ? "Review the exact wording and recipient for the local outcome check." : hasWording ? "Review or edit the wording you supplied." :
          "What would you like to say? Type it here or reply in chat with ‘Tell them:’ followed by your message.",
        "To: " + teacher.name + " <" + teacher.address + ">" +
          (hasWording ? " · Class date and time have not been checked." : ""));
      trackSMSReceiptEntry(question, smsOrigin);
      const recover = (item, nextTicket, subject, body, options = {}) =>
        offerProfessorDraftRecovery(item, nextTicket, subject, body,
          {...options, smsOrigin});
      const evidence = document.createElement("p");
      const inlineEvidence = "Canvas course " + syllabus.course_id + ". " + recipientEvidence.description;
      const nextStep = document.createElement("div");
      const browserFallback = !outcomeOnly && recipientEvidence.line === null ? offerProfessorBrowserFallback(nextStep, ticket) : null;
      const refreshRecipientEvidence = () => {
        const pdf = getReviewedPDF();
        const match = pdf?.matches.find(row => row.teacher_index === index && row.address === teacher.address &&
          row.section_id === teacher.section_id);
        evidence.textContent = inlineEvidence + (match ? " The address also appears in reviewed syllabus file " +
          pdf.file + ", page " + match.page + ", line " + match.line + "." : "");
        nextStep.hidden = recipientEvidence.line !== null || Boolean(match);
      };
      refreshRecipientEvidence();
      question.append(evidence, nextStep);
      const subjectField = document.createElement("input");
      subjectField.type = "text";
      subjectField.maxLength = 120;
      subjectField.placeholder = "Subject";
      subjectField.setAttribute("aria-label", "Email subject");
      if (seed) subjectField.value=seed.subject;
      else if (topic || wording) subjectField.value = topic || "Class message";
      const field = document.createElement("textarea");
      field.maxLength = 512;
      field.setAttribute("aria-label", "Email message");
      if (seed) field.value=seed.body;
      else if (wording) field.value = wording;
      const review = document.createElement("button");
      review.type = "button";
      review.textContent = outcomeOnly ? "Review saved Gmail outcome" : "Review local draft";
      subjectField.readOnly = field.readOnly = outcomeOnly;
      const checkConnection = async (show=addNote) => {
        const current=()=>ticket===chatTicket && !review.disabled && pendingProfessorWording===draftView;
        if (!current() || chatBusy) return;
        if (lookup?.setupChanged?.()) { await retireStaleDraft(); return; }
        const unconfirmed = outcomeOnly ?
          "Canvas status could not be confirmed. Check Sent for the email outcome." :
          "Canvas status could not be confirmed. Your unsent wording is still shown.";
        chatBusy=true;updateCompanionControls();
        try {
          const result=await bridge.postMessage({canvas_action:"status",draft_ticket:syllabus.draft_ticket});
          if (!current() || lookup?.setupChanged?.()) return;
          if (!localPlanKeys(result,["profile","message","draft_current"]) ||
              result.profile!=="canvas-draft-status-v1" || typeof result.message!=="string" ||
              !result.message.trim() || utf8Size(result.message)===null || utf8Size(result.message)>384 ||
              typeof result.draft_current!=="boolean") {
            show(unconfirmed);return;
          }
          if (!result.draft_current) {
            draftView.retire();
            pendingProfessorWording=null;
            retireProfessorLookup();
            show(result.message + (outcomeOnly ?
              " Check Sent for the email outcome. To check the local record again, reselect the original recipient." :
              " Find the instructor again before reviewing this message. Your unsent wording is still shown."));
            recover(question,ticket,subjectField.value,field.value,{outcomeOnly,outcomeRecipient:teacher.address});
          } else show(result.message);
        } catch {if (current() && !lookup?.setupChanged?.()) show(unconfirmed);}
        finally {
          if (lookup?.setupChanged?.()) await retireStaleDraft();
          if (ticket===chatTicket){chatBusy=false;updateCompanionControls();}
        }
      };
      const retireStaleDraft = async (canvasChanged = false) => {
        if ((!canvasChanged && !lookup?.setupChanged?.()) || pendingProfessorWording !== draftView) return false;
        draftView.retire();
        pendingProfessorWording = null;
        retireProfessorLookup();
        if (smsOrigin?.messagesOrigin) {
          await releaseCanceledMessagesProfessorReview(smsOrigin.messagesOrigin, null, outcomeOnly);
        } else {
          const change = canvasChanged ? "Canvas access changed." : "Account setup changed.";
          addNote(change + (outcomeOnly ? " Check Sent or reselect the original recipient." :
            " Choose the course and instructor again before reviewing your wording."));
          recover(question,ticket,subjectField.value,field.value,
            {outcomeOnly,outcomeRecipient:teacher.address,partial:!outcomeOnly});
        }
        return true;
      };
      const reviewDraft = async () => {
        if (ticket !== chatTicket || chatBusy || review.disabled || pendingProfessorWording !== draftView) return;
        if (lookup?.setupChanged?.()) { await retireStaleDraft(); return; }
        const subject = subjectField.value.trim();
        const body = field.value.trim();
        if (outcomeWording && (subject !== outcomeWording.subject || body !== outcomeWording.body)) {
          addNote("The displayed wording changed. Reopen the exact outcome check.");
          return;
        }
        if (!subject || utf8Size(subject) > 120 || !body || utf8Size(body) > 512) {
          addNote("Enter a subject and message within the draft limits.");
          return;
        }
        if (smsOrigin) {
          const confirmed = await confirmSMS();
          if (lookup?.setupChanged?.()) { await retireStaleDraft(); return; }
          if (!confirmed || !currentLookup() || pendingProfessorWording !== draftView ||
              subjectField.value.trim() !== subject || field.value.trim() !== body) return;
        }
        if (signoff?.appliesTo(field.value)) {
          const original = field.value;
          chatBusy = true;
          updateCompanionControls();
          const fresh = await signoff.checkBeforeReview(original);
          if (ticket !== chatTicket) return;
          chatBusy = false;
          updateCompanionControls();
          if (!fresh || pendingProfessorWording !== draftView || field.value !== original ||
              subjectField.value.trim() !== subject) return;
        }
        if (lookup?.setupChanged?.()) { await retireStaleDraft(); return; }
        const consentRevision = smsConsentRevision;
        const canvasRevision = canvasConnectionRevision;
        const canvasChanged = () => !smsOrigin && canvasRevision !== canvasConnectionRevision;
        const reviewCurrent = () => ticket === chatTicket &&
          (!isCarrierProfessorOrigin(smsOrigin) || consentRevision === smsConsentRevision);
        const retireLateLocalDraft = async (claimReleased = false) => {
          if (!reviewCurrent()) return;
          if (smsOrigin?.messagesOrigin) {
            if (!claimReleased) await releaseCanceledMessagesProfessorReview(smsOrigin.messagesOrigin);
          } else {
            addNote((canvasChanged() ? "Canvas access changed." : "Account setup changed.") +
              " Choose the course and instructor again before reviewing your wording.");
            recover(question,ticket,subject,body);
          }
        };
        const staleLocalDraft = result => (draftOnly && lookup?.setupChanged?.()) ||
          (canvasChanged() && result?.profile === "canvas-local-professor-draft-v1");
        const canRecover = async () => {
          const current = () => reviewCurrent() && !staleLocalDraft();
          if (!smsOrigin) return ticket === chatTicket;
          try {
            if (current() && await matchesCurrentProfessorOrigin(smsOrigin, current)) return true;
          } catch {
            if (current()) addNote(smsOrigin?.messagesOrigin ? "The Apple Messages request could not be verified after review." : "The SMS could not be verified after review.");
          }
          if (ticket === chatTicket && !staleLocalDraft()) {
            question.remove();
            addNote(draftOnly ? "The SMS wording was not recovered." :
              "The SMS wording was not recovered. Check Sent for the email outcome.");
          }
          return false;
        };
        const reviewedDateEvidence = appliedDate?.body===field.value ? appliedDate : null;
        draftView.retire(false);
        pendingProfessorWording = null;
        retireProfessorLookup();
        chatBusy = true;
        updateCompanionControls();
        try {
          const request = {draft_ticket: syllabus.draft_ticket, teacher_index: index,
            message_subject: subject, message_body: body};
          if (outcomeOnly) request.draft_outcome_only = true;
          else if (draftOnly) request.draft_local_only = true;
          if (smsOrigin) Object.assign(request, professorOriginFields(smsOrigin));
          let draft = await bridge.postMessage(request);
          if (ticket !== chatTicket) return;
          const released = smsOrigin?.messagesOrigin && draft?.messages_claim_released === true &&
            (draft.profile === "canvas-local-professor-draft-v1" ||
              (draft.status === "review-cleared" && ["canvas-gmail-send-result-v1",
                "canvas-local-professor-draft-result-v1"].includes(draft.profile)));
          if (staleLocalDraft(draft)) { await retireLateLocalDraft(released); return; }
          if (released) {
            const {messages_claim_released: _, ...result} = draft;
            draft = result;
            if (draft.status === "review-cleared") {
              addNote("Review closed. Nothing was sent. You can review the Messages request again.");
              return;
            }
          }
          const accepted = draft?.profile === "canvas-gmail-send-result-v1" &&
            (draft.status === "gmail-already-accepted" || (!outcomeOnly && draft.status === "gmail-accepted")) &&
            localPlanKeys(draft,["profile","status","receipt"]) &&
            typeof draft.receipt === "string" && /^[A-Za-z0-9_-]{1,128}$/.test(draft.receipt);
          if (!accepted && !released) {
            const recoverable = await canRecover();
            if (staleLocalDraft(draft)) { await retireLateLocalDraft(); return; }
            if (!recoverable) return;
          }
          if (draft?.profile === "canvas-local-professor-draft-result-v1" &&
              draft.status === "review-cleared" && localPlanKeys(draft,["profile","status"])) {
            addNote(outcomeOnly ? "Outcome check canceled. No new message was sent." : "Draft review canceled. Nothing was sent.");
            recover(question,ticket,subject,body,{outcomeOnly,outcomeRecipient:teacher.address});
            return;
          }
          if (!draftOnly && draft?.profile === "canvas-gmail-send-result-v1") {
            if (accepted) {
              const message = draft.status === "gmail-already-accepted" ?
                "Gmail previously accepted this exact email. No additional email was submitted. Original message ID: " :
                "Gmail accepted the email. Message ID: ";
              addNote(message + draft.receipt);
              return;
            }
            const notes = new Map([
              ["gmail-outcome-unavailable", "The local Gmail outcome could not be checked. Check Sent before trying again."],
              ["gmail-journal-missing", "No local outcome was found for this exact email and sender. Check Sent before trying again."],
              ["outcome-unknown", "The Gmail send could not be confirmed. Check Sent before trying again."],
              ["gmail-refused", outcomeOnly ? "Gmail refused the earlier submission." : "Gmail refused the email submission. You can recover the wording as a local draft."],
              ["gmail-not-submitted", "This approval expired or its connection changed before Gmail submission. You can recover the wording as a local draft."],
              ["review-cleared", "Gmail review closed."],
              ["review-unavailable", "Gmail review was unavailable. Check the Canvas and Gmail connections."],
              ["workspace-send-unavailable", "Check Google Workspace and grant Gmail sending before reviewing this draft."],
            ]);
            const notice = localPlanKeys(draft,["profile","status"]) && notes.get(draft.status);
            addNote(notice || "Gmail returned an unrecognized result. Check Sent before trying again.");
            if (outcomeOnly || !notice || ["outcome-unknown","gmail-outcome-unavailable","gmail-journal-missing"].includes(draft.status)) {
              recover(question,ticket,subject,body,{outcomeOnly:true,outcomeRecipient:teacher.address});
            } else if (notice && ["review-cleared","review-unavailable","gmail-refused","gmail-not-submitted","workspace-send-unavailable"].includes(draft.status)) {
              recover(question,ticket,subject,body,{
                keptInChat: ["gmail-not-submitted","workspace-send-unavailable"].includes(draft.status) ||
                  (!smsOrigin && draft.status === "review-cleared"),
                gmailSetupBridge:draft.status === "review-unavailable" && canSetUpGmail ? bridge : null,
                workspaceSetup:draft.status === "workspace-send-unavailable" && !smsOrigin &&
                  canSetUpWorkspace && configuredWorkspacePurposes.has("gmail-send"),
              });
            }
            return;
          }
          if (outcomeOnly) {
            addNote("The local Gmail outcome could not be checked. Check Sent before trying again.");
            recover(question,ticket,subject,body,{outcomeOnly:true,outcomeRecipient:teacher.address});
            return;
          }
          if (draft?.profile !== "canvas-local-professor-draft-v1" || draft.to !== teacher.address ||
              draft.subject !== subject || draft.body !== body || draft.course_id !== syllabus.course_id) {
            if (draftOnly) {
              addNote("The draft review was unavailable or canceled.");
              recover(question,ticket,subject,body);
            } else {
              addNote("The draft review was unavailable or canceled. Check Sent before trying again.");
              recover(question,ticket,subject,body,{outcomeOnly:true,outcomeRecipient:teacher.address});
            }
            return;
          }
          const source = draft.pdf_support;
          const pdf = getReviewedPDF();
          const fileCitation = source && pdf && source.file_id === pdf.file && source.metadata_sha256 === pdf.metadata &&
            source.content_sha256 === pdf.content && pdf.matches.some(match =>
              match.teacher_index === index && match.address === teacher.address && match.section_id === source.section_id &&
              match.page === source.page && match.line === source.line) && source.section_id === teacher.section_id &&
            Array.isArray(syllabus.student_sections) && syllabus.student_sections.includes(source.section_id) &&
            Array.isArray(syllabus.file_references) && syllabus.file_references.includes(source.file_id) &&
            /^[1-9][0-9]{0,18}$/.test(source.file_id) &&
            /^[a-f0-9]{64}$/.test(source.metadata_sha256) && /^[a-f0-9]{64}$/.test(source.content_sha256) &&
            Number.isInteger(source.page) && source.page >= 1 && source.page <= 20 &&
            Number.isInteger(source.line) && source.line >= 1 && source.line <= 16385 ?
            " · Address also appears in syllabus file " + source.file_id + ", page " + source.page + ", line " + source.line : "";
          const kept = addEntry("chat-assistant", "Local email draft", draft.body,
            "To: " + draft.to + " · Subject: " + draft.subject + fileCitation);
          trackSMSReceiptEntry(kept, smsOrigin);
          const sourceNote = document.createElement("p");
          sourceNote.textContent = inlineEvidence;
          kept.append(sourceNote);
          if (reviewedDateEvidence) {
            const dateNote=document.createElement("p");
            dateNote.textContent="Date chosen from the reviewed Canvas page · "+reviewedDateEvidence.day+
              " · "+reviewedDateEvidence.meeting+" · Partial coverage";
            kept.append(dateNote);
          }
          recover(kept,ticket,draft.subject,draft.body,{keptInChat:true});
        } catch {
          if (staleLocalDraft()) { await retireLateLocalDraft(); return; }
          const recoverable = ticket === chatTicket && await canRecover();
          if (staleLocalDraft()) { await retireLateLocalDraft(); return; }
          if (recoverable) {
            if (draftOnly) {
              addNote("The draft review was unavailable.");
              recover(question,ticket,subject,body);
            } else {
              addNote("The draft review was unavailable or canceled. Check Sent before trying again.");
              recover(question,ticket,subject,body,{outcomeOnly:true,outcomeRecipient:teacher.address});
            }
          }
        } finally {
          if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
        }
      };
      review.addEventListener("click", reviewDraft);
      const day = document.createElement("input");
      day.type = "date";
      day.setAttribute("aria-label", "Class date to check");
      const checkDate = document.createElement("button");
      checkDate.type = "button";
      checkDate.textContent = "Check course calendar";
      const dateResult = document.createElement("p");
      dateResult.setAttribute("role", "status");
      const useDate = document.createElement("button");
      useDate.type = "button";
      useDate.hidden = true;
      const meetingChoices = document.createElement("div");
      let dateRevision = null, appliedDate = null, dateCheckVersion = 0;
      let meetingActions = [];
      function retireDateRevision() {
        dateCheckVersion++;
        dateRevision = null;
        meetingActions = [];
        useDate.hidden = true;
        meetingChoices.replaceChildren();
      }
      const applyDate = () => {
        if (ticket !== chatTicket || chatBusy || review.disabled) return;
        if (!dateRevision) { addNote("Check the intended course date before adding it to the draft."); return; }
        const {original, selectedDay, revised, meeting} = dateRevision;
        retireDateRevision();
        const relative=professorRelativeDate(original);
        if (field.value !== original || day.value !== selectedDay ||
            !professorRelativeCourseDates(relative,syllabus.course_time_zone).includes(selectedDay)) {
          dateResult.textContent = "The draft or selected date changed. Check again before using the date.";
          return;
        }
        field.value = revised;
        suggestDates();
        appliedDate = {body:revised,day:selectedDay,meeting};
        dateResult.textContent = "Date added to the draft. Review the full message before sending.";
        field.focus?.();
      };
      useDate.addEventListener("click", applyDate);
      const reviewDate = async () => {
        if (ticket !== chatTicket || chatBusy || review.disabled) return;
        if (lookup?.setupChanged?.()) { await retireStaleDraft(); return; }
        const requestedDay = day.value, requestedText = field.value;
        retireDateRevision();
        const version = dateCheckVersion;
        if (!validReviewedDateChoice(requestedDay,syllabus.course_time_zone || "UTC")) {
          dateResult.textContent = "Choose the date you mean first.";
          return;
        }
        chatBusy = true;
        updateCompanionControls();
        dateResult.textContent = "Waiting for Canvas calendar review…";
        const currentDate = () => currentLookup() && !lookup?.setupChanged?.() && pendingProfessorWording === draftView && !review.disabled;
        try {
          if (smsOrigin && (!await confirmProfessorSMSOrigin(smsOrigin, currentDate) || !currentDate() ||
              version !== dateCheckVersion || day.value !== requestedDay || field.value !== requestedText)) return;
          const result = await bridge.postMessage({draft_ticket: syllabus.draft_ticket, calendar_day: requestedDay,
            teacher_index: index});
          if (!currentDate()) return;
          if (smsOrigin && (!await confirmProfessorSMSOrigin(smsOrigin, currentDate) || !currentDate())) return;
          if (version!==dateCheckVersion || day.value!==requestedDay || field.value!==requestedText) {
            dateResult.textContent = "The draft or selected date changed. Check again before using a meeting.";
            return;
          }
          const expectedSection = syllabus.student_sections?.includes(teacher.section_id) ? teacher.section_id : undefined;
          const fields = ["profile","origin","course_id","day","resource_sha256","coverage_complete","omitted_count","candidates"];
          if (expectedSection !== undefined) fields.push("section_id");
          if (syllabus.course_time_zone !== undefined) fields.push("course_time_zone");
          if (!localPlanKeys(result, fields) || result.profile !== "canvas-course-calendar-candidates-v1" ||
              result.section_id !== expectedSection || result.course_id !== syllabus.course_id ||
              result.origin !== syllabus.origin || result.day !== requestedDay ||
              result.course_time_zone !== syllabus.course_time_zone || result.coverage_complete !== false ||
              !validCanvasHex(result.resource_sha256, 64) || !Number.isInteger(result.omitted_count) ||
              result.omitted_count < 0 || result.omitted_count > 128 ||
              !Array.isArray(result.candidates) || result.candidates.length > 20 ||
              new Set(result.candidates.map(event=>event?.event_id)).size !== result.candidates.length ||
              result.candidates.some(event => {
                if (!localPlanKeys(event, ["title","event_id","start_at","end_at","locator"]) ||
                    !validCanvasText(event.title, 256) || !event.title.trim() || /\p{Cc}/u.test(event.title) ||
                    typeof event.event_id !== "string" || !/^[1-9][0-9]{0,18}$/.test(event.event_id) ||
                    typeof event.locator !== "string" || !/^\/(?:0|[1-9][0-9]{0,2})$/.test(event.locator) ||
                    [event.start_at,event.end_at].some(value => typeof value !== "string" || value.trim() !== value)) return true;
                const start=calendarInstantMicros(event.start_at), end=calendarInstantMicros(event.end_at);
                return start === null || end === null || end <= start;
              })) {
            dateResult.textContent = "Course calendar evidence was unavailable. Confirm the class date yourself.";
            return;
          }
          const formatter = result.course_time_zone ? new Intl.DateTimeFormat("en-US", {
            timeZone:result.course_time_zone, month:"short", day:"numeric",
            hour:"numeric", minute:"2-digit", timeZoneName:"short"}) : null;
          const calendarDate = result.course_time_zone ? new Intl.DateTimeFormat("en-CA", {
            timeZone:result.course_time_zone, year:"numeric", month:"2-digit", day:"2-digit"}) : null;
          const dayOf = value => {
            if (!calendarDate) return value.slice(0,10);
            const parts=Object.fromEntries(calendarDate.formatToParts(new Date(value)).map(part=>[part.type,part.value]));
            return parts.year+"-"+parts.month+"-"+parts.day;
          };
          if (result.candidates.some(event=>dayOf(event.start_at)!==requestedDay)) {
            dateResult.textContent = "Course calendar evidence was unavailable. Confirm the class date yourself.";
            return;
          }
          const events = result.candidates.map(event => event.title + " · " +
            (formatter ? formatter.format(new Date(event.start_at)) : event.start_at) + " to " +
            (formatter ? formatter.format(new Date(event.end_at)) : event.end_at) + " · Canvas event " + event.event_id);
          dateResult.textContent = (events.length ? events.join("\n") + "\n" :
            "No eligible event appeared on the returned page. ") +
            (result.section_id ? "Course-wide and section " + result.section_id + " candidates. " : "") +
            "Confirm which meeting you mean. Calendar coverage is partial. Your draft was not changed.";
          const match=professorRelativeDate(field.value);
          if (events.length && match) {
            const date = new Date(requestedDay + "T12:00:00Z");
            if (Number.isFinite(date.getTime())) {
              if (professorRelativeCourseDates(match,syllabus.course_time_zone).includes(requestedDay)) {
                const label = new Intl.DateTimeFormat("en-US", {weekday:"long", month:"long",
                  day:"numeric", year:"numeric", timeZone:"UTC"}).format(date);
                const original = field.value;
                const revised = original.slice(0, match.index) + label +
                  original.slice(match.index + match[0].length);
                if (utf8Size(revised) <= 512) {
                  const offerDate = (event,position) => {
                    if (ticket!==chatTicket || review.disabled || version!==dateCheckVersion ||
                        field.value!==original || day.value!==requestedDay) return;
                    if (!professorRelativeCourseDates(match,syllabus.course_time_zone).includes(requestedDay)) {
                      retireDateRevision();
                      dateResult.textContent = "The draft or selected date changed. Check again before using a meeting.";
                      return;
                    }
                    dateRevision = {original, selectedDay:requestedDay, revised, meeting:events[position]};
                    useDate.textContent = "Use " + label + " in draft";
                    useDate.hidden = false;
                    if (result.candidates.length>1)
                      dateResult.textContent = "Selected Canvas event " + event.event_id + " · " + event.title +
                        ". Calendar coverage is partial. Review the date before adding it.";
                  };
                  if (result.candidates.length===1) {
                    offerDate(result.candidates[0],0);
                  } else {
                    const hint=document.createElement("p");
                    hint.textContent="Choose the intended meeting before using this date. You can name the meeting or choose its number in chat.";
                    meetingChoices.append(hint);
                    result.candidates.forEach((event,position)=>{
                      const choose=document.createElement("button");
                      choose.type="button";
                      choose.textContent="Choose meeting "+(position+1)+" · "+events[position];
                      const select = () => { if (!chatBusy) offerDate(event,position); };
                      meetingActions.push({title:event.title,select});
                      choose.addEventListener("click",select);
                      meetingChoices.append(choose);
                    });
                  }
                }
              } else {
                dateResult.textContent += "\nThis date no longer matches the relative date in your draft. Choose a matching date or edit the wording.";
              }
            }
          }
        } catch {
          if (currentDate() && version===dateCheckVersion)
            dateResult.textContent = "Course calendar evidence was unavailable. Confirm the class date yourself.";
        } finally {
          if (lookup?.setupChanged?.()) await retireStaleDraft();
          if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
        }
      };
      checkDate.addEventListener("click", reviewDate);
      day.addEventListener("change", () => { retireDateRevision(); dateResult.textContent = ""; });
      const dateChoices = document.createElement("div");
      let suggestionVersion=0;
      function suggestDates(requested=null) {
        const version=++suggestionVersion;
        dateChoices.replaceChildren();
        const original=field.value;
        const match=requested || professorRelativeDate(original);
        const candidates=professorRelativeCourseDates(match,syllabus.course_time_zone);
        if (!candidates.length || review.disabled) return;
        const label=document.createElement("p");
        label.textContent=(requested ? "Which course date should I check? " : "Which date do you mean? ")+
          "Suggestions use the Canvas course time zone ("+syllabus.course_time_zone+").";
        dateChoices.append(label);
        for (const candidate of candidates) {
          const select=document.createElement("button");
          select.type="button";
          select.textContent=candidate;
          select.addEventListener("click",()=>{
            if (ticket!==chatTicket || chatBusy || review.disabled || field.value!==original ||
                version!==suggestionVersion || !professorRelativeCourseDates(match,syllabus.course_time_zone).includes(candidate)) return;
            retireDateRevision();
            day.value=candidate;
            if (requested) {
              suggestDates();
              return reviewDate();
            }
            dateResult.textContent="Date selected. Check the course calendar or edit your draft.";
          });
          dateChoices.append(select);
        }
      }
      const reviseMessage = () => {
        appliedDate = null;
        retireDateRevision();
        day.value = "";
        dateResult.textContent = "";
        suggestDates();
      };
      field.addEventListener("input", reviseMessage);
      suggestDates();
      const discard = document.createElement("button");
      discard.type = "button";
      discard.textContent = "Cancel this email draft";
      const alternate = document.createElement("button");
      alternate.type = "button";
      alternate.textContent = "Choose another instructor";
      const alternateWithWording=document.createElement("button");
      alternateWithWording.type="button";
      alternateWithWording.textContent="Choose another instructor and keep wording";
      const changeCourse=document.createElement("button");
      changeCourse.type="button";
      changeCourse.textContent="Choose another course and keep wording";
      const setAside=document.createElement("button");
      setAside.type="button";
      setAside.textContent="Set this professor draft aside";
      const refreshInstructor = document.createElement("button");
      refreshInstructor.type = "button";
      refreshInstructor.textContent = "Refresh Canvas instructor records";
      let assignmentDeadlineControl = null, gmailSenderControl = null;
      const draftView = {
        retireOnCanvasChange() {
          if (!smsOrigin) void retireStaleDraft(true);
        },
        ticket,
        smsOrigin,
        revokeSMS() {
          draftView.retire();
          subjectField.value = field.value = "";
          question.remove();
        },
        refreshRecipientEvidence,
        checkConnection,
        review: reviewDraft,
        reviewSignoff: () => signoff?.reviewSaved(),
        reviewCompetingSignoffs: outcomeOnly ? null : () => signoff.reviewCompeting(),
        addSignoff: () => signoff?.addReviewed(),
        correctSignoff: value => signoff?.correctReviewed(value),
        applyDate: () => !outcomeOnly && applyDate(),
        chooseMeeting(index) {
          if (outcomeOnly || ticket!==chatTicket || chatBusy || review.disabled) return;
          const meeting=meetingActions[index];
          if (meeting) meeting.select();
          else addNote("Choose a numbered meeting from the current course calendar review.");
        },
        chooseMeetingNamed(name) {
          if (outcomeOnly || ticket!==chatTicket || chatBusy || review.disabled) return;
          const key=value=>value.normalize("NFC").trim().replace(/\s+/g," ").toLowerCase();
          const wanted=key(name);
          let matches=meetingActions.filter(meeting=>key(meeting.title)===wanted);
          if (!matches.length && /[.!?]$/.test(wanted)) {
            matches=meetingActions.filter(meeting=>key(meeting.title)===wanted.slice(0,-1));
          }
          if (matches.length===1) matches[0].select();
          else addNote(matches.length ? "More than one reviewed meeting has that name. Choose its number." :
            "No current reviewed meeting has that name. Choose from the current course calendar review.");
        },
        reviewDate(date) {
          if (outcomeOnly) return;
          retireDateRevision();
          const phrase=date.trim().replace(/[.!?]+$/,"");
          const weekday=professorRelativeDate(phrase);
          if (weekday?.[1] && weekday[0].length===phrase.length) {
            if (!professorRelativeCourseDates(weekday,syllabus.course_time_zone).length) {
              dateResult.textContent="The course time zone is unavailable. Enter the course date as YYYY-MM-DD.";
              return;
            }
            day.value="";
            dateResult.textContent="Choose one of the displayed course dates to request calendar review.";
            suggestDates(weekday);
            return;
          }
          const relative=/^(today|tomorrow)$/i.exec(phrase);
          if (relative) {
            const [resolved]=professorRelativeCourseDates([null,null,relative[1]],syllabus.course_time_zone);
            if (!resolved) {
              dateResult.textContent = "The course time zone is unavailable. Enter the course date as YYYY-MM-DD.";
              return;
            }
            date=resolved;
          } else date=phrase;
          suggestDates();
          const parsed = new Date(date + "T12:00:00Z");
          if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || !Number.isFinite(parsed.getTime()) ||
              parsed.toISOString().slice(0, 10) !== date) {
            dateResult.textContent = "Enter the course date as YYYY-MM-DD.";
            return;
          }
          day.value = date;
          return reviewDate();
        },
        edit(part, text) {
          if (outcomeOnly) { addNote("The exact wording is locked for this outcome check."); return; }
          if (part === "subject") subjectField.value = text;
          else {
            field.value = text;
            reviseMessage();
          }
          addNote("Draft " + part + " updated. Review the current message when ready.");
        },
        apply(text) {
          if (outcomeOnly) return;
          if (field.value.trim()) {
            addNote("Your current email draft was kept. Edit its message directly to replace the wording.");
            return;
          }
          if (!subjectField.value.trim()) subjectField.value = "Class message";
          field.value = text;
          reviseMessage();
          addNote("I put your wording in the local email draft. Review the subject and message when you’re ready. Nothing was sent.");
          field.focus?.();
        },
        copyAuthoredWording() {
          return outcomeOnly ? null : copyProfessorWording(subjectField.value,field.value,{partial:true});
        },
        offerWordingRecovery(nextTicket) {
          recover(question,nextTicket,subjectField.value,field.value,{outcomeOnly,outcomeRecipient:teacher.address,partial:!outcomeOnly});
        },
        setAside() {
          if (outcomeOnly) return;
          if (ticket!==chatTicket || chatBusy || pendingProfessorWording!==draftView) return;
          if (setAsideProfessorWording) {
            addNote("Resume or discard the wording already set aside before setting another draft aside.");
            return;
          }
          const wording=draftView.copyAuthoredWording();
          if (!wording) {
            addNote("Enter a valid subject or message before setting the draft wording aside.");
            return;
          }
          retireProfessorWording();
          subjectField.value=field.value="";
          question.remove();
          offerSetAsideProfessorWording(wording,smsOrigin);
        },
        async refreshInstructor() {
          if (ticket!==chatTicket || chatBusy || pendingProfessorWording!==draftView) return;
          if (lookup?.setupChanged?.()) { await retireStaleDraft(); return; }
          if (outcomeOnly) {
            addNote("This saved Gmail outcome check uses the original recipient.");
            return;
          }
          if (smsOrigin) {
            const confirmed = await confirmSMS();
            if (lookup?.setupChanged?.()) { await retireStaleDraft(); return; }
            if (!confirmed || pendingProfessorWording !== draftView) return;
          }
          const subject=subjectField.value, body=field.value;
          draftView.retire();
          pendingProfessorWording=null;
          retireProfessorLookup();
          const nextTicket=++chatTicket;
          const refreshedLookup={ticket:nextTicket,controls:new Set(),course:[],instructor:[],assignment:[],smsOrigin,
            setupChanged:lookup?.setupChanged};
          pendingProfessorLookup=refreshedLookup;
          const currentRefresh=()=>nextTicket===chatTicket && pendingProfessorLookup===refreshedLookup;
          const staleRefresh = () => currentRefresh() && refreshedLookup.setupChanged?.();
          const retireStaleRefresh = async () => {
            if (!staleRefresh()) return false;
            retireProfessorLookup();
            if (smsOrigin?.messagesOrigin) {
              await releaseCanceledMessagesProfessorReview(smsOrigin.messagesOrigin);
            } else {
              addNote("Account setup changed. Choose the course and instructor again before reviewing your wording.");
              recover(question,nextTicket,subject,body,{partial:true});
            }
            return true;
          };
          refreshedLookup.releaseStaleLookup = retireStaleRefresh;
          chatBusy=true;
          updateCompanionControls();
          let missingScope = false;
          try {
            const refreshed=await bridge.postMessage({refresh_professor_ticket:syllabus.draft_ticket});
            if (!currentRefresh()) return;
            if (staleRefresh()) { await retireStaleRefresh(); return; }
            if (smsOrigin) {
              const confirmed = await confirmProfessorSMSOrigin(smsOrigin, () => currentRefresh() && !staleRefresh());
              if (staleRefresh()) { await retireStaleRefresh(); return; }
              if (!confirmed || !currentRefresh()) return;
            }
            missingScope = refreshed?.status === "canvas-instructor-scope-missing";
            if (validProfessorSyllabus(refreshed, syllabus.origin, syllabus.course_id) &&
                /^[a-f0-9]{32}$/.test(refreshed.draft_ticket || "") && refreshed.draft_ticket!==syllabus.draft_ticket &&
                Array.isArray(refreshed.teachers) && refreshed.teachers.some(row=>typeof row?.address==="string" && row.address)) {
              const previousAppears=refreshed.teachers.some(row=>row?.address===teacher.address &&
                row.name===teacher.name && row.section_id===teacher.section_id);
              addNote((previousAppears ? "Your previous instructor record appears in the refreshed results. " :
                "Your previous instructor record did not appear in the refreshed results. Canvas results may be incomplete. ") +
                "Choose an instructor from the refreshed Canvas records. Recheck any class date carried in the wording.");
              showProfessorSyllabus(refreshed,bridge,nextTicket,{wording:body,draftOnly:draftMode,topic:subject,refreshWording:{subject,body}});
              return;
            }
          } catch {
            if (!currentRefresh()) return;
            if (staleRefresh()) { await retireStaleRefresh(); return; }
          } finally {
            if (nextTicket===chatTicket) {chatBusy=false;updateCompanionControls();}
          }
          retireProfessorLookup();
          addNote(missingScope ?
            "This Canvas connection does not include permission to read instructor records. Your unsent wording is still shown." :
            "A fresh Canvas recipient was unavailable. Your unsent wording is still shown.");
          recover(question,nextTicket,subject,body,{partial:true,smsOrigin});
        },
        async chooseCourse() {
          if (ticket!==chatTicket || chatBusy || pendingProfessorWording!==draftView) return;
          if (lookup?.setupChanged?.()) { await retireStaleDraft(); return; }
          const subject=subjectField.value, body=field.value;
          retireProfessorWording();
          subjectField.value=field.value="";
          question.remove();
          addNote("Choose the new course and instructor. I’ll carry your subject and message. Recheck any class date for the new course.");
          askProfessorCourse(body,draftMode,subject,smsOrigin);
        },
        async discard() {
          subjectField.value = field.value = "";
          const canceled = retireProfessorWording();
          if (smsOrigin?.messagesOrigin)
            await releaseCanceledMessagesProfessorReview(smsOrigin.messagesOrigin, canceled, outcomeOnly);
          else addNote(outcomeOnly ? "Outcome check closed. No new message was sent." : "Draft canceled. Nothing was sent.");
        },
        retire(clearStatus = true) {
          review.disabled = checkDate.disabled = subjectField.disabled = field.disabled = day.disabled =
            discard.disabled = alternate.disabled = alternateWithWording.disabled = changeCourse.disabled = setAside.disabled = refreshInstructor.disabled = true;
          if (browserFallback) browserFallback.disabled = true;
          if (assignmentDeadlineControl) assignmentDeadlineControl.disabled = true;
          if (gmailSenderControl) gmailSenderControl.disabled = true;
          signoff?.retire();
          appliedDate = null;
          retireDateRevision();
          day.value = "";
          suggestionVersion++;
          for (const choice of Array.from(dateChoices.children).slice(1)) choice.disabled = true;
          if (clearStatus) dateResult.textContent = "This draft is no longer active.";
        },
      };
      const onCurrentDraft = action => async (...args) => {
        if (lookup?.setupChanged?.()) { await retireStaleDraft(); return; }
        try { return await action(...args); }
        finally { if (lookup?.setupChanged?.()) await retireStaleDraft(); }
      };
      const signoff = outcomeOnly ? null : offerProfessorSignoff(question, field,
        () => ticket === chatTicket && pendingProfessorWording === draftView && !review.disabled && !lookup?.setupChanged?.(),
        value => {
          if (appliedDate?.body === field.value) appliedDate = {...appliedDate, body:value};
          field.value = value;
        }, smsOrigin, onCurrentDraft);
      pendingProfessorWording = draftView;
      if (pendingReviewPanel.open) renderPendingChatReviewPanel();
      discard.addEventListener("click", () => {
        if (ticket !== chatTicket || chatBusy || pendingProfessorWording !== draftView) return;
        return draftView.discard();
      });
      draftView.chooseAnother = async (carry=false) => {
        if (ticket !== chatTicket || chatBusy || pendingProfessorWording !== draftView) return;
        if (lookup?.setupChanged?.()) { await retireStaleDraft(); return; }
        if (buttons.length < 2) { addNote("Canvas returned one instructor with an address for this course."); return; }
        pendingProfessorWording = null;
        draftSeed=carry || outcomeOnly ? {subject:subjectField.value,body:field.value} : null;
        draftView.retire();
        subjectField.value = field.value = "";
        question.remove();
        for (const button of buttons) button.disabled = false;
        addNote(carry ?
          "Choose the intended instructor from the Canvas records. I’ll keep your subject and message. Check any class date again for the chosen instructor. Nothing was sent." :
          "Choose the intended instructor from the Canvas records. Nothing was sent.");
      };
      alternate.addEventListener("click",()=>draftView.chooseAnother());
      alternateWithWording.addEventListener("click",()=>draftView.chooseAnother(true));
      changeCourse.addEventListener("click",()=>draftView.chooseCourse());
      setAside.addEventListener("click",()=>draftView.setAside());
      const reviewHint = document.createElement("p");
      reviewHint.textContent = "You can type or dictate ‘Review my professor draft’. To edit in chat, start with ‘Professor draft subject:’ or ‘Professor draft body:’. To refresh the recipient choices, say or type ‘Refresh Canvas instructor records’.";
      const dateHint = document.createElement("p");
      dateHint.textContent = "In chat, submit ‘Check professor course date’ followed by a date, ‘today’, ‘tomorrow’ or a phrase like ‘next Wednesday’. After reviewing the matching meeting, submit ‘Use reviewed professor course date’ to add the date.";
      const signoffHint = document.createElement("p");
      signoffHint.textContent = "Type or dictate ‘Review saved professor email sign-off’. Use ‘Review competing sign-offs’ if more than one matches. For a single match, use ‘Add reviewed professor email sign-off’ or ‘Replace reviewed professor email sign-off:’ followed by the new wording.";
      if (outcomeOnly) {
        reviewHint.textContent = "You can also submit ‘Review my professor draft’ to open the protected outcome check.";
        question.append(reviewHint, discard);
      } else {
        question.append(reviewHint, dateHint, signoffHint);
        question.append(dateChoices, day, checkDate, dateResult, meetingChoices, useDate, discard);
      }
      if (buttons.length > 1) {
        if (!outcomeOnly) question.append(alternate);
        question.append(alternateWithWording);
      }
      question.append(changeCourse);
      if (!outcomeOnly) {
        refreshInstructor.addEventListener("click",()=>draftView.refreshInstructor());
        question.append(refreshInstructor,setAside);
      }
      if (canSetUpGmail && !draftOnly && !outcomeOnly) {
        const checkSender = gmailSenderControl = document.createElement("button");
        checkSender.type = "button";
        checkSender.textContent = "Check Gmail sending address";
        const senderStatus = document.createElement("p");
        senderStatus.setAttribute("role", "status");
        const current = () => ticket === chatTicket && pendingProfessorWording === draftView && !review.disabled;
        localSourceAction(checkSender, async () => {
          senderStatus.textContent = "";
          if (lookup?.setupChanged?.()) { await retireStaleDraft(); return; }
          if (smsOrigin) {
            const confirmed = await confirmSMS();
            if (lookup?.setupChanged?.()) { await retireStaleDraft(); return; }
            if (!confirmed) return;
          }
          if (!current()) return;
          const fresh = () => current() && !lookup?.setupChanged?.();
          await connectCanvasFromChat(bridge, "status", async message => {
            if (!fresh() || (smsOrigin && !await confirmProfessorSMSOrigin(smsOrigin, fresh)) || !fresh()) return;
            senderStatus.textContent = message + " The exact email review will show the sending address again.";
          });
          if (lookup?.setupChanged?.()) await retireStaleDraft();
        }, current);
        question.append(checkSender,senderStatus);
      }
      const deadline = lookup?.deadlineReview;
      if (!outcomeOnly && deadline) {
        const details = document.createElement("p");
        details.textContent = "Canvas reported the assignment deadline as " + deadline.due + ".";
        const useDeadline = assignmentDeadlineControl = document.createElement("button");
        useDeadline.type = "button";
        useDeadline.textContent = "Add reviewed assignment deadline";
        const currentDeadline = () => currentLookup() && pendingProfessorWording === draftView && !review.disabled;
        draftView.addAssignmentDeadline = async () => {
          if (!currentDeadline() || chatBusy) return;
          if (lookup?.setupChanged?.()) { await retireStaleDraft(); return; }
          const age = Date.now() - deadline.observed;
          if (age < 0 || age > 5 * 60 * 1000) {
            addNote("Read the assignment planning details again before adding the deadline.");
            return;
          }
          const line = "Canvas lists the assignment deadline as " + deadline.due + ".";
          const body = field.value;
          if (body.split("\n").includes(line)) return;
          const updated = body ? body + "\n\n" + line : line;
          const size = utf8Size(updated);
          if (size === null || size > 512) {
            addNote("The deadline does not fit in the current draft. Shorten the wording and try again.");
            return;
          }
          field.value = updated;
          reviseMessage();
        };
        localSourceAction(useDeadline, draftView.addAssignmentDeadline, currentDeadline);
        question.append(details,useDeadline);
      }
      question.append(subjectField,field,review);
    };
    choose.addEventListener("click",pick);
    buttons.push(choose);
    list ||= professorChoiceList(item,"instructor");
    const row = addProfessorChoice(list,choose,pick,"instructor",ticket,{name:teacher.name,sectionId:teacher.section_id});
    if (row) {
      const sourceEvidence = document.createElement("p");
      sourceEvidence.id = "canvas-instructor-evidence-" + ticket + "-" + index;
      sourceEvidence.textContent = recipientEvidence.description;
      choose.setAttribute("aria-describedby",sourceEvidence.id);
      row.append(sourceEvidence);
    }
  }
  if (outcomeOnly && !buttons.length) {
    offerProfessorCourseRetry(item,ticket,wording,draftMode,topic);
  }
}

const professorCourseCode = "[A-Za-z]{2,8}[ -]?[0-9]{3,5}";
const professorCourseWord = String.raw`\p{L}[\p{L}\p{M}]{1,23}`;
const professorCoursePattern = "(?:" + professorCourseCode + "|" + professorCourseWord + "(?: " + professorCourseWord + "){0,3}?)";
const professorCourseCluePattern = new RegExp("^(?:" + professorCoursePattern + ")$","u");

function professorCourseClue(value) {
  const clue=value.trim().normalize("NFC");
  const size=utf8Size(clue);
  if (size===null || size>48 || !professorCourseCluePattern.test(clue)) return null;
  return /^[\x00-\x7f]+$/.test(clue) ? clue.toUpperCase() : clue;
}

function stripProfessorRequestAddress(text) {
  return text.trim().replace(/^hey vance(?:,\s*|\s+)/i, "")
    .replace(/^(?:(?:could|can|would|will) you(?: please)?|please)\s+/i, "");
}

function professorEmailIntent(text) {
  const course = professorCoursePattern;
  const person = "(?:professor|instructor)";
  const addressed = "(?:email|send (?:an )?email to|(?:draft|write) (?:an )?email (?:to|for))";
  const ending = String.raw`(?:(?:\s*:\s*|\s+(?:that|saying)\s+|(?:\s*,\s*|\s+)and\s+(?:tell them|let them know)(?:\s+that)?\s+)(?<wording>[\s\S]+)|\s+(?:about\s+|for\s+(?=(?:an?|the)\s+))(?<topic>[\s\S]+))?[.!?]?$`;
  const prefixed = new RegExp(
    `^(?:${addressed} my (?:(?<addressedCourse>${course}) )?${person}|(?:send|draft|write) my (?:(?<directCourse>${course}) )?${person} (?:an )?email)` + ending, "iu");
  const followed = new RegExp(
    `^(?:${addressed} my ${person}|(?:send|draft|write) my ${person} (?:an )?email)` +
    ` (?:in|for|from) (?:(?<courseCode>${professorCourseCode})|(?:my |the )?(?<className>${course}) class|(?:my |the )?course (?<courseName>${course}))` + ending, "iu");
  let request = stripProfessorRequestAddress(text);
  const assistance=/^help me\s+/i.exec(request);
  const personal=/^i (?:need|want|would like) to\s+/i.exec(request);
  const introduction=assistance || personal;
  if (introduction) request=request.slice(introduction[0].length);
  const informal = new RegExp(
    `^(?:tell my (?:(?<tellCourse>${course}) )?${person}|let my (?:(?<notifyCourse>${course}) )?${person} know)` +
    String.raw`(?:\s*:\s*|\s+that\s+)(?<wording>[\s\S]+)$`, "iu").exec(request);
  let match = followed.exec(request) || prefixed.exec(request) || informal;
  let supplied = null;
  if (!match) {
    const suffix = /[ \t]+with[ \t]+(?:subject|message)\b/i.exec(request);
    if (!suffix) return null;
    const head = request.slice(0,suffix.index);
    match = followed.exec(head) || prefixed.exec(head);
    if (!match || match.groups.wording || match.groups.topic) return null;
    const fields = /^[ \t]+with[ \t]+subject[ \t]+(?:"([^"]*)"|“([^”]*)”)[ \t]+and[ \t]+message[ \t]+(?:"([^"]*)"|“([^”]*)”)[.!?]?$/iu.exec(request.slice(suffix.index));
    supplied = fields && copyProfessorWording(fields[1] ?? fields[2],fields[3] ?? fields[4]);
    if (!supplied) return {invalidWording:true};
  }
  const {addressedCourse, directCourse, courseCode, className, courseName, tellCourse, notifyCourse} = match.groups;
  const namedClass = className && !/^(?:my|the)$/i.test(className) ? className : "";
  const candidate = addressedCourse || directCourse || courseCode || namedClass || courseName || tellCourse || notifyCourse || "";
  const clue=candidate ? professorCourseClue(candidate) : "";
  if (clue===null) return null;
  const wording = match.groups.wording?.trim() || "";
  if (wording && !copyProfessorWording("Class message",wording)) return {invalidWording:true};
  const intent = {clue, wording:supplied?.body ?? wording};
  if (match===informal || ((assistance || personal) && !/^send /i.test(request)) ||
      /^(?:draft|write) /i.test(request)) intent.draftOnly = true;
  const topic = supplied?.subject ?? (match.groups.topic?.trim() || "");
  const topicSize = utf8Size(topic);
  if (topicSize && topicSize <= 120 && !/[\r\n\x00-\x1f\x7f]/.test(topic)) intent.topic = topic;
  return intent;
}

function offerProfessorBrowserFallback(item, ticket, {topic, wording} = {}) {
  const scope = document.createElement("p");
  scope.textContent = "If you already have a syllabus or directory open, select the relevant lines in your browser. " +
    "You can review that exact text and separately decide whether to use it for a local draft. " +
    "The address stays unverified. Reviewing or using selected text does not send email.";
  const choose = document.createElement("button");
  choose.type = "button";
  choose.textContent = "Review selected browser text instead";
  const lookup = pendingProfessorLookup;
  const smsOrigin = lookup?.ticket === ticket ? lookup.smsOrigin : null;
  const current = () => !item.hidden && ticket === chatTicket &&
    (!smsOrigin || pendingProfessorLookup === lookup);
  localSourceAction(choose, async () => {
    if (lookup?.setupChanged?.()) { await lookup.releaseStaleLookup(); return; }
    if (smsOrigin) {
      const confirmed = await confirmProfessorOriginContinuation(smsOrigin, current, ticket);
      if (lookup?.setupChanged?.()) { await lookup.releaseStaleLookup(); return; }
      if (!confirmed) return;
    }
    if (!current()) return;
    choose.disabled = true;
    const draft = pendingProfessorWording?.ticket === ticket ? pendingProfessorWording : null;
    if (!smsOrigin && !setAsideProfessorWording) {
      const kept = draft ? draft.copyAuthoredWording() : copyProfessorWording(topic ?? "",wording ?? "",{partial:true});
      if (kept) offerSetAsideProfessorWording(kept);
    }
    if (draft) {
      draft.retire();
      pendingProfessorWording = null;
    }
    if (pendingProfessorLookup?.ticket === ticket) {
      retireProfessorLookup();
      cancelCanvasAssignment();
    }
    await reviewBrowserSelection({forProfessor:true, recheckConsent:!smsOrigin});
  }, current);
  rememberProfessorControl(ticket,choose);
  item.append(scope,choose);
  return choose;
}

function offerProfessorCourseRetry(item, ticket, wording, draftOnly, topic) {
  if (draftOnly?.type === "outcome") {
    addNote("Canvas could not confirm the original recipient from these records. Check Sent for the exact email, or try another course to recheck the original recipient.");
  }
  const retry = document.createElement("button");
  retry.type = "button";
  retry.textContent = "Try another course";
  const lookup = pendingProfessorLookup;
  const current = () => ticket === chatTicket && pendingProfessorLookup === lookup;
  localSourceAction(retry, async () => {
    const {smsOrigin, instructorOnly} = lookup;
    if (lookup?.setupChanged?.()) { await lookup.releaseStaleLookup(); return; }
    if (smsOrigin) {
      const confirmed = await confirmProfessorOriginContinuation(smsOrigin, current, ticket);
      if (lookup?.setupChanged?.()) { await lookup.releaseStaleLookup(); return; }
      if (!confirmed) return;
    }
    if (!current()) return;
    retireProfessorWording();
    if (instructorOnly) return startCanvasInstructorLookup(null, {needsCourse:true}, smsOrigin);
    askProfessorCourse(wording,draftOnly,topic,smsOrigin);
  }, () => lookup?.ticket === ticket && current());
  rememberProfessorControl(ticket,retry);
  item.append(retry);
}

function askProfessorCourse(wording,draftOnly,topic,smsOrigin=null) {
  pendingProfessorCourse = {ticket:chatTicket,wording,draftOnly,topic,smsOrigin,setupGeneration:accountSetupGeneration};
  addNote("Which course? Reply with ‘Course:’ and its name or code." +
    (topic && wording ? " I’ll keep your subject and message." : topic ? " I’ll keep your subject." :
      wording ? " I’ll keep your wording." : "") +
    " No new read or send has been requested.");
}

function retireProfessorDraftRecovery() {
  if (pendingProfessorRecovery) {
    for (const button of pendingProfessorRecovery.buttons) button.disabled=true;
  }
  pendingProfessorRecovery=null;
}

function copyProfessorWording(subject,body,{partial=false}={}) {
  const valid=(value,max,allowLines=false)=>{
    const length=utf8Size(value);
    const checked=allowLines ? value.replace(/[\n\t]/g,"") : value;
    return (partial || value) && length!==null && length<=max && !/[\p{Cc}\p{Cf}\u2028\u2029]/u.test(checked);
  };
  subject=subject.trim();
  body=body.trim();
  return (subject || body) && valid(subject,120) && valid(body,512,true) ? {subject,body} : null;
}

function retireSetAsideProfessorWording() {
  setAsideProfessorWording?.card.remove();
  setAsideProfessorWording=null;
}

function offerSetAsideProfessorWording(wording,smsOrigin=null) {
  const card=addEntry("chat-assistant","Professor draft set aside",
    "Your subject and message are available until you clear this chat. Resume them as a fresh local draft.",
    (wording.subject ? "Subject: "+wording.subject+" · " : "")+"Choose the course and instructor again");
  const resume=document.createElement("button"), discard=document.createElement("button");
  resume.type=discard.type="button";
  resume.textContent="Resume set-aside professor wording";
  discard.textContent="Discard set-aside professor wording";
  const slot={card,run,smsOrigin};
  setAsideProfessorWording=slot;
  async function run(action) {
    if (setAsideProfessorWording!==slot) return;
    const course = pendingProfessorCourse;
    const lookup = pendingProfessorLookup;
    const expiredPrompt = staleLocalInstructorPrompt(course);
    const expiredLookup = staleLocalInstructorLookup(lookup);
    if (action==="resume" && (pendingProfessorWording?.ticket===chatTicket ||
        (course?.ticket === chatTicket && !expiredPrompt) ||
        (lookup?.ticket === chatTicket && !expiredLookup && !lookup.assignmentLookup &&
          !lookup.navigationOnly))) {
      addNote("Finish or cancel the current professor draft before resuming set-aside wording.");
      return;
    }
    if (action==="resume" && smsOrigin) {
      const ticket=chatTicket;
      const current=()=>ticket===chatTicket && setAsideProfessorWording===slot;
      const generation=accountSetupGeneration;
      const fresh=()=>current() && (!smsOrigin.messagesOrigin || generation===accountSetupGeneration);
      const setupChanged=()=>current() && !fresh();
      const noteSetupChanged=()=>addNote("Check the Apple Messages request again after changing account setup.");
      chatBusy=true;
      updateCompanionControls();
      try {
        const matched=await matchesCurrentProfessorOrigin(smsOrigin, fresh);
        if (setupChanged()) { noteSetupChanged(); return; }
        if (!fresh()) return;
        if (!matched) {
          retireSetAsideProfessorWording();
          addNote(smsOrigin?.messagesOrigin ? "This Apple Messages request is no longer available for the professor email." : "This SMS is no longer available for the professor email.");
          return;
        }
      } catch {
        if (setupChanged()) noteSetupChanged();
        else if (fresh()) addNote(smsOrigin?.messagesOrigin ? "The Apple Messages request could not be checked. Try again." : "The SMS could not be checked. Try again.");
        return;
      } finally {
        if (ticket===chatTicket) {chatBusy=false;updateCompanionControls();}
      }
    }
    retireSetAsideProfessorWording();
    if (action==="resume") {
      if (expiredPrompt || expiredLookup) retireProfessorWording();
      askProfessorCourse(wording.body,true,wording.subject,smsOrigin);
    } else if (smsOrigin?.messagesOrigin) await releaseCanceledMessagesProfessorReview(smsOrigin.messagesOrigin);
    else addNote("Set-aside professor wording discarded.");
  }
  localSourceAction(resume,()=>run("resume"),()=>setAsideProfessorWording===slot);
  localSourceAction(discard,()=>run("discard"),()=>setAsideProfessorWording===slot);
  card.append(resume,discard);
}

function offerProfessorDraftRecovery(item,ticket,subject,body,{keptInChat=false,outcomeOnly=false,outcomeRecipient=null,partial=false,gmailSetupBridge=null,workspaceSetup=false,smsOrigin=null}={}) {
  // The prior recipient, source claims, date evidence and send authority are retired.
  const wording=copyProfessorWording(subject,body,{partial:partial && !outcomeOnly});
  if (!wording || (outcomeOnly && !outcomeRecipient)) return;
  ({subject,body}=wording);
  retireProfessorDraftRecovery();
  const reuse=document.createElement("button");
  reuse.type="button";
  reuse.textContent=outcomeOnly ? "Recheck saved Gmail outcome" : "Reuse wording in a new local draft";
  const canPrepareGmail = !outcomeOnly && canReviewProfessorSend && (keptInChat || Boolean(gmailSetupBridge));
  const current=()=>ticket===chatTicket && pendingProfessorRecovery===recovery;
  const run=async (draftOnly=true)=>{
    if (!current() || chatBusy || (!draftOnly && !canPrepareGmail)) return;
    const course = pendingProfessorCourse;
    const expiredInstructorPrompt = staleLocalInstructorPrompt(course);
    if (pendingProfessorWording?.ticket===ticket || (course?.ticket===ticket && !expiredInstructorPrompt) ||
        pendingProfessorLookup?.ticket===ticket) {
      addNote("Finish or cancel the current professor draft before reusing older wording.");
      return;
    }
    if (smsOrigin && !await confirmProfessorOriginContinuation(smsOrigin, current, ticket)) return;
    if (!current()) return;
    retireProfessorDraftRecovery();
    addNote(outcomeOnly
      ? "I’ll carry the exact subject and message. Choose the course and reselect the original recipient for the outcome check."
      : "I’ll carry only the subject and message. Choose the course and instructor again and verify any class date in the wording.");
    const mode = outcomeOnly ? Object.freeze({type:"outcome", recipient:outcomeRecipient}) : draftOnly;
    askProfessorCourse(body,mode,subject,smsOrigin);
  };
  const recovery={ticket,buttons:[reuse],canPrepareGmail,outcomeOnly,run,smsOrigin};
  pendingProfessorRecovery=recovery;
  trackSMSReceiptEntry(item, smsOrigin);
  localSourceAction(reuse,()=>run(),current);
  const hint=document.createElement("p");
  hint.textContent=outcomeOnly ? "You can also submit ‘Recheck saved Gmail outcome’ in this chat."
    : "You can also submit ‘Recover unsent professor wording’ in this chat.";
  item.append(reuse,hint);
  if (gmailSetupBridge) {
    const setup = document.createElement("button");
    setup.type = "button";
    setup.textContent = "Open Gmail sending setup";
    recovery.buttons.push(setup);
    localSourceAction(setup, async () => {
      if (smsOrigin && !await confirmProfessorOriginContinuation(smsOrigin, current, ticket)) return;
      if (current() && !chatBusy) await connectCanvasFromChat(gmailSetupBridge, "connect", addNote, smsOrigin);
    }, current);
    item.append(setup);
  }
  if (workspaceSetup) {
    const generation = accountSetupGeneration;
    recovery.buttons.push(appendWorkspaceSetupButton(item, () => current() && generation === accountSetupGeneration));
  }
  if (canPrepareGmail) {
    const prepare=document.createElement("button");
    prepare.type="button";
    prepare.textContent="Prepare this wording for Gmail review";
    recovery.buttons.push(prepare);
    localSourceAction(prepare,()=>run(false),current);
    const gmailHint=document.createElement("p");
    gmailHint.textContent = gmailSetupBridge
      ? "After connecting Gmail, choose the recipient again and review the exact email before sending."
      : "You can also submit ‘Prepare kept professor wording for Gmail review’. You’ll choose the recipient again and review the exact email before sending.";
    item.append(prepare,gmailHint);
  }
}

function validCanvasHex(value, length) {
  return typeof value === "string" && value.length === length && !/[^a-f0-9]/.test(value);
}

function validCanvasText(value, limit) {
  const bytes = typeof value === "string" ? utf8Size(value) : null;
  return bytes !== null && bytes <= limit;
}

function validCanvasContact(value) {
  return typeof value === "string" && value.length <= 254 &&
    !/[^!-~]/.test(value) && /^[^@]+@[^@]+\.[^@]+$/.test(value);
}

function validProfessorSyllabus(syllabus, origin, course) {
  const identifier = value => typeof value === "string" && value.length <= 19 && /^[1-9]/.test(value) && !/[^0-9]/.test(value);
  if (syllabus?.profile !== "canvas-discover-syllabus-v1" || syllabus.origin !== origin ||
      syllabus.course_id !== course || !validCanvasHex(syllabus.resource_sha256, 64) ||
      (syllabus.omitted_contacts !== undefined &&
        (!Number.isSafeInteger(syllabus.omitted_contacts) || syllabus.omitted_contacts < 0)) ||
      !Array.isArray(syllabus.contacts) || syllabus.contacts.length > 16 ||
      syllabus.contacts.some(row => !localPlanKeys(row, ["address", "line", "excerpt"]) ||
        !validCanvasContact(row.address) || !Number.isInteger(row.line) || row.line < 1 || row.line > 16384 ||
        (row.excerpt !== null && (!validCanvasText(row.excerpt, 256) || !row.excerpt.includes(row.address))))) return false;
  if (syllabus.teachers !== undefined || syllabus.student_sections !== undefined) {
    if (!Array.isArray(syllabus.teachers) || syllabus.teachers.length > 16 ||
        !Array.isArray(syllabus.student_sections) || syllabus.student_sections.length > 128 ||
        !syllabus.student_sections.every(identifier) ||
        syllabus.teachers.some(row => !localPlanKeys(row, ["name", "section_id", "address"]) ||
          !validCanvasText(row.name, 256) || !(row.section_id === null || identifier(row.section_id)) ||
          !(row.address === null || validCanvasContact(row.address)))) return false;
  }
  if (syllabus.syllabus_unavailable !== undefined &&
      (syllabus.syllabus_unavailable !== true || syllabus.contacts.length || syllabus.omitted_contacts !== 0)) return false;
  if (syllabus.file_references !== undefined &&
      (!Array.isArray(syllabus.file_references) || syllabus.file_references.length > 8 ||
        !syllabus.file_references.every(identifier) ||
        new Set(syllabus.file_references).size !== syllabus.file_references.length)) return false;
  return (syllabus.draft_ticket === undefined || validCanvasHex(syllabus.draft_ticket, 32)) &&
    (syllabus.file_ticket === undefined || validCanvasHex(syllabus.file_ticket, 32));
}

function validCanvasPDFContacts(view, syllabus, file) {
  const fields = ["profile", "origin", "course_id", "file_id", "metadata_sha256", "content_sha256",
    "contacts", "omitted_contacts", "has_text_gaps", "recipient_verified"];
  if (view?.roster_matches !== undefined) fields.push("roster_matches");
  return localPlanKeys(view, fields) && view.profile === "canvas-pdf-contact-candidates-v1" &&
    view.origin === syllabus.origin && view.course_id === syllabus.course_id && view.file_id === file &&
    view.recipient_verified === false && validCanvasHex(view.metadata_sha256, 64) &&
    validCanvasHex(view.content_sha256, 64) && typeof view.has_text_gaps === "boolean" &&
    Number.isSafeInteger(view.omitted_contacts) && view.omitted_contacts >= 0 && view.omitted_contacts <= 32768 &&
    Array.isArray(view.contacts) && view.contacts.length <= 16 &&
    view.contacts.every(row => localPlanKeys(row, ["address", "page", "line"]) && validCanvasContact(row.address) &&
      Number.isInteger(row.page) && row.page >= 1 && row.page <= 20 &&
      Number.isInteger(row.line) && row.line >= 1 && row.line <= 16385);
}

function showProfessorSyllabus(syllabus, bridge, ticket, {wording, draftOnly, topic, refreshWording}) {
  const lookup = pendingProfessorLookup;
  const smsOrigin = lookup?.ticket === ticket ? lookup.smsOrigin : null;
  const addSourceEntry = (title, body, scope) => {
    const entry = addEntry("chat-assistant", title, body, scope);
    trackSMSReceiptEntry(entry, smsOrigin);
    return entry;
  };
  const lines = syllabus.contacts.map(contact => {
    const label = contact.address + " · syllabus line " + contact.line;
    return contact.excerpt ? label + "\n" + contact.excerpt : label;
  });
  if (syllabus.omitted_contacts) lines.push("Some addresses were omitted.");
  if (syllabus.syllabus_unavailable === true) {
    addSourceEntry("Syllabus unavailable",
      "Canvas supplied no syllabus text. You can review the approved teacher records below.",
      "Canvas course " + syllabus.course_id + " · Course response SHA-256 " + syllabus.resource_sha256);
  } else {
    addSourceEntry("Syllabus addresses", lines.join("\n") || "No address was found.",
      "Confirm the instructor before drafting. Canvas course " + syllabus.course_id +
      " · /syllabus_body · SHA-256 " + syllabus.resource_sha256);
  }
  const currentFiles = () => ticket === chatTicket && pendingProfessorLookup === lookup;
  const staleFiles = () => currentFiles() && lookup?.setupChanged?.();
  const freshFiles = () => currentFiles() && !staleFiles();
  let reviewedPDF = null;
  if (draftOnly?.type !== "outcome" && /^[a-f0-9]{32}$/.test(syllabus.file_ticket || "") &&
      Array.isArray(syllabus.file_references) && syllabus.file_references.length <= 8) {
    const files = addSourceEntry("Syllabus file references",
      syllabus.pdf_review_available === true ? "Review file details before separately approving a local PDF read." :
        "Review a linked file's details. Reading file contents is not available yet.", "Links come from the reviewed syllabus.");
    const fileButtons = [];
    for (const identity of syllabus.file_references) {
      if (typeof identity !== "string" || !/^[1-9][0-9]{0,18}$/.test(identity)) continue;
      const fileButton = document.createElement("button");
      fileButton.type = "button";
      fileButton.textContent = "Review file " + identity;
      fileButton.addEventListener("click", async () => {
        if (!currentFiles() || chatBusy || fileButton.disabled) return;
        if (staleFiles()) { await lookup.releaseStaleLookup(); return; }
        chatBusy = true;
        updateCompanionControls();
        try {
          if (smsOrigin) {
            const confirmed = await confirmProfessorSMSOrigin(smsOrigin, freshFiles);
            if (staleFiles()) { await lookup.releaseStaleLookup(); return; }
            if (!confirmed || !freshFiles()) return;
          }
          for (const choice of fileButtons) choice.disabled = true;
          reviewedPDF = null;
          if (pendingProfessorWording?.ticket === ticket) pendingProfessorWording.refreshRecipientEvidence();
          const details = await bridge.postMessage({file_ticket:syllabus.file_ticket, file_id:identity});
          if (!currentFiles()) return;
          if (staleFiles()) { await lookup.releaseStaleLookup(); return; }
          if (smsOrigin) {
            const confirmed = await confirmProfessorSMSOrigin(smsOrigin, freshFiles);
            if (staleFiles()) { await lookup.releaseStaleLookup(); return; }
            if (!confirmed || !freshFiles()) return;
          }
          if (syllabus.pdf_review_available === true && validCanvasPDFContacts(details, syllabus, identity)) {
            const matches = Array.isArray(details.roster_matches) && details.roster_matches.length <= 16 ?
              details.roster_matches : [];
            const visibleMatches = [];
            const rows = details.contacts.map(row => {
              const matched = matches.find(match => {
                const roster = Array.isArray(syllabus.teachers) && Number.isInteger(match?.teacher_index) ?
                  syllabus.teachers[match.teacher_index] : null;
                return roster && roster.address === row.address && match.address === row.address &&
                  match.section_id === roster.section_id && Array.isArray(syllabus.student_sections) &&
                  syllabus.student_sections.includes(match.section_id) && match.page === row.page && match.line === row.line;
              });
              if (matched) visibleMatches.push(matched);
              return row.address + " · page " + row.page + ", line " + row.line +
                (matched ? " · Also listed for a Canvas teacher in your returned section " + matched.section_id : "");
            });
            reviewedPDF = {file:identity, metadata:details.metadata_sha256,
              content:details.content_sha256, matches:visibleMatches};
            if (pendingProfessorWording?.ticket === ticket) pendingProfessorWording.refreshRecipientEvidence();
            const limits = details.has_text_gaps === true ? " Some pages had no extractable text." : "";
            const more = Number.isInteger(details.omitted_contacts) && details.omitted_contacts > 0 ?
              " Additional candidates were omitted." : "";
            addSourceEntry("Syllabus PDF contact candidates",
              rows.length ? rows.join("\n") : "No email address was found in the available PDF text.",
              "Candidate evidence only. Confirm the instructor before selecting a recipient." + limits + more);
            return;
          }
          if (details?.profile !== "canvas-syllabus-file-metadata-v1" || details.origin !== syllabus.origin ||
              details.course_id !== syllabus.course_id || details.file_id !== identity ||
              details.bytes_admitted !== false || details.pdf_bytes_verified !== false) {
            addNote("File details were unavailable or canceled.");
            return;
          }
          const host = details.destination?.host || "Destination unavailable";
          addSourceEntry(details.display_name,
            details.declared_mime + " · " + details.declared_size + " bytes declared · " + details.access +
              "\nDestination " + host,
            syllabus.pdf_review_available === true ? "Metadata from Canvas · No PDF content was admitted." :
              "Metadata from Canvas · Reading file contents is not available in this build.");
        } catch {
          if (staleFiles()) await lookup.releaseStaleLookup();
          else if (currentFiles()) addNote("File details were unavailable.");
        } finally {
          if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
        }
      });
      files.append(fileButton);
      fileButtons.push(fileButton);
      rememberProfessorControl(ticket,fileButton);
    }
  }
  if (Array.isArray(syllabus.teachers) && Array.isArray(syllabus.student_sections)) {
    const sections = new Set(syllabus.student_sections);
    const rows = syllabus.teachers.map(teacher => {
      const agrees = syllabus.contacts.some(contact => contact.address === teacher.address);
      return [teacher.name, teacher.section_id ? "Section " + teacher.section_id : "Section unavailable",
        teacher.address || "Address unavailable", agrees ? "Address also appears in the syllabus" : "",
        sections.has(teacher.section_id) ? "Matches a returned section of yours" : ""]
        .filter(Boolean).join(" · ");
    });
    const teachers = addSourceEntry("Canvas teacher records",
      rows.join("\n") || "No teacher record was returned.",
      "Canvas results may be incomplete. Confirm the recipient before drafting.");
    if (!/^[a-f0-9]{32}$/.test(syllabus.draft_ticket || "") ||
        !syllabus.teachers.some(teacher => typeof teacher.address === "string" && teacher.address)) {
      if (draftOnly?.type !== "outcome") {
        addNote("Canvas did not provide an instructor address that can be reviewed for Gmail. Try another course or review selected browser text for a local draft.");
        offerProfessorBrowserFallback(teachers,ticket,{wording,topic});
      }
      offerProfessorCourseRetry(teachers,ticket,wording,draftOnly,topic);
      return;
    }
    offerProfessorDraft(teachers, syllabus, bridge, ticket, wording, () => reviewedPDF, draftOnly, topic, refreshWording);
  } else {
    const next = addSourceEntry("Instructor review",
      "Canvas did not return instructor records for this review.", "");
    if (draftOnly?.type !== "outcome") offerProfessorBrowserFallback(next,ticket,{wording,topic});
    offerProfessorCourseRetry(next,ticket,wording,draftOnly,topic);
  }
}

function validCanvasAgendaWindow({start_day,end_day,zone}) {
  if (typeof zone !== "string" || zone.length > 80 ||
      !/^[A-Za-z0-9_+-]+(?:\/[A-Za-z0-9_+-]+)*$/.test(zone)) return false;
  try { new Intl.DateTimeFormat("en", {timeZone:zone}); } catch { return false; }
  const civil = day => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return NaN;
    const instant = Date.parse(day + "T00:00:00Z");
    return Number.isFinite(instant) && new Date(instant).toISOString().slice(0,10) === day ? instant : NaN;
  };
  const days = (civil(end_day) - civil(start_day)) / 86400000;
  return Number.isInteger(days) && days >= 1 && days <= 7;
}

function offerCanvasDeadlineLookup({day, zone}, current) {
  const card = addEntry("chat-assistant", "Check a Canvas course",
    "Choose a course to review its Canvas deadlines for " + day + " in " + zone + ".", "Canvas");
  const form = document.createElement("form");
  const label = document.createElement("label");
  label.textContent = "Course name or code";
  const input = document.createElement("input");
  input.required = true;
  input.maxLength = 48;
  label.append(input);
  const submit = document.createElement("button");
  submit.type = "submit";
  submit.textContent = "Find Canvas course";
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  form.append(label, submit, status);
  card.append(form);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (chatBusy || submit.disabled) return;
    if (!current()) {
      submit.disabled = input.disabled = true;
      status.textContent = "Ask for the deadlines again after changing account setup.";
      return;
    }
    const clue = professorCourseClue(input.value);
    if (clue === null) {
      status.textContent = "Enter a supported course name or catalog code.";
      return;
    }
    const end_day = new Date(Date.parse(day + "T00:00:00Z") + 86400000).toISOString().slice(0, 10);
    submit.disabled = input.disabled = true;
    retireProfessorWording();
    retireCanvasQuestionReview();
    await findProfessorFromCanvas(null, {clue, assignmentLookup:true, showRequest:false,
      agenda:{start_day:day, end_day, zone}});
  });
}

function canvasAgendaRelativeDates(zone, period) {
  const format = new Intl.DateTimeFormat("en-CA", {
    timeZone:zone, calendar:"gregory", numberingSystem:"latn", year:"numeric", month:"2-digit", day:"2-digit"
  });
  const parts = Object.fromEntries(format.formatToParts(Date.now()).map(part => [part.type,part.value]));
  const day = Date.parse(parts.year + "-" + parts.month + "-" + parts.day + "T00:00:00Z");
  const offset = period === "the day after tomorrow" ? 2 :
    period === "tomorrow" || period === "tomorrow and the following day" ? 1 : 0;
  const duration = period === "for the next two days" || period === "tomorrow and the following day" ? 2 : 1;
  const at = days => new Date(day + days * 86400000).toISOString().slice(0,10);
  return [at(offset), at(offset + duration)];
}

function addCanvasAgendaPageSummary(item, lookup, rows, format, zone) {
  const summary = lookup.agendaSummary ??= {pages:0, rows:new Map(), element:null};
  summary.pages++;
  for (const row of rows) {
    const prior = summary.rows.get(row.assignment_id);
    if (!prior) summary.rows.set(row.assignment_id,row);
    else if (!prior.changed && (prior.title !== row.title || prior.due_state !== row.due_state ||
        prior.due_at !== row.due_at)) {
      summary.rows.set(row.assignment_id,{title:row.title,changed:true});
    }
  }
  if (summary.pages < 2) return;
  summary.element?.remove();
  const details = document.createElement("details");
  const heading = document.createElement("summary");
  heading.textContent = "Deadlines from " + summary.pages + " reviewed pages";
  const limits = document.createElement("p");
  limits.textContent = "Canvas reports from the pages you reviewed. The list may be incomplete. Assignment buttons use the current page.";
  details.append(heading,limits);
  const sorted = [...summary.rows.values()].filter(row => !row.changed && row.due_state === "value")
    .map(row => ({row, instant:calendarInstantMicros(row.due_at)}));
  sorted.sort((a,b) => a.instant < b.instant ? -1 : a.instant > b.instant ? 1 : 0);
  if (sorted.length) {
    const list = document.createElement("ul");
    for (const {row} of sorted) {
      const entry = document.createElement("li");
      entry.textContent = row.title + " · " + format.format(Date.parse(row.due_at)) + " in " + zone;
      entry.title = "Canvas reported " + row.due_at;
      list.append(entry);
    }
    details.append(list);
  }
  const unresolved = [...summary.rows.values()].filter(row => row.changed || row.due_state !== "value");
  if (unresolved.length) {
    const note = document.createElement("p");
    note.textContent = unresolved.length + " assignment" + (unresolved.length === 1 ? " has" : "s have") + " an unresolved deadline.";
    details.append(note);
  }
  for (const row of unresolved.filter(row => row.changed)) {
    const note = document.createElement("p");
    note.textContent = row.title + " changed between reviewed pages. Review the assignment before planning.";
    details.append(note);
  }
  summary.element = details;
  item.append(details);
}

function offerCanvasAgendaBriefing(item, lookup, course, origin, ticket, bridge, agenda, receipt, rows, format) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Show this page beside my daily briefing";
  const current = () => ticket === chatTicket && pendingProfessorLookup === lookup && !button.disabled;
  button.addEventListener("click", async () => {
    if (!current() || chatBusy || startBusy || attachmentBusy || asrBusy || microphone?.active) return;
    chatBusy = true;
    updateCompanionControls();
    try {
      const recheck = async () => {
        const review = await bridge.postMessage({assignment_list_ticket:receipt, agenda_action:"briefing"});
        return current() && review?.profile === "canvas-deadline-briefing-review-v1" && review.origin === origin &&
          review.course_id === course && Object.keys(agenda).every(key => agenda[key] === review.deadline_window?.[key]);
      };
      if (!await recheck()) {
        if (current()) addNote("Review Canvas deadlines again before using them in a briefing.");
        return;
      }
      const plan = await request({cmd:"reviewed-day-plan"});
      if (!current()) return;
      if (!readOnlyBriefing(plan)) { addNote("A current reviewed briefing was not available."); return; }
      if (!await recheck()) {
        if (current()) addNote("Review Canvas deadlines again before using them in a briefing.");
        return;
      }
      const entry = addEntry("chat-assistant", "Daily briefing with Canvas deadlines",
        dailyBriefing(plan.data, reviewedPlanReply(plan)),
        "Current reviewed plan inputs. Canvas deadlines appear alongside the plan.");
      const scope = document.createElement("p");
      scope.textContent = "Canvas course " + course + " · " + agenda.start_day + " to the start of " +
        agenda.end_day + " in " + agenda.zone + ". One page was reviewed. Coverage may be incomplete.";
      entry.append(scope);
      const list = document.createElement("ul");
      for (const row of rows) {
        const line = document.createElement("li");
        line.textContent = row.title + (row.due_state === "value" ?
          " · " + format.format(Date.parse(row.due_at)) + " in " + agenda.zone : " · Deadline unresolved");
        if (row.due_state === "value") line.title = "Canvas reported " + row.due_at;
        list.append(line);
      }
      entry.append(list);
      appendEvidence(entry, plan.data, "Reviewed plan inputs & evidence");
    } catch {
      if (current()) addNote("A current reviewed briefing was not available.");
    } finally {
      if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
    }
  });
  item.append(button);
  rememberProfessorControl(ticket,button);
}

function showCanvasAssignmentChoices(result, course, origin, ticket, bridge, assignmentSearch, agenda) {
  const civilDay = agenda && validCanvasAgendaWindow(agenda) ? new Intl.DateTimeFormat("en-CA", {
    timeZone:agenda.zone, calendar:"gregory", numberingSystem:"latn", year:"numeric", month:"2-digit", day:"2-digit"
  }) : null;
  const withinAgenda = value => {
    if (typeof value !== "string" || value.trim() !== value) return false;
    const instant = calendarInstantMicros(value);
    if (instant === null || !civilDay) return false;
    const milliseconds = Number(instant / 1000n) - (instant % 1000n < 0n ? 1 : 0);
    const parts = Object.fromEntries(civilDay.formatToParts(milliseconds).map(part => [part.type, part.value]));
    const day = parts.year.padStart(4, "0") + "-" + parts.month + "-" + parts.day;
    return agenda.start_day <= day && day < agenda.end_day;
  };
  const ticketValid = typeof result?.assignment_list_ticket === "string" &&
    result.assignment_list_ticket.length === 32 && !/[^a-f0-9]/.test(result.assignment_list_ticket);
  const rowKeys = ["assignment_id", "title"];
  const agendaKeys = [...rowKeys, "due_state"];
  const agendaDateKeys = [...agendaKeys, "due_at"];
  const validTitle = row => typeof row.title === "string" && row.title.trim() &&
    row.title.length <= 256 && utf8Size(row.title) !== null && !/\p{Cc}/u.test(row.title);
  const validUnresolved = row => {
    if (row?.due_state === "unknown-offset") {
      return localPlanKeys(row, agendaDateKeys) && typeof row.due_at === "string" &&
        row.due_at.endsWith("-00:00") && calendarInstantMicros(row.due_at.slice(0, -6) + "Z") !== null;
    }
    return localPlanKeys(row, agendaKeys) && ["missing","null","invalid"].includes(row.due_state);
  };
  const validId = value => typeof value === "string" && /^[1-9][0-9]{0,18}$/.test(value);
  const matches = agenda ? result?.in_window : result?.matches;
  const unresolved = agenda ? result?.unresolved : [];
  const profile = agenda ? "canvas-discover-assignment-deadlines-v1" : "canvas-discover-assignments-v1";
  if (result?.profile !== profile || result.origin !== origin ||
      (agenda && (!civilDay || Object.keys(agenda).some(key => agenda[key] !== result.deadline_window?.[key]) ||
        !Array.isArray(unresolved) || !Number.isInteger(result.outside_window_count) ||
        result.outside_window_count < 0)) ||
      result.course_id !== course || result.coverage_complete !== false ||
      !Array.isArray(matches) || matches.length > 10 ||
      (result.next_page_available !== undefined && result.next_page_available !== true) ||
      (matches.length || unresolved.length || result.next_page_available ? !ticketValid :
        result.assignment_list_ticket !== undefined) ||
      matches.some(row => !localPlanKeys(row, agenda ? agendaDateKeys : rowKeys) ||
        !validId(row.assignment_id) || !validTitle(row)) ||
      (agenda && (matches.length + unresolved.length + result.outside_window_count > 10 ||
        matches.some(row => row.due_state !== "value" || !withinAgenda(row.due_at)) ||
        unresolved.some(row => !validUnresolved(row) || !validId(row.assignment_id) || !validTitle(row)))) ||
      new Set([...matches,...unresolved].map(row => row.assignment_id)).size !== matches.length + unresolved.length) {
    addNote("The assignment list was unavailable or canceled.");
    return;
  }
  const title = agenda ? "Canvas deadlines" : assignmentSearch ? "Canvas assignments matching “" + assignmentSearch + "”" : "Canvas assignments";
  const item = addEntry("chat-assistant", title,
    matches.length ? "Choose an assignment to review its instructions." :
      agenda ? "No dated assignment on this page falls within the selected window." : "No assignments appeared on the available page.",
    (agenda ? "Canvas course " + course + " · " + origin + " · " +
      agenda.start_day + " to the start of " + agenda.end_day + " in " + agenda.zone + ". " : "") +
      "One Canvas page was checked. The list may be incomplete.");
  const labels = {"missing":"No deadline field","null":"No deadline reported","invalid":"Invalid date",
    "unknown-offset":"Local offset unknown"};
  if (agenda && unresolved.length) {
    const note = document.createElement("p");
    note.textContent = "Unresolved deadlines can be reviewed below. They are outside the dated list.";
    item.append(note);
  }
  const lookup = pendingProfessorLookup;
  if (lookup?.ticket !== ticket) return;
  lookup.assignment = [];
  lookup.nextAssignmentPage = null;
  const current = () => ticket === chatTicket && pendingProfessorLookup === lookup;
  const reviewPage = async (window, fromList = false) => {
    if (!current() || chatBusy) return;
    lookup.nextAssignmentPage = null;
    for (const control of lookup.controls) control.disabled = true;
    chatBusy = true;
    updateCompanionControls();
    try {
      const request = {assignment_list_ticket:result.assignment_list_ticket};
      if (fromList) request.deadline_window = window;
      const page = await bridge.postMessage(request);
      if (current()) showCanvasAssignmentChoices(page, course, origin, ticket, bridge,
        fromList ? null : assignmentSearch, window);
    } catch {
      if (current()) addNote("The Canvas review was unavailable. Search again to restart.");
    } finally {
      if (ticket === chatTicket) {
        chatBusy = false;
        updateCompanionControls();
      }
    }
  };
  if (result.next_page_available) {
    const next = document.createElement("button");
    next.type = "button";
    next.textContent = agenda ? "Review next Canvas deadline page" : "Review next Canvas assignment page";
    const reviewNext = () => !next.disabled && reviewPage(agenda);
    next.addEventListener("click", reviewNext);
    lookup.nextAssignmentPage = reviewNext;
    item.append(next);
    rememberProfessorControl(ticket,next);
  }
  if (!agenda && result.assignment_list_ticket) {
    const details = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = "Review deadlines for this course";
    details.append(summary);
    const fields = [["Start day","date"],["End day (excluded)","date"],["Time zone","text"]].map(([title,type]) => {
      const label = document.createElement("label");
      label.textContent = title + " ";
      const input = document.createElement("input");
      input.type = type;
      if (type === "text") input.placeholder = "America/Chicago";
      label.append(input);
      details.append(label);
      rememberProfessorControl(ticket,input);
      return input;
    });
    const review = document.createElement("button");
    review.type = "button";
    review.textContent = "Review Canvas deadlines";
    const status = document.createElement("p");
    status.setAttribute("role","status");
    review.addEventListener("click", () => {
      if (!current() || review.disabled) return;
      const [start_day,end_day,zone] = fields.map(input => input.value.trim());
      const window = {start_day,end_day,zone};
      if (!validCanvasAgendaWindow(window)) {
        status.textContent = "Enter a date range of one to seven days and a named time zone.";
        return;
      }
      return reviewPage(window, true);
    });
    details.append(review,status);
    item.append(details);
    rememberProfessorControl(ticket,review);
  }
  const choices = [...matches,...unresolved];
  const localDue = agenda ? new Intl.DateTimeFormat("en-CA",{
    timeZone:agenda.zone, calendar:"gregory", year:"numeric", month:"short", day:"numeric",
    hour:"numeric", minute:"2-digit", second:"2-digit"
  }) : null;
  if (agenda) {
    addCanvasAgendaPageSummary(item, lookup, choices, localDue, agenda.zone);
    if (choices.length) offerCanvasAgendaBriefing(item, lookup, course, origin, ticket, bridge,
      agenda, result.assignment_list_ticket, choices, localDue);
  }
  if (!choices.length) return;
  const list = professorChoiceList(item,"assignment");
  for (const row of choices) {
    const button = document.createElement("button");
    button.type = "button";
    let deadline = "";
    if (agenda && row.due_state === "value") {
      const instant = Date.parse(row.due_at);
      deadline = Number.isFinite(instant) ? localDue.format(instant) + " in " + agenda.zone : row.due_at;
      button.title = "Canvas reported " + row.due_at;
    } else if (agenda) deadline = labels[row.due_state];
    button.textContent = row.title + (deadline ? " · " + deadline : "") + " · Canvas assignment " + row.assignment_id;
    const pick = async (planning = false) => {
      if (!current() || chatBusy || button.disabled) return;
      retireProfessorLookup();
      const command = planning ? "Review Canvas assignment " + row.assignment_id + " for planning" :
        "Read Canvas assignment " + row.assignment_id;
      await readCanvasAssignment(command, row.assignment_id,
        course, false, planning, null, result.assignment_list_ticket, agenda ? row : null);
    };
    button.addEventListener("click", () => pick());
    const option = addProfessorChoice(list,button,pick,"assignment",ticket);
    const planning = document.createElement("button");
    planning.type = "button";
    planning.textContent = "Review for planning";
    planning.setAttribute("aria-label", "Review " + row.title + " (Canvas assignment " + row.assignment_id + ") for planning");
    planning.addEventListener("click", () => pick(true));
    option?.append(planning);
    rememberProfessorControl(ticket,planning);
  }
}

function canvasInstructorIntent(text) {
  if (/^(?:who teaches my class|who is my (?:professor|instructor)|find my (?:professor|instructor))[.!?]?$/iu.test(text.trim()))
    return {needsCourse:true};
  const match=/^(?:who teaches my (.+?) class|find my (.+?) (?:professor|instructor))[.!?]?$/iu.exec(text.trim());
  return match ? {clue:professorCourseClue(match[1] || match[2])} : null;
}

async function startCanvasInstructorLookup(text, {clue,needsCourse}, smsOrigin=null) {
  if (!needsCourse) {
    if (clue===null) addNote("Enter a course name or catalog code. No account read was requested.");
    else await findProfessorFromCanvas(text,{clue,instructorOnly:true,smsOrigin,showRequest:!smsOrigin});
    return;
  }
  if (text !== null) {
    chatText.value="";
    if (!smsOrigin) addEntry("chat-user","You",text,"");
  }
  if (!canvasAssignmentBridge() || !canSetUpCanvas) {
    addNote("This window has no configured Canvas school. No account read was requested.");
    return;
  }
  pendingProfessorCourse={ticket:chatTicket,instructorOnly:true,smsOrigin,setupGeneration:accountSetupGeneration};
  addNote("Which course? Reply with ‘Course:’ and its name or code. No account read has been requested. After you name a course, VANCE asks before reading Canvas.");
}

async function confirmProfessorOriginContinuation(origin, current, ticket) {
  const source = origin.messagesOrigin ? "Apple Messages" : "SMS";
  const generation = accountSetupGeneration;
  const sameView = () => current() && (!origin.messagesOrigin || generation === accountSetupGeneration);
  if (chatText.value) {
    addNote("Finish or clear the current chat draft before retrying the " + source + " request.");
    return false;
  }
  const revision = composerRevision;
  chatBusy = true;
  updateCompanionControls();
  try {
    const matched = await confirmProfessorSMSOrigin(origin, sameView);
    if (!sameView()) {
      if (current()) addNote("Check the Apple Messages request again after changing account setup.");
      return false;
    }
    if (!matched) return false;
    if (revision === composerRevision) return true;
    addNote("Your chat draft was kept. Finish or clear it before retrying the " + source + " request.");
    return false;
  } catch {
    if (sameView()) addNote("The " + source + " request could not be checked. Try again.");
    return false;
  } finally {
    if (ticket === chatTicket) {
      chatBusy = false;
      updateCompanionControls();
    }
  }
}

async function confirmProfessorSMSOrigin(origin, current) {
  const matched = await matchesCurrentProfessorOrigin(origin, current);
  if (!current()) return false;
  if (!matched) {
    retireBoundProfessorDraft();
    retireProfessorDraftRecovery();
    retireProfessorLookup();
    addNote(origin.messagesOrigin ? "This Apple Messages request is no longer available." :
      "This SMS is no longer available for the Canvas lookup.");
  }
  return matched;
}

async function findProfessorFromCanvas(text, {clue, wording, draftOnly, topic, assignmentLookup = false, assignmentSearch = null, agenda = null, navigationOnly = false, instructorOnly = false, smsOrigin = null, showRequest = true}) {
  chatText.value = "";
  if (showRequest) addEntry("chat-user", "You", text, "");
  clue=professorCourseClue(clue);
  if (clue===null) {
    addNote("Enter a supported course name or catalog code.");
    return;
  }
  const bridge = canvasAssignmentBridge();
  if (!bridge) {
    const unavailable = addEntry("chat-assistant", "Canvas course lookup unavailable",
      "Open the native VANCE window to find courses in your connected Canvas account.", "");
    if (draftOnly?.type === "outcome") addNote("Check Sent for the exact email.");
    else if (!instructorOnly && !assignmentLookup && !navigationOnly) offerProfessorBrowserFallback(unavailable,chatTicket,{wording,topic});
    return;
  }
  if (instructorOnly && !canSetUpCanvas) {
    addNote("This window has no configured Canvas school. No account read was requested.");
    return;
  }
  if (navigationOnly && !canSetUpCanvas) {
    addNote("Connect Canvas for your school before looking up a course to open.");
    return;
  }
  const outcomeOnly = draftOnly?.type === "outcome";
  const reportSourceGap = message => addNote(message +
    (outcomeOnly ? " Check Sent for the email outcome." : ""));
  const ticket = ++chatTicket;
  const setupGeneration = accountSetupGeneration;
  const lookup={ticket,controls:new Set(),course:[],instructor:[],assignment:[],assignmentLookup,navigationOnly,instructorOnly,smsOrigin,outcomeOnly,busy:true};
  pendingProfessorLookup=lookup;
  const localProfessorLookup = !smsOrigin && !navigationOnly && !assignmentLookup && !instructorOnly;
  const canvasBoundLookup = !smsOrigin;
  const canvasConnection = canvasConnectionRevision;
  const setupChanged = () => ((!smsOrigin || smsOrigin.messagesOrigin) && setupGeneration !== accountSetupGeneration) ||
    (canvasBoundLookup && canvasConnection !== canvasConnectionRevision);
  if (canvasBoundLookup) {
    lookup.retireOnCanvasChange = () => {
      if (ticket !== chatTicket || pendingProfessorLookup !== lookup) return;
      retireProfessorLookup();
      if (localProfessorLookup) {
        reportSourceGap("Canvas access changed.");
        askProfessorCourse(wording,draftOnly,topic);
      } else {
        const search = assignmentLookup ? "assignment" : "Canvas course";
        addNote("Canvas access changed. Start a new " + search + " search to continue.");
      }
    };
  }
  const current=()=>ticket===chatTicket && (!smsOrigin || pendingProfessorLookup===lookup) && !setupChanged();
  const releaseStaleLookup = async () => {
    if (setupChanged() && ticket === chatTicket && pendingProfessorLookup === lookup) {
      retireProfessorLookup();
      if (smsOrigin?.messagesOrigin) {
        await releaseCanceledMessagesProfessorReview(smsOrigin.messagesOrigin, null, outcomeOnly);
      } else {
        reportSourceGap("Account setup changed. Start a fresh Canvas lookup.");
      }
    }
  };
  const canRetryProfessorRead = localProfessorLookup && !outcomeOnly;
  const reportProfessorReadFailure = message => {
    if (!canRetryProfessorRead) return reportSourceGap(message);
    const failure = addEntry("chat-note", "Status", message, "");
    const retry = document.createElement("button");
    retry.type = "button";
    retry.textContent = "Find Canvas courses again";
    localSourceAction(retry, async () => {
      if (setupChanged()) { await releaseStaleLookup(); return; }
      retireProfessorLookup();
      await findProfessorFromCanvas(text, {clue, wording, draftOnly, topic, showRequest:false});
    }, () => ticket === chatTicket && pendingProfessorLookup === lookup && !chatBusy);
    rememberProfessorControl(ticket, retry);
    lookup.retryCourse = retry;
    failure.append(retry);
  };
  lookup.releaseStaleLookup = releaseStaleLookup;
  lookup.setupChanged = setupChanged;
  chatBusy = true;
  updateCompanionControls();
  try {
    if (smsOrigin && (!await confirmProfessorSMSOrigin(smsOrigin, current) || !current())) return;
    const request = {course_clue: clue};
    if (smsOrigin) Object.assign(request, professorOriginFields(smsOrigin));
    const result = await withChatActivity("Checking Canvas courses…", current,
      () => bridge.postMessage(request));
    if (!current()) return;
    if (smsOrigin?.messagesOrigin && result?.status === "canvas-read-declined") {
      reportSourceGap(result.request_available === true
        ? "Canvas course review canceled. You can review the Messages request again."
        : "Canvas course review canceled.");
      return;
    }
    if (smsOrigin && (!await confirmProfessorSMSOrigin(smsOrigin, current) || !current())) return;
    if (result?.status === "canvas-course-scope-missing") {
      reportSourceGap("This Canvas connection does not include permission to list courses. Ask your school administrator whether course-list access is available for this connection.");
      return;
    }
    if (result == null && canRetryProfessorRead) {
      reportProfessorReadFailure("Canvas course discovery was unavailable or canceled.");
      return;
    }
    if (result?.profile !== "canvas-discover-courses-v1" || result.course_clue !== clue ||
        !Array.isArray(result.matches) || result.matches.length > 20 || result.coverage_complete !== false ||
        result.matches.some(row => !row || typeof row.course_id !== "string" || !/^[1-9][0-9]{0,18}$/.test(row.course_id) ||
          typeof row.code !== "string" || row.code.length > 256 || typeof row.name !== "string" || row.name.length > 256 ||
          (Object.hasOwn(row,"course_dates") && (!localPlanKeys(row.course_dates,["start","end"]) ||
            !localWindowTime(row.course_dates.start,false) || !localWindowTime(row.course_dates.end,false) ||
            Date.parse(row.course_dates.start)>=Date.parse(row.course_dates.end)))) ||
        new Set(result.matches.map(row => row.course_id)).size !== result.matches.length) {
      reportSourceGap("Canvas course discovery was unavailable or canceled.");
      return;
    }
    if ((!smsOrigin || navigationOnly) && (!validCanvasInstitutionOrigin(result.origin) ||
        (selectedCanvasOrigin && result.origin !== selectedCanvasOrigin))) {
      reportProfessorReadFailure("Canvas course discovery did not match this window’s school. Check the Canvas connection.");
      return;
    }
    if (navigationOnly && result.matches.length && !/^[a-f0-9]{32}$/.test(result.course_navigation_ticket || "")) {
      addNote("Opening reviewed Canvas courses is unavailable in this build.");
      return;
    }
    const titles = result.matches.map(row => [row.code.trim(), row.name.trim()].filter(Boolean).join(" · "));
    const identity = title => title.normalize("NFC").toLowerCase().replace(/\s+/g, " ");
    const counts = new Map();
    for (const title of titles) counts.set(identity(title), (counts.get(identity(title)) || 0) + 1);
    const duplicates = [...counts.values()].some(count => count > 1);
    const item = addEntry("chat-assistant", "Canvas courses",
      result.matches.length ? (navigationOnly ? "Choose the course to open in Chrome." :
        assignmentLookup ? "Choose the course to list its assignments." :
        instructorOnly ? "Choose the course to review its instructor records." :
        "Choose the course to look for addresses in its syllabus.") +
        (duplicates ? " Some listings have the same name. " +
        (result.matches.some(row=>row.course_dates) ? "Compare the available Canvas dates and course IDs before choosing." :
          "Check the Canvas course ID before choosing.") : "") :
        "No matching course appeared in the available page.",
      "Only one Canvas course page was checked. Other courses may be missing.");
    trackSMSReceiptEntry(item, smsOrigin);
    if (!result.matches.length && !assignmentLookup && !navigationOnly) {
      if (!instructorOnly && draftOnly?.type !== "outcome") offerProfessorBrowserFallback(item,ticket,{wording,topic});
      offerProfessorCourseRetry(item,ticket,wording,draftOnly,topic);
    }
    const choices = [];
    const courseList = result.matches.length ? professorChoiceList(item,"course") : null;
    for (const [index, row] of result.matches.entries()) {
      const button = document.createElement("button");
      button.type = "button";
      const title = titles[index], courseID = "Canvas course " + row.course_id;
      const repeated=counts.get(identity(title))>1;
      const dates=repeated && row.course_dates ?
        " · Canvas dates "+row.course_dates.start.slice(0,10)+" to "+row.course_dates.end.slice(0,10)+" (UTC)" : "";
      button.textContent = !title ? courseID : repeated ? title+" · "+courseID+dates : title;
      const pick = async () => {
        if (ticket !== chatTicket || chatBusy || button.disabled) return;
        if (!current()) {
          await releaseStaleLookup();
          return;
        }
        for (const choice of choices) choice.disabled = true;
        lookup.busy = true;
        chatBusy = true;
        updateCompanionControls();
        try {
          if (navigationOnly) {
            const receipt = await bridge.postMessage({course_navigation_ticket:result.course_navigation_ticket,course_id:row.course_id});
            const url = result.origin + "/courses/" + row.course_id;
            const launched = receipt?.profile === "canvas-course-navigation-v1" && receipt.origin === result.origin &&
              receipt.course_id === row.course_id && receipt.url === url && receipt.status === "launch-requested";
            if (!current()) {
              if (launched && canvasBoundLookup && ticket === chatTicket &&
                  setupGeneration === accountSetupGeneration && canvasConnection !== canvasConnectionRevision) {
                addNote("Chrome accepted the earlier Canvas request. Check Chrome for the page or a sign-in prompt.");
              }
              return;
            }
            if (launched) {
              addNote("Chrome accepted the request to open " + url + ". Check Chrome for the page or a sign-in prompt.");
            } else addNote("The course opening was canceled or Chrome could not open it.");
            return;
          }
          if (assignmentLookup) {
            const request = {assignment_course_id:row.course_id};
            if (assignmentSearch) request.assignment_search = assignmentSearch;
            if (agenda) request.deadline_window = agenda;
            const listing = await bridge.postMessage(request);
            if (current()) showCanvasAssignmentChoices(listing, row.course_id, result.origin,
              ticket, bridge, assignmentSearch, agenda);
            return;
          }
          if (smsOrigin) {
            let matched;
            try {
              matched = await matchesCurrentProfessorOrigin(smsOrigin, current);
            } catch {
              if (current()) {
                for (const choice of choices) choice.disabled = false;
                addNote(smsOrigin.messagesOrigin ? "The Apple Messages request could not be checked. Try choosing the course again." : "The SMS could not be checked. Try choosing the course again.");
              }
              return;
            }
            if (!current()) return;
            if (!matched) {
              retireProfessorLookup();
              addNote(smsOrigin.messagesOrigin ? "This Apple Messages request is no longer available for the Canvas lookup." :
                "This SMS is no longer available for the Canvas lookup.");
              return;
            }
          }
          const request = {syllabus_course_id: row.course_id};
          if (smsOrigin) Object.assign(request, professorOriginFields(smsOrigin));
          if (instructorOnly) {
            request.instructor_only = true;
            const view = await withChatActivity("Checking Canvas instructor records…", current,
              () => bridge.postMessage(request));
            if (!current()) return;
            if (smsOrigin && (!await confirmProfessorSMSOrigin(smsOrigin, current) || !current())) return;
            if (view?.status === "canvas-instructor-scope-missing") {
              addNote("This Canvas connection does not include permission to read instructor records.");
              return;
            }
            if (!localPlanKeys(view,["profile","origin","course_id","teachers","resource_sha256"]) ||
                view.profile!=="canvas-instructor-names-v1" || view.origin!==result.origin ||
                view.course_id!==row.course_id || !validCanvasHex(view.resource_sha256, 64) ||
                !Array.isArray(view.teachers) || view.teachers.length>16 || view.teachers.some(teacher=>
                  !localPlanKeys(teacher,["name","section_id","matches_section"]) ||
                  !validCanvasText(teacher.name, 256) || /[@\p{Cc}\p{Cf}\u2028\u2029]/u.test(teacher.name) ||
                  !(teacher.section_id===null || (typeof teacher.section_id==="string" && /^[1-9][0-9]{0,18}$/.test(teacher.section_id))) ||
                  typeof teacher.matches_section!=="boolean" || (teacher.matches_section && teacher.section_id===null))) {
              addNote("The instructor records were unavailable or canceled.");
              return;
            }
            const rows=view.teachers.map(teacher=>
              (teacher.name.trim() || "Name unavailable")+" · "+
              (teacher.section_id ? "Section "+teacher.section_id : "Section unavailable")+
              (teacher.matches_section ? " · Matches one of your returned sections" : ""));
            const summary=rows.join("\n") || "Canvas returned no instructor names for this review.";
            const answer=addEntry("chat-assistant","Canvas instructor records",summary,
              "Course "+row.course_id+" · "+result.origin+" · Canvas results may be incomplete. No email draft was created.");
            if (smsOrigin) {
              trackSMSReceiptEntry(answer, smsOrigin);
              if (smsOrigin.reply) attachSMSAnswerReply(answer,smsOrigin,ticket,
                "Canvas instructor records may be incomplete.\n"+summary,{sourceBody:smsOrigin.body});
            }
            retireProfessorLookup();
            return;
          }
          const syllabus = await withChatActivity("Checking the Canvas syllabus…", current,
            () => bridge.postMessage(request));
          if (!current()) return;
          if (smsOrigin?.messagesOrigin && syllabus?.status === "canvas-read-declined") {
            retireProfessorLookup();
            reportSourceGap(syllabus.request_available === true
              ? "Canvas syllabus review canceled. You can review the Messages request again."
              : "Canvas syllabus review canceled.");
            return;
          }
          if (smsOrigin && (!await confirmProfessorSMSOrigin(smsOrigin, current) || !current())) return;
          if (!validProfessorSyllabus(syllabus, result.origin, row.course_id)) {
            reportProfessorReadFailure("The syllabus read was unavailable or canceled.");
            return;
          }
          showProfessorSyllabus(syllabus, bridge, ticket, {wording,draftOnly,topic});
        } catch {
          if (current()) reportProfessorReadFailure(navigationOnly ? "The course opening could not be confirmed." :
            assignmentLookup ? "The assignment list was unavailable." : "The syllabus read was unavailable.");
        } finally {
          await releaseStaleLookup();
          lookup.busy = false;
          if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
        }
      };
      button.addEventListener("click",pick);
      choices.push(button);
      addProfessorChoice(courseList,button,pick,"course",ticket,{courseId:row.course_id});
    }
  } catch {
    if (current()) reportProfessorReadFailure("Canvas course discovery was unavailable.");
  } finally {
    await releaseStaleLookup();
    lookup.busy = false;
    if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
  }
}

let activeCanvasLinePicker = null;
let activeCanvasLineInspector = null;
let activeCanvasAssignmentPreview = null;
let activeCanvasAssignmentSave = null;
let activeSavedCanvasAssignments = null;
let canvasConnectionRevision = 0;
let activeSavedCanvasProposal = null;
let activeCanvasWorkFit = null;

function retireCanvasAssignmentPlanning() {
  lastCanvasDeadlineReview = null;
  retireCanvasQuestionReview();
  activeCanvasAssignmentPreview?.retire();
  activeCanvasAssignmentSave?.retire();
  activeSavedCanvasAssignments?.retire();
  activeSavedCanvasProposal?.retire();
  activeSavedCanvasProposal = null;
  activeSavedCanvasAssignments = null;
  activeCanvasAssignmentSave = null;
  activeCanvasWorkFit?.retire();
  activeCanvasAssignmentPreview = null;
  activeCanvasWorkFit = null;
}

function workFitTimestamp(value) {
  const parts = typeof value === "string" &&
    /^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,6}))?(Z|[+-]\d{2}:\d{2})$/.exec(value);
  if (!parts || !localWindowTime(parts[1] + "Z", false) || parts[3] === "-00:00") return null;
  const zone = parts[3];
  if (zone !== "Z") {
    const hours = Number(zone.slice(1,3)), minutes = Number(zone.slice(4,6));
    if (hours > 14 || minutes > 59 || (hours === 14 && minutes !== 0)) return null;
  }
  const milliseconds = Date.parse(parts[1] + zone);
  if (!Number.isSafeInteger(milliseconds)) return null;
  return {milliseconds, seconds:parts[1].slice(17), fraction:parts[2] || ""};
}

function assignmentPlanningDeadline(value) {
  const stamp = workFitTimestamp(value);
  if (!stamp || stamp.seconds !== "00" || stamp.fraction) return null;
  const utc = new Date(stamp.milliseconds).toISOString().replace(".000Z","Z");
  return localWindowTime(utc) ? stamp.milliseconds : null;
}

function reportedAssignmentPlanningCutoff(value) {
  const stamp = workFitTimestamp(value);
  if (!stamp) return null;
  const earlier = stamp.seconds !== "00" || /[1-9]/.test(stamp.fraction);
  const cutoff = Math.floor(stamp.milliseconds / 60000) * 60000;
  const utc = new Date(cutoff).toISOString().replace(".000Z", "Z");
  return localWindowTime(utc) ? {earlier, value:assignmentPlanningDeadline(value) === null ? utc : value} : null;
}

function calendarBusyForAssignmentFit(calendar, earliest, deadline) {
  const instant = value => {
    const stamp = workFitTimestamp(value);
    return stamp ? BigInt(stamp.milliseconds) * 1000n + BigInt(stamp.fraction.padEnd(6,"0")) : null;
  };
  if (calendar?.profile !== "calendar-primary-window-v1" || calendar.usable_complete !== true ||
      calendar.page_complete !== true || calendar.omitted_count !== 0 || calendar.covers_other_calendars !== false ||
      !Array.isArray(calendar.candidates) || calendar.candidates.length > 50) return null;
  const lower = instant(calendar.start), upper = instant(calendar.end);
  const left = BigInt(earliest) * 1000n, right = BigInt(deadline) * 1000n;
  if (lower === null || upper === null || !(lower < upper) || lower > left || upper < right) return null;
  const busy = [];
  for (const candidate of calendar.candidates) {
    if (!candidate || typeof candidate.blocks_time !== "boolean") return null;
    const timing = candidate.timing;
    if (!["instant","all-day"].includes(timing?.kind)) return null;
    const start = instant(timing.kind === "all-day" ? timing.start_instant : timing.start);
    const end = instant(timing.kind === "all-day" ? timing.end_instant : timing.end);
    if (start === null || end === null || !(start < end && start < upper && end > lower)) return null;
    if (!candidate.blocks_time || start >= right || end <= left) continue;
    // Validate and clip at source precision before conservatively rounding busy bounds.
    const from = start < left ? left : start, until = end > right ? right : end;
    const floor = micros => (micros - (micros % 1000n + 1000n) % 1000n) / 1000n;
    busy.push([Number(floor(from)), Number(-floor(-until))]);
  }
  return busy;
}

function reviewedWorkFit(plan, deadline, minutes, calendar = null) {
  const horizon = reviewedPlanHorizon(plan);
  const data = plan?.data, blocks = data?.proposal?.blocks;
  if (!validReviewedDayPlan(plan) || !horizon || plan.history_scope !== "explicit host plan; no model or history mutation" ||
      data?.proposal?.authority !== "proposal-only" || !Array.isArray(data.rows) || !data.rows.length ||
      typeof data.feasible_for_selected_reviewed_inputs !== "boolean" ||
      !Array.isArray(blocks) || blocks.length > 100 || (!blocks.length && !data.feasible_for_selected_reviewed_inputs) ||
      !Array.isArray(plan.effects) || plan.effects.length) return null;
  if (deadline <= horizon.start || deadline > horizon.end) return {status:"outside"};
  if (deadline <= Date.now()) return {status:"past"};
  const spans = [];
  for (const block of blocks) {
    if (!["fixed", "work"].includes(block?.kind) || !localWindowTime(block.start, false) ||
        !localWindowTime(block.end, false) || block.start >= block.end) return null;
    spans.push([Date.parse(block.start), Date.parse(block.end)]);
  }
  const earliest = Math.max(Date.now(), horizon.start);
  if (calendar !== null) {
    const busy = calendarBusyForAssignmentFit(calendar, earliest, deadline);
    if (!busy) return {status:"calendar-incomplete"};
    spans.push(...busy);
  }
  const minute = 60000;
  const duration = minutes * minute;
  const options = [];
  let openFrom = Math.ceil(earliest / minute) * minute;
  let longestMinutes = 0;
  let freeMinutes = 0;
  const recordGap = until => {
    const wholeMinutes = Math.floor((Math.min(deadline, until) - openFrom) / minute);
    if (wholeMinutes <= 0) return;
    longestMinutes = Math.max(longestMinutes, wholeMinutes);
    freeMinutes += wholeMinutes;
    if (wholeMinutes >= minutes && options.length < 3) {
      options.push({start:openFrom, end:openFrom + duration});
    }
  };
  for (const [from, until] of spans.sort((a,b) => a[0] - b[0])) {
    if (until <= openFrom) continue;
    recordGap(from);
    openFrom = Math.ceil(until / minute) * minute;
    if (openFrom >= deadline) break;
  }
  recordGap(deadline);
  const partial = !data.feasible_for_selected_reviewed_inputs;
  return options.length ? {status:"fits", ...options[0], alternatives:options.slice(1), partial} :
    {status:"unplaced", longestMinutes, freeMinutes, partial};
}

function offerAssignmentWorkFit(item, current, ticket, reportedDeadline, assignment, bridge) {
  const minutes = document.createElement("input");
  minutes.type = "number";
  minutes.min = "1";
  minutes.max = "1440";
  minutes.placeholder = "Work estimate in minutes";
  minutes.setAttribute("aria-label", "Work estimate in minutes");
  const deadline = document.createElement("input");
  deadline.type = "text";
  deadline.placeholder = "Deadline with offset, e.g. 2030-12-03T08:30:00-06:00";
  deadline.setAttribute("aria-label", "Deadline with UTC or a numeric time zone offset");
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Check for a work window";
  const calendarButton = canSetUpGoogleCalendar && /^[a-f0-9]{32}$/.test(assignment.assignment_work_fit_ticket || "") ?
    document.createElement("button") : null;
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  const alternatives = document.createElement("ul");
  alternatives.setAttribute("aria-label", "Other possible work windows");
  let reviewedCalendar = null;
  const check = async (includeCalendar = false) => {
    if (ticket !== chatTicket || chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy || microphone?.active) return;
    if (includeCalendar && (!calendarButton || calendarButton.disabled)) return;
    if (!current() || activeCanvasWorkFit !== fitView) { status.textContent = "Read the assignment again for a current preview."; return; }
    alternatives.replaceChildren();
    const due = deadline.value.trim();
    const estimate = minutes.value.trim();
    const dueInstant = assignmentPlanningDeadline(due);
    if (dueInstant === null || !/^[1-9]\d{0,3}$/.test(estimate) || Number(estimate) > 1440) {
      status.textContent = "Enter an exact deadline with Z or a known numeric offset and a work estimate from 1 to 1440 minutes.";
      return;
    }
    const utcDeadline = new Date(dueInstant).toISOString().replace(".000Z","Z");
    if (includeCalendar && reviewedCalendar && reviewedCalendar.deadline !== utcDeadline) {
      status.textContent = "The reviewed Calendar window ends at the original deadline. Read the assignment again to check a different deadline.";
      return;
    }
    chatBusy = true;
    updateCompanionControls();
    status.textContent = "Checking the current reviewed plan…";
    let calendarReadPending = false;
    try {
      // Only the existing local plan request crosses the loopback boundary.
      const plan = await request({cmd:"reviewed-calendar-comparison"});
      const stillCurrent = () => current() && activeCanvasWorkFit === fitView;
      const sameInputs = () => due === deadline.value.trim() && estimate === minutes.value.trim();
      if (!stillCurrent()) return;
      if (!sameInputs()) {
        status.textContent = "Your inputs changed. Check the revised estimate or deadline.";
        return;
      }
      let fit = reviewedWorkFit(plan, dueInstant, Number(estimate));
      let calendarAccount = null;
      if (includeCalendar && fit?.status === "fits") {
        calendarButton.disabled = true;
        calendarReadPending = true;
        const priorReview = reviewedCalendar;
        reviewedCalendar = null;
        status.textContent = priorReview ? "Checking the reviewed Calendar window…" :
          "Review the Google Calendar read in the VANCE window.";
        const response = await bridge.postMessage(priorReview ? {
          assignment_work_fit_reuse_ticket:priorReview.ticket, deadline:utcDeadline,
        } : {
          assignment_work_fit_ticket:assignment.assignment_work_fit_ticket, deadline:utcDeadline,
        });
        if (!stillCurrent()) return;
        if (!sameInputs()) {
          status.textContent = "Your inputs changed. Read the assignment again for another Calendar comparison.";
          return;
        }
        if (response?.profile === "canvas-assignment-work-fit-status-v1") {
          if (response.status === "canvas-review-required") {
            status.textContent = "The Canvas assignment review changed or expired. Read the assignment again before comparing Calendar.";
            return;
          }
          if (response.status === "calendar-read-declined") {
            status.textContent = "Google Calendar read canceled. No Calendar-based suggestion was made.";
            return;
          }
        }
        if (response?.profile === "calendar-connection-status-v1" &&
            ["disconnected", "expired", "consent-declined", "unconfigured"].includes(response.phase)) {
          status.textContent = response.phase === "unconfigured"
            ? "Google Calendar is unavailable in this build. No Calendar-based suggestion was made."
            : "Google Calendar needs authorization. Connect it in Account access, then review the assignment again.";
          return;
        }
        if (response?.profile !== "canvas-assignment-work-fit-v1" ||
            response.origin !== assignment.origin || response.course_id !== assignment.course_id ||
            response.assignment_id !== assignment.assignment_id || response.resource_sha256 !== assignment.resource_sha256 ||
            typeof response.calendar?.account_label !== "string" || !response.calendar.account_label.trim() ||
            utf8Size(response.calendar.account_label) > 320) {
          status.textContent = "Calendar comparison was canceled or unavailable. Read the assignment again to try another Calendar comparison.";
          return;
        }
        calendarReadPending = false;
        calendarAccount = response.calendar.account_label;
        status.textContent = "Refreshing the reviewed plan…";
        const currentPlan = await request({cmd:"reviewed-calendar-comparison"});
        if (!stillCurrent()) return;
        if (!sameInputs()) {
          status.textContent = "Your inputs changed. Read the assignment again for another Calendar comparison.";
          return;
        }
        fit = reviewedWorkFit(currentPlan, dueInstant, Number(estimate), response.calendar);
        if (fit && fit.status !== "calendar-incomplete" &&
            /^[a-f0-9]{32}$/.test(response.assignment_work_fit_reuse_ticket || "")) {
          reviewedCalendar = {ticket:response.assignment_work_fit_reuse_ticket, deadline:utcDeadline};
          calendarButton.disabled = false;
          calendarButton.textContent = "Recheck with reviewed Calendar";
        }
      }
      const format = time => new Date(time).toISOString().replace(".000Z", "Z");
      status.textContent = !fit ? "A current reviewed plan was unavailable. Review planning inputs first." :
        fit.status === "outside" ? "Choose a deadline within the current 24-hour plan." :
        fit.status === "past" ? "This deadline has already passed." :
        fit.status === "calendar-incomplete" ? "This primary calendar read does not cover the full work window. No Calendar-based suggestion was made." :
        fit.status === "unplaced" ? "No continuous window of " + estimate + " minutes fits before that deadline. " +
        "Longest opening: " + fit.longestMinutes + " minutes. Total open time across gaps: " + fit.freeMinutes + " minutes." +
        (calendarAccount ? " Primary calendar: " + calendarAccount + "." : "") +
        (fit.partial ? " Some reviewed inputs were unavailable, unresolved or unplaced." : "") :
        "Possible work window from " + format(fit.start) + " to " + format(fit.end) +
        ". Deadline checked: " + format(dueInstant) +
        (calendarAccount ? ". Primary calendar: " + calendarAccount : "") +
        (fit.partial ? ". Some reviewed inputs were unavailable, unresolved or unplaced" : "") +
        ". Check commitments outside the reviewed plan before using it.";
      if (fit?.status === "fits") {
        for (const option of fit.alternatives) {
          const row = document.createElement("li");
          row.textContent = "Another opening: " + format(option.start) + " to " + format(option.end);
          alternatives.append(row);
        }
      }
    } catch {
      if (current() && activeCanvasWorkFit === fitView) {
        status.textContent = calendarReadPending ?
          "Calendar comparison was canceled or unavailable. Read the assignment again to try another Calendar comparison." :
          "A current reviewed plan was unavailable.";
      }
    } finally {
      if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
    }
  };
  const reportedCutoff = reportedAssignmentPlanningCutoff(reportedDeadline);
  const useReported = reportedCutoff ? document.createElement("button") : null;
  const fitView = {
    ticket,
    retire() {
      minutes.disabled = deadline.disabled = button.disabled = true;
      if (useReported) useReported.disabled = true;
      if (calendarButton) calendarButton.disabled = true;
      reviewedCalendar = null;
      alternatives.replaceChildren();
      status.textContent = "Read the assignment again for a current preview.";
    },
    checkText(estimate, due, includeCalendar) {
      if (includeCalendar && !calendarButton) {
        addNote("Google Calendar comparison is unavailable for this assignment preview.");
        return;
      }
      if (includeCalendar && calendarButton.disabled) {
        addNote("Read the assignment again for another Calendar comparison.");
        return;
      }
      minutes.value = estimate;
      deadline.value = due;
      return check(includeCalendar);
    },
  };
  activeCanvasWorkFit = fitView;
  const clearOutdatedResult = () => {
    alternatives.replaceChildren();
    if (status.textContent) status.textContent = "Check again with the revised estimate and deadline.";
  };
  minutes.addEventListener("input", clearOutdatedResult);
  deadline.addEventListener("input", clearOutdatedResult);
  button.addEventListener("click", () => check());
  const help = document.createElement("p");
  help.textContent = "Check a continuous work window using your estimate and deadline. Or submit “Check assignment work window: 60 minutes by” followed by an exact deadline with Z or a known offset.";
  item.append(help, minutes, deadline);
  if (useReported) {
    useReported.type = "button";
    useReported.textContent = reportedCutoff.earlier ? "Use an earlier whole-minute cutoff" : "Use Canvas deadline";
    useReported.addEventListener("click", () => {
      if (!current() || activeCanvasWorkFit !== fitView || chatBusy || useReported.disabled) return;
      deadline.value = reportedCutoff.value;
      alternatives.replaceChildren();
      status.textContent = reportedCutoff.earlier ?
        "Canvas reported " + reportedDeadline + ". The planning cutoff is " + reportedCutoff.value +
          ". Check the time and enter your work estimate." :
        "Canvas deadline filled in. Check the time and enter your work estimate.";
    });
    item.append(useReported);
  }
  item.append(button);
  if (calendarButton) {
    calendarButton.type = "button";
    calendarButton.textContent = "Check with Google Calendar";
    calendarButton.addEventListener("click", () => check(true));
    item.append(calendarButton);
  }
  item.append(status, alternatives);
}

function offerCanvasAssignmentPlanning(item, source, bridge, ticket) {
  if (!/^[a-f0-9]{32}$/.test(source.planning_ticket || "")) return;
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Preview this assignment for planning";
  const observed = Date.now(), generation = accountSetupGeneration;
  const sameView = () => ticket === chatTicket && generation === accountSetupGeneration;
  const current = () => {
    const age = Date.now() - observed;
    return sameView() && age >= 0 && age <= 5 * 60 * 1000;
  };
  const previewAssignment = async () => {
    if (ticket !== chatTicket || button.disabled || chatBusy || startBusy || obligationBusy ||
        attachmentBusy || asrBusy || microphone?.active) return;
    if (activeCanvasAssignmentPreview !== selection) return;
    activeCanvasAssignmentPreview = null;
    button.disabled = true;
    if (!current()) {
      addNote("Read this Canvas assignment again before previewing it for planning.");
      return;
    }
    chatBusy = true;
    updateCompanionControls();
    try {
      const view = await bridge.postMessage({assignment_plan_ticket:source.planning_ticket});
      if (!current()) return;
      if (view?.profile !== "canvas-assignment-planning-preview-v1" ||
          view.origin !== source.origin || view.course_id !== source.course_id ||
          view.assignment_id !== source.assignment_id || view.resource_sha256 !== source.resource_sha256) {
        addNote("The Canvas assignment is no longer available for planning preview. Read it again to continue.");
        return;
      }
      const preview = addEntry("chat-assistant", "Canvas assignment planning preview",
        "Use the instructions above to decide what work is needed. Confirm the deadline and estimate the work before planning.",
        "Course " + view.course_id + " · Assignment " + view.assignment_id + " · " + view.origin +
        " · Canvas resource SHA-256 " + view.resource_sha256 + " · Session only");
      const due = source.planning_claims?.due_state === "value" ? source.planning_claims.due_at : null;
      offerAssignmentWorkFit(preview, current, ticket, due, view, bridge);
    } catch {
      if (sameView()) addNote("Canvas planning preview is unavailable.");
    } finally {
      if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
    }
  };
  const selection = {ticket, run:previewAssignment, retire() {button.disabled = true;}};
  activeCanvasAssignmentPreview = selection;
  button.addEventListener("click", previewAssignment);
  item.append(button);
}

function offerCanvasAssignmentSave(entry, source, bridge, chat) {
  if (!/^[a-f0-9]{32}$/.test(source.assignment_save_ticket || "")) return;
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Review saving this assignment";
  const generation = accountSetupGeneration;
  const sameView = () => chat === chatTicket && generation === accountSetupGeneration;
  const offer = {
    retire() { button.disabled = true; }
  };
  activeCanvasAssignmentSave = offer;
  button.addEventListener("click", async () => {
    if (!sameView() || activeCanvasAssignmentSave !== offer || button.disabled ||
        chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy || microphone?.active) return;
    activeCanvasAssignmentSave = null;
    offer.retire();
    chatBusy = true;
    updateCompanionControls();
    try {
      const result = await bridge.postMessage({assignment_save_ticket: source.assignment_save_ticket});
      if (!sameView()) return;
      if (result?.profile === "canvas-assignment-saved-v1" && result.course_id === source.course_id &&
          result.assignment_id === source.assignment_id && result.resource_sha256 === source.resource_sha256) {
        addNote("Assignment saved on this Mac. Say ‘show saved Canvas assignments’ to review it for planning.");
      } else {
        addNote("Assignment save was not confirmed. Read it again to open a new review.");
      }
    } catch {
      if (sameView()) addNote("Assignment save was not confirmed.");
    } finally {
      if (chat === chatTicket) { chatBusy = false; updateCompanionControls(); }
    }
  });
  entry.append(button);
}

function validSavedCanvasAssignments(view, expectedOrigin) {
  const validTicket = value => typeof value === "string" && /^[a-f0-9]{32}$/.test(value);
  if (!localPlanKeys(view, ["profile", "origin", "next_ticket", "items"]) ||
      view.profile !== "canvas-saved-assignments-v1" || !validCanvasInstitutionOrigin(view.origin) ||
      (expectedOrigin && view.origin !== expectedOrigin) ||
      !Array.isArray(view.items) || view.items.length > 8 ||
      (view.next_ticket !== null && (!view.items.length || !validTicket(view.next_ticket)))) return false;
  const seen = new Set();
  return view.items.every(row => {
    if (!localPlanKeys(row, ["ticket", "course_id", "assignment_id", "title", "due_state", "due_at",
        "planning_reviewed", "planning_summary"]) || !validTicket(row.ticket) ||
        seen.has(row.ticket) || typeof row.planning_reviewed !== "boolean" ||
        ![row.course_id, row.assignment_id].every(id => typeof id === "string" && /^[1-9][0-9]{0,18}$/.test(id)) ||
        !validCanvasPlanningClaims({title:row.title,due_state:row.due_state,due_at:row.due_at})) return false;
    const summary = row.planning_summary;
    if (row.planning_reviewed) {
      if (!localPlanKeys(summary, ["earliest","deadline","minutes","schedule_eligible"]) ||
          typeof summary.schedule_eligible !== "boolean" ||
          (summary.minutes !== null && (!Number.isInteger(summary.minutes) || summary.minutes < 1 || summary.minutes > 2880)) ||
          ![summary.earliest,summary.deadline].every(time => time === null || typeof time === "string" &&
            /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$/.test(time))) return false;
    } else if (summary !== null) return false;
    seen.add(row.ticket);
    return true;
  });
}

function offerSavedAssignmentCalendarComparison(entry, blocks, chat) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Compare with a reviewed Google Calendar window";
  const observed = Date.now(), generation = accountSetupGeneration;
  const sameView = () => chat === chatTicket && generation === accountSetupGeneration;
  const selection = {retire() { button.disabled = true; }};
  activeSavedCanvasProposal = selection;
  button.addEventListener("click", () => {
    if (!sameView() || activeSavedCanvasProposal !== selection || button.disabled || chatBusy) return;
    const age = Date.now() - observed;
    if (age < 0 || age > 120000) {
      selection.retire(); addNote("Open a fresh assignment proposal before comparing."); return;
    }
    const calendar = activeCalendarComparison;
    const summary = calendar?.ticket === chat && calendar.assignmentOverlap?.(blocks);
    if (!summary) { addNote("Review a Google Calendar window in this chat before comparing."); return; }
    if (summary.outside) {
      addNote("Some assignment work is outside the reviewed Calendar window. Choose a window that contains all of it.");
      return;
    }
    selection.retire();
    activeSavedCanvasProposal = null;
    const body = summary.count ? summary.count + (summary.count === 1 ?
      " returned blocking event overlaps this proposal." : " returned blocking events overlap this proposal.") :
      "No blocking overlap appeared in the returned events.";
    const comparison = addEntry("chat-assistant", "Assignment and Google Calendar · possible overlaps", body,
      "Reviewed primary calendar for " + summary.account + (summary.day ? " · " + summary.day : "") +
      (summary.partial ? " · Partial coverage" : " · Returned event types only") +
      ". Other commitments may exist. Nothing was scheduled or changed.");
    if (summary.count && calendar.reviewedWindows().length) {
      const review = document.createElement("button");
      review.type = "button";
      review.textContent = "Reopen assignments to review a busy time";
      review.addEventListener("click", async () => {
        if (!sameView() || review.disabled || chatBusy || startBusy || obligationBusy ||
            attachmentBusy || asrBusy || microphone?.active) return;
        if (activeCalendarComparison !== calendar || !calendar.reviewedWindows().length) {
          addNote("Review a current Google Calendar window first."); return;
        }
        review.disabled = true;
        await showSavedCanvasAssignments();
      });
      comparison.append(review);
    }
  });
  entry.append(button);
}

const canvasDayNotice = new Map(Object.entries({
  "applicability-contingent":"Applies only if a condition is met",
  "applicability-unknown":"Applicability needs review",
  "time-unresolved":"No reviewed time",
  "time-date":"A date is known but the time needs review",
  "signup-pending":"Signup is pending",
  "exam-signup-unknown":"Exam signup is unknown",
  "event-signup-unknown":"Event signup is unknown",
  "event-state-not-open":"The event is no longer open",
  "minutes-unknown":"No reviewed work estimate",
  "response-awaited":"Marked as awaiting a response",
  "blocked":"Marked blocked",
  "unknown-duration":"No reviewed work estimate",
  "unknown-deadline":"No reviewed deadline",
  "capacity":"Insufficient time within the reviewed window",
  "deadline-passed":"The reviewed deadline has passed",
  "starts-after-window":"The reviewed work starts after this proposal",
  "different-human-times":"Related reviews give different times",
  "different-human-dates":"Related reviews give different dates",
  "related-records-require-selection":"Related reviews need a choice before scheduling",
  "fixed-overlap":"Overlaps another fixed commitment",
}));

function validCanvasDayPlan(plan, expectedMinutes, exclusion) {
  const keys = ["start","end","blocks","omitted_blocks","assignment_minutes","remaining_minutes","needs_review",
    "notices","omitted_notices","unavailable_inputs","assignment_room","other_notice_counts"];
  if (exclusion) keys.push("work_exclusion");
  if (!localPlanKeys(plan,keys) ||
      !localWindowTime(plan.start,false) || !localWindowTime(plan.end,false) ||
      Date.parse(plan.end) - Date.parse(plan.start) !== 86400000 ||
      !Number.isInteger(plan.assignment_minutes) || plan.assignment_minutes !== expectedMinutes ||
      !Number.isInteger(plan.remaining_minutes) || plan.remaining_minutes < 0 ||
      plan.remaining_minutes > plan.assignment_minutes || typeof plan.needs_review !== "boolean" ||
      !Number.isInteger(plan.assignment_room) || plan.assignment_room > plan.assignment_minutes ||
      plan.assignment_room < plan.assignment_minutes - plan.remaining_minutes ||
      !Number.isInteger(plan.omitted_blocks) || plan.omitted_blocks < 0 || plan.omitted_blocks > 300 ||
      !Array.isArray(plan.blocks) || plan.blocks.length > 12) return false;
  if (!Array.isArray(plan.notices) || plan.notices.length > 6 ||
      !Number.isInteger(plan.omitted_notices) || plan.omitted_notices < 0 || plan.omitted_notices > 1000 ||
      !Number.isInteger(plan.unavailable_inputs) || plan.unavailable_inputs < 0 || plan.unavailable_inputs > 100 ||
      plan.needs_review !== Boolean(plan.notices.length || plan.omitted_notices || plan.unavailable_inputs)) return false;
  const counts = plan.other_notice_counts;
  if (!counts || typeof counts !== "object" || Array.isArray(counts)) return false;
  const groups = Object.entries(counts);
  if ((groups.length && plan.notices.length !== 6) ||
      groups.some(([reason,count]) => !canvasDayNotice.has(reason) || !Number.isInteger(count) || count < 1 || count > 1000) ||
      groups.reduce((total,[,count]) => total + count, 0) !== plan.omitted_notices) return false;
  for (const row of plan.notices) {
    if (!localPlanKeys(row, ["title","reason","minutes","selected_canvas"]) || typeof row.title !== "string" ||
        !row.title.trim() || !utf8Size(row.title) || utf8Size(row.title) > 96 ||
        !canvasDayNotice.has(row.reason) || typeof row.selected_canvas !== "boolean" ||
        (row.minutes !== null && (!Number.isInteger(row.minutes) || row.minutes < 1 || row.minutes > 2880))) return false;
  }
  const selectedNotices = plan.notices.filter(row => row.selected_canvas);
  if (plan.remaining_minutes ? selectedNotices.length !== 1 ||
      !["capacity","deadline-passed","starts-after-window"].includes(selectedNotices[0].reason) ||
      selectedNotices[0].minutes !== plan.remaining_minutes : selectedNotices.length !== 0) return false;
  if (exclusion && (!localPlanKeys(plan.work_exclusion, ["start","end"]) ||
      plan.work_exclusion.start !== exclusion.start || plan.work_exclusion.end !== exclusion.end ||
      exclusion.start < plan.start || exclusion.end > plan.end)) return false;
  let shownMinutes = 0;
  for (const block of plan.blocks) {
    if (!localPlanKeys(block, ["title","start","end","kind","selected_canvas"]) ||
        typeof block.title !== "string" || !block.title.trim() || utf8Size(block.title) > 256 ||
        !localWindowTime(block.start,false) || !localWindowTime(block.end,false) ||
        block.start >= block.end || block.start >= plan.end || block.end <= plan.start ||
        typeof block.selected_canvas !== "boolean" || !["fixed","work"].includes(block.kind) ||
        (block.kind === "work" && (block.start < plan.start || block.end > plan.end ||
          (exclusion && block.start < exclusion.end && block.end > exclusion.start)))) return false;
    if (block.selected_canvas) {
      const minutes = (Date.parse(block.end) - Date.parse(block.start)) / 60000;
      if (block.kind !== "work" || !Number.isInteger(minutes)) return false;
      shownMinutes += minutes;
    }
  }
  const placed = plan.assignment_minutes - plan.remaining_minutes;
  return plan.omitted_blocks ? shownMinutes <= placed : shownMinutes === placed;
}

async function showSavedCanvasAssignments(next = null, previousOrigin = null) {
  const bridge = canvasAssignmentBridge();
  if (!bridge) { addNote("Open the native VANCE window to review saved Canvas assignments."); return; }
  if (chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy || microphone?.active) return;
  retireCanvasAssignmentPlanning();
  const chat = chatTicket, generation = accountSetupGeneration;
  const connection = canvasConnectionRevision;
  const sameView = () => chat === chatTicket && generation === accountSetupGeneration &&
    connection === canvasConnectionRevision;
  chatBusy = true;
  updateCompanionControls();
  try {
    const view = await bridge.postMessage(next ? {saved_next_ticket:next} : {canvas_action:"saved-assignments"});
    if (!sameView()) return;
    const expectedOrigin = previousOrigin || selectedCanvasOrigin;
    if (!validSavedCanvasAssignments(view, expectedOrigin)) {
      const message = "Saved assignments are unavailable. Connect the matching Canvas account and try again.";
      if (next || !canSetUpCanvas) { addNote(message); return; }
      const item = addEntry("chat-assistant", "Saved Canvas assignments", message, "");
      const setup = document.createElement("button");
      setup.type = "button";
      setup.textContent = "Show Canvas connection options";
      const selection = {retire() { setup.disabled = true; }};
      activeSavedCanvasAssignments = selection;
      localSourceAction(setup, showCanvasConnectionOptions,
        () => sameView() && activeSavedCanvasAssignments === selection);
      item.append(setup);
      return;
    }
    const item = addEntry("chat-assistant", "Saved Canvas assignments",
      view.items.length ? "Review assignments saved on this Mac for the current Canvas account." :
        "There are no saved assignments in this selection.", view.origin + " · Local records");
    const controls = [];
    const selection = {retire() { for (const node of controls) node.disabled = true; }};
    activeSavedCanvasAssignments = selection;
    const current = () => sameView() && activeSavedCanvasAssignments === selection;
    const act = async (row, action, fields = {}, savedWindow = null) => {
      if (!current() || chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy || microphone?.active) return;
      selection.retire();
      activeSavedCanvasAssignments = null;
      chatBusy = true;
      updateCompanionControls();
      try {
        if (savedWindow) {
          const review = await request({cmd:"canvas-work-window-review",...savedWindow});
          if (!sameView()) return;
          if (!localPlanKeys(review, ["status","ticket","work_exclusion"]) ||
              review.status !== "canvas-work-window-ready" || typeof review.ticket !== "string" ||
              !/^[a-f0-9]{32}$/.test(review.ticket) ||
              !localPlanKeys(review.work_exclusion, ["start","end"]) ||
              review.work_exclusion.start !== savedWindow.start || review.work_exclusion.end !== savedWindow.end) {
            addNote("This saved time window is no longer available for the day proposal. Review your saved assignments again.");
            return;
          }
          fields = {work_exclusion:review.work_exclusion,window_ticket:review.ticket};
        }
        if (["plan", "withdraw", "forget", "reminder-save", "reminder-remove"].includes(action))
          retireCanvasBriefingReminders();
        const result = await bridge.postMessage({saved_assignment_ticket:row.ticket,saved_action:action,...fields});
        if (!sameView()) return;
        if (action.startsWith("reminder-")) {
          const reminder = result?.reminder;
          const valid = result?.profile === "canvas-saved-assignment-reminder-v1" &&
            result.ticket === row.ticket && result.action === action &&
            (reminder === null || (localPlanKeys(reminder, ["day","zone"]) &&
              validReviewedDateChoice(reminder.day, reminder.zone))) &&
            (action !== "reminder-save" || (reminder?.day === fields.day && reminder.zone === fields.zone)) &&
            (action !== "reminder-remove" || reminder === null);
          if (!valid) {
            addNote("The reminder change could not be confirmed. Reopen saved assignments to check.");
          } else if (reminder) {
            addNote("Local reminder for " + row.title + " on " + reminder.day + " in " + reminder.zone +
              ". Notification delivery is unavailable.");
          } else {
            addNote(action === "reminder-remove" ? "Local reminder removed." : "No local reminder is saved.");
          }
          return;
        }
        if (action === "day") {
          if (result?.profile !== "canvas-saved-assignment-day-v1" || result.ticket !== row.ticket ||
              !validCanvasDayPlan(result.plan,row.planning_summary.minutes,fields.work_exclusion)) {
            addNote("The day proposal could not be confirmed. Reopen the saved assignment to review it.");
            return;
          }
          const plan = result.plan;
          const placed = plan.assignment_minutes - plan.remaining_minutes;
          const lines = [plan.start + " to " + plan.end,
            placed + " of " + plan.assignment_minutes + " minutes placed for " + row.title + "."];
          if (plan.remaining_minutes && plan.notices.find(notice => notice.selected_canvas)?.reason === "capacity") {
            if (plan.assignment_room < plan.assignment_minutes)
              lines.push("Up to " + plan.assignment_room + " minutes fit after fixed commitments and any time you kept free.");
            if (plan.assignment_room > placed)
              lines.push("Up to " + (plan.assignment_room - placed) + " more minutes could fit without the other reviewed work.");
          }
          if (plan.work_exclusion) lines.push("Flexible work kept out of " + plan.work_exclusion.start +
            " to " + plan.work_exclusion.end + "." +
            (savedWindow ? " Your saved window was used for this proposal only." :
              fields.calendar_receipt ? " The reviewed Google Calendar time was used for this proposal only." : ""));
          if (plan.unavailable_inputs) lines.push(plan.unavailable_inputs +
            (plan.unavailable_inputs === 1 ? " reviewed input was unavailable." : " reviewed inputs were unavailable."));
          if (plan.omitted_blocks) lines.push("Showing " + plan.blocks.length + " blocks. " + plan.omitted_blocks + " more are outside this display.");
          const entry = addEntry("chat-assistant", "Day proposal with Canvas", lines.join("\n"),
            "One selected Canvas review and current local planning inputs · Proposal only");
          if (plan.blocks.length) {
            const list = document.createElement("ol");
            for (const block of plan.blocks) {
              const item = document.createElement("li");
              item.textContent = block.start + " to " + block.end + " · " + block.title +
                (block.selected_canvas ? " · Selected Canvas assignment" : block.kind === "fixed" ? " · Fixed commitment" : "");
              list.append(item);
            }
            entry.append(list);
          }
          if (plan.notices.length) {
            const issues = document.createElement("ul");
            issues.setAttribute("aria-label", "Planning issues");
            for (const notice of plan.notices) {
              const item = document.createElement("li");
              const source = notice.selected_canvas ? "Selected Canvas assignment" : "Local review";
              item.textContent = notice.title + " · " + source + " · " + canvasDayNotice.get(notice.reason) +
                (notice.minutes === null ? "" : " · " + notice.minutes + " minutes unplaced");
              issues.append(item);
            }
            entry.append(issues);
          }
          if (plan.omitted_notices) {
            const details = document.createElement("details");
            const summary = document.createElement("summary");
            summary.textContent = (plan.omitted_notices === 1 ? "More planning issue" : "More planning issues") +
              " (" + plan.omitted_notices + ")";
            const groups = document.createElement("ul");
            for (const [reason,label] of canvasDayNotice) {
              if (!Object.hasOwn(plan.other_notice_counts, reason)) continue;
              const item = document.createElement("li");
              item.textContent = plan.other_notice_counts[reason] + " · " + label;
              groups.append(item);
            }
            details.append(summary,groups);
            entry.append(details);
          }
          if (plan.unavailable_inputs || plan.omitted_notices || plan.notices.some(notice => !notice.selected_canvas))
            offerReviewedPlanningInputs(entry, () => chat === chatTicket, chat);
          if (plan.remaining_minutes) {
            const revisit = document.createElement("button");
            revisit.type = "button";
            revisit.textContent = "Review saved Canvas assignments";
            revisit.addEventListener("click", async () => {
              if (!sameView() || revisit.disabled || chatBusy || startBusy || obligationBusy ||
                  attachmentBusy || asrBusy || microphone?.active) return;
              revisit.disabled = true;
              await showSavedCanvasAssignments();
            });
            entry.append(revisit);
          }
          const selected = plan.blocks.filter(block => block.selected_canvas);
          const minutesShown = selected.reduce((total,block) =>
            total + (Date.parse(block.end) - Date.parse(block.start)) / 60000, 0);
          if (canSetUpGoogleCalendar && selected.length && minutesShown === placed)
            offerSavedAssignmentCalendarComparison(entry, selected, chat);
          return;
        }
        if (action === "propose") {
          const block = result?.block;
          if (result?.profile !== "canvas-saved-assignment-proposal-v1" || result.ticket !== row.ticket ||
              result.start !== fields.start || result.end !== fields.end ||
              !Number.isInteger(result.remaining_minutes) || result.remaining_minutes < 0 || result.remaining_minutes > 2880 ||
              (block === null ? !result.remaining_minutes :
                !localWindowTime(block?.start,false) || !localWindowTime(block?.end,false) ||
                block.start < fields.start || block.start >= block.end || block.end > fields.end)) {
            addNote("This proposal was unavailable or the saved planning review changed."); return;
          }
          const resultText = block ? "Possible work from " + block.start + " to " + block.end + "." :
            "No work fits in this window before your confirmed deadline.";
          const remaining = result.remaining_minutes ? " " + result.remaining_minutes + " minutes remain unplaced." : "";
          const proposal = addEntry("chat-assistant", "Assignment work proposal", resultText + remaining,
            "Uses this saved planning review only · Does not check your calendar or create an event");
          if (block && canSetUpGoogleCalendar) offerSavedAssignmentCalendarComparison(proposal, [block], chat);
          return;
        }
        if (result?.profile !== "canvas-saved-assignment-change-v1" || result.ticket !== row.ticket ||
            result.action !== action || (action === "plan" ? typeof result.schedule_eligible !== "boolean" :
              result.schedule_eligible !== null)) {
          addNote("No change was confirmed. Say ‘show saved Canvas assignments’ to check the current state."); return;
        }
        addNote(action === "forget" ? "This assignment is excluded from future retrieval. Old copies may remain." :
          action === "withdraw" ? "Removed the planning input. The saved assignment remains." :
          result.schedule_eligible ? "Saved your confirmed planning input. No event or message was created." :
            "Saved the planning review. It does not have enough information for a proposed schedule.");
      } catch {
        if (sameView()) addNote("The change could not be confirmed. Reopen saved assignments to check the current state.");
      } finally {
        if (chat === chatTicket) { chatBusy = false; updateCompanionControls(); }
      }
    };
    const control = (parent, caption, handler) => {
      const button = document.createElement("button");
      button.type = "button"; button.textContent = caption;
      button.addEventListener("click", handler);
      parent.append(button); controls.push(button);
    };
    for (const row of view.items) {
      const section = document.createElement("section");
      const title = document.createElement("h3");
      title.textContent = row.title;
      const info = document.createElement("p");
      info.textContent = "Course " + row.course_id + " · Assignment " + row.assignment_id +
        (row.due_state === "value" ? " · Canvas reported " + row.due_at : " · No exact Canvas deadline shown") +
        (row.planning_reviewed ? " · Planning reviewed" : "");
      section.append(title, info);
      const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
      if (row.due_state === "value" && workFitTimestamp(row.due_at) && zone) {
        const label = document.createElement("label");
        label.textContent = "Local reminder date in " + zone;
        const day = document.createElement("input");
        day.type = "date";
        label.append(day);
        section.append(label);
        controls.push(day);
        control(section, "Review saving local reminder", () => {
          if (!current()) return;
          if (!validReviewedDateChoice(day.value, zone)) {
            addNote("Choose a valid reminder date.");
            return;
          }
          return act(row, "reminder-save", {day:day.value,zone});
        });
      }
      control(section, "Check local reminder", () => act(row, "reminder-read"));
      control(section, "Review removing local reminder", () => act(row, "reminder-remove"));
      if (row.planning_summary) {
        const summary = row.planning_summary;
        const details = document.createElement("p");
        details.textContent = "Your planning review: " + (summary.minutes === null ? "no estimate" : summary.minutes + " minutes") +
          (summary.earliest ? " · Earliest " + summary.earliest : "") +
          (summary.deadline ? " · Deadline " + summary.deadline : "") +
          (summary.schedule_eligible ? "" : " · Needs more review to propose work");
        section.append(details);
      }
      let opened = false;
      control(section, row.planning_reviewed ? "Review new planning details" : "Review for planning", () => {
        if (!current() || opened) return;
        opened = true;
        const form = document.createElement("fieldset");
        const hint = document.createElement("legend");
        hint.textContent = "Confirm your work window and effort. These values are separate from the Canvas deadline.";
        form.append(hint);
        const field = (name, type, placeholder) => {
          const label = document.createElement("label"), input = document.createElement("input");
          label.textContent = name + " ";
          input.type = type; input.placeholder = placeholder;
          label.append(input); form.append(label); controls.push(input);
          return input;
        };
        const earliest = field("Earliest (UTC)", "text", "2030-12-03T12:30:00Z");
        const deadline = field("Deadline (UTC)", "text", "2030-12-03T16:30:00Z");
        const effort = field("Minutes of work", "number", "45");
        effort.min = "5"; effort.max = "720"; effort.step = "1";
        const choose = (caption, options) => {
          const label = document.createElement("label"), select = document.createElement("select");
          label.textContent = caption + " "; select.setAttribute("aria-label", caption);
          for (const [value,text] of [["","Choose one"],...options]) {
            const option = document.createElement("option"); option.value = value; option.textContent = text;
            select.append(option);
          }
          label.append(select); form.append(label); controls.push(select);
          return select;
        };
        const applies = choose("Does this assignment apply to you?", [["applicable","Yes"],
          ["unknown","I'm not sure"],["contingent","It depends on a condition"]]);
        const signup = choose("Signup needed before work?", [["not-required","No"],["pending","Signup still pending"],
          ["unknown","I'm not sure"]]);
        const status = document.createElement("p");
        status.setAttribute("role", "status");
        form.append(status);
        control(form, "Review exact planning details", () => {
          const from = earliest.value.trim(), until = deadline.value.trim(), minutes = Number(effort.value);
          if (!localWindowTime(from) || !localWindowTime(until) || Date.parse(until) <= Date.parse(from) ||
              !Number.isInteger(minutes) || minutes < 5 || minutes > 720) {
            status.textContent = "Use UTC times such as 2030-12-03T12:30:00Z, a later deadline, and 5–720 minutes.";
            return;
          }
          if (!["applicable","unknown","contingent"].includes(applies.value) ||
              !["not-required","pending","unknown"].includes(signup.value)) {
            status.textContent = "Choose whether the assignment applies and whether signup is needed.";
            return;
          }
          void act(row,"plan",{earliest:from,deadline:until,minutes,applicability:applies.value,signup:signup.value});
        });
        section.append(form);
      });
      if (row.planning_reviewed) {
        if (row.planning_summary.schedule_eligible) {
          control(section, "Review for my day", () => void act(row,"day"));
          const calendar = activeCalendarComparison;
          if (calendar?.ticket === chat && calendar.reviewedWindows().length) {
            let openedCalendar = false;
            control(section, "Review a busy time from Google Calendar", () => {
              if (!current() || openedCalendar || activeCalendarComparison !== calendar) return;
              const intervals = calendar.reviewedWindows();
              if (!intervals.length) { addNote("Review a current Google Calendar window first."); return; }
              openedCalendar = true;
              const choice = document.createElement("fieldset"), prompt = document.createElement("legend");
              prompt.textContent = "Choose one busy interval. Times are shown in UTC.";
              choice.append(prompt);
              for (const interval of intervals) {
                control(choice, "Keep " + interval.start + " to " + interval.end + " free", () => {
                  if (activeCalendarComparison !== calendar ||
                      !calendar.reviewedWindows().some(w => w.start === interval.start && w.end === interval.end)) {
                    addNote("Review a current Google Calendar window first.");
                    return;
                  }
                  if (!current() || chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy || microphone?.active) return;
                  calendar.retireAssignmentReview();
                  void act(row,"day",{work_exclusion:interval,calendar_receipt:calendar.receipt});
                });
              }
              section.append(choice);
            });
          }
          let openedSavedWindow = false;
          control(section, "Review a saved time to keep free", async () => {
            if (!current() || openedSavedWindow || chatBusy || startBusy || obligationBusy ||
                attachmentBusy || asrBusy || microphone?.active) return;
            openedSavedWindow = true;
            chatBusy = true;
            updateCompanionControls();
            try {
              const result = await request({cmd:"planning-preference-list"});
              if (!current()) return;
              if (!validPlanningPreferences(result,"planning-preference-list")) {
                addNote("Saved time windows are unavailable."); return;
              }
              if (!result.records.length) {
                addNote("No saved time windows. You can enter a one-time window above."); return;
              }
              const choice = document.createElement("fieldset"), prompt = document.createElement("legend");
              prompt.textContent = "Choose one saved window to review. Only its times are used.";
              choice.append(prompt);
              for (const saved of result.records)
                control(choice, "Review " + saved.start + " to " + saved.end,
                  () => void act(row,"day",{},saved));
              section.append(choice);
            } catch {
              if (current()) addNote("Saved time windows are unavailable.");
            } finally {
              if (chat === chatTicket) {chatBusy=false;updateCompanionControls();}
            }
          });
          let openedExclusion = false;
          control(section, "Review a time to keep free", () => {
            if (!current() || openedExclusion) return;
            openedExclusion = true;
            const form = document.createElement("fieldset");
            const hint = document.createElement("legend");
            hint.textContent = "Keep flexible work out of one time window in your next 24 hours.";
            form.append(hint);
            const inputs = ["Keep free from (UTC)","Keep free until (UTC)"].map((name,index) => {
              const label = document.createElement("label"), input = document.createElement("input");
              label.textContent = name + " ";
              input.type = "text"; input.placeholder = index ? "2030-12-03T15:00:00Z" : "2030-12-03T14:00:00Z";
              label.append(input); form.append(label); controls.push(input);
              return input;
            });
            const status = document.createElement("p"); status.setAttribute("role","status"); form.append(status);
            control(form, "Review day proposal and time window", () => {
              const [start,end] = inputs.map(input => input.value.trim());
              const span = Date.parse(end) - Date.parse(start);
              if (!localWindowTime(start) || !localWindowTime(end) || !(span > 0 && span <= 86400000)) {
                status.textContent = "Enter two UTC minute times, up to 24 hours apart."; return;
              }
              void act(row,"day",{work_exclusion:{start,end}});
            });
            section.append(form);
          });
        }
        let openedProposal = false;
        if (row.planning_summary.schedule_eligible) control(section, "Propose work in a window", () => {
          if (!current() || openedProposal) return;
          openedProposal = true;
          const form = document.createElement("fieldset");
          const hint = document.createElement("legend");
          hint.textContent = "Choose a window of up to 48 hours. This checks only this assignment.";
          form.append(hint);
          const inputs = ["Window starts (UTC)","Window ends (UTC)"].map((name, index) => {
            const label = document.createElement("label"), input = document.createElement("input");
            label.textContent = name + " ";
            input.type = "text"; input.placeholder = index ? "2030-12-03T17:00:00Z" : "2030-12-03T12:00:00Z";
            label.append(input); form.append(label); controls.push(input);
            return input;
          });
          const status = document.createElement("p"); status.setAttribute("role", "status"); form.append(status);
          control(form, "Propose assignment work", () => {
            const [start,end] = inputs.map(input => input.value.trim());
            const span = Date.parse(end) - Date.parse(start);
            if (!localWindowTime(start) || !localWindowTime(end) || !(span > 0 && span <= 48 * 3600000)) {
              status.textContent = "Enter two exact UTC minute times, up to 48 hours apart."; return;
            }
            void act(row,"propose",{start,end});
          });
          section.append(form);
        });
        control(section, "Review removing planning input", () => void act(row,"withdraw"));
      }
      control(section, "Review forgetting assignment", () => void act(row,"forget"));
      item.append(section);
    }
    if (view.next_ticket) control(item, "Show older saved assignments", () => {
      if (current()) return showSavedCanvasAssignments(view.next_ticket, view.origin);
    });
  } catch {
    if (sameView()) addNote("Saved Canvas assignments could not be read.");
  } finally {
    if (chat === chatTicket) { chatBusy = false; updateCompanionControls(); }
  }
}

function validCanvasPlanningClaims(claims) {
  return claims && typeof claims === "object" && Object.keys(claims).length === 3 &&
    typeof claims.title === "string" && claims.title.trim() && claims.title.length <= 256 &&
    (claims.due_state === "value" ? typeof claims.due_at === "string" &&
      /^[0-9TZ:.+-]{20,35}$/.test(claims.due_at) : ["missing", "null"].includes(claims.due_state) &&
      claims.due_at === null);
}

function selectCanvasQuestion(text, number) {
  const lines = text.split(/\r\n|[\r\n\u0085\u2028\u2029]/u);
  const heading = /^\s*(?:question\s+([1-9][0-9]{0,2})(?=\s*$|\s*[:)]|\s*[.-](?!\s*\d))|([1-9][0-9]{0,2})[.)]\s+)/i;
  const marks = [];
  for (const [index, line] of lines.entries()) {
    const match = heading.exec(line);
    if (match) marks.push({number:match[1] || match[2], index});
  }
  const matches = marks.filter(mark => mark.number === number);
  if (matches.length !== 1) return {ambiguous: matches.length > 1};
  const mark = matches[0];
  return {start: mark.index, end: marks[marks.indexOf(mark) + 1]?.index ?? lines.length, lines};
}

function retireCanvasQuestionReview() {
  currentCanvasQuestions = null;
  if (activeCanvasLineInspector) activeCanvasLineInspector.disabled = true;
  activeCanvasLineInspector = null;
  retireCanvasLinePicker();
}

function retireCanvasLinePicker() {
  activeCanvasLinePicker?.retire();
  activeCanvasLinePicker = null;
}

async function explainCanvasAssignmentLines(view, first, last, text) {
  if (!currentCanvasQuestionView(view) || chatBusy) return false;
  const count = view.text.split(/\r\n|[\r\n\u0085\u2028\u2029]/u).length;
  if (!Number.isInteger(first) || !Number.isInteger(last) ||
      first < 1 || last < first || last > Math.min(count,100) || last-first >= 40) {
    addNote("Choose up to 40 consecutive lines within the first 100 lines of this assignment.");
    return false;
  }
  if (!/^[a-f0-9]{32}$/.test(view.approval || "")) {
    addNote("Read the Canvas assignment again to review local processing for these lines.");
    return false;
  }
  await readCanvasAssignment(text, view.assignment, view.course, true, false,
    {view,range:[first,last],start:first-1,end:last});
  return true;
}

function currentCanvasQuestionView(view) {
  return currentCanvasQuestions === view && view?.chat === chatTicket &&
    view.generation === accountSetupGeneration;
}

function showCanvasAssignmentLines(view) {
  if (!currentCanvasQuestionView(view) || chatBusy) return;
  retireCanvasLinePicker();
  const lines = view.text.split(/\r\n|[\r\n\u0085\u2028\u2029]/u);
  const max = Math.min(lines.length,100);
  const entry = addEntry("chat-assistant", "Canvas assignment lines",
    lines.slice(0,max).map((line,index) => (index+1) + ". " + line).join("\n"),
    "Canvas course " + view.course + " · Assignment " + view.assignment + " · " + view.origin +
      (lines.length > max ? " · Showing the first " + max + " lines" : ""));
  if (!/^[a-f0-9]{32}$/.test(view.approval || "")) return;
  const group = document.createElement("fieldset");
  const legend = document.createElement("legend");
  legend.textContent = "Choose up to 40 lines for a local explanation";
  group.append(legend);
  const input = (name) => {
    const label = document.createElement("label"), field = document.createElement("input");
    label.textContent = name + " ";
    field.type = "text";
    field.inputMode = "numeric";
    field.size = 4;
    field.maxLength = 3;
    label.append(field);
    group.append(label);
    return field;
  };
  const first = input("First line"), last = input("Last line (optional)");
  const review = document.createElement("button");
  review.type = "button";
  review.textContent = "Review local explanation";
  const state = {retire() { first.disabled = last.disabled = review.disabled = true; }};
  activeCanvasLinePicker = state;
  review.addEventListener("click", async () => {
    if (activeCanvasLinePicker !== state || review.disabled || !currentCanvasQuestionView(view)) return;
    const parse = value => /^[1-9][0-9]{0,2}$/.test(value.trim()) ? Number(value) : NaN;
    const a = parse(first.value), b = last.value.trim() ? parse(last.value) : a;
    const label = a === b ? "line " + a : "lines " + a + " to " + b;
    await explainCanvasAssignmentLines(view,a,b,"Explain " + label + " from this assignment.");
  });
  group.append(review);
  entry.append(group);
}

function currentCanvasAssignmentForQuestions() {
  if (currentCanvasQuestionView(currentCanvasQuestions)) return currentCanvasQuestions;
  addNote("Read a Canvas assignment in this chat first.");
  return null;
}

function canvasQuestionNumber(value) {
  if (/^[1-9][0-9]{0,2}$/.test(value)) return value;
  const [tens,unit]=value.toLowerCase().split(/[- ]/);
  const simple=spokenOptionIndex(tens)+1;
  if (!unit && simple>0) return String(simple);
  const decades=["twenty","thirty","forty","fifty","sixty","seventy","eighty","ninety"];
  const index=decades.indexOf(tens), digit=unit ? spokenOptionIndex(unit)+1 : 0;
  return index>=0 && (!unit || digit>=1 && digit<=9) ? String((index+2)*10+digit) : null;
}

function reviewedCanvasQuestion(number) {
  const view = currentCanvasAssignmentForQuestions();
  if (!view) return null;
  const question = selectCanvasQuestion(view.text, number);
  if (!question.lines) {
    addNote(question.ambiguous ? "The instructions repeat that question number. Check the original assignment to choose the right one." :
      "I couldn’t find that question number in the reviewed instructions. Check the original assignment for the question text.");
    addNote("Say ‘Show assignment lines’, then choose an exact range, such as ‘Explain lines 4 to 6 from this assignment’.");
    return null;
  }
  return {view, ...question};
}

function showCanvasAssignmentQuestion(number) {
  const selected = reviewedCanvasQuestion(number);
  if (!selected) return;
  const {view, start, end, lines} = selected;
  addEntry("chat-assistant", "Question " + number + " in Canvas", lines.slice(start, end).join("\n").trimEnd(),
    "Canvas course " + view.course + " · Assignment " + view.assignment + " · Extracted description line " + (start + 1) + " · " + view.origin);
}

function offerAssignmentChromeNavigation(entry,result,view,bridge) {
  const receipt=result.assignment_navigation_ticket;
  if (!/^[a-f0-9]{32}$/.test(receipt || "")) return;
  let expected;
  try {
    const origin=new URL(view.origin);
    if (origin.protocol!=="https:" || origin.origin!==view.origin) return;
    expected=view.origin+"/courses/"+view.course+"/assignments/"+view.assignment;
  } catch { return; }
  const open=document.createElement("button");
  open.type="button";
  open.textContent="Open this Canvas assignment in Chrome";
  const current=()=>currentCanvasQuestionView(view);
  view.openChrome=async()=>{
    if (!current() || chatBusy || open.disabled) return;
    open.disabled=true;
    chatBusy=true;
    updateCompanionControls();
    try {
      const response=await bridge.postMessage({assignment_navigation_ticket:receipt});
      if (!current()) return;
      if (localPlanKeys(response,["profile","origin","course_id","assignment_id","url","status"]) &&
          response.profile==="canvas-assignment-navigation-v1" && response.origin===view.origin &&
          response.course_id===view.course && response.assignment_id===view.assignment &&
          response.url===expected && response.status==="launch-requested") {
        addNote("Chrome accepted the request to open this Canvas assignment. Check Chrome for the page or a sign-in prompt.");
      } else addNote("The assignment opening was canceled or Chrome could not open it.");
    } catch {
      if (current()) addNote("The Canvas assignment could not be opened in Chrome.");
    } finally {
      if (view.chat===chatTicket) {chatBusy=false;updateCompanionControls();}
    }
  };
  open.addEventListener("click",view.openChrome);
  entry.append(open);
}

function offerAssignmentProfessorDraft(entry, {professor_ticket: approval, origin, course_id: course, assignment_id: assignment},
    bridge, chat, deadlineReview = null) {
  if (!/^[a-f0-9]{32}$/.test(approval || "")) return;
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Draft a question to this assignment’s instructor";
  const generation = accountSetupGeneration;
  const connection = canvasConnectionRevision;
  const setupChanged = () => generation !== accountSetupGeneration || connection !== canvasConnectionRevision;
  const selection = {chat, retire: () => {button.disabled = true;}, open: async (draftOnly = true, question = null, wording = "") => {
    if (chat !== chatTicket || assignmentProfessorDraft !== selection || chatBusy || button.disabled) return;
    if (setupChanged()) {
      selection.retire();
      assignmentProfessorDraft = null;
      addNote("Read the Canvas assignment again before starting an instructor draft.");
      return;
    }
    button.disabled = true;
    assignmentProfessorDraft = null;
    retireCanvasQuestionReview();
    const ticket = ++chatTicket;
    const topic = (question ? "Question " + question + " about" : "Question about") +
      " Canvas assignment " + assignment;
    const lookup = {ticket,controls:new Set(),course:[],instructor:[],deadlineReview,setupChanged};
    const current = () => ticket === chatTicket && pendingProfessorLookup === lookup && !setupChanged();
    lookup.retireOnCanvasChange = () => {
      if (ticket !== chatTicket || pendingProfessorLookup !== lookup) return;
      retireProfessorLookup();
      addNote("Canvas access changed. Read the assignment again to review its instructor.");
      if (wording) askProfessorCourse(wording,true,topic);
    };
    lookup.releaseStaleLookup = async () => {
      if (setupChanged() && ticket === chatTicket && pendingProfessorLookup === lookup) {
        retireProfessorLookup();
        addNote("Read the Canvas assignment again before reviewing its instructor.");
      }
    };
    pendingProfessorLookup = lookup;
    chatBusy = true;
    updateCompanionControls();
    try {
      const syllabus = await bridge.postMessage({assignment_professor_ticket:approval});
      if (!current()) {
        if (pendingProfessorLookup?.ticket === ticket) retireProfessorWording();
        return;
      }
      if (!validProfessorSyllabus(syllabus, origin, course)) {
        addNote("The syllabus review was unavailable or canceled. Reopen the assignment to try again.");
        return;
      }
      showProfessorSyllabus(syllabus, bridge, ticket, {wording,draftOnly,topic});
    } catch {
      if (current()) addNote("The syllabus review was unavailable.");
    } finally {
      if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
    }
  }};
  assignmentProfessorDraft = selection;
  button.addEventListener("click",() => selection.open());
  entry.append(button);
}

function offerCanvasReminderPreview(item, source, claims, ticket) {
  if (claims.due_state !== "value" || !workFitTimestamp(claims.due_at)) return;
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  if (!zone) return;
  const formatter = new Intl.DateTimeFormat("en-CA", {
    timeZone:zone, calendar:"gregory", numberingSystem:"latn", year:"numeric", month:"2-digit", day:"2-digit"
  });
  const parts = Object.fromEntries(formatter.formatToParts(Date.parse(claims.due_at)).map(part => [part.type, part.value]));
  const deadlineDay = [parts.year, parts.month, parts.day].join("-");
  const today = reviewedDeadlineDay("today", zone);
  if (deadlineDay < today || Date.parse(claims.due_at) <= Date.now()) return;
  const form = document.createElement("form");
  const label = document.createElement("label");
  const day = document.createElement("input");
  label.textContent = "Proposed reminder date in " + zone;
  day.type = "date";
  day.min = today;
  day.max = deadlineDay;
  day.required = true;
  label.append(day);
  const preview = document.createElement("button");
  preview.type = "submit";
  preview.textContent = "Preview assignment reminder";
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  form.append(label, preview, status);
  item.append(form);
  form.addEventListener("submit", event => {
    event.preventDefault();
    const review = lastCanvasDeadlineReview;
    if (ticket !== chatTicket || review?.ticket !== ticket || review.generation !== accountSetupGeneration ||
        review.origin !== source.origin || review.courseId !== source.course_id ||
        review.assignmentId !== source.assignment_id || review.digest !== source.resource_sha256 ||
        review.due !== claims.due_at || Date.now() - review.observed > 300000 ||
        Date.now() < review.observed || Date.parse(claims.due_at) <= Date.now()) {
      status.textContent = "Review the assignment deadline again before previewing a reminder.";
      return;
    }
    if (!validReviewedDateChoice(day.value, zone) || day.value < reviewedDeadlineDay("today", zone) || day.value > deadlineDay) {
      status.textContent = "Choose a date from today through the reviewed deadline date.";
      return;
    }
    status.textContent = "Proposed reminder for " + claims.title + " on " + day.value + " in " + zone +
      ". Canvas reported " + claims.due_at + ". No reminder was saved or scheduled.";
  });
}

async function readCanvasAssignment(text, assignmentId, courseId, explain, planningPreview = false, question = null, listingTicket = null, agendaClaim = null) {
  const priorDeadline = lastCanvasDeadlineReview;
  retireProfessorWording();
  assignmentProfessorDraft?.retire();
  assignmentProfessorDraft = null;
  retireCanvasAssignmentPlanning();
  tutorContext = null;
  chatText.value = "";
  addEntry("chat-user", "You", text, "");
  const bridge = canvasAssignmentBridge();
  if (!bridge) {
    addNote("Open this chat in the native VANCE window to review a Canvas read.");
    return;
  }
  const ticket = chatTicket, generation = accountSetupGeneration;
  const connection = canvasConnectionRevision;
  const sameView = () => ticket === chatTicket && generation === accountSetupGeneration &&
    connection === canvasConnectionRevision;
  chatBusy = true;
  updateCompanionControls();
  try {
    const message = question ? {assignment_professor_ticket:question.view.approval,
      ...(question.number ? {question_number:question.number} : {source_lines:question.range})} :
      listingTicket ? {assignment_list_ticket:listingTicket, assignment_id:assignmentId} :
      {course_id: courseId, assignment_id: assignmentId};
    if (explain && !question) message.explain = true;
    if (planningPreview) message.planning_preview = true;
    const result = await bridge.postMessage(message);
    if (!sameView()) return;
    if (!result || result.profile !== "canvas-tutoring-text-v1" ||
        result.course_id !== courseId || result.assignment_id !== assignmentId ||
        (result.question_number ?? null) !== (question?.number ?? null) ||
        (question?.range ? !Array.isArray(result.source_lines) || result.source_lines.length !== 2 ||
          result.source_lines.some((line,index) => line !== question.range[index]) :
          Object.hasOwn(result,"source_lines")) ||
        (question && (result.origin !== question.view.origin || result.resource_sha256 !== question.view.digest ||
          result.text !== question.view.text)) ||
        result.locator !== "/description" || !/^[a-f0-9]{64}$/.test(result.resource_sha256) ||
        typeof result.origin !== "string" || typeof result.text !== "string" ||
        !Number.isInteger(result.omitted_link_destinations) || Boolean(result.explanation) !== explain ||
        Object.hasOwn(result, "planning_claims") !== planningPreview ||
        (planningPreview && !validCanvasPlanningClaims(result.planning_claims))) {
      if (question) {
        addNote("No question explanation was returned. If the assignment changed or the review expired, read it again before retrying.");
        return;
      }
      addNote(explain ? "No Canvas explanation was returned. Check the connection and local AI status, or request the instructions alone." : "No Canvas instructions were returned. Check the connection or try a new request.");
      return;
    }
    const links = result.omitted_link_destinations;
    if (!planningPreview) currentCanvasQuestions = {chat:ticket, generation, course:courseId, assignment:assignmentId,
      origin:result.origin, text:result.text, approval:result.professor_ticket, digest:result.resource_sha256};
    const instructions = addEntry("chat-assistant", "Canvas instructions", result.text,
      `Course ${courseId} · Assignment ${assignmentId} · ${result.origin} · ${result.locator} · SHA-256 ${result.resource_sha256}`);
    if (planningPreview) {
      const claims = result.planning_claims;
      if (claims.due_state === "value" && workFitTimestamp(claims.due_at)) {
        lastCanvasDeadlineReview = {ticket, generation, origin:result.origin, courseId, assignmentId,
          digest:result.resource_sha256, due:claims.due_at, observed:Date.now()};
      }
      const deadline = claims.due_state === "value" ? `Canvas reported deadline: ${claims.due_at}${claims.due_at.endsWith("-00:00") ? " (local offset unknown)" : ""}` :
        claims.due_state === "null" ? "Canvas reported no deadline." : "Canvas did not return a deadline field.";
      const planningDetails = addEntry("chat-assistant", "Canvas planning details", `${claims.title}\n${deadline}`,
        "Reported by Canvas for this chat. Confirm the deadline and enter the time you want to plan around.");
      if (agendaClaim && (agendaClaim.due_state !== claims.due_state ||
          (claims.due_state === "value" && agendaClaim.due_at !== claims.due_at))) {
        addNote("The assignment read returned a different deadline value from the agenda. Review the latest Canvas report.");
      } else {
        offerCanvasReminderPreview(planningDetails, result, claims, ticket);
      }
      offerCanvasAssignmentSave(planningDetails, result, bridge, ticket);
    }
    if (!explain) offerCanvasAssignmentPlanning(instructions, result, bridge, ticket);
    let instructorDraftAnchor = instructions;
    if (explain) {
      const model = result.explanation;
      const lines = result.text.split(/\r\n|[\r\n\u0085\u2028\u2029]/u);
      const groups = [model.evidence_ids, model.limit_ids];
      const valid = groups.every(group => Array.isArray(group) && group.length <= 4 &&
        group.every(id => typeof id === "string" && /^u(?:0|[1-9][0-9]?)$/.test(id) &&
          lines[Number(id.slice(1))]?.trim() &&
          (!question || (Number(id.slice(1)) >= question.start && Number(id.slice(1)) < question.end))));
      const ids = valid ? groups.flat() : [];
      if (valid && new Set(ids).size === ids.length && typeof model.answer === "string" &&
          model.answer.trim() && groups[0].length) {
        const heading = question?.number ? "Local explanation of question " + question.number :
          question?.range ? "Local explanation of lines " + question.range.join(" to ") : "Local explanation";
        instructorDraftAnchor = addEntry("chat-assistant", heading,
          model.answer, "Model interpretation of the retrieved instructions");
        for (const [index, group] of groups.entries()) {
          for (const id of group) {
            const line = Number(id.slice(1));
            addEntry("chat-note", index ? "Cited limitation" : "Cited instruction", lines[line],
              `Extracted description line ${line + 1} · SHA-256 ${result.resource_sha256}`);
          }
        }
      } else addNote("Local AI did not return a supported explanation.");
    }
    if (!planningPreview) {
      const view = currentCanvasQuestions;
      const inspect = document.createElement("button");
      inspect.type = "button";
      inspect.textContent = "Show numbered assignment lines";
      activeCanvasLineInspector = inspect;
      inspect.addEventListener("click", () => showCanvasAssignmentLines(view));
      instructions.append(inspect);
      offerAssignmentChromeNavigation(instructions,result,view,bridge);
      const deadline = priorDeadline?.ticket === ticket && priorDeadline.generation === generation &&
        priorDeadline.origin === result.origin &&
        priorDeadline.courseId === courseId && priorDeadline.assignmentId === assignmentId &&
        priorDeadline.digest === result.resource_sha256 ? priorDeadline : null;
      offerAssignmentProfessorDraft(instructorDraftAnchor, result, bridge, ticket, deadline);
    }
    addNote(links ? `Read the available text. ${links} link destination(s) and any external content were omitted.` :
      "Read the available text. Formatting and any external content were not verified.");
  } catch {
    if (sameView()) addNote("The Canvas read was unavailable.");
  } finally {
    if (ticket === chatTicket) {
      chatBusy = false;
      updateCompanionControls();
    }
  }
}

function spokenOptionIndex(value) {
  const words = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(" ");
  return /^\d/.test(value) ? Number(value) - 1 : words.indexOf(value.toLowerCase());
}

const workflowDemoSteps = Object.freeze([
  {spoken:"daily briefing",command:"Show my daily briefing",id:"reviewed-day-briefing",
    label:"Open the daily briefing from current reviewed inputs"},
  {spoken:"planning review queue",command:"Show my planning review queue",id:"reviewed-day-plan",
    label:"Open the planning review queue from current reviewed inputs"},
  {id:"reviewed-plan-on-date", label:"Open the planning review queue for a chosen date and time zone"},
]);
const workflowDemoLimit = 6;
const workflowDemoDuration = 5 * 60 * 1000;

function currentWorkflowDemoView(session) {
  return session.ticket === chatTicket && session.generation === modelTicket &&
    session.setupGeneration === accountSetupGeneration;
}

function currentWorkflowDemo() {
  const session = workflowDemo;
  if (!session) return null;
  const age = Date.now() - session.started;
  if (!currentWorkflowDemoView(session) || age<0 || age>=workflowDemoDuration) {
    workflowDemo = null;
    return null;
  }
  return session;
}

function appendWorkflowDemoDate(row, number, session, invalidate) {
  const date=document.createElement("input"), zone=document.createElement("input");
  date.type="date";date.value="";
  zone.type="text";zone.value="";zone.maxLength=80;zone.placeholder="e.g. America/Chicago";
  const fields=[["Date for step "+number,date],["Time zone for step "+number,zone]];
  for (const [text,input] of fields) {
    const label=document.createElement("label");label.textContent=text;input.setAttribute("aria-label",text);
    label.append(input);row.append(label);
  }
  const validate=document.createElement("button"), result=document.createElement("p");
  validate.type="button";validate.textContent="Check date fields";
  result.setAttribute("role","status");
  const current=()=>workflowDemoPreview === session && currentWorkflowDemoView(session);
  for (const [,input] of fields) input.addEventListener("input",()=>{result.textContent="";invalidate();});
  validate.addEventListener("click",()=>{
    if (!current()) return;
    const zoneName=zone.value.trim();
    result.textContent=validReviewedDateChoice(date.value,zoneName) ?
      "The date and time zone are valid for this preview. No planning view was opened." :
      "Enter a valid calendar date and a named time zone.";
  });
  row.append(validate,result);
  return () => ({day:date.value,zone:zone.value.trim()});
}

function offerWorkflowInputCheck(item, session, steps, result, revision) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Check current reviewed inputs";
  const current = () => workflowDemoPreview === session &&
    currentWorkflowDemoView(session);
  button.addEventListener("click", async () => {
    if (!current() || chatBusy || startBusy || obligationBusy || attachmentBusy ||
        asrBusy || microphone?.active) return;
    const inputs = steps.map(step => step.date?.() ?? null);
    if (inputs.some(date => date && !validReviewedDateChoice(date.day,date.zone))) {
      result.textContent = "Enter a valid date and named time zone for every dated step.";
      return;
    }
    const version = revision();
    const fresh = () => current() && version === revision();
    result.textContent = "Checking current reviewed inputs…";
    button.disabled = true;
    chatBusy = true;
    updateCompanionControls();
    try {
      const summaries = [];
      for (const [index,step] of steps.entries()) {
        const date = inputs[index];
        const response = await request(date ? {cmd:step.id,...date} : {cmd:step.id});
        if (!fresh()) return;
        const reviewed = currentReviewedPlanningList(response,date);
        if (!reviewed || (date && !standardReviewedDateScope(reviewed.data,date))) {
          result.textContent = "Step " + (index+1) + " could not verify the current reviewed inputs.";
          return;
        }
        const count = reviewed.rows.size;
        const omitted = reviewed.data.omitted?.length || 0;
        summaries.push("Step " + (index+1) + " found " + count +
          (count===1 ? " current reviewed item" : " current reviewed items") +
          (omitted ? " and excluded " + omitted + (omitted===1 ? " unavailable item" : " unavailable items") : "") + ".");
      }
      result.textContent = summaries.join(" ") + " This check only read the current local inputs.";
    } catch {
      if (fresh()) result.textContent = "The current reviewed inputs could not be checked.";
    } finally {
      if (current()) button.disabled = false;
      else if (workflowDemoPreview === session && session.setupGeneration !== accountSetupGeneration)
        result.textContent = "Account setup changed. Start a fresh workflow demonstration.";
      if (session.ticket === chatTicket && session.generation === modelTicket) {
        chatBusy = false;
        updateCompanionControls();
      }
    }
  });
  item.append(button,result);
}

function workflowDemoCommand(raw) {
  const input=raw.trim();
  const match=/^(start|finish|stop|discard|cancel) (?:a |the )?(?:local )?workflow demonstration[.!?]?$/i.exec(input);
  const trial=/^demonstrate(?:\s+([\s\S]+?))?[.!?]?$/i.exec(input);
  if (!match && !trial) {
    if (!/^(?:start|finish|stop|discard|cancel) (?:a |the )?(?:local )?workflow demonstration\b/i.test(input)) return null;
    chatText.value="";
    addNote("Use ‘Start workflow demonstration’, ‘Finish workflow demonstration’, or ‘Discard workflow demonstration’. No action ran.");
    return {};
  }
  const action=match?.[1]?.toLowerCase();
  const current=currentWorkflowDemo();
  chatText.value="";
  if (action==="start") {
    if (current) addNote("A workflow demonstration is already open. Finish or discard it before starting another.");
    else {
      workflowDemoPreview=null;
      workflowDemo={ticket:chatTicket,generation:modelTicket,setupGeneration:accountSetupGeneration,
        started:Date.now(),steps:[],unsupported:0};
      addNote("Workflow demonstration started for this chat. Try ‘Demonstrate daily briefing’ or ‘Demonstrate planning review queue’. You can add ‘on’ with an exact date and named time zone to the queue step. Only these explicit local reads can be recorded, for up to five minutes and six steps. No account actions, source contents, or background activity are recorded. Say ‘Finish workflow demonstration’ to preview or ‘Discard workflow demonstration’ to cancel.");
    }
  } else if (action==="discard" || action==="cancel") {
    workflowDemo=null;
    addNote(current ? "Workflow demonstration discarded. Nothing was saved." : "No current workflow demonstration to discard.");
  } else if (!current) {
    addNote("Start a new workflow demonstration first. No action ran.");
  } else if (action==="finish" || action==="stop") {
    workflowDemo=null;
    const item=addEntry("chat-assistant","Workflow demonstration preview",
      current.steps.length ? "Review the steps you demonstrated. They are shown in order." : "No supported steps were recorded.",
      "Current chat only · No saved workflow or replay");
    workflowDemoPreview=current;
    const list=document.createElement("ol");
    const result=document.createElement("p");
    result.setAttribute("role","status");
    let revision=0;
    const invalidate=()=>{revision++;result.textContent="";};
    const steps=[];
    for (const [index,id] of current.steps.entries()) {
      const row=document.createElement("li");
      row.textContent=workflowDemoSteps.find(step=>step.id===id).label;
      const date=id==="reviewed-plan-on-date" ?
        appendWorkflowDemoDate(row,index+1,current,invalidate) : null;
      steps.push({id,date});
      list.append(row);
    }
    if (steps.length) {
      item.append(list);
      offerWorkflowInputCheck(item,current,steps,result,()=>revision);
    }
    if (current.steps.includes("reviewed-plan-on-date")) {
      const details=document.createElement("p");
      details.textContent="Date fields start empty. Values from the demonstration aren’t copied here. Checking these fields only validates the preview.";
      item.append(details);
    }
    if (current.unsupported) {
      const unsupported=document.createElement("p");
      unsupported.textContent=(current.unsupported===workflowDemoLimit ? "At least " : "")+current.unsupported +
        (current.unsupported===1 ? " unsupported request was" : " unsupported requests were") +
        " excluded from the demonstration. No command text was retained.";
      item.append(unsupported);
    }
  } else {
    const detail=trial?.[1] ?? "";
    const date=/^planning review queue on (\d{4}-\d{2}-\d{2}) in ([A-Za-z0-9_+/-]{1,80})$/i.exec(detail);
    const step=date ? {...workflowDemoSteps.find(step=>step.id==="reviewed-plan-on-date"),command:"Show my planning review queue on "+date[1]+" in "+date[2]} :
      workflowDemoSteps.find(candidate=>candidate.spoken===detail.toLowerCase());
    if (!step) {
      current.unsupported=Math.min(workflowDemoLimit,current.unsupported+1);
      addNote("That demonstration step is unsupported. Only the local daily briefing and planning review queue can be demonstrated. No action ran.");
    } else if (current.steps.length>=workflowDemoLimit) {
      addNote("This demonstration already has six steps. Finish or discard it. No action ran.");
    } else return {session:current,step};
  }
  return {};
}

function recordWorkflowDemoStep(demo) {
  if (!demo?.step || currentWorkflowDemo()!==demo.session) return;
  demo.session.steps.push(demo.step.id);
  addNote("Recorded local workflow step " + demo.session.steps.length + " for this demonstration.");
}

async function demonstrateLocalBriefing(demo) {
  const ticket=chatTicket, generation=modelTicket;
  const current=()=>currentWorkflowDemo()===demo.session;
  chatBusy=true;updateCompanionControls();
  addEntry("chat-user","You","Demonstrate daily briefing","");
  try {
    const plan=await request({cmd:demo.step.id});
    if (!current()) return;
    if (!validReviewedDayPlan(plan) || !Array.isArray(plan.effects) || plan.effects.length ||
        !Array.isArray(plan.data?.effects) || plan.data.effects.length) {
      addNote("A current local briefing could not be confirmed. The demonstration step was not recorded.");
      return;
    }
    const item=addEntry("chat-assistant","Daily briefing",dailyBriefing(plan.data,reviewedPlanReply(plan)),
      "Workflow demonstration · Current reviewed inputs only");
    appendEvidence(item,plan.data,"Plan inputs & evidence");
    recordWorkflowDemoStep(demo);
  } catch {
    if (current()) addNote("The local briefing was unavailable. The demonstration step was not recorded.");
  } finally {
    if (ticket===chatTicket && generation===modelTicket) {chatBusy=false;updateCompanionControls();}
  }
}

async function sendChat(event) {
  event.preventDefault();
  if (chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy || Boolean(microphone && microphone.active)) return;
  const rawText = chatText.value;
  const size = utf8Size(rawText);
  if (size === null || !rawText.trim() || size > 1024) {
    addNote("Enter a message within 1024 UTF-8 bytes.");
    return;
  }
  const smsDraft = pendingSMSChatDraft;
  if (smsDraft) {
    if (await confirmCurrentSMSChatDraft(rawText, smsDraft)) await answerSMSChatDraft(rawText, smsDraft);
    return;
  }
  const demo=workflowDemoCommand(rawText);
  if (demo && !demo.step) return;
  const text=demo?.step.command ?? rawText;
  if (demo?.step.id==="reviewed-day-briefing") {
    await demonstrateLocalBriefing(demo);
    return;
  }
  if (/^(what can you do|how can you help|show chat commands)[.!?]?$/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    showChatHelp();
    return;
  }
  if (/^(what local sources can you access|show local source access)[.!?]?$/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    showLocalSourceAccess();
    return;
  }
  if (/^show (?:my )?gmail send activity[.!?]?$/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    await showGmailSendActivity();
    return;
  }
  if (/^show (?:my )?(?:sms|texting) reply activity[.!?]?$/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    await showSMSReplyActivity();
    return;
  }
  if (/^show (?:my )?(?:sms|texting) inbox[.!?]?$/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    await showSMSInbox();
    return;
  }
  if (/^(?:connect|link) (?:my )?google(?: account| workspace)?[.!?]?$/i.test(text.trim())) {
    chatText.value = "";
    if (hasNativeAccountSetup && canSetUpGoogle) {
      showAccountSetup();
      document.querySelector("#setup-google-heading").focus?.();
    } else {
      addNote("Google account setup is unavailable in this build.");
    }
    return;
  }
  if (/^(what accounts can you access|what can you access|show account access|show connection options)[.!?]?$/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    showAccountAccessInChat();
    return;
  }
  if (/^(?:please )?find reviewed planning titles\b/i.test(text.trim())) {
    await startReviewedPlanningTitleSearch(text);
    return;
  }
  const searchInspection=/^inspect planning match(?:\s+([\s\S]+?))?[.!?]?$/i.exec(text.trim());
  if (searchInspection) {
    chatText.value="";
    addEntry("chat-user","You",text,"");
    const state=activeReviewedPlanningSearch;
    const option=searchInspection[1] || "";
    const index=/^(?:[1-9][0-9]?|[a-z]+)$/i.test(option) ? spokenOptionIndex(option) : -1;
    const selected=state?.current() && state.items[index];
    if (selected) await inspectExactPlanningItem(selected,state.current,state.ticket);
    else addNote("Choose a number from the current reviewed planning title search.");
    return;
  }
  if (/^find (?:a )?saved source\b/i.test(text.trim())) {
    chatText.value="";
    const match=/^find (?:a )?saved source named (?:"([^"]+)"|“([^”]+)”)[.!?]?$/i.exec(text.trim());
    const filename=match?.[1] ?? match?.[2] ?? "";
    const size=utf8Size(filename);
    if (!size || size>255 || !filename.trim() || /[\/\\\p{Cc}\p{Cf}]/u.test(filename)) {
      addNote('Use ‘Find saved source named "notes.txt"’ with the exact filename.');
      return;
    }
    addEntry("chat-user","You",text,"");
    await findSavedSource(filename);
    return;
  }
  const weekOverview = reviewedWeekIntent(text);
  if (weekOverview) {
    chatText.value="";
    if (!weekOverview.date) {
      addNote("Use ‘Show my weekly briefing’ or ‘Show my reviewed week’. You can include a named time zone.");
      return;
    }
    addEntry("chat-user","You",text,"");
    await showReviewedWeek(weekOverview.date,null,weekOverview.briefing);
    return;
  }
  const decisionList=/^show (?:my )?(current )?reviewed decisions[.!?]?$/i.exec(text.trim());
  const decisionHistory=/^show (?:my )?reviewed decision history[.!?]?$/i.test(text.trim());
  if (decisionList || decisionHistory) {
    chatText.value="";
    addEntry("chat-user","You",text,"");
    await showReviewedDecisions(decisionHistory ? "history" : decisionList[1] ? "current" : "all");
    return;
  }
  if (/^inspect reviewed decision\b/i.test(text.trim())) {
    chatText.value="";
    addEntry("chat-user","You",text,"");
    const command=/^inspect reviewed decision ([1-9][0-9]?|100|[a-z]+)(?: (primary|supporting))? source[.!?]?$/i.exec(text.trim());
    const list=activeReviewedDecisionList;
    const entry=command && list?.current() && list.entries[spokenOptionIndex(command[1])];
    const source=entry && (command[2]?.toLowerCase()==="supporting" ? entry.support_source : entry.source);
    if (source) await inspectExactPlanningItem(source,list.current,list.ticket);
    else addNote("Choose a decision number and its primary or supporting source from the current list.");
    return;
  }
  const coverageRequest = /^show (?:my )?reviewed planning coverage(?:\s+([\s\S]+?))?[.!?]?$/i.exec(text.trim());
  if (coverageRequest) {
    chatText.value="";
    const scope = coverageRequest[1];
    const dated = /^on (\d{4}-\d{2}-\d{2}|today|tomorrow) in ([A-Za-z0-9_+/-]{1,80})$/i.exec(scope ?? "");
    const zone = dated?.[2];
    const day = zone ? reviewedDeadlineDay(dated[1].toLowerCase(),zone) : null;
    if (scope && (!day || !validReviewedDateChoice(day,zone))) {
      addNote("Use ‘Show reviewed planning coverage’, or include a date and named time zone.");
      return;
    }
    addEntry("chat-user","You",text,"");
    const ticket=chatTicket, generation=modelTicket;
    await readReviewedPlanningCoverage(()=>ticket===chatTicket && generation===modelTicket,ticket,day ? {day,zone} : null);
    return;
  }
  const communicationRequest = /^show (?:my )?reviewed replies and requests(?:\s+([\s\S]+?))?[.!?]?$/i.exec(text.trim());
  const queueRequest = /^show (?:my )?(?:planning review|review) queue(?:\s+([\s\S]+?))?[.!?]?$/i.exec(text.trim());
  if (communicationRequest || queueRequest || /^what needs review in my plan[.!?]?$/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user","You",demo ? rawText.trim() : text,"");
    const ticket = chatTicket;
    const generation = modelTicket;
    activePlanningReviewQueue = null;
    const scope = /^(?:from (canvas|gmail|calendar|local sources)(?:\s+|$))?(?:on (\d{4}-\d{2}-\d{2}|today|tomorrow) in ([A-Za-z0-9_+/-]{1,80}))?$/i.exec((communicationRequest || queueRequest)?.[1] ?? "");
    const zone = scope?.[3];
    const day = zone ? reviewedDeadlineDay(scope[2].toLowerCase(),zone) : null;
    if (!scope || (zone && (!day || !validReviewedDateChoice(day,zone)))) {
      addNote("Choose a date and named time zone, as in ‘Show my planning review queue on 2030-12-03 in America/Chicago.’ You can filter by Canvas, Gmail, Calendar, or local sources.");
      return;
    }
    const date = day ? {day,zone} : null;
    const showed=await readPlanningReviewQueue(() => ticket===chatTicket && generation===modelTicket &&
      (!demo || currentWorkflowDemo()===demo.session),ticket,date,
      undefined,scope[1]?.toLowerCase() ?? null,Boolean(communicationRequest));
    if (showed) recordWorkflowDemoStep(demo);
    return;
  }
  const browserInspection = /^preview saved browser selection(?:\s+([\s\S]+?))?[.!?]?$/i.exec(text.trim());
  if (browserInspection) {
    chatText.value = "";
    addEntry("chat-user","You",text,"");
    const option=browserInspection[1] || "";
    const index=/^(?:[1-9][0-9]?|[a-z]+)$/i.test(option) ? spokenOptionIndex(option) : -1;
    const list=activeSavedBrowserList;
    const preview=list?.ticket===chatTicket && list.previews[index];
    if (preview) await preview();
    else addNote("Choose a number from the current saved browser selections.");
    return;
  }
  const queueInspection = /^inspect (?:planning )?review item(?:\s+([\s\S]+?))?[.!?]?$/i.exec(text.trim());
  if (queueInspection) {
    chatText.value = "";
    addEntry("chat-user","You",text,"");
    const state = activePlanningReviewQueue;
    const option = queueInspection[1] || "";
    const index = /^(?:[1-9][0-9]?|[a-z]+)$/i.test(option) ? spokenOptionIndex(option) : -1;
    const item = state?.current() && state.items[index];
    if (item) await inspectExactPlanningItem(item,state.current,state.ticket);
    else addNote("Choose a number from the current planning review queue.");
    return;
  }
  if (/^show (?:my )?pending chat reviews[.!?]?$/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user","You",text,"");
    showPendingChatReviews();
    return;
  }
  const readerStatus = /^(?:check )?(gmail inbox|gmail(?: sending)?|google calendar) status[.!?]?$/i.exec(text.trim());
  if (readerStatus) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const bridge = canvasAssignmentBridge();
    const source = readerStatus[1].toLowerCase().replace(/^gmail sending$/, "gmail");
    if (source === "gmail inbox" && bridge && canSetUpGmailInbox) await checkGoogleReaderStatus("Gmail inbox", gmailInboxFromChat);
    else if (source === "gmail" && bridge && canSetUpGmail) await connectCanvasFromChat(bridge,"status");
    else if (source === "gmail" && bridge && canSetUpWorkspace && configuredWorkspacePurposes.has("gmail-send"))
      await checkWorkspacePurposeInChat("gmail-send", "Gmail sending");
    else if (source === "google calendar" && bridge && canSetUpGoogleCalendar) await checkGoogleReaderStatus("Google Calendar", googleCalendarFromChat);
    else if (source === "gmail inbox" && bridge && canSetUpWorkspace && configuredWorkspacePurposes.has("gmail-inbox"))
      await checkWorkspacePurposeInChat("gmail-inbox", "Gmail inbox");
    else if (source === "google calendar" && bridge && canSetUpWorkspace && configuredWorkspacePurposes.has("calendar-read"))
      await checkWorkspacePurposeInChat("calendar-read", "Google Calendar");
    else addNote(source === "gmail inbox" ? "Gmail inbox previews are unavailable in this build." :
      source === "google calendar" ? "Google Calendar is unavailable in this build." :
        "Gmail connection options are unavailable in this window.");
    return;
  }
  if (/^preview my canvas assignment for planning[.!?]?$/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    if (activeCanvasAssignmentPreview?.ticket === chatTicket) await activeCanvasAssignmentPreview.run();
    else addNote("Read a connected Canvas assignment first.");
    return;
  }
  const workFit = /^check assignment work window( with google calendar)?:\s*(\d{1,4})\s+minutes?\s+by\s+(\S+)$/i.exec(text.trim());
  if (!workFit && /^check assignment work window\b/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    addNote("Use “Check assignment work window: 60 minutes by 2030-12-03T08:30:00-06:00” with your own estimate and deadline. Add “with Google Calendar” before the colon to review your primary calendar.");
    return;
  }
  if (workFit) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    if (activeCanvasWorkFit?.ticket === chatTicket) await activeCanvasWorkFit.checkText(workFit[2], workFit[3], Boolean(workFit[1]));
    else addNote("Preview a connected Canvas assignment for planning first.");
    return;
  }
  if (/^(?:review )?(?:the )?next canvas (?:assignment|deadline) page[.!?]?$/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const lookup = pendingProfessorLookup;
    if (lookup?.ticket === chatTicket && lookup.nextAssignmentPage) await lookup.nextAssignmentPage();
    else addNote("No next Canvas assignment page is available for review.");
    return;
  }
  const activityPlan = /^(?:compare|show) (?:my |this )?(?:foreground |app )?activity (?:beside|with) (?:my |the )?(?:reviewed )?plan(?= on\b|[.!?]*$)/i.exec(text.trim());
  if (activityPlan) {
    chatText.value="";
    addEntry("chat-user","You",text,"");
    const suffix=text.trim().slice(activityPlan[0].length);
    const date=/^ on (\d{4}-\d{2}-\d{2}) in ([A-Za-z0-9_+/-]{1,80})[.!?]*$/i.exec(suffix);
    if ((!date && !/^[.!?]*$/.test(suffix)) || (date && !validReviewedDateChoice(date[1],date[2]))) {
      addNote("Choose a date and a named time zone for the comparison.");
      return;
    }
    if (!foregroundContextCard) {
      addNote("Open an app activity review before comparing it with the plan.");
      return;
    }
    await foregroundContextCard.compare(date ? {day:date[1],zone:date[2]} : null);
    return;
  }
  const activityRequest = /^(?:watch|observe) (?:google )?(chrome|finder|terminal|xcode) activity(?: for (\S+) minutes?)?[.!?]?$/i.exec(text.trim());
  const activityAction = /^(show|pause|clear) (?:foreground )?app activity[.!?]?$/i.exec(text.trim());
  if (activityRequest || activityAction) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const action = activityRequest ? "start" : activityAction[1].toLowerCase() === "show" ? "status" : activityAction[1].toLowerCase();
    const duration=activityRequest?.[2];
    const minutes=duration && /^(?:[0-9]{1,2}|[a-z]+)$/i.test(duration) ? spokenOptionIndex(duration)+1 : null;
    if (duration && (!minutes || minutes>10)) {
      addNote("Choose a whole number from 1 to 10 minutes.");
      return;
    }
    await reviewForegroundContext(action, activityRequest ? activityRequest[1].toLowerCase() : null,
      null,minutes);
    return;
  }
  const openCanvasCourse = /^(?:open|take me to) (?:my )?canvas (?:course|class) (.+?)(?: in (?:google )?chrome)?[.!?]?$/iu.exec(text.trim()) ||
    /^(?:open|take me to) (?:my )?(.+?) (?:course|class) on canvas(?: in (?:google )?chrome)?[.!?]?$/iu.exec(text.trim());
  if (openCanvasCourse) {
    await findProfessorFromCanvas(text, {clue:openCanvasCourse[1],navigationOnly:true});
    return;
  }
  const sectionInstructor = /^choose canvas instructor section(?:\s+([\s\S]+?))?[.!?]?$/iu.exec(text.trim());
  if (sectionInstructor) {
    chatText.value = "";
    addEntry("chat-user","You",text,"");
    const lookup = pendingProfessorLookup?.ticket === chatTicket ? pendingProfessorLookup : null;
    const section = sectionInstructor[1] ?? "";
    const matches = /^[1-9][0-9]{0,18}$/.test(section) ?
      lookup?.instructor.filter(choice => choice.sectionId === section && !choice.control.disabled) ?? [] : [];
    if (matches.length === 1) await matches[0].pick();
    else if (matches.length > 1)
      addNote("This section has more than one instructor in the current Canvas list. Compare the listed details, including any email addresses, then choose an option by number.");
    else addNote("Choose a section ID shown in the current Canvas instructor list.");
    return;
  }
  const namedInstructor = /^choose canvas instructor named(?: +(.+))?$/iu.exec(text.trim());
  if (namedInstructor) {
    chatText.value = "";
    addEntry("chat-user","You",text,"");
    const name=namedInstructor[1]?.trim() || "";
    if (!name || utf8Size(name)>256 || /[\p{C}\p{Zl}\p{Zp}]/u.test(name)) {
      addNote("Enter the instructor’s full name as it appears in the current Canvas list.");
      return;
    }
    const lookup=pendingProfessorLookup?.ticket===chatTicket ? pendingProfessorLookup : null;
    const choices=lookup?.instructor.filter(choice=>!choice.control.disabled) || [];
    if (!choices.length) {
      addNote("Open a Canvas instructor review before choosing by name.");
      return;
    }
    const normalize=value=>value.normalize("NFC").toLowerCase().replace(/\s+/gu," ").trim();
    const find=value=>choices.filter(choice=>normalize(choice.name)===normalize(value));
    let matches=find(name);
    if (!matches.length && /[.!?]$/.test(name)) matches=find(name.slice(0,-1));
    if (matches.length===1) await matches[0].pick();
    else if (matches.length>1) addNote("Canvas lists more than one instructor with that name. Compare the listed sections and email addresses, then choose an option by number.");
    else addNote("That full name does not appear in the current Canvas instructor choices. Use a listed name or choose by number.");
    return;
  }
  const exactCanvasCourse = /^choose canvas course id(?:\s+([\s\S]+?))?[.!?]?$/iu.exec(text.trim());
  if (exactCanvasCourse) {
    chatText.value = "";
    addEntry("chat-user","You",text,"");
    const state = pendingProfessorLookup?.ticket === chatTicket ? pendingProfessorLookup : null;
    const id = exactCanvasCourse[1];
    const choice = /^[1-9][0-9]{0,18}$/.test(id ?? "") &&
      state?.course.find(option => option.courseId === id && !option.control.disabled);
    if (choice) await choice.pick();
    else addNote("Choose a course ID from the current Canvas results.");
    return;
  }
  const ownedProfessorChoice = /^choose canvas (course|instructor|assignment) (\d{1,3}|[a-z]+)( for planning)?[.!?]?$/i.exec(text.trim());
  if (ownedProfessorChoice) {
    chatText.value = "";
    addEntry("chat-user","You",text,"");
    const [_,type,value,planning] = ownedProfessorChoice;
    const state = pendingProfessorLookup?.ticket === chatTicket ? pendingProfessorLookup : null;
    const choice = state?.[type.toLowerCase()]?.[spokenOptionIndex(value)];
    if (choice && !choice.control.disabled && (!planning || type.toLowerCase() === "assignment")) await choice.pick(Boolean(planning));
    else addNote("Choose an available option in the current Canvas " + type.toLowerCase() + " review. Nothing was read or sent.");
    return;
  }
  const calendarCommand = text.trim().toLowerCase().replace(/[.!?]+$/, "");
  const datedOption = /^review dated calendar option (\d{1,3}|[a-z]+)$/.exec(calendarCommand);
  if (datedOption) {
    chatText.value = "";
    addEntry("chat-user","You",text,"");
    const state = activeDatedCalendarOptions;
    const choose = state?.ticket === chatTicket ? state.options[spokenOptionIndex(datedOption[1])] : null;
    if (choose) await choose();
    else addNote("Choose an available option from the current dated Calendar comparison.");
    return;
  }
  const reviewOverlap = /^review calendar overlap (\d{1,3}|[a-z]+)$/.exec(calendarCommand);
  if (reviewOverlap || calendarCommand === "apply this calendar exclusion" ||
      calendarCommand === "cancel this calendar exclusion") {
    chatText.value = "";
    addEntry("chat-user","You",text,"");
    const state = activeCalendarExclusion?.ticket === chatTicket ? activeCalendarExclusion : null;
    if (reviewOverlap) {
      // An unsuccessful attempt to change the selection must not leave an earlier approval live.
      state?.dismiss();
      const select = state?.options[spokenOptionIndex(reviewOverlap[1])];
      if (select) select();
      else addNote("Choose an available option from the current Calendar and plan comparison.");
    } else if (calendarCommand.startsWith("apply")) {
      const pending = state?.apply();
      if (pending) await pending;
      else addNote("Review a current Calendar overlap before applying an exclusion.");
    } else {
      const dismissed = state?.dismiss();
      addNote(dismissed ? "Calendar exclusion canceled. Nothing was changed." : "No Calendar exclusion is awaiting review.");
    }
    return;
  }
  activeCalendarExclusion?.dismiss();
  if (/^cancel (?:(?:this|my) )?(?:canvas )?instructor lookup[.!?]?$/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user","You",text,"");
    if (!cancelInstructorLookup()) addNote("No instructor lookup is pending in this chat.");
    return;
  }
  if (/^cancel (?:this )?canvas assignment lookup[.!?]?$/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user","You",text,"");
    const pending = pendingProfessorLookup?.ticket === chatTicket && pendingProfessorLookup.assignmentLookup;
    if (pending) retireProfessorWording();
    addNote(pending ? "Canvas assignment lookup canceled. Previously reviewed results remain in chat." :
      "There is no current Canvas assignment lookup to cancel.");
    return;
  }
  if (/^prepare kept professor wording for gmail review[.!?]?$/i.test(text.trim())) {
    chatText.value="";
    addEntry("chat-user","You",text,"");
    const recovery=pendingProfessorRecovery;
    if (recovery?.ticket===chatTicket && recovery.canPrepareGmail) await recovery.run(false);
    else addNote("Keep a local professor draft in this chat before preparing its wording for Gmail review.");
    return;
  }
  if (/^recheck saved gmail outcome[.!?]?$/i.test(text.trim())) {
    chatText.value="";
    addEntry("chat-user","You",text,"");
    const recovery=pendingProfessorRecovery;
    if (recovery?.ticket===chatTicket && recovery.outcomeOnly) await recovery.run();
    else addNote("No professor email outcome is available to recheck in this chat.");
    return;
  }
  if (/^recover unsent professor wording[.!?]?$/i.test(text.trim())) {
    chatText.value="";
    addEntry("chat-user","You",text,"");
    const recovery=pendingProfessorRecovery;
    if (recovery?.ticket===chatTicket && !recovery.outcomeOnly) await recovery.run();
    else addNote("No current unsent professor wording is available to recover in this chat.");
    return;
  }
  if (/^cancel (?:my |this )?professor email(?: request)?[.!?]?$/i.test(stripProfessorRequestAddress(text))) {
    chatText.value = "";
    addEntry("chat-user","You",text,"");
    const recovery = pendingProfessorRecovery?.ticket === chatTicket ? pendingProfessorRecovery : null;
    retireProfessorDraftRecovery();
    if (pendingProfessorWording?.ticket === chatTicket) await pendingProfessorWording.discard();
    else if (pendingProfessorLookup?.ticket === chatTicket && !pendingProfessorLookup.assignmentLookup &&
        !pendingProfessorLookup.instructorOnly && !pendingProfessorLookup.navigationOnly) {
      const {smsOrigin, outcomeOnly} = pendingProfessorLookup;
      const origin = smsOrigin?.messagesOrigin;
      retireProfessorLookup();
      chatTicket++;
      const cancel = cancelCanvasAssignment();
      if (origin) await releaseCanceledMessagesProfessorReview(origin, cancel, outcomeOnly);
      else addNote(outcomeOnly ? "Outcome check closed. Check Sent for the email outcome." :
        "Professor lookup canceled. Previously reviewed results remain in chat. Nothing was sent.");
    } else {
      const pending = pendingProfessorCourse?.ticket === chatTicket && !pendingProfessorCourse.instructorOnly
        ? pendingProfessorCourse : null;
      if (pending) pendingProfessorCourse = null;
      const origin = pending?.smsOrigin?.messagesOrigin ?? recovery?.smsOrigin?.messagesOrigin;
      const outcomeOnly = pending?.draftOnly?.type === "outcome" || recovery?.outcomeOnly === true;
      if (origin) {
        await releaseCanceledMessagesProfessorReview(origin, undefined, outcomeOnly);
        return;
      }
      if (!pending && !recovery && setAsideProfessorWording) {
        await setAsideProfessorWording.run("discard");
        return;
      }
      addNote(outcomeOnly ? "Outcome check closed. Check Sent for the email outcome." :
        pending || recovery ? "Email request canceled. Nothing was read or sent." :
        "There is no pending professor email request to cancel here.");
    }
    return;
  }
  const setAsideCommand=/^(resume|discard) set-aside professor wording[.!?]?$/i.exec(text.trim());
  if (setAsideCommand) {
    chatText.value="";
    addEntry("chat-user","You",text,"");
    if (setAsideProfessorWording) await setAsideProfessorWording.run(setAsideCommand[1].toLowerCase());
    else addNote("No professor wording is currently set aside in this chat.");
    return;
  }
  const signoffCorrection = /^replace reviewed professor email sign[ -]off:\s*([\s\S]*)$/i.exec(text.trim());
  if (signoffCorrection) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const draft = pendingProfessorWording;
    if (draft?.ticket !== chatTicket) addNote("Choose a Canvas instructor to start a professor draft.");
    else await draft.correctSignoff(signoffCorrection[1].trim());
    return;
  }
  if (/^review competing (?:professor email )?sign[ -]offs[.!?]?$/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const draft = pendingProfessorWording;
    if (draft?.ticket !== chatTicket || !draft.reviewCompetingSignoffs) {
      addNote("Open an editable professor draft to review competing sign-offs.");
    } else {
      await draft.reviewCompetingSignoffs();
    }
    return;
  }
  const professorSignoffCommand = /^(review (?:my )?saved|add (?:the )?reviewed) professor email sign[ -]off[.!?]?$/i.exec(text.trim());
  if (professorSignoffCommand) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const draft = pendingProfessorWording;
    if (draft?.ticket !== chatTicket) addNote("Choose a Canvas instructor to start a professor draft.");
    else if (/^review/i.test(professorSignoffCommand[1])) await draft.reviewSignoff();
    else await draft.addSignoff();
    return;
  }
  const professorDraftCommand = /^(review my professor draft|refresh canvas instructor records|choose another canvas instructor(?: and keep wording)?|choose another (?:canvas )?course and keep wording|set (?:this|my) professor draft aside)[.!?]?$/i.exec(text.trim());
  if (professorDraftCommand) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const draft = pendingProfessorWording;
    if (draft?.ticket !== chatTicket) addNote("Choose a Canvas instructor to start a professor draft.");
    else if (/^review/i.test(professorDraftCommand[1])) await draft.review();
    else if (/^refresh/i.test(professorDraftCommand[1])) await draft.refreshInstructor();
    else if (/^set/i.test(professorDraftCommand[1])) draft.setAside();
    else if (/^choose another (?:canvas )?course/i.test(professorDraftCommand[1])) await draft.chooseCourse();
    else await draft.chooseAnother(professorDraftCommand[1].toLowerCase().endsWith(" and keep wording"));
    return;
  }
  if (/^(canvas status|check canvas status)[.!?]?$/i.test(text.trim()) &&
      pendingProfessorWording?.ticket===chatTicket) {
    chatText.value="";
    addEntry("chat-user","You",text,"");
    await pendingProfessorWording.checkConnection();
    return;
  }
  const professorDate = /^check (?:professor course date|(?:my )?professor['’]s course calendar for)(?: +(.*))?$/i.exec(text.trim());
  const professorMeeting = /^choose professor course meeting ([0-9]{1,2}|[A-Za-z]+)[.!?]?$/i.exec(text.trim());
  const professorNamedMeeting = /^choose professor course meeting named(?: +(.*))?$/iu.exec(text.trim());
  if (professorDate || professorMeeting || professorNamedMeeting || /^use reviewed professor course date[.!?]?$/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const draft = pendingProfessorWording;
    if (draft?.ticket !== chatTicket) addNote("Choose a Canvas instructor to start a professor draft.");
    else if (professorDate) await draft.reviewDate(professorDate[1] || "");
    else if (professorMeeting) draft.chooseMeeting(spokenOptionIndex(professorMeeting[1]));
    else if (professorNamedMeeting) {
      const name=professorNamedMeeting[1] || "";
      const bytes=utf8Size(name);
      if (!bytes || bytes>256 || /[\p{Cc}\p{Cf}]/u.test(name)) addNote("Enter a short meeting name from the current course calendar review.");
      else draft.chooseMeetingNamed(name);
    } else draft.applyDate();
    return;
  }
  if (/^add reviewed assignment deadline[.!?]?$/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const draft = pendingProfessorWording;
    if (draft?.ticket === chatTicket && draft.addAssignmentDeadline) await draft.addAssignmentDeadline();
    else addNote("Open a professor draft from the assignment after reviewing its planning details.");
    return;
  }
  const professorDraftEdit = /^professor draft (subject|body)\s*:\s*([\s\S]*)$/i.exec(text.trim());
  if (professorDraftEdit) {
    const draft = pendingProfessorWording;
    const part = professorDraftEdit[1].toLowerCase();
    const value = professorDraftEdit[2].trim();
    const limit = part === "subject" ? 120 : 512;
    const controls = /[\p{Cc}\p{Cf}]/u;
    const candidate = part === "body" ? value.replace(/[\n\t]/g, "") : value;
    if (draft?.ticket !== chatTicket) addNote("Choose a Canvas instructor to start a professor draft.");
    else if (!value || utf8Size(value) > limit || controls.test(candidate) ||
        (part === "subject" && /[\u2028\u2029]/u.test(value))) {
      addNote("Enter a draft " + part + " within " + limit + " UTF-8 bytes.");
    } else {
      chatText.value = "";
      addEntry("chat-user", "You", text, "");
      draft.edit(part, value);
    }
    return;
  }
  const courseReply = /^course\s*:\s*([\s\S]*)$/i.exec(text.trim());
  if (courseReply) {
    const pending = pendingProfessorCourse;
    if (pending?.ticket !== chatTicket) {
      addNote("Start an email request for your professor or an instructor lookup before choosing a course.");
      return;
    }
    const clue = professorCourseClue(courseReply[1].replace(/[.!?]$/, ""));
    if (clue===null) {
      addNote("Enter a course name or code after ‘Course:’. Nothing was read.");
      return;
    }
    if (!pending.smsOrigin && pending.setupGeneration !== accountSetupGeneration) {
      pendingProfessorCourse = null;
      chatText.value = "";
      addNote(pending.instructorOnly ?
        "Account setup changed. Start a fresh instructor request." :
        "Account setup changed. Start a fresh professor email request.");
      return;
    }
    if (pending.smsOrigin) {
      const messagesOrigin = Boolean(pending.smsOrigin.messagesOrigin);
      const active = () => pending.ticket === chatTicket && pendingProfessorCourse === pending;
      const stale = () => active() && messagesOrigin && pending.setupGeneration !== accountSetupGeneration;
      const retirePrompt = async () => {
        pendingProfessorCourse = null;
        await releaseCanceledMessagesProfessorReview(pending.smsOrigin.messagesOrigin, null,
          pending.draftOnly?.type === "outcome");
      };
      if (stale()) { await retirePrompt(); return; }
      const revision=composerRevision;
      chatBusy=true;
      updateCompanionControls();
      let matched;
      try {
        matched=await matchesCurrentProfessorOrigin(pending.smsOrigin, () =>
          active() && !stale());
      } catch {
        if (stale()) { await retirePrompt(); return; }
        if (active()) addNote(messagesOrigin ? "The Apple Messages request could not be checked. Try again." : "The SMS could not be checked. Try again.");
        return;
      } finally {
        if (pending.ticket===chatTicket) {chatBusy=false;updateCompanionControls();}
      }
      if (stale()) { await retirePrompt(); return; }
      if (!active() || revision!==composerRevision) return;
      if (!matched) {
        pendingProfessorCourse=null;
        addNote(messagesOrigin ? "This Apple Messages request is no longer available for the Canvas lookup." : "This SMS is no longer available for the Canvas lookup.");
        return;
      }
    }
    pendingProfessorCourse = null;
    await findProfessorFromCanvas(text, {clue,wording:pending.wording,
      draftOnly:pending.draftOnly,topic:pending.topic,instructorOnly:pending.instructorOnly,smsOrigin:pending.smsOrigin});
    return;
  }
  const wording = /^tell them(?:\s+that\s+|:\s*)([\s\S]+)$/i.exec(text.trim());
  if (wording) {
    if (pendingProfessorWording?.ticket !== chatTicket) {
      addNote("Choose the Canvas instructor first, then add your wording. Nothing was sent.");
      return;
    }
    const message = wording[1].trim();
    if (!message || utf8Size(message) > 512) {
      addNote("Enter up to 512 UTF-8 bytes for the email message. Nothing was sent.");
      return;
    }
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    pendingProfessorWording.apply(message);
    return;
  }
  const gmailHeaderFilter=/^find in (?:my )?gmail preview(?:\s*:\s*([\s\S]*))?[.!?]?$/i.exec(text.trim());
  if (gmailHeaderFilter) {
    chatText.value="";
    addEntry("chat-user","You",text,"");
    filterCurrentGmailHeaders(gmailHeaderFilter[1] || "");
    return;
  }
  if (/^\s*(?:please\s+)?(?:prepare\s+to\s+)?replace\s+local\s+statement\b/i.test(text)) {
    const command=/^(?:please\s+)?prepare to replace local statement ([a-z]+(?:[- ][a-z]+)?|[1-9][0-9]{0,2})[.!?]?$/i.exec(text.trim());
    const number=command && Number(canvasQuestionNumber(command[1]));
    const list=activeLocalMemoryList;
    const choice=list?.ticket===chatTicket && list.view===localMemoryView && number>=1 && number<=100 ? list.choices[number-1] : null;
    if (!choice || !choice()) {
      localMemoryEdit=null;
      addNote("Choose a number from the current local memory list, for example ‘Prepare to replace local statement two’. No replacement was prepared.");
    }
    return;
  }
  const gmailAction = {"connect gmail": "connect", "disconnect gmail": "disconnect",
    "cancel gmail sign-in": "cancel-sign-in", "save gmail": "save", "saved gmail": "saved"}
    [text.trim().toLowerCase().replace(/[.!?]+$/, "")];
  const gmailLabelFilter=/^find in (?:my )?gmail label (?:"([^"]+)"|“([^”]+)”)\s*:\s*([\s\S]*)$/i.exec(text.trim());
  const namedGmailLabel=/^(?:preview|show) (?:my )?gmail label(?: named)?\s*:\s*([\s\S]*)$/i.exec(text.trim());
  const gmailInboxAction = gmailInboxReadIntent(text) ? "read" : {"connect gmail inbox": "connect",
    "preview one gmail label": "read-label", "choose a gmail label": "read-label",
    "disconnect gmail inbox": "disconnect"}
    [text.trim().toLowerCase().replace(/[.!?]+$/, "")];
  const datedCalendarBriefing=/^show my (?:daily |morning )?briefing with (?:my )?google calendar (?:on )?(\d{4}-\d{2}-\d{2}|today|tomorrow)[.!?]?$/i.exec(text.trim());
  const datedCalendarComparison=/^compare (?:my )?google calendar with my (?:reviewed )?plan (?:on )?(\d{4}-\d{2}-\d{2}|today|tomorrow)[.!?]?$/i.exec(text.trim());
  const datedCalendarPlan=datedCalendarBriefing || datedCalendarComparison;
  const selectedCalendarDay = googleCalendarDayIntent(text);
  const googleCalendarAction = {"connect google calendar": "connect",
    "read google calendar": "read", "show my google calendar": "read",
    "what's on my google calendar": "read", "what is on my google calendar": "read",
    "disconnect google calendar": "disconnect"}
    [text.trim().toLowerCase().replaceAll("’", "\u0027").replace(/[.!?]+$/, "")];
  const calendarChange = calendarChangeIntent(text);
  const combinedReviewBriefing = /^show my daily briefing with reviewed gmail and calendar previews[.!?]?$/i.test(text.trim());
  const calendarCurrentBriefing = /^show my daily briefing with (?:this |my |google )?calendar[.!?]?$/i.test(text.trim());
  const calendarCurrentComparison = ["compare my calendar with my plan", "compare my google calendar with my reviewed plan",
       "compare calendar and reviewed plan"].includes(text.trim().toLowerCase().replace(/[.!?]+$/, ""));
  const savedCanvasAssignments = /^show (?:my )?saved canvas assignments[.!?]?$/i.test(text.trim());
  const readerRequest = Boolean(savedCanvasAssignments || gmailLabelFilter || namedGmailLabel ||
    ["read", "read-label"].includes(gmailInboxAction) || datedCalendarPlan || selectedCalendarDay ||
    googleCalendarAction === "read" || calendarCurrentBriefing || calendarCurrentComparison || combinedReviewBriefing || calendarChange);
  const readerSetup = typeof gmailInboxAction === "string" || typeof googleCalendarAction === "string";
  retireProfessorWording({
    keepDraftText:typeof gmailAction === "string" || readerSetup || readerRequest,
    keepCoursePrompt:readerRequest
  });
  const selectedMemoryEdit=localMemoryEdit && localMemoryEdit.ticket===chatTicket && localMemoryEdit.view===localMemoryView ? {...localMemoryEdit} : null;
  localMemoryEdit=null;
  localMemoryView += 1;
  activeLocalMemoryList=null;
  for (const item of localMemoryButtons) item.button.disabled=true;
  localMemoryButtons.clear();
  const savedContactBinding=contactBinding;clearContactView();
  const canvasQuote=/^quote email: ?([\s\S]*)$/i.exec(text);
  if(savedContactBinding?.kind==="canvas-roster" && canvasQuote) {
    tutorContext=null;await sourceDraftChat(text,canvasQuote[1],savedContactBinding,true);return;
  }
  const workspaceInbox = canSetUpWorkspace && configuredWorkspacePurposes.has("gmail-inbox");
  if (gmailLabelFilter) {
    chatText.value="";
    addEntry("chat-user","You",text,"");
    const label=gmailHeaderPhrase(gmailLabelFilter[1] ?? gmailLabelFilter[2]);
    const term=gmailHeaderPhrase(gmailLabelFilter[3]);
    if ((!canSetUpGmailInbox && !workspaceInbox) || !canvasAssignmentBridge()) {
      addNote("Gmail inbox previews are unavailable in this build.");
      return;
    }
    if (!label || !term) {
      addNote("Enter the exact label name and a short sender name or subject phrase.");
      return;
    }
    if (!canSetUpGmailInbox) {
      await checkWorkspacePurposeInChat("gmail-inbox", "Gmail inbox", true, null, null, {name:label, term});
      return;
    }
    const preview=await gmailInboxFromChat("read-label",null,label);
    if (preview && activeGmailHeaderPreview===preview && preview.ticket===chatTicket) {
      if (preview.label===label) filterCurrentGmailHeaders(term);
      else addNote("A different label was approved. Its headers were shown without applying this filter.");
    }
    return;
  }
  if (namedGmailLabel) {
    chatText.value="";
    addEntry("chat-user","You",text,"");
    const name=gmailHeaderPhrase(namedGmailLabel[1]);
    if ((!canSetUpGmailInbox && !workspaceInbox) || !canvasAssignmentBridge()) addNote("Gmail inbox previews are unavailable in this build.");
    else if (!name) addNote("Enter the exact Gmail label name.");
    else if (canSetUpGmailInbox) await gmailInboxFromChat("read-label",null,name);
    else await checkWorkspacePurposeInChat("gmail-inbox", "Gmail inbox", true, null, null, {name});
    return;
  }
  if (typeof gmailInboxAction === "string") {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    if (!canSetUpGmailInbox && canvasAssignmentBridge() && workspaceInbox &&
        (gmailInboxAction === "read" || gmailInboxAction === "read-label"))
      await checkWorkspacePurposeInChat("gmail-inbox", "Gmail inbox", true, null, null,
        gmailInboxAction === "read-label" ? {} : null);
    else if (!canSetUpGmailInbox && canvasAssignmentBridge() && canSetUpWorkspace &&
        (gmailInboxAction === "connect" || gmailInboxAction === "disconnect"))
      showWorkspaceConnectionReview("gmail-inbox", "Gmail inbox", gmailInboxAction);
    else if (!canSetUpGmailInbox || !canvasAssignmentBridge()) addNote("Gmail inbox previews are unavailable in this build.");
    else await gmailInboxFromChat(gmailInboxAction);
    return;
  }
  if (datedCalendarPlan) {
    chatText.value="";
    addEntry("chat-user","You",text,"");
    const workspaceCalendar = canSetUpWorkspace && configuredWorkspacePurposes.has("calendar-read");
    if ((!canSetUpGoogleCalendar && !workspaceCalendar) || !canvasAssignmentBridge()) {
      addNote("Google Calendar is unavailable in this build.");
      return;
    }
    const day=resolveGoogleCalendarDay(datedCalendarPlan[1]);
    if (!day) {
      addNote("Choose a valid date for Google Calendar.");
      return;
    }
    if (!canSetUpGoogleCalendar) {
      await checkWorkspacePurposeInChat("calendar-read", "Google Calendar", true, day,
        datedCalendarComparison ? "compare" : "briefing");
      return;
    }
    const ticket=chatTicket;
    await googleCalendarFromChat("read-day",null,day);
    if (ticket===chatTicket && activeCalendarComparison?.ticket===ticket) {
      if (datedCalendarComparison) await activeCalendarComparison.compare();
      else await activeCalendarComparison.briefing();
    }
    return;
  }
  if (calendarChange) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    await reviewCalendarChanges(calendarChange);
    return;
  }
  if (combinedReviewBriefing) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const calendar = calendarComparisonFromChat();
    const gmail = currentGmailHeaderPreview();
    if (!gmail || !calendar?.current())
      addNote("Review Gmail headers and a Google Calendar window before using them together in a briefing.");
    else await calendar.briefing(gmail);
    return;
  }
  if (calendarCurrentBriefing) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const comparison = calendarComparisonFromChat();
    if (comparison) await comparison.briefing();
    else if (!canSetUpGoogleCalendar && canvasAssignmentBridge() && canSetUpWorkspace &&
        configuredWorkspacePurposes.has("calendar-read"))
      await checkWorkspacePurposeInChat("calendar-read", "Google Calendar", true, null, "briefing");
    else addNote("Read a Google Calendar window first to show it beside your daily briefing.");
    return;
  }
  if (calendarCurrentComparison) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const comparison = calendarComparisonFromChat();
    if (comparison) await comparison.compare();
    else if (!canSetUpGoogleCalendar && canvasAssignmentBridge() && canSetUpWorkspace &&
        configuredWorkspacePurposes.has("calendar-read"))
      await checkWorkspacePurposeInChat("calendar-read", "Google Calendar", true, null, "compare");
    else if (!canSetUpGoogleCalendar || !canvasAssignmentBridge()) addNote("Google Calendar is unavailable in this build.");
    else addNote("Read a Google Calendar window first. I can compare it with your reviewed plan here.");
    return;
  }
  if (selectedCalendarDay) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const workspaceCalendar = canSetUpWorkspace && configuredWorkspacePurposes.has("calendar-read");
    if ((!canSetUpGoogleCalendar && !workspaceCalendar) || !canvasAssignmentBridge()) {
      addNote("Google Calendar is unavailable in this build.");
      return;
    }
    const day=resolveGoogleCalendarDay(selectedCalendarDay);
    if (!day) addNote("Choose a valid date for Google Calendar.");
    else if (canSetUpGoogleCalendar) await googleCalendarFromChat("read-day",null,day);
    else await checkWorkspacePurposeInChat("calendar-read", "Google Calendar", true, day);
    return;
  }
  if (typeof googleCalendarAction === "string") {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    if (!canSetUpGoogleCalendar && googleCalendarAction === "read" && canvasAssignmentBridge() &&
        canSetUpWorkspace && configuredWorkspacePurposes.has("calendar-read"))
      await checkWorkspacePurposeInChat("calendar-read", "Google Calendar", true);
    else if (!canSetUpGoogleCalendar && canvasAssignmentBridge() && canSetUpWorkspace &&
        (googleCalendarAction === "connect" || googleCalendarAction === "disconnect"))
      showWorkspaceConnectionReview("calendar-read", "Google Calendar", googleCalendarAction);
    else if (!canSetUpGoogleCalendar || !canvasAssignmentBridge()) addNote("Google Calendar is unavailable in this build.");
    else await googleCalendarFromChat(googleCalendarAction);
    return;
  }
  if (/^(canvas status|check canvas status)[.!?]?$/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    if (canSetUpCanvas && canvasAssignmentBridge()) await checkCanvasStatus();
    else addNote("Canvas status is unavailable in this window.");
    return;
  }
  if (typeof gmailAction === "string") {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const bridge = canvasAssignmentBridge();
    if (bridge && !canSetUpGmail && canSetUpWorkspace) {
      if (gmailAction === "connect" || gmailAction === "disconnect")
        showWorkspaceConnectionReview("gmail-send", "Gmail sending", gmailAction);
      else if (gmailAction === "cancel-sign-in")
        addNote("Open Google Workspace Setup to check or cancel its sign-in.");
      else addNote("Saving Gmail sign-ins is unavailable for this Workspace connection.");
    } else if (bridge) await connectCanvasFromChat(bridge, gmailAction);
    else addNote("Open the native VANCE window to manage Gmail.");
    return;
  }
  if (/^(?:open|take me to) this (?:canvas )?assignment in (?:google )?chrome[.!?]?$/i.test(text.trim())) {
    chatText.value="";
    addEntry("chat-user","You",text,"");
    const view=currentCanvasAssignmentForQuestions();
    if (view?.openChrome) await view.openChrome();
    else if (view) addNote("Read the Canvas assignment again to get a current Chrome opening review.");
    return;
  }
  const assignmentLines = /^explain lines? ([1-9][0-9]{0,2})(?: (?:to|through) ([1-9][0-9]{0,2}))? (?:from|in) this assignment[.!?]?$/i.exec(text.trim());
  if (assignmentLines || /^show assignment lines[.!?]?$/i.test(text.trim())) {
    const view = currentCanvasAssignmentForQuestions();
    if (view) {
      if (!assignmentLines) {
        addEntry("chat-user", "You", text, "");
        showCanvasAssignmentLines(view);
      } else {
        const first = Number(assignmentLines[1]), last = Number(assignmentLines[2] ?? assignmentLines[1]);
        if (await explainCanvasAssignmentLines(view,first,last,text)) return;
      }
    }
    chatText.value = "";
    return;
  }
  const assignmentQuestion = /^(show|explain|help me (?:understand|with)) question ([1-9][0-9]{0,2}|[a-z]+(?:[- ][a-z]+)?) (?:from|in|on) this assignment[.!?]?$/i.exec(text.trim());
  if (assignmentQuestion) {
    const number=canvasQuestionNumber(assignmentQuestion[2]);
    if (!number) {
      chatText.value="";
      addEntry("chat-user","You",text,"");
      addNote("Use the question number from the reviewed assignment, for example question 11.");
      return;
    }
    if (assignmentQuestion[1].toLowerCase() !== "show") {
      const selected = reviewedCanvasQuestion(number);
      if (selected && /^[a-f0-9]{32}$/.test(selected.view.approval || "")) {
        await readCanvasAssignment(text, selected.view.assignment, selected.view.course, true, false, {...selected,number});
        return;
      }
      chatText.value = "";
      if (selected) addNote("Read the Canvas assignment again to review local processing for this question.");
    } else {
      chatText.value = "";
      addEntry("chat-user", "You", text, "");
      showCanvasAssignmentQuestion(number);
    }
    return;
  }
  const scopedAssignmentEmail = /^(email|send (?:an )?email to|draft (?:an )?email to) my (?:professor|instructor) about (?:(?:question ([1-9][0-9]{0,2}|[a-z]+(?:[- ][a-z]+)?) (?:in|on|from) )?this assignment)(?:[.!?]|\s*:\s*([\s\S]*))?$/i.exec(text.trim());
  if (scopedAssignmentEmail) {
    const [,verb,question,body]=scopedAssignmentEmail;
    const number=question ? canvasQuestionNumber(question) : null;
    const wording=body===undefined ? "" : copyProfessorWording("Question",body)?.body;
    if (wording===undefined || (question && !number)) {
      addNote(wording===undefined ? "Enter a message within 512 UTF-8 bytes after the colon." :
        "Use the question number from the reviewed assignment, for example question 11.");
      return;
    }
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const selection=assignmentProfessorDraft;
    if (selection?.chat !== chatTicket) addNote("Read or explain a Canvas assignment in this chat to start a draft for its instructor.");
    else if (!number || reviewedCanvasQuestion(number)) await selection.open(/^draft /i.test(verb),number,wording);
    return;
  }
  const assignmentEmail = /^(draft a question to|email|send a question to) this assignment['’]?s instructor(?: about question ([1-9][0-9]{0,2}|[a-z]+(?:[- ][a-z]+)?))?[.!?]?$/i.exec(text.trim());
  if (assignmentEmail) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const number=assignmentEmail[2] ? canvasQuestionNumber(assignmentEmail[2]) : null;
    if (assignmentEmail[2] && !number) addNote("Use the question number from the reviewed assignment, for example question 11.");
    else if (assignmentProfessorDraft?.chat === chatTicket)
      await assignmentProfessorDraft.open(assignmentEmail[1].toLowerCase() === "draft a question to", number);
    else addNote("Read or explain a Canvas assignment in this chat to start a draft for its instructor.");
    return;
  }
  if (/^(?:remind me|(?:set|create|schedule) (?:a )?reminder)\b[^\n]*\b(?:canvas|assignment)\b/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    addNote("To save a local Canvas reminder, open “Show saved Canvas assignments” and choose a reminder date for the assignment. No reminder was scheduled.");
    return;
  }
  const agendaCourse = "^(?:review|show) canvas deadlines in (.+?) ";
  const agendaQuestion = "^what(?:['’]s| is) due in canvas for (.+?) ";
  const agendaZone = " in ([A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*)[.!?]?$";
  const agendaDates = "from (\\d{4}-\\d{2}-\\d{2}) to (\\d{4}-\\d{2}-\\d{2})";
  const agendaPeriod = "(today|tomorrow|for the next two days|the day after tomorrow|tomorrow and the following day)";
  const exactAgenda = new RegExp(agendaCourse + agendaDates + agendaZone,"i").exec(text.trim());
  const relativeAgenda = new RegExp(agendaCourse + agendaPeriod + agendaZone,"i").exec(text.trim()) ||
    new RegExp(agendaQuestion + agendaPeriod + agendaZone,"i").exec(text.trim());
  if (exactAgenda || relativeAgenda) {
    const course = (exactAgenda || relativeAgenda)[1];
    const zone = exactAgenda ? exactAgenda[4] : relativeAgenda[3];
    let [start_day,end_day] = exactAgenda ? exactAgenda.slice(2,4) : [];
    let validZone = zone.length <= 80;
    try {
      if (relativeAgenda && validZone) [start_day,end_day] = canvasAgendaRelativeDates(zone, relativeAgenda[2].toLowerCase());
      else new Intl.DateTimeFormat("en", {timeZone:zone});
    } catch { validZone = false; }
    if (professorCourseClue(course)===null ||
        !validZone || !validCanvasAgendaWindow({start_day,end_day,zone})) {
      chatText.value = "";
      addEntry("chat-user", "You", text, "");
      addNote("Choose an exact date range of one to seven days and a named time zone.");
      return;
    }
    retireProfessorWording();
    retireCanvasQuestionReview();
    await findProfessorFromCanvas(text, {clue:course, assignmentLookup:true,
      agenda:{start_day,end_day,zone}});
    return;
  }
  if (new RegExp(agendaCourse + "(?:" + agendaDates + "|" + agendaPeriod + ")[.!?]?$","i").test(text.trim()) ||
      new RegExp(agendaQuestion + agendaPeriod + "[.!?]?$","i").test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    addNote("Add your time zone to the request, for example “in America/Chicago.”");
    return;
  }
  const filteredAssignments = new RegExp("^(?:find|list) canvas assignments matching (.+?) in (" +
    professorCoursePattern + ")[.!?]?$","iu").exec(text.trim());
  if (filteredAssignments && filteredAssignments[2].length <= 48) {
    const title = filteredAssignments[1].trim();
    const bytes = utf8Size(title);
    if (bytes < 2 || bytes > 48 || /[\p{C}\p{Zl}\p{Zp}]/u.test(title)) {
      chatText.value = "";
      addEntry("chat-user", "You", text, "");
      addNote("Enter a short assignment title fragment, such as “Budget.”");
      return;
    }
    retireProfessorWording();
    retireCanvasQuestionReview();
    await findProfessorFromCanvas(text, {clue:filteredAssignments[2],
      assignmentLookup:true,assignmentSearch:title});
    return;
  }
  const courseAssignments = new RegExp("^(?:find|list) canvas assignments in (" +
    professorCoursePattern + ")[.!?]?$","iu").exec(text.trim());
  if (courseAssignments && courseAssignments[1].length <= 48) {
    retireProfessorWording();
    retireCanvasQuestionReview();
    await findProfessorFromCanvas(text, {clue:courseAssignments[1],assignmentLookup:true});
    return;
  }
  const instructorLookup = canvasInstructorIntent(text);
  if (instructorLookup) {
    await startCanvasInstructorLookup(text,instructorLookup);
    return;
  }
  const professorRequest = professorEmailIntent(text);
  if (professorRequest) {
    await startProfessorEmailRequest(text, professorRequest);
    return;
  }
  if (savedCanvasAssignments) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    await showSavedCanvasAssignments();
    return;
  }
  const planningAssignment = /^read canvas assignment ([1-9][0-9]{0,18}) in course ([1-9][0-9]{0,18}) for planning[.!?]?$/i.exec(text.trim());
  if (planningAssignment) {
    await readCanvasAssignment(text, planningAssignment[1], planningAssignment[2], false, true);
    return;
  }
  const assignmentRead = /^(read|explain) canvas assignment ([1-9][0-9]{0,18}) in course ([1-9][0-9]{0,18})[.!?]?$/i.exec(text.trim());
  if (assignmentRead) {
    await readCanvasAssignment(text, assignmentRead[2], assignmentRead[3], assignmentRead[1].toLowerCase() === "explain");
    return;
  }
  if (await canvasCourseMessage(text,savedContactBinding)) return;
  clearCourseFlow();
  if (["connect canvas", "connect my canvas", "connect utd elearning", "set up canvas", "show canvas connection options"].includes(text.trim().toLowerCase().replace(/[.!?]+$/, ""))) {
    tutorContext=null;
    addEntry("chat-user","You",text,"");chatText.value="";
    const bridge = canvasAssignmentBridge();
    if (bridge && !/^show canvas connection options[.!?]*$/i.test(text.trim())) await connectCanvasFromChat(bridge);
    else await showCanvasConnectionOptions();
    return;
  }
  if (["show planning preferences","show my planning preferences"].includes(text.trim().toLowerCase().replace(/[.!?]+$/,""))) {
    tutorContext=null;chatText.value="";addEntry("chat-user","You",text,"");await planningPreferenceAction("list");return;
  }
  if (/^\s*(?:please\s+)?show\s+(?:my\s+)?planning\s+preferences?\b/i.test(text)) {addNote("Use show planning preferences to inspect saved absolute windows. Nothing was sent to AI.");return;}
  const memoryReplace=/^replace local note:([\s\S]*)$/i.exec(text);
  if (memoryReplace) {
    tutorContext=null;
    if (!selectedMemoryEdit) {addNote("Choose Replace on a current saved local statement first. Nothing was saved or sent to AI.");return;}
    await localMemoryChat(text,null,{...selectedMemoryEdit,new_text:memoryReplace[1]});return;
  }
  if (/^\s*(?:please\s+)?replace\s+(?:(?:my|the|a)\s+)?(?:local\s+)?notes?\b/i.test(text)) {addNote("Choose Replace on a saved local statement, then type replace local note:<new text>. Nothing was saved or sent to AI.");return;}
  const memorySave=/^remember (preference|goal):([\s\S]*)$/i.exec(text);
  if (/^\s*(?:please\s+)?remember\b/i.test(text) && !memorySave) {addNote("Use remember preference:<one-line text> or remember goal:<one-line text>. Nothing was sent to AI or saved.");return;}
  const memoryFilter=/^show (?:my )?saved (preferences|goals)[.!?]?$/i.exec(text.trim());
  if (memorySave || memoryFilter || ["show local memory", "show my local memory"].includes(text.trim().toLowerCase().replace(/[.!?]+$/, ""))) {
    tutorContext=null;
    await localMemoryChat(text,memorySave ? {kind:memorySave[1].toLowerCase(),text:memorySave[2]} : null,null,
      memoryFilter ? memoryFilter[1].toLowerCase().slice(0,-1) : null);
    return;
  }
  const savedTutorContext=tutorContext; tutorContext=null; // any other submitted chat turn drops the client reference
  const quoteDraftRequest=/^quote email: ?([\s\S]*)$/i.exec(text);
  if (quoteDraftRequest) {await sourceDraftChat(text,quoteDraftRequest[1],savedContactBinding,true);return;}
  const modelDraftRequest=/^compose email: ?([\s\S]*)$/i.exec(text);
  if (modelDraftRequest) {await modelDraftChat(text,modelDraftRequest[1],savedContactBinding);return;}
  const draftRequest=/^draft email: ?([\s\S]*)$/i.exec(text);
  if (["show contact addresses","show email addresses","find contact addresses in this text"].includes(text.trim().toLowerCase().replace(/[.!?]+$/,"")) || draftRequest) {
    await contactChat(text,draftRequest ? draftRequest[1] : null,savedContactBinding);return;
  }
  const savedBrowser = /^(?:show|list) saved browser (?:selections|text)(?:\s+([\s\S]+?))?[.!?]?$/i.exec(text.trim());
  if (savedBrowser) {
    addEntry("chat-user", "You", text, "");
    chatText.value = "";
    const filter = /^from ([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*)$/i.exec(savedBrowser[1] ?? "");
    if (savedBrowser[1] && (!filter || filter[1].length>253)) {
      activeSavedBrowserList?.retire();
      addNote("Use ‘Show saved browser selections from example.com’ with the exact host name.");
      return;
    }
    await showSavedBrowserSources(filter?.[1].toLowerCase() ?? null);
    return;
  }
  if (["review browser selection", "use selected browser text", "use the browser selection"].includes(text.trim().toLowerCase().replace(/[.!?]+$/, ""))) {
    addEntry("chat-user", "You", text, ""); chatText.value = "";
    await reviewBrowserSelection(); return;
  }
  const consentRequest = text.trim().toLowerCase().replace(/[.!?]+$/, "");
  if (["browser text permission", "show browser text permission", "enable browser text", "allow selected browser text",
       "revoke browser text permission", "stop reading browser text"].includes(consentRequest)) {
    addEntry("chat-user", "You", text, ""); chatText.value = "";
    await showBrowserTextConsent(consentRequest === "revoke browser text permission" || consentRequest === "stop reading browser text");
    return;
  }
  const reviewChoice = text.trim().match(/^review(?: candidate)? ([1-9][0-9]?|100)[.!]?$/i);
  if (reviewChoice) {
    const index = Number(reviewChoice[1]) - 1;
    if (!planningBatch || !activeAttachment || index >= planningBatch.rows.length) { addNote("Choose a number from the current selected file’s candidate list. Ask to review the selected text or show calendar events first."); return; }
    chatText.value = "";
    await openPlanningReview(planningBatch,index);
    return;
  }
  const browserRequest = ["open doordash", "open doordash in chrome", "open doordash in chrome for me", "take me to doordash"].includes(text.trim().toLowerCase().replace(/[.!]+$/, ""));
  const linksRequest = ["show source links", "show links in this text", "show links in this email", "show links in this message", "where do i register"].includes(text.trim().toLowerCase().replace(/[.!]+$/, ""));
  const sittingRequest = ["does this email mention an exam", "does this message mention an exam", "does this message report an exam sitting", "check this email for an exam sitting"].includes(text.trim().toLowerCase().replace(/[.!?]+$/, ""));
  if (sittingRequest && (!activeAttachment || activeAttachment.kind !== "message")) { addNote("Select a complete plain email snapshot first. This local model check only interprets its quoted text; it cannot verify your exams, enrollment or signup."); return; }
  if (linksRequest && (!activeAttachment || !["text","message"].includes(activeAttachment.kind))) { addNote("Select a saved text or plain email snapshot first. I can show cited URLs locally; I have not verified a registration site or your signup."); return; }
  if (!activeAttachment && ["show this assignment", "read this assignment", "show this canvas assignment", "review this assignment", "plan this assignment", "review this assignment for planning"].includes(text.trim().toLowerCase().replace(/[.!]+$/, ""))) {
    addNote("Attach an assignment snapshot or select one from ‘show saved assignments’ first. No school account is connected.");
    return;
  }
  const projectionWindow = text.trim().match(/^(?:(?:expand|project) (?:this )?calendar|show (?:this )?calendar occurrences) from ([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z) to ([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z)$/i);
  const projectionRequest = Boolean(projectionWindow) || ["expand this calendar", "show recurring calendar events", "show upcoming calendar occurrences", "show my calendar for the next week"].includes(text.trim().toLowerCase().replace(/[.!]+$/, ""));
  if (projectionRequest && (!activeAttachment || activeAttachment.kind !== "calendar")) { addNote("Attach a calendar or select one from ‘show saved calendars’ first."); return; }
  if (/^plan my day with a break\b/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const match = /^plan my day with a break:\s*(\d{1,2}) minutes? after (\d{1,3}) minutes? of work(?:,? with (\d{1,2}) minutes? after fixed commitments)?(?: on (\d{4}-\d{2}-\d{2}) in ([A-Za-z0-9_+/-]{1,80}))?[.!?]?$/i.exec(text.trim());
    const minutes = Number(match?.[1]), after = Number(match?.[2]), transition=match?.[3] ? Number(match[3]) : null;
    if (!match || minutes < 5 || minutes > 60 || after < 15 || after > 180 ||
        (transition!==null && (transition<1 || transition>60)) ||
        (match[4] && !validReviewedDateChoice(match[4],match[5]))) {
      addNote("Try “Plan my day with a break: 10 minutes after 45 minutes of work.” Choose a 5–60 minute break after 15–180 minutes of proposed work.");
      return;
    }
    await planWithFocusBreak(after,minutes,match[4] ? {day:match[4],zone:match[5]} : null,()=>true,transition);
    return;
  }
  if (/^plan my day with transition time\b/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const match = /^plan my day with transition time:\s*([1-9][0-9]?)\s+minutes?[.!?]?$/i.exec(text.trim());
    const minutes = match ? Number(match[1]) : 0;
    if (minutes < 1 || minutes > 60) {
      addNote("Try “Plan my day with transition time: 10 minutes.” Choose 1–60 minutes.");
      return;
    }
    await planWithFixedTransition(minutes);
    return;
  }
  if (/^show planning gaps on\b/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const match = /^show planning gaps on (\d{4}-\d{2}-\d{2}) in ([A-Za-z0-9_+/-]{1,80})[.!?]?$/i.exec(text.trim());
    if (!match || !validReviewedDateChoice(match[1],match[2])) {
      addNote("Choose a date and a named time zone. For example, “Show planning gaps on 2030-12-03 in America/Chicago.”");
      return;
    }
    await planOnReviewedDate(match[1],match[2],{onlyGaps:true});
    return;
  }
  if (/^keep .{1,32} free on\b/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const match = /^keep (\d{2}:\d{2}) to (\d{2}:\d{2}) free on (\d{4}-\d{2}-\d{2}) in ([A-Za-z0-9_+/-]{1,80})[.!?]?$/i.exec(text.trim());
    if (!match || !validReviewedDateChoice(match[3],match[4]) || !validFreeTimeChoice(match[1],match[2])) {
      addNote("Try “Keep 12:00 to 13:00 free on 2030-12-03 in America/Chicago.” Use a named time zone and 24-hour times.");
      return;
    }
    await planOnReviewedDate(match[3],match[4],{freeTime:{start_local:match[1],end_local:match[2]}});
    return;
  }
  if (/^compare my reviewed plan on\b/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user","You",text,"");
    const match=/^compare my reviewed plan on (\d{4}-\d{2}-\d{2}) in ([A-Za-z0-9_+/-]{1,80})[.!?]?$/i.exec(text.trim());
    const baseline=activeDatedPlanComparison;
    if (!match || baseline?.ticket!==chatTicket || baseline.date.day!==match[1] || baseline.date.zone!==match[2]) {
      addNote("Preview that date in this chat first, then use its Compare with a fresh proposal button.");
      return;
    }
    await baseline.compare();
    return;
  }
  const deadlineWeek=/^show (?:my )?reviewed deadlines (?:for the )?next (?:seven|7) (?:days|dates)(?: in ([A-Za-z0-9_+/-]{1,80}))?[.!?]?$/i.exec(text.trim()) ||
    /^what(?:['’]s| is) due (?:(?:in|over|during) )?(?:the )?next (?:seven|7) days(?: in ([A-Za-z0-9_+/-]{1,80}))?[.!?]?$/i.exec(text.trim());
  const pastDeadlineWeek=/^show (?:my )?reviewed deadlines (?:for the )?(?:previous|last) (?:seven|7) (?:days|dates)(?: in ([A-Za-z0-9_+/-]{1,80}))?[.!?]?$/i.exec(text.trim()) ||
    /^what was due (?:(?:in|over|during) )?(?:the )?(?:previous|last) (?:seven|7) days(?: in ([A-Za-z0-9_+/-]{1,80}))?[.!?]?$/i.exec(text.trim());
  if (deadlineWeek || pastDeadlineWeek) {
    chatText.value="";
    addEntry("chat-user","You",text,"");
    const zone=(deadlineWeek || pastDeadlineWeek)[1] || Intl.DateTimeFormat().resolvedOptions().timeZone;
    const day=reviewedDeadlineDay(pastDeadlineWeek ? "seven-days-ago" : "today",zone);
    if (!day) {addNote("Choose a valid named time zone.");return;}
    await previewReviewedDeadlineDate({day,zone},()=>true,{week:true,pastWeek:Boolean(pastDeadlineWeek)});
    return;
  }
  const shortDeadlineRequest=currentDeadlineIntent(text) ||
    /^what was due (yesterday)(?: in ([A-Za-z0-9_+/-]{1,80}))?[.!?]?$/i.exec(text.trim());
  if (shortDeadlineRequest || /^show (?:my )?reviewed deadlines\b/i.test(text.trim())) {
    chatText.value="";
    addEntry("chat-user","You",text,"");
    const match=shortDeadlineRequest ||
      /^show (?:my )?reviewed deadlines(?: (?:on )?(yesterday|today|tomorrow|\d{4}-\d{2}-\d{2})(?: in ([A-Za-z0-9_+/-]{1,80}))?)?[.!?]?$/i.exec(text.trim());
    if (!match) {
      addNote("Try “Show reviewed deadlines tomorrow” or “Show reviewed deadlines on 2030-12-03 in America/Chicago.”");
      return;
    }
    if (!match[1]) {
      const ticket=chatTicket, current=()=>ticket===chatTicket;
      const card=addEntry("chat-assistant","Reviewed deadlines",
        "Choose a date and time zone. Only your current reviewed planning inputs will be checked.","Local review");
      offerReviewedDatePicker(card,current,{label:"Choose a deadline date",dateLabelText:"Deadline date",
        preview:(date,active)=>previewReviewedDeadlineDate(date,active)});
      return;
    }
    const zone=match[2] || Intl.DateTimeFormat().resolvedOptions().timeZone;
    const day=reviewedDeadlineDay(match[1].toLowerCase(),zone);
    if (!day) {addNote("Choose a date and a valid named time zone.");return;}
    const ticket = chatTicket, setupGeneration = accountSetupGeneration;
    const current = () => ticket === chatTicket && setupGeneration === accountSetupGeneration;
    await previewReviewedDeadlineDate({day,zone},current);
    if (current() && currentDeadlineIntent(text) && canSetUpCanvas && canvasAssignmentBridge()) {
      offerCanvasDeadlineLookup({day,zone}, current);
    }
    return;
  }
  if (/^plan two days from\b/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user","You",text,"");
    const match=/^plan two days from (\d{4}-\d{2}-\d{2}) in ([A-Za-z0-9_+/-]{1,80})[.!?]?$/i.exec(text.trim());
    if (!match || !validReviewedDateChoice(match[1],match[2])) {
      addNote("Choose the first date and its time zone, for example “Plan two days from 2030-12-03 in America/Chicago.”");
      return;
    }
    await previewTwoDates({day:match[1],zone:match[2]},()=>true);
    return;
  }
  if (/^plan my day on\b/i.test(text.trim())) {
    chatText.value = "";
    addEntry("chat-user", "You", text, "");
    const match = /^plan my day on (\d{4}-\d{2}-\d{2}) in ([A-Za-z0-9_+/-]{1,80})(?: with ([1-9][0-9]?) minutes? of transition time)?[.!?]?$/i.exec(text.trim());
    const minutes = match?.[3] ? Number(match[3]) : null;
    if (!match || !validReviewedDateChoice(match[1], match[2]) || (minutes !== null && minutes > 60)) {
      addNote("Choose a date and a named time zone. For example, “Plan my day on 2030-12-03 in America/Chicago.” You can add 1–60 minutes of transition time.");
      return;
    }
    await planOnReviewedDate(match[1], match[2], {minutes});
    return;
  }
  const dayPlanningRequest = ["organize my day", "make a study plan"].includes(text.trim().toLowerCase().replace(/[.!?]+$/, ""));
  if (activeAttachment && dayPlanningRequest) {
    const sourceQuestion = {text:"find obligations in this text",message:"find obligations in this email",calendar:"show calendar events",canvas:"review this assignment"}[activeAttachment.kind];
    addNote("Do you want a proposal from all reviewed tasks, or to review the selected source? Say ‘plan my reviewed tasks’ for the reviewed proposal, or ‘" + sourceQuestion + "’ for this source. The selected source and any unfinished review are still open; nothing was added to your plan.");
    return;
  }
  const candidatesRequest = ["find obligations in this email", "find obligations in this message", "review this email for planning", "show calendar events", "review this calendar", "find events in this calendar", "find obligations in this text", "find deadlines in this text", "find assignments in this text", "extract tasks from this text", "review this text for planning", "what do i need to do from this text", "plan from this text"].includes(text.trim().toLowerCase().replace(/[.!]+$/, ""));
  if (candidatesRequest && !activeAttachment) { addNote("Select a saved text or attach one first, then ask me to find obligations in this text."); return; }
  const overnightRequest = /^(?:hey vance[, ]+)?(?:can you tell me )?what happened overnight[.!?]*$/i.test(text.trim());
  const briefingRequest = overnightRequest || dailyBriefingIntent(text);
  const nextReviewedStep = /^(?:what(?:'s|’s| is) next in my (?:reviewed )?plan|show my next reviewed step)[.!?]?$/i.test(text.trim());
  const beforeCommitmentRequest = /^what (?:can|could|should) i work on before my next (?:reviewed meeting|fixed commitment)[.!?]?$/i.test(text.trim());
  const nextCommitmentRequest = beforeCommitmentRequest || /^(?:what(?:'s|’s| is) my next (?:reviewed meeting|fixed commitment)|show my next (?:reviewed meeting|fixed commitment))[.!?]?$/i.test(text.trim());
  const planningGapsRequest = /^(what am i missing from my plan|show planning gaps)[.!?]?$/i.test(text.trim());
  const reviewPlanRequest = dayPlanningRequest || briefingRequest || planningGapsRequest || nextReviewedStep || nextCommitmentRequest || ["plan reviewed inputs", "plan my reviewed tasks", "show a plan from reviewed inputs"].includes(text.trim().toLowerCase().replace(/[.!]+$/, ""));
  const reviewListRequest = ["show reviewed planning", "show saved planning"].includes(text.trim().toLowerCase().replace(/[.!]+$/, ""));
  const listRequest = ["show saved texts", "list saved texts", "show saved files", "show saved calendars", "list saved calendars", "show saved messages", "list saved messages", "show saved assignments", "list saved assignments"].includes(text.trim().toLowerCase().replace(/[.!]+$/, ""));
  const messagePreviewRequest = ["show this message", "show this email", "read this email", "read this message", "show the selected email", "what does this message say", "what does this email say"].includes(text.trim().toLowerCase().replace(/[.!?]+$/, ""));
  const messageTurnRequest = Boolean(activeAttachment && activeAttachment.kind === "message" && !planningDraft && !messagePreviewRequest && !sittingRequest && !candidatesRequest && !linksRequest && !browserRequest && !listRequest && !reviewPlanRequest && !reviewListRequest);
  const selectedModelRequest = messageTurnRequest || sittingRequest || Boolean(activeAttachment && candidatesRequest && ["text","message"].includes(activeAttachment.kind));
  if (!planningDraft && !linksRequest && !reviewPlanRequest && !reviewListRequest && !browserRequest && !listRequest && !(activeAttachment && activeAttachment.kind !== "text" && !selectedModelRequest) && !["ready", "stopped"].includes(modelState)) {
    addNote("Local AI is not available yet. Check Tools & context for its status.");
    return;
  }
  const ticket = chatTicket;
  const modelGeneration = modelTicket;
  const selected = activeAttachment ? {...activeAttachment} : null;
  if (selected && !planningDraft && !browserRequest && !listRequest && size > 512) { addNote("Questions about the selected text are limited to 512 UTF-8 bytes."); return; }
  const setupGeneration = accountSetupGeneration;
  const ownsTurn = () => ticket === chatTicket && modelGeneration === modelTicket;
  const current = () => ownsTurn() && (!reviewPlanRequest || setupGeneration === accountSetupGeneration);
  chatBusy = true;
  updateCompanionControls();
  addEntry("chat-user", "You", text, "");
  chatText.value = "";
  try {
    if (linksRequest) {
      discardPlanningReview();
      const payload=await request({cmd:"source-links",id:selected.id,kind:selected.kind});
      if (current()) renderSourceLinks(payload);
      return;
    }
    if (selected && selected.kind === "canvas" && !browserRequest && !listRequest && !reviewPlanRequest && !reviewListRequest && !planningDraft) {
      discardPlanningReview();
      if (["review this assignment", "plan this assignment", "review this assignment for planning"].includes(text.trim().toLowerCase().replace(/[.!]+$/, ""))) {
        const review = await request({cmd:"canvas-review-open",attachment_id:selected.id});
        if (current()) renderPlanningReview(review);
        return;
      }
      const payload = await request({cmd:"canvas-preview",id:selected.id});
      if (current()) renderCanvasPreview(payload,selected.filename);
      return;
    }
    if (selected && selected.kind === "message" && !browserRequest && !listRequest && !reviewPlanRequest && !reviewListRequest && !planningDraft && messagePreviewRequest) {
      discardPlanningReview();
      const payload = await request({cmd:"message-preview",id:selected.id});
      if (current()) renderMessagePreview(payload,selected.filename);
      return;
    }
    if (projectionRequest) {
      discardPlanningReview();
      const now = new Date();
      const start = projectionWindow ? projectionWindow[1].toUpperCase() : now.toISOString().replace(/\.[0-9]{3}Z$/, "Z");
      const end = projectionWindow ? projectionWindow[2].toUpperCase() : new Date(now.getTime()+7*86400000).toISOString().replace(/\.[0-9]{3}Z$/, "Z");
      const payload = await request({cmd:"calendar-project",id:selected.id,start,end});
      if (current()) renderCalendarProjection(payload,selected.filename);
      return;
    }
    if (reviewPlanRequest) {
      const reminderRevision = briefingRequest ? retireCanvasBriefingReminders() : null;
      const plan = await request({cmd:briefingRequest ? "local-day-briefing" : nextReviewedStep || nextCommitmentRequest ? "reviewed-day-briefing" : "reviewed-day-plan"});
      if (!current()) return;
      if (!validReviewedDayPlan(plan) || (briefingRequest && !readOnlyBriefing(plan)) ||
          (nextCommitmentRequest && (!Array.isArray(plan.effects) || plan.effects.length))) {
        addNote("A current reviewed plan was not available. Nothing was scheduled or executed.");
        return;
      }
      const scope = "Current reviewed planning inputs only";
      const reply = reviewedPlanReply(plan);
      const suggestion = nextReviewedStep || briefingRequest || nextCommitmentRequest ?
        reviewedNextStep(plan.data,{fixedOnly:nextCommitmentRequest}) : null;
      if (beforeCommitmentRequest) {
        showWorkBeforeCommitment(plan.data,suggestion,current,ticket);
        return;
      }
      const item = nextCommitmentRequest
        ? addEntry("chat-assistant", "Next reviewed fixed commitment", suggestion?.text ||
          (plan.data?.coverage==="no reviewed rows selected" ? "No current reviewed items are available." :
            "I couldn’t confirm the next fixed commitment from the current reviewed inputs."), scope)
        : nextReviewedStep
        ? addEntry("chat-assistant", "Next in your reviewed plan", suggestion?.text || reply, scope)
        : planningGapsRequest
        ? addEntry("chat-assistant", "Planning gaps", reviewedPlanningGaps(plan.data, reply), scope)
        : briefingRequest
          ? renderDailyBriefing(plan, reply, suggestion, null, reminderRevision)
          : addEntry("chat-assistant", "Proposed next 24 hours", reply, scope);
      if (overnightRequest) appendOvernightCoverage(item);
      if (!nextReviewedStep && !nextCommitmentRequest && !briefingRequest) appendEvidence(item,plan.data,"Plan inputs & evidence");
      if (!planningGapsRequest && !nextReviewedStep && !nextCommitmentRequest) {
        offerReviewedDatePicker(item, current);
        offerSavedPlanningWindows(item, current);
        if (plan.data?.proposal) offerFocusBreak(item,current);
      }
      if (suggestion?.review) offerExactPlanningItem(item,suggestion.review,current,ticket);
      if (briefingRequest) {
        offerBriefingDeadlineWindows(item,current);
        offerPlanningReviewQueue(item,current,ticket);
        offerBriefingRefresh(item, plan, overnightRequest);
      }
      if (planningGapsRequest || nextReviewedStep || nextCommitmentRequest || briefingRequest) offerReviewedPlanningInputs(item, current, ticket);
      else if (hasNativeAccountSetup && canSetUpCanvas) {
        const choose = document.createElement("button");
        choose.type = "button";
        choose.textContent = "Choose a saved Canvas assignment";
        choose.addEventListener("click", async () => {
          if (!current() || chatBusy || choose.disabled || startBusy || obligationBusy || attachmentBusy ||
              asrBusy || microphone?.active) return;
          choose.disabled = true;
          await showSavedCanvasAssignments();
        });
        item.append(choose);
      }
      if (planningDraft) addNote("The review still in progress has not been saved and is not part of this proposal.");
      return;
    }
    if (reviewListRequest) {
      await readReviewedPlanning(current);
      return;
    }
    if (listRequest) {
      const name = text.trim().toLowerCase().replace(/[.!]+$/, "");
      if (!name.includes("calendars") && !name.includes("messages") && !name.includes("assignments")) {
        const saved = await request({cmd: "attachment-list"});
        if (current()) renderSavedAttachments(saved);
      }
      if (name.includes("assignments") || name === "show saved files") {
        const saved = await request({cmd:"canvas-list"});
        if (current()) renderSavedAttachments(saved,"canvas");
      }
      if (name.includes("messages") || name === "show saved files") {
        const saved = await request({cmd:"message-list"});
        if (current()) renderSavedAttachments(saved,"message");
      }
      if (name.includes("calendars") || name === "show saved files") {
        const saved = await request({cmd: "calendar-list"});
        if (current()) renderSavedAttachments(saved, "calendar");
      }
      return;
    }
    if (browserRequest) {
      let launchAttempted = false;
      try {
        const prepared = await request({cmd: "browser-prepare", text});
        if (!current()) return;
        if (prepared?.status === "extension-limit") {
          addNote("This session reached its browser-request limit. Restart VANCE to continue; no request was sent.");
          return;
        }
        if (prepared?.status !== "prepared" || prepared.intent !== "browser.doordash-home" ||
            prepared.application !== "Google Chrome" || prepared.url !== "https://www.doordash.com/" || !contactUUID(prepared.id)) {
          addNote("Browser request was not prepared. No launch was confirmed.");
          return;
        }
        const matchesOperation = result => result?.id === prepared.id &&
          result.intent === prepared.intent && result.application === prepared.application && result.url === prepared.url;
        launchAttempted = true;
        let result = await request({cmd: "browser-launch", id: prepared.id});
        if (!current()) return;
        for (let poll=0; poll<20 && matchesOperation(result) &&
            ["extension-queued","extension-dispatched"].includes(result.status); poll++) {
          await new Promise(resolve=>setTimeout(resolve,250));
          if (!current()) return;
          result = await request({cmd:"browser-operation",id:prepared.id});
          if (!current()) return;
        }
        if (matchesOperation(result) && ["extension-queued","extension-dispatched"].includes(result.status)) {
          result = await request({cmd:"browser-cancel",id:prepared.id});
          if (!current()) return;
        }
        if (!matchesOperation(result) || typeof result.status !== "string") {
          addNote("The browser outcome could not be confirmed. Check Chrome before trying again.");
          return;
        }
        const states = {
          "extension-reported-opened": "The Chrome extension reports that it opened a tab for DoorDash. The loaded page and sign-in have not been independently verified.",
          "extension-reported-failed": "The Chrome extension reported a tab-opening error. I have not retried.",
          "extension-unavailable": "The paired Chrome extension is unavailable. No command was queued and I have not used a different launcher.",
          "extension-limit": "This session reached its browser-request limit. Restart VANCE to continue; no request was sent.",
          "extension-queued": "The request is still queued for the paired Chrome extension. A tab opening has not been confirmed.",
          "extension-dispatched": "The request was sent to the Chrome extension; its tab result is still pending. I have not retried.",
          "extension-unknown": "The browser outcome is unknown. A tab may have opened; I have not retried.",
          "launch-requested": "I requested Google Chrome to open DoorDash’s public homepage. I have not verified the loaded page or inspected your sign-in.",
          "launch-unavailable": "The Chrome launch was unavailable or reported an error. The page outcome is unverified; I have not retried.",
          "launch-uncertain": "The Chrome launch outcome is uncertain. It may already have opened the page; I have not retried.",
          "launch-pending": "This browser operation is already in progress. It has not been sent a second time.",
          "not-sent": "The browser request was not sent and will not dispatch later."
        };
        const item = addEntry("chat-model", "VANCE", Object.hasOwn(states, result.status) ? states[result.status] :
          "The browser outcome could not be confirmed. Check Chrome before trying again.", "Public navigation · No account read, order or payment");
        const details = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = "Operation evidence";
        const evidence = document.createElement("pre");
        evidence.textContent = JSON.stringify(result, null, 2);
        details.append(summary, evidence);
        item.append(details);
        return;
      } catch {
        if (current()) addNote(launchAttempted
          ? "The browser outcome could not be confirmed. Check Chrome before trying again."
          : "The browser request could not be prepared. No Chrome launch was requested.");
      }
      return;
    }
    if (planningDraft && !sittingRequest) {
      const draft = {...planningDraft};
      const response = await request({cmd:"plan-review-message", draft_id:draft.id, version:draft.version, text});
      if (current()) renderPlanningReview(response);
      return;
    }
    if (selected && selected.kind === "calendar") {
      discardPlanningReview();
      const payload = await request({cmd:"calendar-candidates",id:selected.id});
      if (!current()) return;
      if (payload.status === "calendar-candidates" && Array.isArray(payload.candidates)) renderAttachmentCandidates(payload,selected.filename);
      else addNote("Calendar reading unavailable. No event was scheduled or submitted.");
      return;
    }
    if (!await ensureChatModel(current, modelGeneration) || !current()) return;
    if (sittingRequest) {
      discardPlanningReview();
      const payload=await request({cmd:"message-sitting",id:selected.id});
      if (current()) renderSittingEvidence(payload);
      return;
    }
    if (messageTurnRequest) {
      discardPlanningReview();
      const payload = await request({cmd:"message-turn",id:selected.id,text});
      if (current()) renderMessageTurn(payload,selected.filename);
      return;
    }
    if (selected && candidatesRequest) {
      discardPlanningReview();
      const payload = await request({cmd: selected.kind === "message" ? "message-candidates" : "attachment-candidates", id: selected.id});
      if (!current()) return;
      if (payload.status === "candidates-only" && Array.isArray(payload.candidates)) {
        renderAttachmentCandidates(payload, selected.filename);
      } else {
        addNote(payload.reason === "obligation-source-too-large" ? "This text is too large for a complete obligation reading. Nothing was extracted or scheduled; no partial scan was substituted." : "No obligation extraction was published (" + (payload.reason || "unavailable") + "). Nothing was scheduled.");
      }
      return;
    }
    if (selected) {
      const tutorCue=/\b(step[ -]by[ -]step|walk me through|tutor me)\b/i.test(text);
      const tutorNegated=/\b(?:do not|don't|dont|avoid|skip|without|no)\s+(?:(?:go|explain|use|a|any|need|to)\s+){0,3}(?:step[ -]by[ -]step|walk me through|tutor me)\b/i.test(text);
      const followup = selected.kind === "text" && !tutorNegated && savedTutorContext && savedTutorContext.id===selected.id &&
        savedTutorContext.source_id===selected.source_id && savedTutorContext.sha256===selected.sha256 &&
        /^(?:explain (?:that |it )?again|why is that|i still (?:don't|do not|don’t) understand|can you explain that differently)[.!?]*$/i.test(text.trim());
      const previous = followup ? savedTutorContext : null;
      const tutoring = selected.kind === "text" && (followup || tutorCue && !tutorNegated);
      tutorContext = null; // no automatic replay, including lost or refused replies
      const answer = await request({cmd: followup ? "attachment-tutor-followup" : tutoring ? "attachment-tutor" : "attachment-answer", id: selected.id, question: text, ...(followup ? {turn_id:previous.turn_id} : {})});
      if (!current()) return;
      if (tutoring) {
        renderSelectedTextTutor(answer,selected,Boolean(followup));
      } else if (answer.profile === "selected-text-answer-v2") {
        renderSelectedTextAnswer(answer,selected);
      } else if (answer.status === "answered-from-source" && typeof answer.quote === "string" && answer.quote) {
        const item = addEntry("chat-model", "VANCE", "From " + selected.filename + ":\n\n" + answer.quote,
          "Exact source quote · Interpretation and completeness not independently verified");
        appendEvidence(item, answer, "Source & model interpretation");
      } else if (answer.status === "insufficient-evidence") {
        addEntry("chat-model", "VANCE", "I couldn't support an answer from the selected text.", "No unsupported substitute answer");
      } else {
        addNote(answer.reason === "source-too-large-for-complete-context" ? "This text is too large for complete-source answering. It remains stored locally; no partial answer was generated." : "Selected-text answer unavailable (" + (answer.reason || "unavailable") + ").");
      }
      return;
    }
    activeChatTurnSave?.remove();
    activeChatTurnSave = null;
    const payload = await withChatActivity("Generating a local reply…", current,
      () => request({cmd: "agent-chat", text}));
    if (!current()) return;
    if (payload && payload.status === "answered" && typeof payload.reply === "string" && payload.reply && (payload.authority === "text-only" && payload.tool === "none" || payload.authority === "read-only-tools" && ["capabilities", "context.reviewed", "day.reviewed", "profile.read"].includes(payload.tool))) {
      const item = addEntry("chat-model", "VANCE", payload.reply,
        payload.authority === "text-only" ? "Local AI · Text response" : "Used " + ({"capabilities":"capability information", "context.reviewed":"reviewed context", "day.reviewed":"day planning", "profile.read":"saved context"}[payload.tool]));
      if (payload.authority === "text-only" && /^[a-f0-9]{32}$/.test(payload.save_token || "")) {
        offerChatTurnSave(item, payload.save_token, current);
      }
      if (payload.authority === "read-only-tools" && payload.data && typeof payload.data === "object") {
        const disclosure = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = "Sources & evidence";
        const evidence = document.createElement("pre");
        evidence.textContent = JSON.stringify(payload.data, null, 2);
        disclosure.append(summary, evidence);
        item.append(disclosure);
      }
      return;
    }
    const reason = payload && typeof payload.reason === "string" ? payload.reason : "unavailable";
    addNote("No answer was produced (" + reason + ").");
  } catch (_) {
    if (current()) addNote(planningDraft ? "The review receipt could not be read. It may already have saved; say ‘show reviewed planning’ to inspect before retrying. No automatic retry was made." : "The response could not be read. No substitute answer was written.");
  } finally {
    if (ownsTurn()) { chatBusy = false; updateCompanionControls(); }
  }
}

let activeChatTurnSave = null;

function offerChatTurnSave(item, token, current) {
  const controls = document.createElement("div");
  const button = document.createElement("button");
  const feedback = document.createElement("p");
  feedback.setAttribute("role", "status");
  button.type = "button";
  button.textContent = "Review conversation to save";
  activeChatTurnSave = controls;
  let confirming = false;
  button.addEventListener("click", async () => {
    if (!current() || activeChatTurnSave !== controls || button.disabled || chatBusy) return;
    if (!confirming) {
      button.disabled = true;
      try {
        const preview = await request({cmd:"agent-chat-save-preview", token});
        if (!current() || activeChatTurnSave !== controls) return;
        if (preview?.status !== "chat-save-preview" || !Array.isArray(preview.messages) ||
            !preview.messages.length || preview.messages.length > 24 || preview.messages.length % 2 ||
            preview.messages.some((message, index) => message?.role !== (index % 2 ? "assistant" : "user") ||
              typeof message.text !== "string" || !message.text || message.text.length > 2048)) {
          throw new Error("Preview unavailable");
        }
        const messages = document.createElement("ol");
        for (const message of preview.messages) {
          const row = document.createElement("li");
          row.textContent = (message.role === "user" ? "You: " : "VANCE: ") + message.text;
          messages.append(row);
        }
        controls.replaceChildren(feedback, messages, button);
        confirming = true;
        button.textContent = "Confirm local save";
        feedback.textContent = "Save the " + preview.messages.length + " messages below to History on this Mac.";
      } catch {
        if (current() && activeChatTurnSave === controls) feedback.textContent = "The conversation could not be previewed.";
      } finally {
        if (current() && activeChatTurnSave === controls) button.disabled = false;
      }
      return;
    }
    button.disabled = true;
    try {
      const saved = await request({cmd:"agent-chat-save", token, human_confirmed:true});
      if (!current() || activeChatTurnSave !== controls) return;
      if (saved?.status !== "chat-turn-saved") throw new Error("Save unavailable");
      controls.replaceChildren(feedback);
      activeChatTurnSave = null;
      feedback.textContent = "Saved to History.";
      if (historyDrawer.open) {
        clearConversationHistory();
        historyQuery.value = "";
        await showConversationHistory();
      }
    } catch {
      if (current() && activeChatTurnSave === controls) {
        button.disabled = false;
        feedback.textContent = "The conversation could not be saved.";
      }
    }
  });
  controls.append(button, feedback);
  item.append(controls);
}

async function ensureChatModel(current, modelGeneration) {
  // Sending is the explicit user gesture that starts this local-only model.
  // Loading the page itself still never starts inference.
  if (modelState === "stopped") {
    return withChatActivity("Starting local AI…", current, async () => {
      const started = await request({cmd: "model-start"});
      if (modelGeneration !== modelTicket) return false;
      applyStatus(started);
      if (!current()) return false;
      const deadline = Date.now() + 30000;
      while (modelState === "loading" && Date.now() < deadline) {
        await new Promise(resolve => setTimeout(resolve, 400));
        if (!current()) return false;
        const state = await request({cmd: "model-status"});
        if (modelGeneration !== modelTicket) return false;
        applyStatus(state);
        if (!current()) return false;
      }
      if (!current()) return false;
      if (modelState !== "ready") {
        addNote("Local AI did not become ready in time. Your message was not sent to it. You can retry after checking its status.");
        return false;
      }
      return true;
    });
  }
  if (!current()) return false;
  return true;
}

async function answerSMSChatDraft(text, draft) {
  if (!["ready", "stopped"].includes(modelState)) {
    addNote("Local AI is not available yet. Check Tools & context for its status.");
    return;
  }
  if (pendingSMSChatDraft !== draft || chatText.value !== text) return;
  pendingSMSChatDraft = null;
  const ticket = chatTicket, modelGeneration = modelTicket;
  const consentRevision = smsConsentRevision;
  const pending = {origin:draft, retired:false};
  activeSMSAnswer = pending;
  const sameTurn = () => ticket === chatTicket && modelGeneration === modelTicket;
  const current = () => activeSMSAnswer === pending && !pending.retired &&
    sameTurn() && consentRevision === smsConsentRevision;
  chatBusy = true;
  updateCompanionControls();
  trackSMSReceiptEntry(addEntry("chat-user", "You", text, "From SMS · Local text response"), draft);
  chatText.value = "";
  try {
    if (!await ensureChatModel(current, modelGeneration) || !current()) return;
    const result = await withChatActivity("Generating a local SMS reply…", current,
      () => request({cmd:"texting-answer", inbound:draft.inbound, body:draft.body, text}));
    if (!current()) return;
    if (result?.status !== "answered" || result.inbound !== draft.inbound ||
        result.authority !== "text-only" || typeof result.reply !== "string" || !result.reply) {
      addNote("No local SMS answer was available. Reopen the SMS from the inbox if needed.");
      return;
    }
    const receipt = await readCurrentSMSReceipt(draft.inbound, current);
    if (receipt === null || !current()) return;
    if (!matchesSMSReceipt(receipt, draft.inbound, draft.body)) {
      retireSMSReceiptContext(origin => origin.inbound === draft.inbound && origin.body === draft.body);
      addNote("The original SMS is no longer available for this answer.");
      return;
    }
    const item = addEntry("chat-model", "VANCE", result.reply, "Local AI · SMS text response");
    trackSMSReceiptEntry(item, draft);
    if (draft.reply && result.reply_status === null && !receipt.reply_status) {
      attachSMSAnswerReply(item, draft, ticket, result.reply, {sourceBody:draft.body});
    }
  } catch {
    if (current()) addNote("The local SMS answer could not be read. No reply was submitted.");
  } finally {
    if (activeSMSAnswer === pending) {
      activeSMSAnswer = null;
      if (sameTurn()) {
        chatBusy = false;
        updateCompanionControls();
      }
    }
  }
}

async function confirmCurrentSMSChatDraft(text, draft) {
  if (pendingSMSChatDraft !== draft || checkingSMSChatDraft === draft) return false;
  if (draft.ticket !== chatTicket) {
    addNote("This SMS draft is no longer current. Clear the composer and reopen it from the SMS inbox.");
    return false;
  }
  const revision = composerRevision;
  checkingSMSChatDraft = draft;
  try {
    const result = await readCurrentSMSReceipt(draft.inbound, () => pendingSMSChatDraft === draft && draft.ticket === chatTicket);
    if (result === null || pendingSMSChatDraft !== draft || draft.ticket !== chatTicket
        || revision !== composerRevision || chatText.value !== text) return false;
    if (!matchesSMSReceipt(result, draft.inbound, draft.body)) {
      retireSMSReceiptContext(origin => origin.inbound === draft.inbound && origin.body === draft.body);
      updateCompanionControls();
      addNote("The SMS used for your chat draft is no longer available.");
      return false;
    }
    if (chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy || microphone?.active) return false;
    return true;
  } catch {
    if (pendingSMSChatDraft === draft && draft.ticket === chatTicket) addNote("The SMS draft could not be rechecked.");
    return false;
  } finally {
    if (checkingSMSChatDraft === draft) checkingSMSChatDraft = null;
  }
}

function professorOriginFields(origin) {
  if (origin.messagesOrigin) return {messages_origin: origin.messagesOrigin};
  return {sms_origin: {inbound: origin.inbound, body: origin.body}};
}

async function matchesCurrentProfessorOrigin(origin, current) {
  if (!origin.messagesOrigin) return matchesCurrentSMSReceipt(origin.inbound, origin.body, current);
  if (!current()) return false;
  const result = await canvasAssignmentBridge().postMessage({
    messages_professor: "check", messages_origin: origin.messagesOrigin,
  });
  return current() && result?.current === true;
}

function validMessagesCalendarReceipt(receipt) {
  return localPlanKeys(receipt, ["submission", "delivery"]) &&
    ["accepted", "refused", "outcome-unknown"].includes(receipt.submission) &&
    ["unconfirmed", "delivered", "undelivered"].includes(receipt.delivery) &&
    (receipt.submission !== "refused" || receipt.delivery === "unconfirmed");
}

function wireMessagesCalendarOutcome(button, feedback, bridge, token, current, ticket) {
  button.addEventListener("click", async () => {
    if (chatBusy || button.hidden || button.disabled || !current()) return;
    const generation = accountSetupGeneration;
    // Receipts are historical, but refresh the exact receipt after leaving setup.
    const sameView = () => current() && generation === accountSetupGeneration;
    button.disabled = true;
    chatBusy = true;
    updateCompanionControls();
    try {
      const receipt = await bridge.postMessage({messages_route: "calendar-outcome", messages_calendar_token: token});
      if (!sameView()) return;
      if (!validMessagesCalendarReceipt(receipt)) {
        feedback.textContent = "This reply’s outcome is unavailable.";
        return;
      }
      if (receipt.delivery === "delivered") feedback.textContent = "Delivery was confirmed.";
      else if (receipt?.delivery === "undelivered") feedback.textContent = "The transport reported that delivery failed.";
      else if (receipt?.submission === "accepted") feedback.textContent = "The transport accepted this reply. Delivery is unconfirmed.";
      else if (receipt?.submission === "refused") feedback.textContent =
        "This Calendar reply was not submitted. " + calendarReplyRefusedNextStep;
      else if (receipt?.submission === "outcome-unknown") feedback.textContent =
        "Calendar reply outcome is uncertain. " + messagesReplyUncertainNextStep;
      else feedback.textContent = "This reply’s outcome is unavailable.";
    } catch {
      if (sameView()) feedback.textContent = "This reply’s outcome is unavailable.";
    } finally {
      if (ticket === chatTicket) {
        chatBusy = false;
        button.disabled = false;
        updateCompanionControls();
      }
    }
  });
}

function validMessagesCalendarRequest(result) {
  return localPlanKeys(result, ["status", "day", "token"]) &&
    result.status === "review-available" && typeof result.token === "string" &&
    /^[a-f0-9]{32}$/.test(result.token) && (result.day === null ||
      (typeof result.day === "string" && resolveGoogleCalendarDay(result.day) === result.day));
}

let messagesCalendarReadRevision = 0;

function wireMessagesCalendarRead(button, bridge, token, day, current, isOpen = current,
                                  setupGeneration = accountSetupGeneration) {
  button.addEventListener("click", async () => {
    if (chatBusy || button.disabled || !current()) return;
    if (setupGeneration !== accountSetupGeneration) {
      button.disabled = true;
      addNote("Request a fresh Calendar review after changing account setup.");
      return;
    }
    const calendarRevision = googleCalendarRevision;
    const lookupRevision = ++messagesCalendarReadRevision;
    button.disabled = true;
    let pending;
    try {
      pending = await bridge.postMessage({messages_route: "calendar-review"});
    } catch {
      // A temporary bridge failure leaves the same review available for retry.
    }
    if (!current() || calendarRevision !== googleCalendarRevision ||
        lookupRevision !== messagesCalendarReadRevision || setupGeneration !== accountSetupGeneration) return;
    const available = validMessagesCalendarRequest(pending);
    if (pending?.status === "unavailable" || (available && (pending.token !== token || pending.day !== day))) {
      addNote("The Messages Calendar request changed. Review the current request again.");
      return;
    }
    if (chatBusy || !available) {
      button.disabled = false;
      if (!available) addNote("The Messages Calendar request could not be checked. Try the review again.");
      return;
    }
    await googleCalendarFromChat(day === null ? "read" : "read-day", null, day, isOpen, null, token);
  });
}

async function reviewMessagesCalendarRequest() {
  if (chatBusy || messagesCalendarButton.disabled || !(canSetUpGoogleCalendar || canSetUpWorkspace)) return;
  const bridge = canvasAssignmentBridge();
  if (!bridge) return;
  const ticket = chatTicket, revision = composerRevision;
  const calendarRevision = googleCalendarRevision, setupGeneration = accountSetupGeneration;
  const current = () => ticket === chatTicket && revision === composerRevision &&
    calendarRevision === googleCalendarRevision && setupGeneration === accountSetupGeneration && !chatBusy;
  messagesCalendarButton.disabled = true;
  try {
    const request = {messages_route: "calendar-review"};
    const result = await bridge.postMessage(request);
    if (!current()) return;
    if (!validMessagesCalendarRequest(result)) {
      addNote("No current Messages Calendar request is available to review.");
      return;
    }
    const entry = addEntry("chat-assistant", "Messages Calendar request",
      result.day === null ? "Review the next 24 hours on your primary calendar." :
        "Review your primary calendar for " + result.day + ".", "");
    const read = document.createElement("button");
    read.type = "button";
    read.textContent = "Review Calendar read";
    wireMessagesCalendarRead(read, bridge, result.token, result.day,
      () => ticket === chatTicket && revision === composerRevision);
    const outcome = document.createElement("button");
    outcome.type = "button";
    outcome.textContent = "Check this Calendar reply";
    const feedback = document.createElement("p");
    feedback.setAttribute("role", "status");
    const sameComposer = () => ticket === chatTicket && revision === composerRevision;
    wireMessagesCalendarOutcome(outcome, feedback, bridge, result.token, sameComposer, ticket);
    entry.append(read, outcome, feedback);
  } catch {
    if (current()) addNote("The Messages Calendar request could not be checked.");
  } finally {
    messagesCalendarButton.disabled = false;
  }
}

async function releaseCanceledMessagesProfessorReview(origin, canceled, outcomeOnly = false) {
  const ticket = chatTicket;
  const bridge = canvasAssignmentBridge();
  messagesProfessorButton.disabled = true;
  const show = message => {
    if (ticket === chatTicket) addNote(outcomeOnly ?
      "Outcome check closed. Check Sent for the email outcome." + (message ? " " + message : "") : message);
  };
  try {
    await canceled;
    const result = await bridge.postMessage({messages_professor: "release", messages_origin: origin});
    if (result?.released === true) {
      show(outcomeOnly ? "" : "Local review canceled. You can reopen the Messages request. Nothing was sent.");
    } else {
      show(outcomeOnly ? "The Messages claim was not released." :
        "Local review canceled. If the Messages request is unavailable, send a new request there.");
    }
  } catch {
    show(outcomeOnly ? "The Messages claim could not be released." :
      "Local review canceled. The Messages claim could not be released.");
  } finally {
    messagesProfessorButton.disabled = false;
  }
}

async function reviewMessagesProfessorRequest() {
  if (messagesProfessorButton.disabled) return;
  if (chatText.value || chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy ||
      microphone?.active || pendingProfessorCourse || pendingProfessorWording || pendingProfessorLookup) {
    addNote("Finish or clear the current draft before reviewing a Messages request.");
    return;
  }
  const ticket = chatTicket;
  const revision = composerRevision;
  const setupGeneration = accountSetupGeneration;
  const current = () => ticket === chatTicket && revision === composerRevision &&
    setupGeneration === accountSetupGeneration && !chatBusy;
  messagesProfessorButton.disabled = true;
  try {
    const result = await canvasAssignmentBridge().postMessage({messages_professor: "claim"});
    if (!current()) {
      if (result?.profile === "messages-professor-review-v1" && /^[a-f0-9]{32}$/.test(result.messages_origin)) {
        await canvasAssignmentBridge().postMessage({
          messages_professor: "release", messages_origin: result.messages_origin,
        });
      }
      return;
    }
    if (result?.status === "canvas-connection-required") {
      addNote("Connect Canvas in Account access, then review this Messages request again.");
      return;
    }
    if (result?.profile !== "messages-professor-review-v1" || typeof result.text !== "string" ||
        !/^[a-f0-9]{32}$/.test(result.messages_origin)) {
      addNote("No Apple Messages professor request is available to review.");
      return;
    }
    const intent = professorEmailIntent(result.text);
    if (!intent || intent.invalidWording) {
      await canvasAssignmentBridge().postMessage({
        messages_professor: "release", messages_origin: result.messages_origin,
      });
      if (current()) {
        const wording = intent?.invalidWording ?
          ' Try “Email my accounting professor with subject "Office hours" and message "Could we meet Tuesday?"”. ' +
          "Keep the subject within 120 UTF-8 bytes and the message within 512 UTF-8 bytes." : "";
        addNote("Ask in Messages with your course and the wording you want in the email." + wording);
      }
      return;
    }
    addEntry("chat-user", "Apple Messages", result.text, "");
    await startProfessorEmailRequest(result.text, intent, {messagesOrigin: result.messages_origin});
  } catch {
    if (current()) addNote("The Apple Messages request could not be reviewed.");
  } finally {
    messagesProfessorButton.disabled = false;
  }
}

async function startProfessorEmailRequest(text, professorRequest, smsOrigin=null) {
  if (professorRequest.invalidWording) {
    addNote("Use ‘Email my professor with subject “…” and message “…”’. Enter a subject within 120 UTF-8 bytes and a message within 512 UTF-8 bytes. Nothing was read or sent.");
    return;
  }
  const bridge = canvasAssignmentBridge();
  if (!bridge || !canSetUpCanvas) {
    // Leave the request editable if there is no configured instructor source.
    const unavailable = addEntry("chat-assistant", "Canvas instructor lookup unavailable",
      bridge ? "This window has no configured Canvas school. Gmail cannot identify your instructor." :
        "Open the native VANCE window with your Canvas school configured to find an instructor.",
      "No account read or send was requested.");
    if (canSetUpBrowserText || !bridge) offerProfessorBrowserFallback(unavailable,chatTicket);
    return;
  }
  if (!professorRequest.clue) {
    chatText.value = "";
    if (!smsOrigin) addEntry("chat-user","You",text,"");
    askProfessorCourse(professorRequest.wording,professorRequest.draftOnly,professorRequest.topic,smsOrigin);
    return;
  }
  await findProfessorFromCanvas(text, {...professorRequest,smsOrigin,showRequest:!smsOrigin});
}

function retireSMSInboxRead() {
  smsInboxRequest = null;
  smsInboxButton.disabled = false;
  updateCompanionControls();
}

function retireBoundProfessorDraft() {
  if (!pendingProfessorWording?.smsOrigin) return;
  pendingProfessorWording.revokeSMS();
  pendingProfessorWording = null;
}

function trackSMSReceiptEntry(entry, origin) {
  if (!isCarrierProfessorOrigin(origin)) return;
  smsEntries.add(entry);
  smsReceiptEntries.set(entry, {inbound: origin.inbound, body: origin.body});
}

function retireSMSReceiptEntries(stale) {
  for (const [entry, origin] of smsReceiptEntries) {
    if (!stale(origin)) continue;
    entry.remove();
    smsEntries.delete(entry);
    smsReceiptEntries.delete(entry);
  }
}

function clearSMSChatDraft() {
  if (!pendingSMSChatDraft) return;
  pendingSMSChatDraft = null;
  chatText.value = "";
  composerRevision++;
}

function isCarrierProfessorOrigin(origin) {
  return Boolean(origin && !origin.messagesOrigin);
}

function retireSMSReceiptContext(stale) {
  retireSMSReceiptEntries(stale);
  if (pendingSMSChatDraft && stale(pendingSMSChatDraft)) clearSMSChatDraft();
  if (activeSMSAnswer && stale(activeSMSAnswer.origin)) activeSMSAnswer.retired = true;
  if (isCarrierProfessorOrigin(pendingProfessorLookup?.smsOrigin) && stale(pendingProfessorLookup.smsOrigin)) retireProfessorLookup();
  if (isCarrierProfessorOrigin(pendingProfessorWording?.smsOrigin) && stale(pendingProfessorWording.smsOrigin)) retireBoundProfessorDraft();
  if (isCarrierProfessorOrigin(pendingProfessorCourse?.smsOrigin) && stale(pendingProfessorCourse.smsOrigin)) pendingProfessorCourse = null;
  if (isCarrierProfessorOrigin(setAsideProfessorWording?.smsOrigin) && stale(setAsideProfessorWording.smsOrigin)) retireSetAsideProfessorWording();
  if (isCarrierProfessorOrigin(pendingProfessorRecovery?.smsOrigin) && stale(pendingProfessorRecovery.smsOrigin)) retireProfessorDraftRecovery();
  for (const [inbound, card] of smsInboxCards) {
    if (!stale({inbound, body:card.body})) continue;
    card.entry.remove();
    smsEntries.delete(card.entry);
    smsInboxCards.delete(inbound);
  }
}

function retireSMSContext() {
  smsConsentRevision++;
  if (smsAccountRetentionFeedback) smsAccountRetentionFeedback.textContent = "";
  document.querySelector("#setup-sms-retention-feedback").textContent = "";
  retireSMSInboxRead();
  if (isCarrierProfessorOrigin(pendingProfessorCourse?.smsOrigin)) pendingProfessorCourse=null;
  if (isCarrierProfessorOrigin(pendingProfessorWording?.smsOrigin)) retireBoundProfessorDraft();
  if (isCarrierProfessorOrigin(setAsideProfessorWording?.smsOrigin)) retireSetAsideProfessorWording();
  if (isCarrierProfessorOrigin(pendingProfessorRecovery?.smsOrigin)) retireProfessorDraftRecovery();
  if (isCarrierProfessorOrigin(pendingProfessorLookup?.smsOrigin)) retireProfessorLookup();
  hideSMSSetupHandoff();
  for (const entry of smsEntries) entry.remove();
  smsEntries.clear();
  smsReceiptEntries.clear();
  smsInboxCards.clear();
  smsInboxEmpty = null;
  clearSMSChatDraft();
  updateCompanionControls();
}

async function showGmailSendActivity(isCurrent = () => true) {
  const bridge = canvasAssignmentBridge();
  if (!canReviewProfessorSend || !bridge) {
    addNote("Gmail send activity is available in the native window with Gmail sending configured.");
    return;
  }
  const ticket = chatTicket, generation = accountSetupGeneration;
  const current = () => ticket === chatTicket && generation === accountSetupGeneration && isCurrent();
  const labels = {accepted:"Accepted by Gmail", refused:"Refused by Gmail", unconfirmed:"Outcome unconfirmed"};
  try {
    const result = await bridge.postMessage({gmail_action:"activity"});
    if (!current()) return;
    if (!localPlanKeys(result, ["profile", ...Object.keys(labels)]) ||
        result.profile !== "gmail-sender-activity-v1" ||
        Object.keys(labels).some(key => !Number.isSafeInteger(result[key]) || result[key] < 0)) {
      throw new Error("Gmail activity unavailable");
    }
    const rows = Object.entries(labels).map(([key, label]) => label + ": " + result[key]);
    addEntry("chat-assistant", "Gmail send activity", rows.join("\n"),
      "Local outcomes for the sender connected at the time of this check. Older entries without sender metadata are excluded.");
  } catch {
    if (current()) addNote("Local Gmail send activity is unavailable. Check the Gmail sending connection.");
  }
}

async function showSMSReplyActivity() {
  const ticket = chatTicket, revision = smsConsentRevision;
  const current = () => ticket === chatTicket && revision === smsConsentRevision;
  const labels = {accepted:"Accepted, delivery pending", delivered:"Delivered",
    undelivered:"Undelivered", unconfirmed:"Outcome unconfirmed"};
  try {
    const result = await request({cmd:"texting-reply-activity"});
    if (!current()) return;
    if (localPlanKeys(result, ["status"]) && retireUnavailableSMS(result.status)) return;
    if (!localPlanKeys(result, ["status", ...Object.keys(labels)]) ||
        result.status !== "texting-reply-activity" ||
        Object.keys(labels).some(key => !Number.isSafeInteger(result[key]) || result[key] < 0)) {
      throw new Error("SMS reply activity unavailable");
    }
    const rows = Object.entries(labels).map(([key, label]) => label + ": " + result[key]);
    smsEntries.add(addEntry("chat-assistant", "SMS reply activity", rows.join("\n"),
      "Recorded local outcomes for this phone. No delivery check was requested."));
  } catch {
    if (current()) addNote("Local SMS reply activity could not be read.");
  }
}

async function showSMSInbox() {
  if (smsInboxRequest) return;
  const epoch = chatTicket;
  const pending = {};
  smsInboxRequest = pending;
  smsInboxButton.disabled = true;
  updateCompanionControls();
  try {
    const result = await request({cmd: "texting-inbox"});
    if (epoch !== chatTicket || smsInboxRequest !== pending) return;
    if (!["texting-disabled","texting-inbox","texting-unavailable"].includes(result?.status)) throw new Error("SMS inbox status");
    if (result.status==="texting-inbox" && (!Array.isArray(result.messages) || result.messages.length>30 ||
        result.messages.some(message=>typeof message?.receipt!=="string" || !/^[A-Za-z0-9_-]{1,128}$/.test(message.receipt) ||
          typeof message.body!=="string" || !message.body.trim()) ||
        new Set(result.messages.map(message=>message.receipt)).size!==result.messages.length)) throw new Error("SMS inbox messages");
    const setup = result.status !== "texting-unavailable" && result.native_setup === true
      ? canvasAssignmentBridge() : null;
    if (setup && !smsInboxSetup) {
      smsInboxSetup = addEntry("chat-assistant", "Texting", "", "");
      attachSMSSetup(smsInboxSetup, epoch, setup);
    } else if (!setup && smsInboxSetup) {
      smsInboxSetup.remove();
      smsInboxSetup = null;
    }
    if (result.status === "texting-disabled") {
      retireSMSContext();
      addNote("Texting is off for this phone.");
    } else if (result.status === "texting-inbox") {
      smsInboxRevision++;
      if (!result.messages.length && !smsInboxEmpty) {
        const message = "There are no SMS messages to review." + (setup ? " " + smsFirstUse : "");
        smsInboxEmpty = addEntry("chat-note", "Status", message, "");
        smsEntries.add(smsInboxEmpty);
      } else if (result.messages.length && smsInboxEmpty) {
        smsInboxEmpty.remove();
        smsEntries.delete(smsInboxEmpty);
        smsInboxEmpty = null;
      }
      const receipts=new Map(result.messages.map(message=>[message.receipt,message.body]));
      const stale = ({inbound, body}) => receipts.get(inbound) !== body;
      const retiredDraft = pendingSMSChatDraft && stale(pendingSMSChatDraft);
      retireSMSReceiptContext(stale);
      if (retiredDraft) {
        addNote("The SMS used for your chat draft is no longer in this inbox view.");
      }
      const nativeReply = result.native_reply === true ? canvasAssignmentBridge() : null;
      for (const message of [...result.messages].reverse()) {
        const canReply = Boolean(nativeReply || result.can_reply) && !message.reply_status;
        const prior=smsInboxCards.get(message.receipt);
        if (prior?.entry.isConnected && prior.epoch===epoch && prior.body===message.body &&
            prior.status===message.reply_status && prior.canReply===canReply &&
            prior.nativeReply===Boolean(nativeReply)) continue;
        if (prior) {
          prior.entry.remove();
          smsEntries.delete(prior.entry);
        }
        const entry = addEntry("chat-assistant", "Incoming SMS", message.body, "");
        smsEntries.add(entry);
        smsInboxCards.set(message.receipt,{entry,epoch,body:message.body,status:message.reply_status,
          canReply,nativeReply:Boolean(nativeReply)});
        if (message.reply_status) attachSMSDeliveryStatus(entry,message,epoch);
        attachTextChatDraft(entry, message, epoch, canReply ? {nativeReply} : null);
        if (canvasAssignmentBridge()) attachSMSWorkflowReview(entry, message, epoch, canReply ? nativeReply : null);
        if (canReply && nativeReply && /^help$/i.test(message.body.trim())) {
          attachSMSAnswerReply(entry,{inbound:message.receipt,body:message.body,reply:{nativeReply}},epoch,
            smsHelpReply(),{sourceBody:message.body,label:"Draft SMS help reply"});
        }
        if (canReply) {
          attachTextReply(entry, message.receipt, epoch, nativeReply, {sourceBody:message.body});
        }
      }
    } else {
      retireSMSContext();
      addNote("SMS requires a configured phone connection.");
    }
  } catch {
    if (epoch === chatTicket && smsInboxRequest === pending) addNote("The SMS inbox could not be loaded. Open it again to retry.");
  } finally {
    if (smsInboxRequest === pending) retireSMSInboxRead();
  }
}

async function readCurrentSMSReceipt(inbound, current) {
  const revision = smsConsentRevision;
  for (let attempt = 0; attempt < 2; attempt++) {
    const inboxRevision = smsInboxRevision;
    const result = await request({cmd:"texting-request-draft", inbound});
    if (!current() || revision !== smsConsentRevision) return null;
    if (inboxRevision !== smsInboxRevision) continue;
    return retireUnavailableSMS(result?.status) ? null : result;
  }
  throw new Error("SMS inbox changed during receipt verification");
}

function matchesSMSReceipt(result, inbound, body) {
  return result?.status === "texting-chat-draft" && result.inbound === inbound && result.body === body;
}

async function matchesCurrentSMSReceipt(inbound, body, current) {
  const result = await readCurrentSMSReceipt(inbound, current);
  const matched = matchesSMSReceipt(result, inbound, body);
  if (result && !matched && current()) {
    retireSMSReceiptEntries(origin => origin.inbound === inbound && origin.body === body);
  }
  return matched;
}

function attachSMSWorkflowReview(entry, {receipt:inbound, body}, ticket, nativeReply) {
  const size = typeof body === "string" ? utf8Size(body) : null;
  if (!size || size > 1024 || typeof inbound !== "string") return;
  const professor = canSetUpCanvas ? professorEmailIntent(body) : null;
  const instructorIntent = canSetUpCanvas ? canvasInstructorIntent(body) : null;
  const instructor = instructorIntent?.clue || instructorIntent?.needsCourse ? instructorIntent : null;
  const calendar = canSetUpGoogleCalendar ? googleCalendarDayIntent(body) : null;
  const gmailInbox = canSetUpGmailInbox && gmailInboxReadIntent(body);
  const deadline = currentDeadlineIntent(body);
  const weekly = reviewedWeekIntent(body);
  const weeklyBriefing = weekly?.briefing ? weekly : null;
  const briefing = dailyBriefingIntent(body);
  if ((!professor || professor.invalidWording) && !calendar && !gmailInbox && !deadline && !briefing && !weeklyBriefing && !instructor) return;
  const inspect = document.createElement("button");
  inspect.type = "button";
  inspect.textContent = calendar ? "Review as Calendar request" :
    gmailInbox ? "Review as Gmail inbox request" : deadline ? "Review as deadline request" :
    weeklyBriefing ? "Review as weekly briefing request" : briefing ? "Review as briefing request" : instructor ? "Review as instructor lookup" : "Review as professor email request";
  entry.append(inspect);

  const consentRevision = smsConsentRevision;
  let inspected = false, started = false;
  const sourceCurrent = () => ticket === chatTicket && consentRevision === smsConsentRevision && entry.isConnected;
  const current = () => sourceCurrent() && !started;
  const ready = () => current() && !chatText.value && !pendingSMSChatDraft && !chatBusy && !startBusy &&
    !obligationBusy && !attachmentBusy && !asrBusy && !microphone?.active &&
    ![pendingProfessorCourse, pendingProfessorWording, pendingProfessorLookup, pendingProfessorRecovery].some(draft => draft?.ticket === ticket);

  const currentReceipt = async (removeReview) => {
    if (!ready()) {
      if (current()) addNote("Finish or clear the current draft before starting this request.");
      return false;
    }
    const revision = composerRevision;
    const matched = await matchesCurrentSMSReceipt(inbound, body, current);
    if (!current()) return false;
    if (!matched) {
      started = true;
      removeReview();
      addNote("This SMS is no longer available for this request.");
      return false;
    }
    return ready() && revision === composerRevision;
  };

  localSourceAction(inspect, async () => {
    if (!await currentReceipt(() => inspect.remove()) || !ready()) return;
    const day = calendar ? resolveGoogleCalendarDay(calendar) : null;
    if (calendar) {
      const today = resolveGoogleCalendarDay("today");
      const offset = Date.parse(day + "T00:00:00Z") - Date.parse(today + "T00:00:00Z");
      if (!Number.isFinite(offset) || offset < 0 || offset > 6 * 86400000) {
        addNote("Choose a Calendar date from today through the next six days.");
        return;
      }
    }
    const deadlineZone = deadline ? deadline[2] || Intl.DateTimeFormat().resolvedOptions().timeZone : null;
    const deadlineDay = deadline ? reviewedDeadlineDay(deadline[1].toLowerCase(),deadlineZone) : null;
    if (deadline && !deadlineDay) {
      addNote("Choose a valid named time zone for the deadline request.");
      return;
    }
    const weekDate = weeklyBriefing ? reviewedWeekIntent(body)?.date : null;
    if (weeklyBriefing && !weekDate) {
      addNote("Choose a valid named time zone for the weekly briefing.");
      return;
    }
    inspected = true;
    inspect.remove();
    const preview = document.createElement("p");
    preview.textContent = day ? "Google Calendar date to review: " + day + "." :
      gmailInbox ? "Review recent sender and subject headers from the connected Gmail inbox." :
      deadlineDay ? "Reviewed deadlines for " + deadlineDay + " in " + deadlineZone + "." :
      weeklyBriefing ? "Weekly briefing starting "+weekDate.day+" in "+weekDate.zone+"." :
      briefing ? "Open your daily briefing from current reviewed planning inputs." :
      (instructor?.clue || professor?.clue) ? "Canvas course to review: " + (instructor?.clue || professor?.clue) + "." :
      "You’ll choose the course before Canvas is read.";
    const start = document.createElement("button");
    start.type = "button";
    start.textContent = day ? "Start Calendar day review" :
      gmailInbox ? "Start Gmail inbox review" : deadlineDay ? "Show reviewed deadlines" :
      weeklyBriefing ? "Show weekly briefing" : briefing ? "Show daily briefing" : instructor ? "Start Canvas instructor lookup" : "Start professor email review";
    const scope = document.createElement("p");
    scope.textContent = day ? "The Calendar preview stays in this chat. Any SMS reply has a separate review." :
      gmailInbox ? "The native review names the connected Gmail account. Approved headers stay in this chat." :
      (deadlineDay || briefing || weeklyBriefing) ? "Only current reviewed planning inputs are checked. Results stay in this chat." :
      instructor ? "Canvas reads require native approval. The lookup shows instructor names and sections in chat." :
      "Use the wording above. Canvas access and any Gmail send have separate reviews.";
    entry.append(preview, scope, start);
    localSourceAction(start, async () => {
      const revision = composerRevision;
      if (!await currentReceipt(() => {
        preview.remove();
        scope.remove();
        start.remove();
      }) || !ready() || revision !== composerRevision) return;
      started = true;
      start.disabled = true;
      if (day) await googleCalendarFromChat("read-day", null, day);
      else if (gmailInbox) await gmailInboxFromChat("read");
      else if (deadlineDay) await previewReviewedDeadlineDate({day:deadlineDay,zone:deadlineZone},sourceCurrent,
        {smsOrigin:{inbound, body, reply:nativeReply ? {nativeReply} : null}});
      else if (weeklyBriefing) await showReviewedWeek(weekDate,null,true,
        {inbound, body, reply:nativeReply ? {nativeReply} : null, current:sourceCurrent});
      else if (briefing) await previewSMSBriefing(sourceCurrent,
        {inbound, body, reply: nativeReply ? {nativeReply} : null});
      else if (instructor) await startCanvasInstructorLookup(body,instructor,{inbound,body,reply:nativeReply ? {nativeReply} : null});
      else await startProfessorEmailRequest(body, professor, {inbound,body});
    }, current);
  }, () => current() && !inspected);
}

function attachTextChatDraft(entry, {receipt:inbound, body}, ticket, reply = null) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Use as chat draft";
  button.addEventListener("click", async () => {
    if (ticket !== chatTicket || !entry.isConnected || button.disabled) return;
    if (chatBusy || chatText.value) {
      addNote("Finish or clear the current chat draft first.");
      return;
    }
    const current = () => ticket === chatTicket && entry.isConnected;
    const revision = composerRevision;
    button.disabled = true;
    try {
      const result = await readCurrentSMSReceipt(inbound, current);
      if (result === null || !current()) return;
      if (!matchesSMSReceipt(result, inbound, body)) {
        addNote("This SMS is no longer available. Refresh the inbox to review current messages.");
        return;
      }
      if (chatBusy || chatText.value || revision !== composerRevision) {
        addNote("The current chat draft was kept.");
        return;
      }
      const size = utf8Size(result.body);
      if (!size || size > 1024) {
        addNote("This SMS is too long for the chat composer. Select a shorter excerpt.");
        return;
      }
      pendingSMSChatDraft = Object.freeze({inbound, body:result.body, ticket,
        reply:result.reply_status || !reply ? null : Object.freeze({...reply})});
      chatText.value = result.body;
      composerRevision++;
      chatText.focus();
      updateCompanionControls();
    } catch {
      if (ticket === chatTicket && entry.isConnected) addNote("The SMS draft could not be opened.");
    } finally {
      button.disabled = false;
    }
  });
  entry.append(button);
}

function smsHelpReply() {
  const examples = ["Show my daily briefing", "What’s due tomorrow?"];
  if (canSetUpCanvas) examples.push("Who teaches my class?");
  if (canSetUpGoogleCalendar) examples.push("Check my Google Calendar for tomorrow");
  return "VANCE SMS. Try: " + examples.join(" • ") +
    ". Review requests and approve replies in VANCE. Text STOP to turn off VANCE SMS.";
}

function attachSMSAnswerReply(entry, origin, ticket, answer, {sourceBody,label="Draft a reply to this SMS"}={}) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.addEventListener("click", async () => {
    if (ticket !== chatTicket || !entry.isConnected || button.disabled || button.hidden) return;
    button.disabled = true;
    try {
      const result = await readCurrentSMSReceipt(origin.inbound, () => ticket === chatTicket && entry.isConnected);
      if (result === null || ticket !== chatTicket || !entry.isConnected) return;
      if (!matchesSMSReceipt(result, origin.inbound, origin.body)) {
        addNote("The original SMS is no longer available for a reply.");
        return;
      }
      if (result.reply_status) {
        addNote(textReplyOutcome(result.reply_status));
        button.remove();
        return;
      }
      const exactAnswer = answer.length <= 1600 && utf8Size(answer) ? answer : "";
      if (!exactAnswer) addNote("Choose an excerpt for the SMS reply. The full answer was kept in chat.");
      attachTextReply(entry, origin.inbound, ticket, origin.reply.nativeReply, {initialBody:exactAnswer, sourceBody, onClose:canceled => {
        if (canceled && ticket === chatTicket && entry.isConnected) button.hidden = false;
        else button.remove();
      }});
      button.hidden = true;
    } catch {
      if (ticket === chatTicket && entry.isConnected) addNote("The original SMS could not be checked.");
    } finally {
      button.disabled = false;
    }
  });
  entry.append(button);
}

function wireSMSSetup(button, bridge, current, showMessage, onStart) {
  button.addEventListener("click", async () => {
    const generation = current();
    if (generation === null || button.disabled) return;
    onStart?.();
    button.disabled = true;
    try {
      const result = await bridge.postMessage({sms_setup:true});
      if (result?.status === "texting-disabled") {
        retireSMSContext();
      }
      if (current() !== generation || !result) return;
      const notes = {
        "texting-enabled": smsConsentEnabled + " " + smsFirstUse,
        "texting-disabled": "Texting is off. Stored incoming message text was cleared. " + smsOffRetention,
        "texting-link-pending": "After texting the code, reopen Manage SMS to check verification.",
        "texting-link-wait": "Reopen Manage SMS to check verification, or wait before requesting another code.",
        "texting-link-expired": "The SMS verification code expired. Open Manage SMS and choose Show code for a new one.",
        "texting-refused": "SMS setup could not be completed. Reopen Manage SMS to check the current status. If verification is no longer current, choose Show code for a new one.",
        "texting-canceled": "SMS setup closed.",
      };
      showMessage(notes[result.status] || "SMS setup could not be completed.", result.status);
    } catch {
      if (current() === generation) showMessage("SMS setup is unavailable.");
    } finally {
      button.disabled = false;
    }
  });
}

function attachSMSSetup(entry, ticket, bridge) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Manage SMS";
  wireSMSSetup(button, bridge, () => ticket === chatTicket && entry.isConnected ? ticket : null, addNote);
  entry.append(button);
}

function retireUnavailableSMS(status) {
  if (status !== "texting-disabled" && status !== "texting-unavailable") return false;
  retireSMSContext();
  addNote(textReplyOutcome(status));
  return true;
}

function textReplyOutcome(status) {
  const messages = {
    "texting-provider-accepted": "The SMS provider accepted the reply. Delivery is unconfirmed.",
    "texting-delivered": "The SMS provider reported delivery.",
    "texting-undelivered": "The SMS provider reported that delivery failed.",
    "texting-native-approval-required": "SMS replies require protected desktop approval.",
    "texting-outcome-unknown": "The SMS provider outcome is unknown. VANCE will not resend this reply.",
    "texting-not-submitted": "The reply was not submitted.",
    "texting-disabled": "Texting is off for this phone.",
    "texting-unavailable": "SMS requires a configured phone connection.",
    "texting-canceled": "SMS reply canceled.",
  };
  return messages[status] || "SMS reply refused.";
}

function attachSMSDeliveryStatus(entry, {receipt,body,reply_status:status}, ticket) {
  const line=document.createElement("p");
  line.className="meta";
  line.setAttribute("role","status");
  line.textContent=textReplyOutcome(status);
  entry.append(line);
  if (status!=="texting-provider-accepted" && status!=="texting-outcome-unknown") return;

  const check=document.createElement("button");
  check.type="button";
  check.textContent="Check SMS delivery status";
  const current=()=>ticket===chatTicket && entry.isConnected;
  localSourceAction(check,async()=>{
    const result = await readCurrentSMSReceipt(receipt, current);
    if (result === null || !current()) return;
    const next = result?.reply_status;
    if (!matchesSMSReceipt(result, receipt, body) ||
        !["texting-provider-accepted","texting-outcome-unknown","texting-delivered","texting-undelivered","texting-not-submitted"].includes(next)) {
      addNote("The saved SMS delivery status could not be confirmed.");
      return;
    }
    line.textContent=textReplyOutcome(next);
    if (next!=="texting-provider-accepted" && next!=="texting-outcome-unknown") check.remove();
  },current);
  entry.append(check);
}

function attachTextReply(entry, inbound, ticket, nativeReply = null, {initialBody = "", onClose = null, sourceBody} = {}) {
  const form = document.createElement("form");
  const field = document.createElement("textarea");
  field.maxLength = 1600;
  field.value = initialBody;
  field.required = true;
  field.setAttribute("aria-label", "SMS reply");
  const review = document.createElement("button");
  review.textContent = "Review SMS reply";
  form.append(field, review);
  const showOutcome = status => {
    if (typeof sourceBody === "string" &&
        ["texting-provider-accepted","texting-outcome-unknown","texting-delivered","texting-undelivered","texting-not-submitted"].includes(status)) {
      attachSMSDeliveryStatus(entry,{receipt:inbound,body:sourceBody,reply_status:status},ticket);
    } else addNote(textReplyOutcome(status));
  };
  const close = canceled => {
    if (canceled && !onClose && ticket === chatTicket && entry.isConnected) {
      field.disabled = false;
      review.disabled = false;
      return;
    }
    form.remove();
    onClose?.(canceled);
  };
  if (onClose) {
    const discard = document.createElement("button");
    discard.type = "button";
    discard.textContent = "Discard SMS draft";
    discard.addEventListener("click", () => { if (!review.disabled && !field.disabled) close(true); });
    form.append(discard);
  }
  entry.append(form);

  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (ticket !== chatTicket || !entry.isConnected || review.disabled) return;
    if (!field.value.trim() || field.value.length > 1600 || !utf8Size(field.value)) {
      addNote("Enter an SMS reply of up to 1,600 characters.");
      return;
    }
    const wording = field.value;
    review.disabled = true;
    try {
      if (nativeReply) {
        if (typeof sourceBody === "string") {
          const source = await readCurrentSMSReceipt(inbound, () => ticket === chatTicket && entry.isConnected);
          if (source === null || ticket !== chatTicket || !entry.isConnected) return;
          if (field.value !== wording) {
            addNote("Review the edited SMS reply when you’re ready.");
            return;
          }
          if (!matchesSMSReceipt(source, inbound, sourceBody)) {
            addNote("This incoming SMS is no longer available for a reply.");
            return;
          }
          if (source.reply_status) {
            showOutcome(source.reply_status);
            close(false);
            return;
          }
        }
        field.disabled = true;
        let canceled = false;
        const consentRevision = smsConsentRevision;
        const inboxRevision = smsInboxRevision;
        try {
          const result = await nativeReply.postMessage({sms_draft:{inbound, body:wording}});
          canceled = result?.status === "texting-canceled";
          if (ticket === chatTicket && consentRevision === smsConsentRevision && result) {
            const unavailable = result.status === "texting-disabled" || result.status === "texting-unavailable";
            if (unavailable && (inboxRevision !== smsInboxRevision || !entry.isConnected)) {
              const checkedInbox = smsInboxRevision;
              const status = await request({cmd:"texting-status"});
              if (ticket !== chatTicket || consentRevision !== smsConsentRevision) return;
              if (checkedInbox === smsInboxRevision && localPlanKeys(status, ["status"]) &&
                  retireUnavailableSMS(status.status)) return;
              addNote("The SMS review ended while the inbox changed. Check the inbox before trying another reply.");
            } else if (entry.isConnected && !retireUnavailableSMS(result.status)) {
              showOutcome(result.status);
            }
          }
        } catch {
          if (ticket === chatTicket && consentRevision === smsConsentRevision) {
            addNote("The SMS outcome could not be read. Check the inbox before trying another reply.");
          }
        } finally {
          close(canceled);
        }
        return;
      }
      const result = await request({cmd:"texting-reply-review", inbound, body:field.value});
      if (ticket !== chatTicket || !entry.isConnected) return;
      if (result.status !== "texting-review") {
        addNote(textReplyOutcome(result.status));
        return;
      }
      field.value = result.body;
      field.disabled = true;
      const preview = document.createElement("p");
      preview.textContent = `From ${result.sending_number} to ${result.recipient}`;
      const send = document.createElement("button");
      send.type = "button";
      send.textContent = "Approve and send this SMS";
      const cancel = document.createElement("button");
      cancel.type = "button";
      cancel.textContent = "Cancel SMS reply";
      form.append(preview, send, cancel);
      const finish = async approve => {
        if (ticket !== chatTicket || !entry.isConnected || send.disabled) return;
        send.disabled = cancel.disabled = true;
        const cmd = approve ? "texting-reply-approve" : "texting-reply-cancel";
        const payload = {cmd, inbound, approval:result.approval};
        if (approve) payload.body = result.body;
        let canceled = false;
        try {
          const outcome = await request(payload);
          canceled = outcome.status === "texting-canceled";
          if (ticket === chatTicket && entry.isConnected) addNote(textReplyOutcome(outcome.status));
        } catch {
          if (ticket === chatTicket && entry.isConnected) {
            addNote(approve ? "The SMS outcome could not be read. Check the inbox before trying another reply."
              : "SMS cancellation could not be confirmed.");
          }
        } finally {
          preview.remove();
          send.remove();
          cancel.remove();
          close(canceled);
        }
      };
      send.addEventListener("click", () => finish(true));
      cancel.addEventListener("click", () => finish(false));
    } catch {
      if (ticket === chatTicket && entry.isConnected) addNote("The SMS review could not be opened.");
    } finally {
      if (!field.disabled) review.disabled = false;
    }
  });
}

async function clearChat() {
  retireSavedCalendarReviews();
  retireWorkspacePreviewResume();
  retireWorkspacePreviewReview();
  clearTrackedGoals();
  personalMemory.open = false;
  clearPersonalMemory();
  hideSMSSetupHandoff();
  retireSMSInboxRead();
  pendingSMSChatDraft = null;
  pendingGoogleReaderReturns.clear();
  clearSetupCalendarComparison();
  clearSetupInboxHandoff();
  const origins = new Set([pendingProfessorCourse, pendingProfessorLookup,
    pendingProfessorWording, pendingProfessorRecovery, setAsideProfessorWording].map(item => item?.smsOrigin?.messagesOrigin).filter(Boolean));
  const canceled = cancelCanvasAssignment();
  clearBrowserSelectionView();
  clearASR(false);
  chatText.value = "";
  composerRevision++;
  clearAttachmentView(true);
  chatTicket += 1;
  chatBusy = false;
  clearTranscript();
  updateCompanionControls();
  const ticket = chatTicket;
  if (origins.size) {
    messagesProfessorButton.disabled = true;
    try {
      await canceled;
      const bridge = canvasAssignmentBridge();
      for (const origin of origins) {
        try {
          await bridge.postMessage({messages_professor: "release", messages_origin: origin});
        } catch {
          if (ticket === chatTicket) addNote("A discarded Messages review could not be released.");
        }
      }
    } finally {
      messagesProfessorButton.disabled = false;
    }
  }
  try {
    const payload = await request({cmd: "chat-clear"});
    if (ticket !== chatTicket) {
      return;
    }
    if (payload && payload.status === "cleared") {
      if (payload.browser_text_consent === "revoked") addNote("New chat. Local browser text permission was revoked and pending text discarded. Previously saved sources remain until forgotten.");
      // A confirmed New chat leaves the conversation ready for input.
      return;
    }
    addNote("Clear was refused. No model answer was produced.");
  } catch (error) {
    if (ticket !== chatTicket) {
      return;
    }
    addNote("Clear could not be read. The page view was emptied. No model answer was produced.");
  }
}

function clearTranscript() {
  pendingComposerPicker = null;
  pendingReviewFocus = null;
  chatWork = null;
  activeChatTurnSave = null;
  historyDrawer.open = false;
  clearConversationHistory();
  historyQuery.value = "";
  conversationFile.value = "";
  clearConversationPreview();
  activeAccountAccess = null;
  clearAccountAccessStatus = null;
  smsAccountRetentionFeedback = null;
  activeSMSAnswer = null;
  smsInboxSetup = null;
  smsEntries.clear();
  smsReceiptEntries.clear();
  smsInboxCards.clear();
  smsInboxEmpty = null;
  retireGmailHeaderPreview();
  retireSetAsideProfessorWording();
  briefingRefresh = null;
  shownFollowUps.clear();
  activePlanningReviewQueue = null;
  activeReviewedPlanningSearch = null;
  activeDatedPlanComparison = null;
  activeLocalMemoryList = null;
  localMemoryEdit = null;
  localMemoryView += 1;
  workflowDemo = null;
  workflowDemoPreview = null;
  activeSavedBrowserList = null;
  activeReviewedDecisionList = null;
  clearForegroundChat();
  retireCanvasBriefingReminders();
  retireLocalSourceAccess?.();
  retireLocalSourceAccess = null;
  removeSavedBrowserPreview?.();
  clearBrowserConsentView();
  retireCanvasAssignmentPlanning();
  retireProfessorDraftRecovery();
  pendingProfessorWording = null;
  pendingProfessorCourse = null;
  pendingProfessorLookup = null;
  assignmentProfessorDraft = null;
  currentCanvasQuestions = null;
  activeCalendarComparison = null;
  activeCalendarExclusion?.dismiss();
  activeCalendarExclusion = null;
  activeDatedCalendarOptions = null;
  for (const feedback of Object.values(setupFeedback)) feedback.textContent = "";
  transcript.replaceChildren();
  const empty = document.createElement("li");
  empty.id = "chat-empty";
  empty.className = "chat-note chat-welcome";
  empty.textContent = "What can I help you with?";
  transcript.append(empty);
}

function addNote(text) {
  addEntry("chat-note", "Status", text, "");
}

function addEntry(kind, whoText, text, meta) {
  const empty = document.querySelector("#chat-empty");
  if (empty) {
    empty.remove();
  }
  const item = document.createElement("li");
  item.className = kind;
  const who = document.createElement("span");
  who.className = "who";
  who.textContent = whoText;
  const body = document.createElement("p");
  body.className = "bubble";
  body.textContent = text;
  item.append(who, body);
  if (meta) {
    const line = document.createElement("p");
    line.className = "meta";
    line.textContent = meta;
    item.append(line);
  }
  transcript.append(item);
  transcript.scrollTop = transcript.scrollHeight;
  if (pendingReviewPanel.open) renderPendingChatReviewPanel();
  return item;
}

function utf8Size(text) {
  for (let index = 0; index < text.length; index += 1) {
    const code = text.charCodeAt(index);
    const loneHigh = code >= 0xD800 && code <= 0xDBFF && (index + 1 >= text.length || text.charCodeAt(index + 1) < 0xDC00 || text.charCodeAt(index + 1) > 0xDFFF);
    const loneLow = code >= 0xDC00 && code <= 0xDFFF && (index === 0 || text.charCodeAt(index - 1) < 0xD800 || text.charCodeAt(index - 1) > 0xDBFF);
    if (loneHigh || loneLow) {
      return null;
    }
  }
  return new TextEncoder().encode(text).length;
}

async function request(body, target = "/api") {
  if (!["/api", "/api/selected-text", "/api/selected-calendar", "/api/selected-message", "/api/selected-canvas", "/api/selected-canvas-courses", "/api/selected-canvas-roster"].includes(target)) throw new Error("target");
  const response = await fetch(target, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Imperium-Session": session,
    },
    body: JSON.stringify(body),
    cache: "no-store",
    redirect: "error",
  });
  return response.json();
}


function clearSourceAnswer(status) {
  document.querySelector("#source-status").textContent = status;
  document.querySelector("#source-answer").textContent = "";
  document.querySelector("#source-quote").textContent = "";
  document.querySelector("#source-evidence").textContent = "No current answer.";
}

async function loadStudySource() {
  const ticket = ++sourceTicket;
  sourceBusy = true;
  sourceLoaded = false;
  clearSourceAnswer("Loading the synthetic study note.");
  updateCompanionControls();
  try {
    const grant = await request({cmd: "grant", id: "syllabus", capability: "source-fixture"});
    if (ticket !== sourceTicket) return;
    if (grant.active !== true) throw new Error("grant");
    const loaded = await request({cmd: "load-syllabus"});
    if (ticket !== sourceTicket) return;
    if (loaded.source !== "fixture:syllabus" || loaded.revision !== "v1") throw new Error("load");
    sourceLoaded = true;
    clearSourceAnswer("Synthetic syllabus loaded. Start local AI to ask a question.");
  } catch (_) {
    if (ticket === sourceTicket) clearSourceAnswer("Source could not be loaded. No answer produced.");
  } finally {
    if (ticket === sourceTicket) { sourceBusy = false; updateCompanionControls(); }
  }
}

async function revokeStudySource() {
  const ticket = ++sourceTicket;
  sourceBusy = false;
  sourceLoaded = false;
  clearSourceAnswer("Revoking study note access; current displayed answer cleared.");
  updateCompanionControls();
  try {
    const payload = await request({cmd: "revoke", id: "syllabus"});
    if (ticket !== sourceTicket) return;
    clearSourceAnswer(payload.state === "applied" ? "Study note access revoked." : "Revoke was not confirmed. Check fixture state.");
  } catch (_) { if (ticket === sourceTicket) clearSourceAnswer("Revoke response could not be read. Check fixture state."); }
}

async function askStudySource(event) {
  event.preventDefault();
  if (sourceBusy || !sourceLoaded || modelState !== "ready") return;
  const question = document.querySelector("#source-question").value;
  const size = utf8Size(question);
  if (size === null || !question.trim() || size > 512) {
    clearSourceAnswer("Enter a question of at most 512 UTF-8 bytes."); return;
  }
  const ticket = ++sourceTicket;
  sourceBusy = true;
  clearSourceAnswer("Reading the complete synthetic source with local AI.");
  updateCompanionControls();
  try {
    const payload = await request({cmd: "ask-source", id: "fixture:syllabus", question});
    if (ticket !== sourceTicket) return;
    if (payload.status === "answered-from-source" && payload.authority === "text-only") {
      document.querySelector("#source-status").textContent = "Answer from the synthetic source. Check the quote and interpretation.";
      document.querySelector("#source-answer").textContent = payload.answer;
      document.querySelector("#source-quote").textContent = payload.quote;
      document.querySelector("#source-evidence").textContent = JSON.stringify(payload.citation, null, 2);
    } else if (payload.status === "insufficient-evidence") {
      clearSourceAnswer(payload.answer);
    } else { clearSourceAnswer("No source answer produced (" + (payload.reason || "unavailable") + ")."); }
  } catch (_) {
    if (ticket === sourceTicket) clearSourceAnswer("Source response could not be read. No answer produced.");
  } finally {
    if (ticket === sourceTicket) { sourceBusy = false; updateCompanionControls(); }
  }
}


function clearDay(text) {
  document.querySelector("#day-status").textContent = text;
  document.querySelector("#day-blocks").replaceChildren();
  document.querySelector("#day-unmet").replaceChildren();
  document.querySelector("#day-evidence").textContent = "No current proposal.";
}

function dayTime(value) {
  return new Intl.DateTimeFormat("en-US", {timeZone: "America/Chicago", month: "short", day: "numeric", hour: "numeric", minute: "2-digit"}).format(new Date(value));
}

async function buildDay() {
  const ticket = ++dayTicket;
  const button = document.querySelector("#day-build");
  button.disabled = true;
  clearDay("Preparing the synthetic day source.");
  try {
    const grant = await request({cmd: "grant", id: "day", capability: "source-fixture"});
    if (ticket !== dayTicket) return;
    if (grant.active !== true || grant.id !== "day") throw new Error("grant");
    const loaded = await request({cmd: "load-day-fixture"});
    if (ticket !== dayTicket) return;
    if (loaded.source !== "fixture:day" || loaded.revision !== "synthetic-v1") throw new Error("source");
    const plan = await request({cmd: "plan-day", id: "fixture:day"});
    if (ticket !== dayTicket) return;
    if (plan.status !== "proposed" || plan.authority !== "proposal-only" || !Array.isArray(plan.blocks) || !Array.isArray(plan.unmet)) {
      clearDay("No proposal produced (" + (plan.reason || "unavailable") + ")."); return;
    }
    document.querySelector("#day-status").textContent = plan.feasible_day === true ? "All supplied work fits this synthetic window. This is a proposal, not completed work." : "This synthetic proposal has unmet work or fixed conflicts. Nothing was completed or submitted.";
    for (const block of plan.blocks) {
      const item = document.createElement("li");
      item.className = block.kind === "fixed" ? "chat-note" : "chat-model";
      const kind = document.createElement("span");
      kind.className = "who";
      kind.textContent = block.kind === "fixed" ? "Fixed commitment" : "Proposed work";
      const text = document.createElement("p");
      text.className = "bubble";
      text.textContent = dayTime(block.start) + " – " + dayTime(block.end) + ": " + block.title;
      item.append(kind, text);
      document.querySelector("#day-blocks").append(item);
    }
    for (const row of plan.unmet) {
      const item = document.createElement("li");
      const minutes = row.remaining_minutes === null ? "Duration unknown" : String(row.remaining_minutes) + " minutes unplanned";
      item.textContent = row.id + ": " + minutes + " (" + row.reason + ").";
      document.querySelector("#day-unmet").append(item);
    }
    document.querySelector("#day-evidence").textContent = JSON.stringify(plan, null, 2);
  } catch (_) {
    if (ticket === dayTicket) clearDay("The day proposal could not be read. No action was performed.");
  } finally {
    if (ticket === dayTicket) button.disabled = false;
  }
}

async function revokeDay() {
  const ticket = ++dayTicket;
  clearDay("Revoking day source access; displayed proposal cleared.");
  document.querySelector("#day-build").disabled = false;
  try {
    const result = await request({cmd: "revoke", id: "day"});
    if (ticket !== dayTicket) return;
    clearDay(result.state === "applied" ? "Day source access revoked. Build explicitly grants the synthetic source again." : "Revoke was not confirmed. Check fixture state.");
  } catch (_) {
    if (ticket === dayTicket) clearDay("Revoke response could not be read. Check fixture state.");
  }
}


function clearObligations(message) {
  window.dispatchEvent(new CustomEvent("imperium-obligation-clear"));
  document.querySelector("#obligation-status").textContent = message;
  document.querySelector("#obligation-rows").replaceChildren();
  document.querySelector("#obligation-evidence").textContent = "No current extraction.";
  document.querySelector("#obligation-source").textContent = "No current source.";
}

async function loadObligations() {
  const ticket = ++obligationTicket;
  obligationLoaded = false;
  obligationBusy = true;
  clearObligations("Loading the synthetic obligation note.");
  updateCompanionControls();
  try {
    const grant = await request({cmd: "grant", id: "obligations", capability: "source-fixture"});
    if (ticket !== obligationTicket) return;
    if (grant.active !== true) throw new Error("grant");
    const source = await request({cmd: "load-obligation-fixture"});
    if (ticket !== obligationTicket) return;
    if (source.source !== "fixture:obligations" || source.revision !== "synthetic-v1") throw new Error("source");
    obligationLoaded = true;
    clearObligations("Synthetic obligation note loaded. Local AI can suggest candidates.");
  } catch (_) {
    if (ticket === obligationTicket) clearObligations("Obligation note could not be loaded.");
  } finally {
    if (ticket === obligationTicket) { obligationBusy = false; updateCompanionControls(); }
  }
}

async function extractObligations() {
  if (!obligationLoaded || obligationBusy || modelState !== "ready") return;
  const ticket = ++obligationTicket;
  obligationBusy = true;
  clearObligations("Reading the complete synthetic note; no actions available.");
  updateCompanionControls();
  try {
    const payload = await request({cmd: "extract-obligations", id: "fixture:obligations"});
    if (ticket !== obligationTicket) return;
    if (payload.status !== "candidates-only" || !Array.isArray(payload.candidates)) {
      clearObligations("No extraction published (" + (payload.reason || "unavailable") + ")."); return;
    }
    clearObligations(payload.candidates.length ? "Unverified suggestions only. Check conditions and dates in each quote. Nothing was scheduled or completed." : "No candidates returned. This does not prove there are no obligations.");
    for (const row of payload.candidates) {
      const item = document.createElement("li");
      const label = document.createElement("span");
      label.className = "who";
      label.textContent = "Unverified · " + row.role;
      const description = document.createElement("p");
      description.textContent = row.title + " — " + (row.time_text || "No explicit time extracted");
      const quote = document.createElement("blockquote");
      quote.textContent = row.quote;
      item.append(label, description, quote);
      document.querySelector("#obligation-rows").append(item);
    }
    document.querySelector("#obligation-source").textContent = payload.complete_source;
    document.querySelector("#obligation-evidence").textContent = JSON.stringify(payload, null, 2);
    window.dispatchEvent(new CustomEvent("imperium-obligation-candidates", {detail:payload}));
  } catch (_) {
    if (ticket === obligationTicket) clearObligations("Extraction could not be read. No action was performed.");
  } finally {
    if (ticket === obligationTicket) { obligationBusy = false; updateCompanionControls(); }
  }
}

async function revokeObligations() {
  const ticket = ++obligationTicket;
  obligationLoaded = false;
  obligationBusy = false;
  clearObligations("Revoking access; displayed candidates cleared.");
  updateCompanionControls();
  try {
    const result = await request({cmd: "revoke", id: "obligations"});
    if (ticket !== obligationTicket) return;
    clearObligations(result.state === "applied" ? "Obligation note access revoked." : "Revoke not confirmed. Check fixture state.");
  } catch (_) {
    if (ticket === obligationTicket) clearObligations("Revoke response unavailable. Check fixture state.");
  }
}


function editProfile(row) {
  document.querySelector("#profile-editor").open = Boolean(row);
  profileEdit = row ? row.id : "";
  document.querySelector("#profile-editing").textContent = row ? "Saving supersedes statement " + row.id : "Saving creates a new statement.";
  if (!row) {
    for (const name of ["subject", "text", "from", "until"]) document.querySelector("#profile-" + name).value = "";
  }
  if (row) {
    document.querySelector("#profile-kind").value = row.kind;
    document.querySelector("#profile-subject").value = row.subject;
    document.querySelector("#profile-text").value = row.text;
    document.querySelector("#profile-from").value = row.valid_from || "";
    document.querySelector("#profile-until").value = row.valid_until || "";
  }
}

function clearProfile(message) {
  clearProfileFind("Profile view changed; previous lookup discarded.");
  document.querySelector("#profile-status").textContent = message;
  document.querySelector("#profile-rows").replaceChildren();
  editProfile(null);
}

function profileControls() {
  for (const button of document.querySelectorAll('[aria-labelledby="profile-heading"] button')) {
    if (button.id !== "profile-revoke") button.disabled = profileBusy;
  }
  document.querySelector("#profile-form").setAttribute("aria-busy", profileBusy ? "true" : "false");
  document.querySelector("#profile-find").disabled = profileBusy || profileFindBusy;
}

function clearProfileFind(message) {
  profileFindTicket += 1;
  profileFindBusy = false;
  document.querySelector("#profile-find-result").textContent = message;
  profileControls();
}

async function findProfile(event) {
  event.preventDefault();
  if (profileBusy || profileFindBusy) return;
  const question = document.querySelector("#profile-question").value;
  const size = utf8Size(question);
  clearProfileFind("Finding relevant saved statements.");
  if (!question.trim() || size === null || size > 512 || modelState !== "ready") {
    clearProfileFind("Enter up to 512 UTF-8 bytes and start local AI before lookup.");
    return;
  }
  const ticket = profileFindTicket;
  profileFindBusy = true;
  profileControls();
  try {
    const payload = await request({cmd: "profile-find", question, as_of: document.querySelector("#profile-as-of").value});
    if (ticket !== profileFindTicket) return;
    const output = document.querySelector("#profile-find-result");
    if (payload.status === "profile-records-selected" && typeof payload.answer === "string") {
      output.textContent = payload.answer + "\nRelevance and completeness unverified. Saved statements only; no completion tracking.";
    } else if (payload.status === "insufficient-evidence") {
      output.textContent = "No relevant saved statement was selected. This does not establish that no such fact or obligation exists.";
    } else {
      output.textContent = "Lookup rejected: " + (payload.reason || "unavailable");
    }
  } catch (error) {
    if (ticket === profileFindTicket) document.querySelector("#profile-find-result").textContent = "Lookup unavailable. No substitute answer produced.";
  } finally {
    if (ticket === profileFindTicket) { profileFindBusy = false; profileControls(); }
  }
}

async function profileOperation(command, message) {
  const ticket = ++profileTicket;
  profileBusy = true;
  clearProfile(message);
  profileControls();
  try {
    if (command) {
      const result = await request(command);
      if (ticket !== profileTicket) return;
      if (result.status === "rejected" || result.status === "refused") {
        clearProfile("Profile operation rejected: " + (result.reason || "unavailable")); return;
      }
    }
    const result = await request({cmd: "profile-list", as_of: document.querySelector("#profile-as-of").value});
    if (ticket !== profileTicket) return;
    if (result.status !== "profile" || !Array.isArray(result.rows)) {
      clearProfile("Profile read rejected: " + (result.reason || "unavailable")); return;
    }
    document.querySelector("#profile-status").textContent = result.rows.length ? "Saved synthetic statements. Explicit lookup can select these records; chat, schedules and actions do not use them." : "No currently eligible statements for this date. Revoked, forgotten, superseded and out-of-window records are excluded.";
    for (const row of result.rows) {
      const item = document.createElement("li");
      const label = document.createElement("span"); label.className = "who"; label.textContent = row.kind + " · " + row.subject;
      const text = document.createElement("p"); text.textContent = row.text;
      const dates = document.createElement("p"); dates.className = "note"; dates.textContent = (row.valid_from || "Open start") + " through " + (row.valid_until || "open end");
      const update = document.createElement("button"); update.type = "button"; update.textContent = "Edit " + row.subject;
      update.addEventListener("click", () => editProfile(row));
      const forget = document.createElement("button"); forget.type = "button"; forget.textContent = "Forget " + row.subject;
      forget.addEventListener("click", () => profileOperation({cmd: "profile-forget", id: row.id}, "Forgetting the selected statement."));
      item.append(label, text, dates, update, forget);
      document.querySelector("#profile-rows").append(item);
    }
  } catch (_) {
    if (ticket === profileTicket) clearProfile("Profile response unavailable. Read again before retrying a write.");
  } finally {
    if (ticket === profileTicket) { profileBusy = false; profileControls(); }
  }
}

function openProfile() { return profileOperation({cmd: "profile-open"}, "Enabling synthetic profile storage."); }
function readProfile() { return profileOperation(null, "Reading currently eligible profile statements."); }
function saveProfile(event) {
  event.preventDefault();
  if (profileBusy) return;
  const body = {cmd: "profile-author", kind: document.querySelector("#profile-kind").value,
    subject: document.querySelector("#profile-subject").value, text: document.querySelector("#profile-text").value,
    valid_from: document.querySelector("#profile-from").value, valid_until: document.querySelector("#profile-until").value,
    supersedes: profileEdit};
  return profileOperation(body, "Saving the explicit synthetic statement.");
}
async function revokeProfile() {
  const ticket = ++profileTicket;
  profileBusy = true;
  clearProfile("Revoking profile access; displayed records cleared.");
  // Clear any selected record content too; forgetting/revoking never claims purge.
  document.querySelector("#profile-text").value = "";
  document.querySelector("#profile-subject").value = "";
  profileControls();
  try {
    const result = await request({cmd: "revoke", id: "synthetic-profile"});
    if (ticket !== profileTicket) return;
    clearProfile(result.state === "applied" ? "Profile access revoked. Re-enabling does not revive previous records." : "Revoke not confirmed. Read profile state before further work.");
  } catch (_) {
    if (ticket === profileTicket) clearProfile("Revoke response unavailable. Check profile state.");
  } finally {
    if (ticket === profileTicket) { profileBusy = false; profileControls(); }
  }
}

function clearSpeechClip() {
  const player = document.querySelector("#speech-player");
  player.pause();
  player.removeAttribute("src");
  player.load();
  player.hidden = true;
  if (speechURL) URL.revokeObjectURL(speechURL);
  speechURL = null;
}

function speechControls() {
  document.querySelector("#speech-generate").disabled = speechBusy;
  document.querySelector("#speech-form").setAttribute("aria-busy", String(speechBusy));
}

async function generateSpeech(event) {
  event.preventDefault();
  if (speechBusy) return;
  const text = document.querySelector("#speech-text").value;
  const size = utf8Size(text);
  const ticket = ++speechTicket;
  clearSpeechClip();
  const status = document.querySelector("#speech-status");
  if (!text.trim() || size === null || size > 500) {
    status.textContent = "Enter nonempty text within 500 strict UTF-8 bytes.";
    return;
  }
  speechBusy = true;
  speechControls();
  status.textContent = "Generating a local clip; playback has not started.";
  try {
    const payload = await request({cmd: "speech-generate", text});
    if (ticket !== speechTicket) return;
    if (payload.status !== "speech-clip") {
      status.textContent = "Speech not generated: " + (payload.reason || "unavailable");
      return;
    }
    if (payload.mime_type !== "audio/wav" || payload.voice !== "Samantha" ||
        !Number.isInteger(payload.bytes) || payload.bytes < 1 || payload.bytes > 2097152 ||
        typeof payload.audio_base64 !== "string" || payload.audio_base64.length > 2796204) {
      throw new Error("clip");
    }
    const raw = atob(payload.audio_base64);
    if (raw.length !== payload.bytes) throw new Error("clip");
    const bytes = Uint8Array.from(raw, char => char.charCodeAt(0));
    speechURL = URL.createObjectURL(new Blob([bytes], {type: "audio/wav"}));
    const player = document.querySelector("#speech-player");
    player.src = speechURL;
    player.hidden = false;
    status.textContent = "Clip ready. Samantha · " + payload.bytes + " bytes. Use Play to listen; nothing played automatically.";
  } catch (error) {
    if (ticket === speechTicket) { clearSpeechClip(); status.textContent = "Speech response unavailable; no substitute audio produced."; }
  } finally {
    if (ticket === speechTicket) { speechBusy = false; speechControls(); }
  }
}

async function stopSpeech() {
  const ticket = ++speechTicket;
  clearSpeechClip();
  speechBusy = true;
  speechControls();
  const status = document.querySelector("#speech-status");
  status.textContent = "Page clip cleared; requesting render cancellation.";
  try {
    const payload = await request({cmd: "speech-cancel"});
    if (ticket !== speechTicket) return;
    status.textContent = payload.cancel === "requested" ?
      "Page clip cleared. Render cancellation requested; server reports " + payload.state + ". No device-wide silence claim." :
      "Page clip cleared; cancellation was not confirmed.";
  } catch (error) {
    if (ticket === speechTicket) status.textContent = "Page clip cleared; cancellation response unavailable.";
  } finally {
    if (ticket === speechTicket) { speechBusy = false; speechControls(); }
  }
}

function validReviewedTimeZone(zone) {
  if (typeof zone !== "string" || zone.length > 80 ||
      !/^[A-Za-z0-9_+-]+(?:\/[A-Za-z0-9_+-]+)*$/.test(zone)) return false;
  try { new Intl.DateTimeFormat("en", {timeZone:zone}); } catch { return false; }
  return true;
}

function validReviewedDateChoice(day, zone) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return false;
  const instant = Date.parse(day + "T00:00:00Z");
  return Number.isFinite(instant) && new Date(instant).toISOString().slice(0, 10) === day &&
    validReviewedTimeZone(zone);
}

function offerReviewedDatePicker(item, current, {
  label="Plan a specific date",preview=null,initialDate=null,dateLabelText="Planning date",
}={}) {
  const generation = accountSetupGeneration;
  const currentView = () => generation === accountSetupGeneration && current();
  const open = document.createElement("button");
  open.type = "button";
  open.textContent = label;
  open.addEventListener("click", () => {
    if (!currentView() || chatBusy || open.disabled) return;
    open.disabled = true;
    const form = document.createElement("form");
    const dateLabel = document.createElement("label");
    dateLabel.textContent = dateLabelText + " ";
    const date = document.createElement("input");
    date.type = "date";
    date.required = true;
    if (initialDate) date.value = initialDate.day;
    dateLabel.append(date);
    const zoneLabel = document.createElement("label");
    zoneLabel.textContent = "Time zone ";
    const zone = document.createElement("input");
    zone.type = "text";
    zone.required = true;
    zone.maxLength = 80;
    zone.value = initialDate?.zone || new Intl.DateTimeFormat().resolvedOptions().timeZone || "";
    zoneLabel.append(zone);
    const transitionLabel = document.createElement("label");
    transitionLabel.textContent = "Transition time after fixed commitments, in minutes (optional) ";
    const transition = document.createElement("input");
    transition.type = "number";
    transition.min = "1";
    transition.max = "60";
    transition.step = "1";
    transitionLabel.append(transition);
    const submit = document.createElement("button");
    submit.type = "submit";
    submit.textContent = "Preview this day";
    const close = document.createElement("button");
    close.type = "button";
    close.textContent = "Close date picker";
    let closed = false;
    close.addEventListener("click", () => {
      closed = true;
      form.remove();
      if (currentView()) { open.disabled = false; open.focus?.(); }
    });
    const status = document.createElement("p");
    status.setAttribute("role", "status");
    form.addEventListener("submit", async event => {
      event.preventDefault();
      if (closed || !currentView() || chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy ||
          microphone?.active || submit.disabled) return;
      const namedZone = zone.value.trim(), transitionText = preview ? "" : transition.value.trim();
      const minutes = transitionText ? Number(transitionText) : null;
      if (!validReviewedDateChoice(date.value, namedZone)) {
        status.textContent = "Enter a date and a named time zone.";
        return;
      }
      if (minutes !== null && (!/^[1-9][0-9]?$/.test(transitionText) || minutes > 60)) {
        status.textContent = "Choose 1–60 whole minutes or leave transition time empty.";
        return;
      }
      submit.disabled = true;
      status.textContent = "";
      const active=()=>!closed && currentView();
      try {
        if (preview) await preview({day:date.value,zone:namedZone},active);
        else await planOnReviewedDate(date.value,namedZone,{minutes,isOpen:active});
      } finally { if (active()) submit.disabled = false; }
    });
    form.append(dateLabel,zoneLabel);
    if (!preview) form.append(transitionLabel);
    form.append(submit,close,status);
    item.append(form);
    date.focus?.();
  });
  item.append(open);
}

function validFreeTimeChoice(start, end) {
  const clock = /^(?:[01]\d|2[0-3]):[0-5]\d$/;
  return clock.test(start) && (clock.test(end) || end === "24:00") && start < end;
}

function offerDayFreeTime(item, day, zone, current) {
  const open = document.createElement("button");
  open.type = "button";
  open.textContent = "Keep time free in this preview";
  open.addEventListener("click", () => {
    if (!current() || chatBusy || open.disabled) return;
    open.disabled = true;
    const form = document.createElement("form");
    const fields = ["From","Until"].map(title => {
      const label = document.createElement("label");
      label.textContent = title + " ";
      const input = document.createElement("input");
      input.type = "time";
      input.step = "60";
      input.required = true;
      label.append(input);
      form.append(label);
      return input;
    });
    const submit = document.createElement("button");
    submit.type = "submit";
    submit.textContent = "Preview with this time free";
    const close = document.createElement("button");
    close.type = "button";
    close.textContent = "Close time picker";
    let closed = false;
    close.addEventListener("click", () => {
      closed = true;
      form.remove();
      if (current()) { open.disabled = false; open.focus?.(); }
    });
    const status = document.createElement("p");
    status.setAttribute("role","status");
    form.addEventListener("submit",async event => {
      event.preventDefault();
      if (closed || !current() || chatBusy || startBusy || obligationBusy ||
          attachmentBusy || asrBusy || microphone?.active || submit.disabled) return;
      const [start_local,end_local] = fields.map(input => input.value);
      if (!validFreeTimeChoice(start_local,end_local)) {
        status.textContent = "Choose an end time after the start on this date.";
        return;
      }
      submit.disabled = true;
      status.textContent = "";
      try { await planOnReviewedDate(day,zone,{freeTime:{start_local,end_local},isOpen:() => !closed && current()}); }
      finally { if (!closed && current()) submit.disabled = false; }
    });
    form.append(submit,close,status);
    item.append(form);
    fields[0].focus?.();
  });
  item.append(open);
}

function matchesSelectedFreeTime(data, requested, day, zone, window) {
  const echo = data.selected_free_time, interval = data.work_exclusion, proposal = data.proposal;
  if (!localPlanKeys(echo,["start_local","end_local"]) ||
      echo.start_local !== requested.start_local || echo.end_local !== requested.end_local ||
      !localPlanKeys(interval,["start","end"]) || !localWindowTime(interval.start) || !localWindowTime(interval.end) ||
      interval.start < window.start || interval.start >= interval.end || interval.end > window.end ||
      proposal.work_exclusion?.start !== interval.start || proposal.work_exclusion?.end !== interval.end) return false;
  const formatter = new Intl.DateTimeFormat("en-CA",{timeZone:zone,year:"numeric",month:"2-digit",
    day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
  const matches = (value, wall) => {
    const parts = Object.fromEntries(formatter.formatToParts(new Date(value)).map(part => [part.type,part.value]));
    return day === parts.year + "-" + parts.month + "-" + parts.day && wall === parts.hour + ":" + parts.minute;
  };
  return matches(interval.start,requested.start_local) &&
    (requested.end_local === "24:00" ? interval.end === window.end : matches(interval.end,requested.end_local)) &&
    proposal.blocks.every(block => {
      if (block.kind === "fixed") return true;
      const start = calendarInstantMicros(block.start), end = calendarInstantMicros(block.end);
      return start !== null && end !== null &&
        (end <= calendarInstantMicros(interval.start) || start >= calendarInstantMicros(interval.end));
    });
}

function validPlanningGapRows(data) {
  const {rows, proposal, conflicts, ineligible, omitted} = data;
  if (![rows, proposal.unmet, conflicts, ineligible, omitted, proposal.hard_conflicts]
      .every(items => Array.isArray(items))) return false;
  const ids = new Set();
  for (const row of rows) {
    if (typeof row?.id !== "string" || ids.has(row.id) || typeof row.human?.title !== "string" ||
        !row.human.title.trim() || utf8Size(row.human.title) === null || utf8Size(row.human.title) > 256) return false;
    ids.add(row.id);
  }
  const pair = value => Array.isArray(value) && value.length === 2 && value.every(id => ids.has(id));
  if (rows.length > 100 || proposal.unmet.length > 100 || ineligible.length > 100 || omitted.length > 100 ||
      conflicts.length > 4950 || proposal.hard_conflicts.length > 4950 ||
      !ineligible.every(id => ids.has(id)) || !conflicts.every(item => pair(item?.ids)) ||
      !proposal.hard_conflicts.every(pair) || !proposal.unmet.every(item => ids.has(item?.id) &&
        ["blocked","unknown-duration","unknown-deadline","capacity"].includes(item.reason) &&
        (item.remaining_minutes === null || (Number.isInteger(item.remaining_minutes) &&
          item.remaining_minutes >= 0 && item.remaining_minutes <= 2880)))) return false;
  return true;
}

function selectedDateGapLines(data) {
  if (!validPlanningGapRows(data)) return null;
  const {omitted} = data;
  const lines = planningAttention(data);
  if (omitted.length) lines.push(omitted.length + (omitted.length === 1 ?
    " reviewed input was unavailable or stale." : " reviewed inputs were unavailable or stale."));
  return lines;
}

function transitionCarry(proposal,start,end,minutes) {
  if (!Object.hasOwn(proposal,"transition_carry")) return null;
  const carry=proposal.transition_carry;
  if (!Number.isInteger(minutes) || !localPlanKeys(carry,["start","end"]) ||
      !localWindowTime(carry.start,false) || !localWindowTime(carry.end,false)) return false;
  const first=Date.parse(carry.start), last=Date.parse(carry.end);
  if (first!==start || last<=first || last>end || last-first>minutes*60000) return false;
  return {first,last};
}

async function planOnReviewedDate(day, zone, {minutes = null, freeTime = null, onlyGaps = false, isOpen = () => true} = {}) {
  const ticket = chatTicket, setupGeneration = accountSetupGeneration;
  const current = () => ticket === chatTicket && setupGeneration === accountSetupGeneration && isOpen();
  if (minutes===null && !freeTime && !onlyGaps) activeDatedPlanComparison=null;
  chatBusy = true;
  updateCompanionControls();
  const refuse = () => addNote(freeTime ?
    "I couldn’t preview that interval. Choose times that are still ahead on the selected date. If clocks repeat or skip that time, choose another interval." :
    "I couldn’t preview that date. Choose today or one of the next seven days and check the time zone.");
  try {
    let requestBody = {cmd:"reviewed-plan-on-date",day,zone};
    if (minutes !== null) requestBody = {...requestBody,cmd:"reviewed-plan-on-date-buffer",minutes};
    if (freeTime) requestBody = {...requestBody,cmd:"reviewed-plan-on-date-free",...freeTime};
    const plan = await request(requestBody);
    if (!current()) return;
    const data = plan?.data;
    const window = data?.selected_day;
    const from = Date.parse(window?.start), until = Date.parse(window?.end), midnight = Date.parse(window?.day_start);
    if (!validReviewedDayPlan(plan) || !Array.isArray(plan.effects) || plan.effects.length ||
        window?.day !== day || window?.zone !== zone || !(midnight <= from && from < until) ||
        until - midnight > 26 * 3600000 || window.today_remaining !== (from > midnight)) {
      refuse();
      return;
    }
    if (data.coverage === "no reviewed rows selected" || data.truncated === true) {
      addNote(reviewedPlanReply(plan));
      return;
    }
    const proposal = data.proposal;
    const carry = proposal && transitionCarry(proposal,from,until,minutes);
    if (carry === false || proposal?.authority !== "proposal-only" || !Array.isArray(data.effects) || data.effects.length ||
        (minutes === null ? Object.hasOwn(proposal,"fixed_buffer_minutes") : !validTransitionImpact(proposal,minutes)) ||
        !Array.isArray(proposal.blocks) || proposal.blocks.length > 200 ||
        proposal.blocks.some(block => {
          const first = Date.parse(block?.start), last = Date.parse(block?.end);
          return typeof block?.title !== "string" || block.title.length > 256 ||
            !(first < last && first < until && last > from) ||
            (block.kind !== "fixed" && (block.kind !== "work" || first < from || last > until || (carry && first<carry.last)));
        }) || (freeTime ? !matchesSelectedFreeTime(data,freeTime,day,zone,window) :
          Object.hasOwn(proposal,"work_exclusion"))) {
      refuse();
      return;
    }
    if (onlyGaps) {
      const gaps = selectedDateGapLines(data);
      if (gaps === null) { refuse(); return; }
      const body = gaps.slice(0,8).join("\n\n") || "No gaps appeared among the current reviewed inputs for this date.";
      const scope = [zone, minutes === null ? "" : minutes + " minutes of transition time",
        freeTime ? "Flexible work excluded " + freeTime.start_local + "–" + freeTime.end_local : ""]
        .filter(Boolean).join(" · ");
      const review = addEntry("chat-assistant", "Planning gaps · " + day,
        body + (gaps.length > 8 ? "\n\n" + (gaps.length-8) + " more in the planning evidence." : ""), scope);
      appendEvidence(review,data,"Plan inputs & evidence");
      offerReviewedPlanningInputs(review,current,ticket);
      offerNextDateAlternatives(review,data,{day,zone},current);
      offerTwoDatePreview(review,{day,zone},current);
      return;
    }
    const format = new Intl.DateTimeFormat(undefined, {timeZone:zone, month:"short", day:"numeric",
      hour:"numeric",minute:"2-digit",timeZoneName:"short"});
    const detail = proposal.blocks.map(block =>
      format.format(new Date(block.start)) + " – " + format.format(new Date(block.end)) + " · " + block.title +
      (block.kind === "fixed" ? " (fixed)" : " (proposed work)"));
    const item = addEntry("chat-assistant", "Proposed day · " + day,
      detail.join("\n") || "No time blocks from current reviewed inputs fall in this window.",
      zone + (window.today_remaining ? " · Rest of the selected day" : "") + " · Review only");
    if (freeTime) {
      const interval = data.work_exclusion;
      const conflicts = proposal.blocks.filter(block => block.kind === "fixed" &&
        Date.parse(block.start) < Date.parse(interval.end) && Date.parse(block.end) > Date.parse(interval.start));
      const status = document.createElement("p");
      status.textContent = "Flexible work stays outside " + freeTime.start_local + "–" + freeTime.end_local +
        " for this proposal. " + (conflicts.length ? conflicts.length +
          (conflicts.length === 1 ? " fixed commitment still overlaps." : " fixed commitments still overlap.") : "");
      item.append(status);
    } else if (minutes === null) {
      offerDayFreeTime(item,day,zone,current);
      offerFocusBreak(item,current,{day,zone});
      offerDatedWorkEstimates(item,data,current,{day,zone});
      offerDatedPlanComparison(item,plan,{day,zone},current);
      offerTwoDatePreview(item,{day,zone},current);
    }
    if (minutes !== null) {
      const impact = document.createElement("p");
      const change = proposal.transition_impact;
      impact.textContent = minutes + " minutes after fixed commitments for this proposal. " +
        change.buffered_work_minutes + " minutes of flexible work placed with transition time, " +
        change.standard_work_minutes + " minutes in the standard proposal.";
      if (change.work_items_starting_later)
        impact.textContent += " " + change.work_items_starting_later +
          (change.work_items_starting_later === 1 ? " item starts later." : " items start later.");
      if (change.work_items_without_a_block)
        impact.textContent += " " + change.work_items_without_a_block +
          (change.work_items_without_a_block === 1 ? " item loses its proposed slot." : " items lose their proposed slots.");
      const standard = document.createElement("button");
      standard.type = "button";
      standard.textContent = "Preview without transition time";
      localSourceAction(standard, () => planOnReviewedDate(day,zone,{isOpen:current}), current);
      if (carry) {
        const prior = document.createElement("p");
        prior.textContent = "Transition time from an earlier reviewed commitment continues until " +
          format.format(new Date(carry.last)) + ".";
        item.append(prior);
      }
      item.append(impact,standard);
    }
    const counts = [
      [proposal.unmet, "work items have time left unplaced"],
      [data.ineligible, "reviewed items still need planning details"],
      [data.omitted, "reviewed inputs were unavailable or stale"],
      [data.conflicts, "related claims need review"],
      [proposal.hard_conflicts, "fixed commitments overlap"],
    ].filter(([rows]) => Array.isArray(rows) && rows.length);
    if (counts.length) {
      const notice = document.createElement("p");
      notice.textContent = counts.map(([rows, label]) => rows.length + " " + label).join(" · ");
      const gaps = document.createElement("button");
      gaps.type = "button";
      gaps.textContent = "Explain planning gaps for this date";
      localSourceAction(gaps, () => planOnReviewedDate(day,zone,{minutes,freeTime,onlyGaps:true,isOpen:current}),
        current);
      item.append(notice,gaps);
    }
    appendEvidence(item,data,"Plan inputs & evidence");
  } catch {
    if (current()) refuse();
  } finally {
    if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
  }
}

function validTransitionImpact(proposal, minutes) {
  const data = proposal?.transition_impact;
  return proposal?.fixed_buffer_minutes === minutes &&
    Number.isInteger(proposal.fixed_buffers_considered) &&
    proposal.fixed_buffers_considered >= 0 && proposal.fixed_buffers_considered <= 100 &&
    localPlanKeys(data, ["standard_work_minutes","buffered_work_minutes",
      "work_items_starting_later","work_items_without_a_block"]) &&
    [data.standard_work_minutes,data.buffered_work_minutes].every(
      n => Number.isInteger(n) && n >= 0 && n <= 2880) &&
    [data.work_items_starting_later,data.work_items_without_a_block].every(
      n => Number.isInteger(n) && n >= 0 && n <= 100);
}

function offerFocusBreak(item,current,selectedDate=null) {
  const generation = accountSetupGeneration;
  const currentView = () => generation === accountSetupGeneration && current();
  const open = document.createElement("button");
  open.type = "button";
  open.textContent = "Try one break";
  open.addEventListener("click", () => {
    if (!currentView() || open.disabled || chatBusy || startBusy || attachmentBusy ||
        obligationBusy || asrBusy || microphone?.active) return;
    open.disabled = true;
    let closed = false;
    const form = document.createElement("form");
    const numberField = (label,min,max,required=true) => {
      const field = document.createElement("label");
      field.textContent = label;
      const input = document.createElement("input");
      input.type = "number";
      input.min = String(min);
      input.max = String(max);
      input.step = "1";
      input.required = required;
      field.append(input);
      form.append(field);
      return input;
    };
    const after = numberField("After this many minutes of proposed work (15–180) ",15,180);
    const length = numberField("Break length in minutes (5–60) ",5,60);
    const transition = numberField("Optional transition after fixed commitments (1–60 minutes) ",1,60,false);
    const preview = document.createElement("button");
    preview.type = "submit";
    preview.textContent = "Preview one break";
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.textContent = "Close";
    cancel.addEventListener("click", () => {
      closed = true;
      form.remove();
      if (currentView()) { open.disabled = false; open.focus?.(); }
    });
    const active = () => !closed && currentView();
    form.addEventListener("submit", async event => {
      event.preventDefault();
      if (!active() || preview.disabled || chatBusy || startBusy || attachmentBusy ||
          obligationBusy || asrBusy || microphone?.active) return;
      const workMinutes = Number(after.value), breakMinutes = Number(length.value);
      const transitionMinutes=transition.value==="" ? null : Number(transition.value);
      if (!Number.isInteger(workMinutes) || workMinutes < 15 || workMinutes > 180 ||
          !Number.isInteger(breakMinutes) || breakMinutes < 5 || breakMinutes > 60 ||
          (transitionMinutes!==null && (!Number.isInteger(transitionMinutes) || transitionMinutes<1 || transitionMinutes>60))) return;
      preview.disabled = true;
      try { await planWithFocusBreak(workMinutes,breakMinutes,selectedDate,active,transitionMinutes); }
      finally { if (active()) preview.disabled = false; }
    });
    form.append(preview,cancel);
    item.append(form);
    after.focus?.();
  });
  item.append(open);
}

function matchedReviewedPlanningDateScope(data,selectedDate) {
  const selected = data?.selected_day, scope = data?.planning_window;
  if (!localPlanKeys(selected,["day","zone","day_start","start","end","today_remaining"]) ||
      selected.day !== selectedDate.day || selected.zone !== selectedDate.zone ||
      !localPlanKeys(scope,["start","end"]) || scope.start !== selected.start || scope.end !== selected.end ||
      ![selected.day_start,selected.start,selected.end].every(value=>localWindowTime(value,false))) return null;
  const start=Date.parse(selected.start), end=Date.parse(selected.end), midnight=Date.parse(selected.day_start);
  if (!(midnight<=start && start<end) || end-midnight>26*3600000 ||
      selected.today_remaining !== (start>midnight)) return null;
  const format = new Intl.DateTimeFormat("en-CA",{timeZone:selected.zone,year:"numeric",month:"2-digit",
    day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"});
  const parts = value => Object.fromEntries(format.formatToParts(new Date(value)).map(p=>[p.type,p.value]));
  const date = fields => fields.year+"-"+fields.month+"-"+fields.day;
  const atMidnight = fields => fields.hour+fields.minute+fields.second==="000000";
  const first=parts(midnight), last=parts(end);
  const following=new Date(Date.parse(selected.day+"T00:00:00Z")+86400000).toISOString().slice(0,10);
  return date(first)===selected.day && atMidnight(first) && date(parts(start))===selected.day &&
    date(last)===following && atMidnight(last) ? {start,end,todayRemaining:selected.today_remaining} : null;
}

async function planWithFocusBreak(after,minutes,selectedDate=null,isOpen=()=>true,transition=null) {
  const ticket = chatTicket, setupGeneration = accountSetupGeneration;
  const current = () => ticket === chatTicket && setupGeneration === accountSetupGeneration;
  chatBusy = true;
  updateCompanionControls();
  try {
    const route = selectedDate ? "reviewed-plan-on-date-focus-break" : "reviewed-day-focus-break";
    const command={cmd:route,...(selectedDate || {}),after,minutes};
    if (transition!==null) { command.cmd+="-with-transition"; command.transition=transition; }
    const plan = await request(command);
    if (!current() || !isOpen()) return;
    const data = plan?.data, proposal = data?.proposal;
    const refuse = () => addNote("The one-time break proposal could not be confirmed.");
    if (!validReviewedDayPlan(plan) || !Array.isArray(plan.effects) || plan.effects.length ||
        !Array.isArray(data?.effects) || data.effects.length) { refuse(); return; }
    if (data.coverage === "no reviewed rows selected") { addNote(reviewedPlanReply(plan)); return; }
    const choice = proposal?.focus_break, impact = proposal?.focus_break_impact;
    const scope = selectedDate ? matchedReviewedPlanningDateScope(data,selectedDate) : reviewedPlanHorizon(plan);
    const maxMinutes = scope ? Math.ceil((scope.end-scope.start)/60000) : 0;
    if (proposal?.authority !== "proposal-only" || !scope || !Array.isArray(proposal.blocks) ||
        !localPlanKeys(choice,transition===null ? ["after","minutes","window"] : ["after","minutes","window","transition"]) ||
        choice.after !== after || choice.minutes !== minutes || (transition!==null && choice.transition!==transition) ||
        !localPlanKeys(impact,["standard_work_minutes","buffered_work_minutes",
          "work_items_starting_later","work_items_without_a_block"]) ||
        [impact.standard_work_minutes,impact.buffered_work_minutes].some(n=>!Number.isInteger(n)||n<0||n>maxMinutes) ||
        [impact.work_items_starting_later,impact.work_items_without_a_block].some(n=>!Number.isInteger(n)||n<0||n>100)) {
      refuse();
      return;
    }
    const carry = transitionCarry(proposal,scope.start,scope.end,transition);
    if (carry === false) { refuse(); return; }
    const carryEnd = carry ? BigInt(carry.last)*1000n : null;
    const window = choice.window, work = [], fixed = [], placement = new Map();
    let total = 0n;
    if (proposal.blocks.some(block=>{
      if (!localWindowTime(block?.start,false) || !localWindowTime(block?.end,false) ||
          !["work","fixed"].includes(block?.kind)) return true;
      const first=calendarInstantMicros(block.start), last=calendarInstantMicros(block.end);
      if (first===null || last===null || first>=last) return true;
      if (block.kind==="work") {
        if ((last-first)%60000000n || first < BigInt(scope.start)*1000n || last > BigInt(scope.end)*1000n ||
            (carryEnd!==null && first<carryEnd)) return true;
        if (!contactUUID(block.id)) return true;
        const elapsed = (last-first)/60000000n;
        total += elapsed;
        const previous = placement.get(block.id);
        placement.set(block.id,{minutes:Number(elapsed)+(previous?.minutes || 0),
          first:previous && previous.first<first ? previous.first : first});
        work.push({first,last});
      } else fixed.push({first,last});
      return false;
    }) || total!==BigInt(impact.buffered_work_minutes)) { refuse(); return; }
    work.sort((a,b)=>a.first===b.first ? 0 : a.first>b.first ? -1 : 1);
    const tail = BigInt(transition || 0)*60000000n;
    if (work.some((row,index)=>(index>0 && row.last>work[index-1].first) ||
        fixed.some(block=>row.first<block.last+tail && row.last>block.first))) { refuse(); return; }
    const changes = proposal.focus_break_changes;
    if (!localPlanKeys(changes,["items","omitted"]) || !Array.isArray(changes.items) || changes.items.length>8 ||
        !Number.isInteger(changes.omitted) || changes.omitted<0 || changes.omitted+changes.items.length>100 ||
        (changes.omitted && changes.items.length!==8) || !Array.isArray(data.rows)) { refuse(); return; }
    const titles = new Map(data.rows.map(row=>[row?.id,row?.human?.title]));
    const seen = new Set();
    const show = value => selectedDate ? new Intl.DateTimeFormat(undefined,{timeZone:selectedDate.zone,
      month:"short",day:"numeric",hour:"numeric",minute:"2-digit",timeZoneName:"shortOffset"}).format(new Date(value)) :
      calendarTimeLabel(value);
    const descriptions = [];
    for (const row of changes.items) {
      if (!localPlanKeys(row,["id","before_minutes","after_minutes","before_start","after_start"]) ||
          !contactUUID(row.id) || seen.has(row.id) || typeof titles.get(row.id)!=="string" ||
          [row.before_minutes,row.after_minutes].some(n=>!Number.isInteger(n)||n<0||n>maxMinutes)) { refuse(); return; }
      seen.add(row.id);
      const validStart = (value,minutes) => minutes===0 ? value===null :
        localWindowTime(value,false) && scope.start<=Date.parse(value) && Date.parse(value)<scope.end;
      const placed = placement.get(row.id);
      if (!validStart(row.before_start,row.before_minutes) || !validStart(row.after_start,row.after_minutes) ||
          (row.before_minutes===row.after_minutes && row.before_start===row.after_start) ||
          (placed?.minutes || 0)!==row.after_minutes ||
          (placed?.first ?? null)!==calendarInstantMicros(row.after_start)) { refuse(); return; }
      let detail = titles.get(row.id) + " · " + row.before_minutes + " → " + row.after_minutes + " minutes";
      if (row.before_start!==row.after_start)
        detail += " · First start: " + (row.before_start===null ? "none" : show(row.before_start)) +
          " → " + (row.after_start===null ? "none" : show(row.after_start));
      descriptions.push(detail);
    }
    let message = "No new break fit between proposed work blocks without overlapping a fixed commitment or leaving no work afterward. ";
    if (window !== null) {
      if (!localPlanKeys(window,["start","end"]) || !localWindowTime(window.start,false) ||
          !localWindowTime(window.end,false)) { refuse(); return; }
      const start = calendarInstantMicros(window.start), end = calendarInstantMicros(window.end);
      if (start === null || end === null || end-start !== BigInt(minutes)*60000000n ||
          start < BigInt(scope.start)*1000n || end > BigInt(scope.end)*1000n ||
          (carryEnd!==null && start<carryEnd) || work.some(block=>block.first<end && block.last>start) ||
          fixed.some(block=>block.first<end && block.last+tail>start)) {
        refuse();
        return;
      }
      let since=start;
      for (const row of work) if (row.last===since) since=row.first;
      if (start-since < BigInt(after)*60000000n || !work.some(row=>row.first>=end)) { refuse(); return; }
      const exact = !selectedDate && window.start.endsWith(":00Z") && window.end.endsWith(":00Z") ? "" :
        " (exact UTC: " + window.start + " to " + window.end + ")";
      message = "Proposed break: " + show(window.start) + " to " + show(window.end) + exact +
        ". It follows at least " + after + " minutes of proposed flexible work. ";
    } else if (impact.standard_work_minutes !== impact.buffered_work_minutes ||
               impact.work_items_starting_later || impact.work_items_without_a_block ||
               changes.items.length || changes.omitted) { refuse(); return; }
    const transitionNote = (transition===null ? "" :
      "Both versions use the same transition rule: " + transition + " minutes after any reviewed fixed commitment. ") +
      (carry ? "Transition time from an earlier reviewed commitment continues until " +
        show(new Date(carry.last).toISOString()) + ". " : "");
    const dateLabel = selectedDate ? " · " + selectedDate.day : "";
    const scopeLabel = selectedDate ? selectedDate.zone + (scope.todayRemaining ? " · Rest of selected day" : "") + " · " : "";
    const item = addEntry("chat-assistant","Proposed day · one break" + dateLabel,
      transitionNote + message + impact.buffered_work_minutes + " minutes of work fit, compared with " +
      impact.standard_work_minutes + " minutes using the same inputs without the break.\n\n" + reviewedPlanReply(plan),
      scopeLabel + "One local proposal · Nothing was saved or written to a calendar");
    if (descriptions.length) {
      const detail = document.createElement("details"), heading = document.createElement("summary");
      heading.textContent = "Work affected by this break";
      const list = document.createElement("ul");
      for (const line of descriptions) {
        const row = document.createElement("li");
        row.textContent = line;
        list.append(row);
      }
      detail.append(heading,list);
      if (changes.omitted) {
        const note = document.createElement("p");
        note.textContent = changes.omitted + " more items changed in this proposal.";
        detail.append(note);
      }
      item.append(detail);
    }
    appendEvidence(item,data,"Plan inputs & evidence");
  } catch {
    if (current() && isOpen()) addNote("The one-time break proposal was unavailable.");
  } finally {
    if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
  }
}

async function planWithFixedTransition(minutes) {
  const ticket = chatTicket, setupGeneration = accountSetupGeneration;
  const current = () => ticket === chatTicket && setupGeneration === accountSetupGeneration;
  chatBusy = true;
  updateCompanionControls();
  try {
    const plan = await request({cmd:"reviewed-day-fixed-buffer",minutes});
    if (!current()) return;
    const data = plan?.data;
    if (validReviewedDayPlan(plan) && data?.coverage === "no reviewed rows selected") {
      addNote(reviewedPlanReply(plan));
      return;
    }
    const proposal = data?.proposal;
    if (!validReviewedDayPlan(plan) || !Array.isArray(plan.effects) || plan.effects.length ||
        !Array.isArray(data?.effects) || data.effects.length || proposal?.authority !== "proposal-only" ||
        !validTransitionImpact(proposal,minutes)) {
      addNote("The transition-time proposal could not be confirmed.");
      return;
    }
    const item = addEntry("chat-assistant", "Proposed day with transition time", reviewedPlanReply(plan),
      "For this proposal only. No preference was saved and no calendar event was changed.");
    appendEvidence(item,data,"Plan inputs & evidence");
  } catch {
    if (current()) addNote("The transition-time proposal was unavailable.");
  } finally {
    if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
  }
}

function readOnlyBriefing(plan) {
  return validReviewedDayPlan(plan) && Array.isArray(plan.effects) && plan.effects.length === 0 &&
    Array.isArray(plan.data?.effects) && plan.data.effects.length === 0;
}

function validReviewedDayPlan(plan) {
  return plan?.status === "answered" && plan.tool === "day.reviewed" &&
    plan.authority === "read-only-tools" && typeof plan.reply === "string";
}

function reviewedPlanReply(plan) {
  return plan.data?.coverage === "no reviewed rows selected" ?
    "There are no current reviewed items to plan from. Review a source and save the commitments you want included." : plan.reply;
}

function planningAttention(data) {
  const {proposal, rows, conflicts, ineligible} = data;
  const titles = new Map(rows.map(row => [row.id, row.human.title]));
  const responses = new Map(rows.filter(row=>row.human.role==="response-awaited").map(row=>[row.id,row]));
  return [
    ...proposal.unmet.map(item => titles.get(item.id) + " · " +
      (item.reason === "capacity" ? "not enough time in the planning window" : item.reason.replaceAll("-", " ")) +
      (Number.isInteger(item.remaining_minutes) && item.remaining_minutes > 0 ? " · " + item.remaining_minutes + " minutes unplaced" : "")),
    ...ineligible.filter(id=>!responses.get(id)?.response_resolution).map(id => titles.get(id) +
      (responses.has(id) ? " · awaiting a response" : " · needs planning details")),
    ...conflicts.map(item => item.ids.map(id => titles.get(id)).join(" / ") + " · needs source review"),
    ...proposal.hard_conflicts.map(ids => ids.map(id => titles.get(id)).join(" / ") + " · fixed events overlap"),
  ];
}

let briefingRefresh = null;
const shownFollowUps = new Map();
let activePlanningReviewQueue = null;
let activeReviewedPlanningSearch = null;

function briefingScheduleConflicts(plan) {
  const list = currentReviewedPlanningList(plan);
  if (!list) return null;
  const conflicts = new Map();
  if (!list.proposal) return conflicts;
  const window = list.data.planning_window;
  const first = calendarInstantMicros(window?.start), last = calendarInstantMicros(window?.end);
  if (first === null || last === null || first >= last) return null;
  for (const pair of list.proposal.hard_conflicts) {
    const ids = [...pair].sort();
    const events = ids.map(id=>list.rows.get(id)?.row);
    if (ids[0] === ids[1] || events.some(row=>!row || !["exam-sitting","fixed-event"].includes(row.human.role) ||
        row.normalized?.role!==row.human.role || !row.normalized.schedule_eligible)) continue;
    const [a,b] = events.map(row=>({
      start:calendarInstantMicros(row.normalized.start), end:calendarInstantMicros(row.normalized.end)
    }));
    if ([a,b].some(event=>event.start===null || event.end===null || event.start>=event.end)) continue;
    const start = a.start>b.start ? a.start : b.start;
    const end = a.end<b.end ? a.end : b.end;
    if (start>=end || end<=first || start>=last) continue;
    const key = ids.join("/")+"@"+start+"/"+end;
    conflicts.set(key,events.map(row=>row.human.title).join(" / "));
  }
  return conflicts;
}

function appendOvernightCoverage(item) {
  const coverage = document.createElement("p");
  coverage.textContent = "I haven’t checked overnight news, markets, business records or completed work.";
  item.append(coverage);
}

function offerBriefingRefresh(item, plan, overnightRequest) {
  const previous = briefingRefresh;
  previous?.button.remove();
  previous?.returnButton.remove();
  const button = document.createElement("button");
  const returnButton = document.createElement("button");
  button.type = returnButton.type = "button";
  const settings = {
    enabled: previous?.enabled ?? false,
    refreshOnReturn: previous?.refreshOnReturn ?? false,
    revision: 0,
    returnRevision: 0,
    awaySince: null,
    conflicts: briefingScheduleConflicts(plan),
    overnightRequest,
    button,
    returnButton,
  };
  briefingRefresh = settings;
  const label = () => {
    button.textContent = settings.enabled ? "Turn off briefing updates" :
      "Update the briefing when I save or remove reviewed planning inputs";
    button.setAttribute("aria-pressed", String(settings.enabled));
    returnButton.textContent = settings.refreshOnReturn ? "Turn off briefing refresh on return" :
      "Refresh briefing when I return after 15 minutes";
    returnButton.setAttribute("aria-pressed", String(settings.refreshOnReturn));
  };
  label();
  button.addEventListener("click", () => {
    if (briefingRefresh !== settings) return;
    settings.enabled = !settings.enabled;
    settings.revision++;
    label();
    addNote(settings.enabled ? "For this chat, a confirmed planning-input change will refresh the local briefing and flag newly detected fixed overlaps." :
      "Briefing updates are off.");
  });
  returnButton.addEventListener("click", () => {
    if (briefingRefresh !== settings) return;
    settings.refreshOnReturn = !settings.refreshOnReturn;
    settings.returnRevision++;
    settings.awaySince = null;
    label();
    addNote(settings.refreshOnReturn ?
      "For this chat, returning after at least 15 minutes will refresh the briefing from reviewed local inputs and flag newly detected fixed overlaps." :
      "Briefing refresh on return is off.");
  });
  item.append(button, returnButton);
}

window.addEventListener("blur", () => {
  const settings = briefingRefresh;
  if (settings?.refreshOnReturn && settings.awaySince === null) settings.awaySince = Date.now();
});
function refreshBriefingOnFocus(checkedReader) {
  const settings = briefingRefresh;
  if (!settings?.refreshOnReturn || settings.awaySince === null) return;
  const awayFor = Date.now() - settings.awaySince;
  settings.awaySince = null;
  if (checkedReader || awayFor < 15 * 60 * 1000) return;
  const revision = settings.returnRevision;
  refreshLocalBriefing(settings, () => settings.refreshOnReturn && settings.returnRevision === revision,
    "After you returned to VANCE", "The local briefing could not be refreshed.");
}

function refreshBriefingAfterReviewChange(change) {
  const settings = briefingRefresh;
  if (!settings?.enabled) return;
  const revision = settings.revision;
  refreshLocalBriefing(settings, () => settings.enabled && settings.revision === revision,
    "After a planning input was " + change, "The planning input was " + change + ". The local briefing could not be refreshed.");
}

function refreshLocalBriefing(settings, enabled, reason, failure) {
  const ticket = chatTicket;
  const generation = modelTicket;
  const setupGeneration = accountSetupGeneration;
  const current = () => ticket === chatTicket && generation === modelTicket &&
    setupGeneration === accountSetupGeneration && briefingRefresh === settings && enabled();
  // A planning review handler can release chatBusy before the read begins.
  void Promise.resolve().then(async () => {
    if (!current() || chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy || microphone?.active) return;
    chatBusy = true;
    updateCompanionControls();
    try {
      const reminderRevision = retireCanvasBriefingReminders();
      const plan = await request({cmd:"local-day-briefing"});
      if (!current()) return;
      if (!readOnlyBriefing(plan)) {
        addNote(failure);
        return;
      }
      const conflicts = briefingScheduleConflicts(plan);
      if (conflicts) {
        const added = settings.conflicts ? [...conflicts].filter(([key])=>!settings.conflicts.has(key)) : [];
        settings.conflicts = conflicts;
        if (added.length) {
          const names = added.slice(0,3).map(([,label])=>label);
          if (added.length>names.length) names.push((added.length-names.length)+" more overlaps in the reviewed plan.");
          addEntry("chat-assistant", "New scheduling "+(added.length===1 ? "conflict" : "conflicts"),
            names.join("\n"), "Overlapping fixed commitments in current reviewed inputs");
        }
      }
      const reviewed = currentReviewedPlanningList(plan);
      if (reviewed) {
        for (const {row} of reviewed.rows.values()) {
          const reminder = row.followup_reminder;
          if (!reminder || row.response_resolution || row.human.role !== "response-awaited" ||
              row.human.applicability !== "applicable" || !["open","blocked"].includes(row.human.state) ||
              !validReviewedDateChoice(reminder.day,reminder.zone)) continue;
          const key = JSON.stringify([row.response_store_epoch,reviewedSourceDigest(row.citation),
            row.citation.grant_generation,reminder.day,reminder.zone]);
          const today = reviewedDeadlineDay("today",reminder.zone);
          if (shownFollowUps.get(row.id) !== key && today && reminder.day <= today) {
            shownFollowUps.set(row.id,key);
            addEntry("chat-assistant", "Follow-up reminder", row.human.title,
              "Due "+reminder.day+" · "+reminder.zone+" · Based on your local review. No inbox check.");
          }
        }
      }
      const suggestion = reviewedNextStep(plan.data);
      const item = addEntry("chat-assistant", "Updated daily briefing",
        dailyBriefing(plan.data, reviewedPlanReply(plan), suggestion),
        reason + " · Current reviewed inputs only");
      if (settings.overnightRequest) appendOvernightCoverage(item);
      appendCanvasBriefingReminders(item, plan.canvas_reminders, reminderRevision);
      appendEvidence(item,plan.data,"Plan inputs & evidence");
      if (suggestion?.review) offerExactPlanningItem(item,suggestion.review,current,ticket);
      offerBriefingDeadlineWindows(item,current);
      offerPlanningReviewQueue(item,current,ticket);
      offerReviewedPlanningInputs(item,current,ticket);
    } catch {
      if (current()) addNote(failure);
    } finally {
      if (ticket===chatTicket && generation===modelTicket) {chatBusy=false;updateCompanionControls();}
    }
  });
}

function pendingChatReviewSteps() {
  const steps = [];
  const add = (text, control = null, label = null) => steps.push({text, control, label});
  if (currentWorkflowDemo()) add("Finish or discard the local workflow demonstration in this chat.");
  const course = pendingProfessorCourse;
  if (course?.ticket === chatTicket && (isCarrierProfessorOrigin(course.smsOrigin) ||
      course.setupGeneration === accountSetupGeneration)) {
    add(course.instructorOnly ?
      "Choose a course for the instructor lookup. Reply with ‘Course:’ and its name or code." :
      "Choose a course for the professor email. Reply with ‘Course:’ and its name or code.");
  }
  const lookup = currentProfessorLookup();
  if (lookup) {
    if (lookup.retryCourse && !lookup.retryCourse.disabled)
      add("Retry the Canvas course lookup for the professor email.", lookup.retryCourse, "Go to Canvas retry");
    for (const [kind, label] of [["course", "Go to course choices"], ["instructor", "Go to instructor choices"],
                                 ["assignment", "Go to assignment choices"]]) {
      const target = lookup[kind]?.find(option => !option.control.disabled)?.control;
      if (target) add("Choose " + (kind === "course" ? "a " : "an ") + kind + " from the current Canvas results.", target, label);
    }
  }
  if (pendingProfessorWording?.ticket === chatTicket)
    add("Review your professor draft. Submit ‘Review my professor draft’ when the wording is ready.");
  if (planningDraft)
    add("Finish the planning review in chat. Review its details before you confirm.");
  if (activeCalendarExclusion?.ticket === chatTicket && activeCalendarExclusion.hasSelection?.())
    add("Review the selected Calendar exclusion before applying it to a proposal.");
  for (const [reader, pending] of pendingGoogleReaderReturns) {
    if (pending.ticket === chatTicket && pending.isOpen())
      add(pending.manualOnly ? "Check " + reader + " status again to continue the requested review." :
        "Check " + reader + " status after you finish signing in through your browser.");
  }
  return steps;
}

function currentPendingReviewControl(control) {
  return pendingReviewPanel.open && control.isConnected && !control.disabled &&
    pendingChatReviewSteps().some(step => step.control === control);
}

function reviewStepRows(steps, interactive = false) {
  return steps.map(step => {
    const row = document.createElement("li");
    row.textContent = step.text;
    if (interactive && step.control) {
      const jump = document.createElement("button");
      jump.type = "button";
      jump.textContent = step.label;
      jump.addEventListener("click", () => {
        if (!currentPendingReviewControl(step.control)) return;
        pendingReviewFocus = {control: step.control, jump};
        step.control.focus();
      });
      row.append(jump);
    }
    return row;
  });
}

let shownPendingReviewSteps = [];

function renderPendingChatReviewPanel() {
  if (!pendingReviewPanel.open) {
    pendingReviewFocus = null;
    shownPendingReviewSteps = [];
    pendingReviewList.replaceChildren();
    pendingReviewStatus.textContent = "";
    return;
  }
  const steps = pendingChatReviewSteps();
  const status = steps.some(step => step.control)
    ? "Press Escape on a choice to return here after using a jump."
    : steps.length ? "These reviews are open in this chat." : "There are no pending reviews in this view.";
  if (pendingReviewStatus.textContent !== status) pendingReviewStatus.textContent = status;
  if (steps.length !== shownPendingReviewSteps.length ||
      steps.some((step, index) => shownPendingReviewSteps[index].text !== step.text ||
        shownPendingReviewSteps[index].control !== step.control)) {
    pendingReviewList.replaceChildren(...reviewStepRows(steps, true));
    shownPendingReviewSteps = steps;
  }
}

function showPendingChatReviews() {
  const steps = pendingChatReviewSteps();
  const item = addEntry("chat-assistant","Pending chat reviews",
    steps.length ? "These reviews are open in this chat." : "There are no pending reviews in this view.",
    "Current chat only");
  if (steps.length) {
    const list = document.createElement("ul");
    list.append(...reviewStepRows(steps));
    item.append(list);
  }
}

function offerPlanningReviewQueue(item, current, ticket) {
  const generation = accountSetupGeneration;
  const currentView = () => generation === accountSetupGeneration && current();
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Open current planning review queue";
  localSourceAction(button, () => readPlanningReviewQueue(currentView,ticket),currentView);
  const coverage=document.createElement("button");
  coverage.type="button";
  coverage.textContent="Check current planning source coverage";
  localSourceAction(coverage,()=>readReviewedPlanningCoverage(currentView,ticket),currentView);
  item.append(button,coverage);
}

async function readReviewedPlanningCoverage(current,ticket,date=null) {
  const generation=modelTicket;
  const setupGeneration = accountSetupGeneration;
  const currentView = () => current() && setupGeneration === accountSetupGeneration;
  chatBusy=true;
  updateCompanionControls();
  try {
    const response=await request(date ? {cmd:"reviewed-plan-on-date",...date} : {cmd:"reviewed-day-plan"});
    if (!currentView()) return;
    const reviewed=currentReviewedPlanningList(response,date);
    if (!reviewed || (date && !standardReviewedDateScope(reviewed.data,date))) {
      addNote("Reviewed planning source coverage is unavailable for this window.");
      return;
    }
    const sources = new Map([["canvas",["Canvas",0]],["gmail",["Gmail",0]],
      ["calendar",["Calendar",0]],["local sources",["Other reviewed local sources",0]]]);
    for (const {source} of reviewed.rows.values()) sources.get(source.kind)[1]++;
    const omitted=reviewed.data.omitted?.length || 0;
    const summary=reviewed.rows.size + (reviewed.rows.size===1 ? " reviewed input" : " reviewed inputs") +
      (omitted ? " · " + omitted + " unavailable or stale" : "") + ".";
    const card=addEntry("chat-assistant","Reviewed planning coverage",summary,
      date ? date.day+" · "+date.zone : "Next 24 hours");
    const list=document.createElement("ul");
    for (const [label,count] of sources.values()) {
      const row=document.createElement("li");
      row.textContent=label+" · "+count;
      list.append(row);
    }
    const scope=document.createElement("p");
    scope.textContent="Counts reflect current reviewed local inputs for this window. They don’t indicate account connection or inbox coverage.";
    card.append(list,scope);
  } catch {
    if (currentView()) addNote("Reviewed planning source coverage could not be checked.");
  } finally {
    if (ticket===chatTicket && generation===modelTicket) {
      chatBusy=false;
      updateCompanionControls();
    }
  }
}

async function readPlanningReviewQueue(current, ticket, date = null, displayedCurrent = current, sourceFilter = null, communications = false) {
  const setupGeneration = accountSetupGeneration;
  const sameSetup = () => setupGeneration === accountSetupGeneration;
  activePlanningReviewQueue = null;
  chatBusy = true;
  updateCompanionControls();
  try {
    const plan = await request(date ? {cmd:"reviewed-plan-on-date",...date} : {cmd:"reviewed-day-plan"});
    if (!current() || !sameSetup()) return;
    if (date) {
      const window = plan?.data?.selected_day;
      const from = Date.parse(window?.start), until = Date.parse(window?.end), midnight = Date.parse(window?.day_start);
      if (window?.day !== date.day || window?.zone !== date.zone || !(midnight <= from && from < until) ||
          until-midnight > 26*3600000 || window.today_remaining !== (from > midnight)) {
        addNote("I couldn’t open the review queue for that date. Choose today or one of the next seven days and check the time zone.");
        return;
      }
    }
    return showPlanningReviewQueue(plan,()=>displayedCurrent() && sameSetup(),ticket,date,sourceFilter,communications);
  } catch {
    if (current() && sameSetup()) addNote("The current planning review queue is unavailable.");
  } finally {
    if (ticket===chatTicket) {chatBusy=false;updateCompanionControls();}
  }
}

function planningReviewSource(row) {
  const citation = row.citation;
  const source = typeof citation.source_id === "string" ? citation.source_id : "";
  const isSelected = prefix => source.startsWith(prefix) && contactUUID(source.slice(prefix.length));
  if (citation.revision === "selected-canvas-assignment-v1" &&
      citation.basis === "canvas-assignment-field-v1" && row.canvas?.kind === "canvas-human-planning-v1" &&
      isSelected("canvas:")) return {kind:"canvas",label:"Canvas assignment snapshot"};
  if (citation.revision === "selected-gmail-message-v1" &&
      citation.basis === "gmail-decoded-part-v1" && isSelected("message:")) return {kind:"gmail",label:"Selected Gmail message"};
  if (citation.revision === "selected-calendar-v1" &&
      citation.offset_basis === "utf8-bytes" && isSelected("calendar:")) {
    return {kind:"calendar",label:row.projection?.kind === "calendar-instance-v1" ?
      "Derived calendar occurrence" : "Selected calendar"};
  }
  return {kind:"local sources",label:"Reviewed local source"};
}

function reviewedPlanningResultRows(data) {
  const rows=new Map();
  for (const row of data.rows || []) {
    if (!contactUUID(row?.id) || rows.has(row.id) || row.standing!=="human-admitted-planning" ||
        !row.human || typeof row.human.title!=="string" || !row.human.title.trim() ||
        utf8Size(row.human.title)===null || utf8Size(row.human.title)>256 || typeof row.human.role!=="string" ||
        reviewedSourceDigest(row.citation)===null) return null;
    rows.set(row.id,{row,source:planningReviewSource(row)});
  }
  return rows;
}

function currentReviewedPlanningList(plan,date) {
  const data=plan?.data;
  const proposal=data?.proposal;
  const empty=localPlanKeys(data,date ? ["coverage","effects","selected_day"] : ["coverage","effects"]) &&
    data.coverage==="no reviewed rows selected";
  if (!validReviewedDayPlan(plan) || !Array.isArray(plan.effects) || plan.effects.length ||
      !Array.isArray(data?.effects) || data.effects.length ||
      (!empty && (data.authority!=="proposal-only" || proposal?.authority!=="proposal-only" ||
        data.truncated===true || !validPlanningGapRows(data)))) return null;
  const rows=reviewedPlanningResultRows(data);
  return rows ? {data,proposal,rows} : null;
}

function reviewedWeekDate(plan,date) {
  const list=currentReviewedPlanningList(plan,date);
  const scope=list && standardReviewedDateScope(list.data,date);
  if (!scope) return null;
  const {data,proposal,rows}=list;
  const fixed=[];
  if (proposal) {
    if (!Array.isArray(proposal.blocks) || proposal.blocks.length>100) return null;
    for (const block of proposal.blocks) {
      if (block.kind==="work") continue;
      const row=rows.get(block.id)?.row;
      const normalized=row?.normalized;
      const start=calendarInstantMicros(block.start), end=calendarInstantMicros(block.end);
      if (block.kind!=="fixed" || !row || !["exam-sitting","fixed-event"].includes(row.human.role) ||
          !normalized?.schedule_eligible || start===null || end===null ||
          calendarInstantMicros(normalized.start)!==start || calendarInstantMicros(normalized.end)!==end ||
          !(start<BigInt(scope.end)*1000n && end>BigInt(scope.start)*1000n && start<end) ||
          fixed.some(item=>item.row.id===row.id)) return null;
      fixed.push({row,start:block.start,end:block.end});
    }
  }
  return {fixed,reviewed:rows.size,omitted:data.omitted?.length ?? 0,
    conflicts:(data.conflicts?.length ?? 0)+(proposal?.hard_conflicts?.length ?? 0),
    remaining:scope.todayRemaining};
}

function reviewedWeekIntent(text) {
  const match = /^(?:show|give me) (?:my )?(reviewed week|weekly briefing)(?:\s+([\s\S]+?))?[.!?]?$/i.exec(text.trim());
  if (!match) return null;
  const suffix=match[2];
  const zone=suffix ? /^in ([A-Za-z0-9_+/-]{1,80})$/i.exec(suffix)?.[1] :
    Intl.DateTimeFormat().resolvedOptions().timeZone;
  const day=zone ? reviewedDeadlineDay("today",zone) : null;
  return {briefing:match[1].toLowerCase()==="weekly briefing",date:day ? {day,zone} : null};
}

async function showReviewedWeek(first, previous=null, briefing=false, smsOrigin=null) {
  const ticket=chatTicket,generation=modelTicket;
  const setupGeneration = accountSetupGeneration;
  const current=()=>ticket===chatTicket && generation===modelTicket &&
    setupGeneration===accountSetupGeneration && (!smsOrigin || smsOrigin.current());
  const start=Date.parse(first.day+"T00:00:00Z");
  const dates=Array.from({length:7},(_,index)=>({
    day:new Date(start+index*86400000).toISOString().slice(0,10),zone:first.zone
  }));
  chatBusy=true;
  updateCompanionControls();
  try {
    const reports=[];
    for (const date of dates) {
      if (!current()) return;
      try {
        const plan=await request({cmd:"reviewed-plan-on-date",...date});
        reports.push(reviewedWeekDate(plan,date));
      } catch {
        reports.push(null);
      }
      if (smsOrigin) {
        if (!current()) return;
        const matched=await matchesCurrentSMSReceipt(smsOrigin.inbound,smsOrigin.body,current);
        if (!current()) return;
        if (!matched) {addNote("The original SMS is no longer available for this weekly briefing.");return;}
      }
    }
    if (!current()) return;
    const format=new Intl.DateTimeFormat(undefined,{timeZone:first.zone,weekday:"short",month:"short",day:"numeric",
      hour:"numeric",minute:"2-digit",timeZoneName:"short"});
    let summary = "Fixed commitments and review counts for each date. A reviewed item can appear on multiple dates. Open a date for a fresh day proposal.";
    if (briefing) {
      const confirmed = reports.filter(Boolean);
      const commitments = [...new Map(confirmed.flatMap(report=>report.fixed)
        .map(item=>[item.row.id,item])).values()].sort((a,b)=>Date.parse(a.start)-Date.parse(b.start));
      const conflictDates = confirmed.filter(report=>report.conflicts>0).length;
      summary = [
        confirmed.length+" of 7 dates confirmed from current reviewed inputs.",
        commitments.length+" fixed "+(commitments.length===1 ? "commitment" : "commitments")+" across confirmed dates.",
        conflictDates+" confirmed "+(conflictDates===1 ? "date has" : "dates have")+" conflicts.",
      ].join(" ");
      if (commitments.length) {
        const next = commitments[0];
        summary += " First fixed commitment: "+next.row.human.title+" · "+format.format(Date.parse(next.start))+".";
      }
    }
    const window=first.day+" to "+dates[6].day+" · "+first.zone;
    const item=addEntry("chat-assistant",briefing ? "Weekly briefing" : "Reviewed week",summary,window);
    if (smsOrigin) {
      trackSMSReceiptEntry(item, smsOrigin);
      if (smsOrigin.reply) attachSMSAnswerReply(item,smsOrigin,ticket,"Weekly briefing · "+window+"\n"+summary,
        {sourceBody:smsOrigin.body});
    } else {
      const sameWeek=()=>current() && reviewedDeadlineDay("today",first.zone)===first.day;
      const refresh=document.createElement("button"), deadlines=document.createElement("button");
      refresh.type=deadlines.type="button";
      refresh.textContent=briefing ? "Refresh this weekly briefing" : "Refresh this reviewed week";
      deadlines.textContent="Review deadlines for these dates";
      localSourceAction(refresh,async()=>{
        if (!sameWeek()) {
          addNote("The local date changed. Ask for a fresh reviewed week.");
          return;
        }
        await showReviewedWeek(first,reports,briefing);
      },current);
      localSourceAction(deadlines,()=>{
        if (!sameWeek()) {
          addNote("The local date changed. Ask for a fresh reviewed week.");
          return;
        }
        return previewReviewedDeadlineDate(first,current,{week:true});
      },current);
      item.append(refresh,deadlines);
    }
    for (const [index,date] of dates.entries()) {
      const section=document.createElement("section");
      const heading=document.createElement("h3");
      const report=reports[index];
      heading.textContent=date.day+(report?.remaining ? " · Rest of today" : "");
      const details=document.createElement("p");
      details.textContent=report ?
        report.reviewed+" reviewed · "+report.omitted+" unavailable · "+report.conflicts+(report.conflicts===1 ? " conflict" : " conflicts") :
        "The reviewed inputs for this date could not be confirmed.";
      section.append(heading,details);
      if (previous) {
        const change=document.createElement("p");
        const before=previous[index];
        if (!report || !before) change.textContent="A date check was unavailable, so changes could not be compared.";
        else {
          const nowIds=new Set(report.fixed.map(item=>item.row.id));
          const priorIds=new Set(before.fixed.map(item=>item.row.id));
          const added=[...nowIds].filter(id=>!priorIds.has(id)).length;
          const absent=[...priorIds].filter(id=>!nowIds.has(id)).length;
          change.textContent=added || absent ? added+" newly shown · "+absent+" no longer shown in this date window" :
            "No change in which fixed commitments are shown for this date.";
        }
        section.append(change);
      }
      if (report?.fixed.length) {
        const list=document.createElement("ul");
        for (const {row,start,end} of report.fixed.slice(0,5)) {
          const line=document.createElement("li");
          line.textContent=row.human.title+" · "+format.format(Date.parse(start))+" to "+format.format(Date.parse(end));
          if (!smsOrigin) offerExactPlanningItem(line,{id:row.id,title:row.human.title,role:row.human.role,citation:row.citation},current,ticket);
          list.append(line);
        }
        section.append(list);
        if (report.fixed.length>5) {
          const more=document.createElement("p");
          more.textContent=(smsOrigin ? "Ask for your reviewed week in chat to see all " : "Open this date to see all ")+report.fixed.length+" fixed commitments.";
          section.append(more);
        }
      }
      if (!smsOrigin) offerPlanFromReviewedDeadlineDate(section,date.day,date.zone,current);
      item.append(section);
    }
  } catch {
    if (current()) addNote("The reviewed week could not be confirmed.");
  } finally {
    if (ticket===chatTicket && generation===modelTicket) {
      chatBusy=false;
      updateCompanionControls();
    }
  }
}

async function startReviewedPlanningTitleSearch(text) {
  chatText.value="";
  activeReviewedPlanningSearch=null;
  const match=/^(?:please )?find reviewed planning titles containing (?:"([^"]+)"|“([^”]+)”)(?: on (\d{4}-\d{2}-\d{2}|today|tomorrow) in ([A-Za-z0-9_+/-]{1,80}))?[.!?]?$/i.exec(text.trim());
  const phrase=(match?.[1] ?? match?.[2] ?? "").trim();
  const bytes=utf8Size(phrase);
  const zone=match?.[4], day=zone ? reviewedDeadlineDay(match[3].toLowerCase(),zone) : null;
  if (!bytes || bytes>120 || /[\p{Cc}\p{Cf}\u2028\u2029]/u.test(phrase) ||
      (zone && (!day || !validReviewedDateChoice(day,zone)))) {
    addNote('Use ‘Find reviewed planning titles containing "Exam"’. For one date, add ‘on’ with an exact date and named time zone.');
    return;
  }
  const date=zone ? {day,zone} : null;
  const ticket=chatTicket,generation=modelTicket;
  const setupGeneration = accountSetupGeneration;
  const state = {items:[],ticket,current:()=>activeReviewedPlanningSearch===state &&
    ticket===chatTicket && generation===modelTicket && setupGeneration===accountSetupGeneration};
  activeReviewedPlanningSearch=state;
  chatBusy=true;updateCompanionControls();
  addEntry("chat-user","You",text,"");
  try {
    const plan=await request(date ? {cmd:"reviewed-plan-on-date",...date} : {cmd:"reviewed-day-plan"});
    if (!state.current()) return;
    const list=currentReviewedPlanningList(plan,date);
    if (!list || (date && !standardReviewedDateScope(list.data,date))) {
      addNote("Reviewed planning titles were unavailable for this window. Try another date or inspect your current reviewed inputs.");
      return;
    }
    const search=phrase.normalize("NFC").toLowerCase();
    const matches=[...list.rows.values()].filter(({row})=>row.human.title.normalize("NFC").toLowerCase().includes(search));
    const conflicting=new Set(list.data.conflicts?.flatMap(item=>item.ids) ?? []);
    const overlap=new Set(list.proposal?.hard_conflicts?.flat() ?? []);
    const omitted=list.data.omitted?.length || 0;
    const summary=matches.length===1 ? "1 title matches." : matches.length ? matches.length+" titles match." : "No reviewed planning titles match.";
    const item=addEntry("chat-assistant","Reviewed planning title search",
      summary+(omitted ? " "+omitted+" reviewed "+(omitted===1 ? "input is" : "inputs are")+" unavailable or stale in this window." : ""),
      date ? day+" · "+zone : "Next 24 hours");
    const scope=document.createElement("p");
    scope.textContent="Searches titles in this window’s reviewed local planning inputs. It doesn’t search connected accounts, message bodies, or all saved material.";
    item.append(scope);
    if (!matches.length) return;
    const hint=document.createElement("p"), ordered=document.createElement("ol");
    hint.textContent="Choose a match below or submit ‘Inspect planning match’ followed by its number.";
    for (const {row,source} of matches.slice(0,12)) {
      const line=document.createElement("li");
      line.textContent=row.human.title+" · "+source.label+
        (conflicting.has(row.id) ? " · Related source claims need review" : "")+
        (overlap.has(row.id) ? " · Overlapping fixed commitment" : "");
      const exact={id:row.id,title:row.human.title,role:row.human.role,citation:{...row.citation}};
      state.items.push(exact);
      offerExactPlanningItem(line,exact,state.current,ticket);
      ordered.append(line);
    }
    item.append(hint,ordered);
    if (matches.length>12) {
      const more=document.createElement("p");
      more.textContent="Showing the first 12 matches. Narrow the phrase to see a smaller set.";
      item.append(more);
    }
  } catch {
    if (state.current()) addNote("Reviewed planning titles could not be read.");
  } finally {
    if (ticket===chatTicket && generation===modelTicket) {chatBusy=false;updateCompanionControls();}
  }
}

function showPlanningReviewQueue(plan, current, ticket, date, sourceFilter, communications) {
  const list=currentReviewedPlanningList(plan,date);
  if (!list) {
    addNote("The current planning review queue is unavailable.");
    return;
  }
  const {data,proposal}=list;
  const rows=sourceFilter ? new Map([...list.rows].filter(([,entry])=>entry.source.kind===sourceFilter)) : list.rows;
  if (communications) {
    for (const [id,{row}] of rows) {
      if (!["reply-needed","action-request","response-awaited"].includes(row.human.role) ||
          !["open","blocked"].includes(row.human.state) || row.response_resolution) rows.delete(id);
    }
  }
  const issues = new Map();
  const mark = (id, reason) => {
    if (!rows.has(id)) return;
    if (!issues.has(id)) issues.set(id,new Set());
    issues.get(id).add(reason);
  };
  if (communications) {
    for (const [id,{row}] of rows) {
      const labels={"reply-needed":"Reply marked as needed","action-request":"Action marked as requested",
        "response-awaited":"Marked as awaiting a response"};
      mark(id,labels[row.human.role]);
      if (row.human.state==="blocked") mark(id,"Marked as blocked");
    }
  }
  if (proposal) {
    for (const ids of proposal.hard_conflicts)
      if (Array.isArray(ids)) for (const id of ids) mark(id,"Overlapping fixed commitment");
    for (const conflict of data.conflicts)
      if (Array.isArray(conflict?.ids)) for (const id of conflict.ids) mark(id,"Related source claims need review");
    for (const id of data.ineligible) {
      if (rows.get(id)?.row.human.role!=="response-awaited") mark(id,"Missing planning details");
    }
    for (const unmet of proposal.unmet) {
      if (Number.isInteger(unmet?.remaining_minutes) && unmet.remaining_minutes > 0)
        mark(unmet.id,unmet.remaining_minutes + " minutes of work unplaced");
      else mark(unmet?.id,"Work not placed in this proposal");
    }
  }
  const unavailable = data.omitted?.length || 0;
  const summary = communications ? (issues.size ? issues.size + (issues.size===1 ?
    " reviewed reply or request." : " reviewed replies and requests.") :
    "No current reviewed replies or requests match this window.") :
    issues.size ? issues.size + (issues.size === 1 ? " item needs review." : " items need review.") :
    sourceFilter ? "No current planning items match this source filter." : "No current planning items need review in this window.";
  const sourceNames = {canvas:"Canvas",gmail:"Gmail",calendar:"Calendar","local sources":"Other local sources"};
  const filterLabel = sourceFilter ? " · Source filter: " + sourceNames[sourceFilter] : "";
  const unavailableNote = unavailable ? " " + unavailable + (unavailable === 1 ?
    " reviewed input is unavailable or stale" : " reviewed inputs are unavailable or stale") +
    (sourceFilter ? " across all sources." : ".") : "";
  const title = communications ? "Reviewed replies and requests" : "Planning review queue";
  const item = addEntry("chat-assistant",date ? title + " · " + date.day : title,
    summary + unavailableNote,
    "Current reviewed inputs only · " + (date ? date.zone + (data.selected_day.today_remaining ? " · Rest of today" : "") : "Next 24 hours") + filterLabel);
  if (communications) {
    const scope = document.createElement("p");
    scope.textContent = "This view uses the roles and status you reviewed in local planning. It does not check inbox activity or delivery.";
    item.append(scope);
  }
  if (issues.size) {
    const state = {items:[],ticket,current:()=>activePlanningReviewQueue===state && current()};
    activePlanningReviewQueue = state;
    const instructions = document.createElement("p");
    instructions.textContent = "Choose an item below, or submit ‘Inspect planning review item’ followed by its number.";
    item.append(instructions);
    const list = document.createElement("ol");
    for (const [id,reasons] of [...issues].slice(0,12)) {
      const {row,source} = rows.get(id);
      const line = document.createElement("li");
      line.textContent = row.human.title + " · " + source.label + " · " + [...reasons].join(" · ");
      const expected = {id,title:row.human.title,role:row.human.role,citation:{...row.citation}};
      state.items.push(expected);
      offerExactPlanningItem(line,expected,state.current,ticket);
      list.append(line);
    }
    item.append(list);
    if (issues.size > 12) {
      const more = document.createElement("p");
      more.textContent = "Showing 12 items. Inspect reviewed planning inputs to see more.";
      item.append(more);
    }
  }
  offerReviewedPlanningInputs(item,current,ticket);
  offerReviewedDatePicker(item,current,{
    label:"Open review queue for a date",
    initialDate:date,
    preview:(selected,active) => readPlanningReviewQueue(active,ticket,selected,current,sourceFilter,communications),
  });
  const reviews = document.createElement("button");
  reviews.type = "button";
  reviews.textContent = "Show pending chat reviews";
  localSourceAction(reviews,showPendingChatReviews,current);
  item.append(reviews);
  return true;
}

function reviewedPlanningGaps(data, emptyReply) {
  if (!data?.proposal) return emptyReply;
  const attention = planningAttention(data);
  const omitted = data.omitted.length;
  if (omitted) attention.push(omitted === 1 ? "1 reviewed input was unavailable or stale." :
    omitted + " reviewed inputs were unavailable or stale.");
  return attention.length ? attention.join("\n\n") :
    "The next 24-hour proposal has no gaps among the current reviewed inputs.";
}

function reviewedNextStep(data,{fixedOnly=false}={}) {
  const proposal = data?.proposal;
  if (data?.authority !== "proposal-only" || proposal?.authority !== "proposal-only" ||
      !Array.isArray(data.effects) || data.effects.length ||
      ![data.rows,data.omitted,data.ineligible,data.conflicts,proposal.blocks,proposal.unmet,proposal.hard_conflicts]
        .every(Array.isArray)) return null;
  const window = data.planning_window || data.selected_day;
  const from = calendarInstantMicros(window?.start), until = calendarInstantMicros(window?.end);
  if (from === null || until === null || from >= until) return null;
  const reviewed = new Map(data.rows.map(row => [row?.id,row]));
  const eligible = [];
  for (const block of proposal.blocks) {
    const first = calendarInstantMicros(block?.start), last = calendarInstantMicros(block?.end);
    const row = reviewed.get(block?.id);
    const title = row?.human?.title;
    if (first === null || last === null || first >= last || typeof title !== "string" || title !== block.title ||
        (block.kind !== "fixed" && (block.kind !== "work" || first < from || last > until))) return null;
    if (last <= from || first >= until) continue;
    if (fixedOnly && block.kind==="fixed" && (!contactUUID(row.id) ||
        row.standing!=="human-admitted-planning" || !["exam-sitting","fixed-event"].includes(row.human.role) ||
        row.normalized?.role!==row.human.role || row.normalized.schedule_eligible!==true ||
        calendarInstantMicros(row.normalized.start)!==first || calendarInstantMicros(row.normalized.end)!==last ||
        reviewedSourceDigest(row.citation)===null)) return null;
    if (!fixedOnly || block.kind==="fixed") eligible.push({block,first});
  }
  const fixed = new Set(eligible.filter(row => row.block.kind === "fixed").map(row => row.block.id));
  if (proposal.hard_conflicts.some(pair => Array.isArray(pair) && pair.length === 2 && pair.every(id => fixed.has(id))))
    return {text:"Next: review the fixed commitments that overlap before relying on this proposal."};
  if (data.conflicts.length)
    return {text:"Next: review the related source claims. VANCE has not chosen between them."};
  if (data.omitted.length)
    return {text:"Next: inspect the unavailable or stale reviewed inputs before relying on the proposed times."};
  eligible.sort((a,b) => a.first === b.first ? 0 : a.first < b.first ? -1 : 1);
  if (!eligible.length) {
    if (fixedOnly) return {text:"No reviewed fixed commitment was placed in the next 24 hours."+
      (data.ineligible.length ? " Some reviewed items still need details." : "")};
    return {text:data.ineligible.length || proposal.unmet.length ?
      "Next: review the planning gaps. There is no proposed time block yet." :
      "No next step was placed in this window from the current reviewed inputs."};
  }
  const {block,first} = eligible[0];
  const time = calendarTimeLabel(block.start,data.selected_day?.zone);
  const when = first < from ? "listed from " : "from ";
  const step = block.kind === "fixed" ? (fixedOnly ? (first < from ?
    "Already underway according to the reviewed times: " : "Next reviewed fixed commitment: ") :
    "Next fixed commitment in this proposal: ") : "Next proposed work: ";
  const gaps = data.ineligible.length || proposal.unmet.length ?
    " Some reviewed items still need details or have unplaced work." : "";
  const row = reviewed.get(block.id), citation = row.citation;
  const review = contactUUID(row.id) && citation ? {
    id:row.id, title:row.human.title, role:row.human.role, citation:{...citation}
  } : null;
  const ending=fixedOnly ? " to "+calendarTimeLabel(block.end,data.selected_day?.zone) : "";
  return {text:step + block.title + " · " + when + time + ending + "." + gaps,review,
    ...(fixedOnly ? {fixed:{first,title:block.title}} : {})};
}

function showWorkBeforeCommitment(data,suggestion,current,ticket) {
  const scope="Current reviewed inputs only · Proposal";
  const title="Work before your next reviewed fixed commitment";
  if (!suggestion?.fixed || !suggestion.review) {
    const item=addEntry("chat-assistant",title,suggestion?.text ||
      "I couldn’t confirm a fixed commitment to use as the cutoff.",scope);
    offerReviewedPlanningInputs(item,current,ticket);
    return;
  }
  const window=data.planning_window || data.selected_day;
  const start=calendarInstantMicros(window.start), cutoff=suggestion.fixed.first;
  const rows=new Map(data.rows.map(row=>[row.id,row]));
  const work=[];
  for (const block of data.proposal.blocks) {
    if (block.kind!=="work") continue;
    const first=calendarInstantMicros(block.start), last=calendarInstantMicros(block.end);
    if (first<start || last>cutoff) continue;
    const row=rows.get(block.id);
    if (!contactUUID(row?.id) || row.standing!=="human-admitted-planning" ||
        row.normalized?.schedule_eligible!==true || reviewedSourceDigest(row.citation)===null) {
      addNote("I couldn’t confirm the reviewed work before this commitment.");
      return;
    }
    work.push({block,row});
  }
  const details=cutoff<=start ? "The fixed commitment has already started or starts now." :
    work.length ? "These reviewed work blocks end before the commitment." :
      "No proposed work block fits before this commitment in the current proposal.";
  const item=addEntry("chat-assistant",title,suggestion.text+" "+details,scope);
  offerExactPlanningItem(item,suggestion.review,current,ticket);
  const list=document.createElement("ul");
  for (const {block,row} of work.slice(0,8)) {
    const line=document.createElement("li");
    line.textContent=block.title+" · "+calendarTimeLabel(block.start,window.zone)+" to "+calendarTimeLabel(block.end,window.zone);
    offerExactPlanningItem(line,{id:row.id,title:row.human.title,role:row.human.role,citation:row.citation},current,ticket);
    list.append(line);
  }
  if (work.length) item.append(list);
  if (work.length>8) {
    const more=document.createElement("p");
    more.textContent=(work.length-8)+" more proposed blocks before the commitment. Open the full plan to see them.";
    item.append(more);
  }
  offerReviewedPlanningInputs(item,current,ticket);
}

function dailyBriefingIntent(text) {
  return ["show my daily briefing", "give me my morning briefing", "show my operations center"].includes(text.trim().toLowerCase().replace(/[.!?]+$/, ""));
}

let canvasBriefingReminderSection = null;
let canvasBriefingReminderRevision = 0;

function retireCanvasBriefingReminders() {
  canvasBriefingReminderSection?.remove();
  canvasBriefingReminderSection = null;
  return ++canvasBriefingReminderRevision;
}

window.addEventListener("imperium-canvas-connection-changed", event => {
  retireCanvasBriefingReminders();
  if (event?.detail?.initial === true) return;
  canvasConnectionRevision++;
  retireCanvasAssignmentPlanning();
  assignmentProfessorDraft?.retire();
  assignmentProfessorDraft = null;
  pendingProfessorWording?.retireOnCanvasChange?.();
  pendingProfessorLookup?.retireOnCanvasChange?.();
});

function appendCanvasBriefingReminders(item, reminders, revision) {
  if (revision !== canvasBriefingReminderRevision || !Array.isArray(reminders) || !reminders.length || reminders.length > 100 ||
      !reminders.every(row => row && typeof row.title === "string" && row.title.length &&
        validReviewedDateChoice(row.day, row.zone))) return;
  const section = document.createElement("details");
  section.open = true;
  const summary = document.createElement("summary");
  summary.textContent = "Canvas reminders due (" + reminders.length + ")";
  const list = document.createElement("ul");
  for (const {title, day, zone} of reminders) {
    const row = document.createElement("li");
    row.textContent = title + " · " + day + " · " + zone;
    list.append(row);
  }
  section.append(summary, list);
  item.append(section);
  canvasBriefingReminderSection = section;
}

function renderDailyBriefing(plan, reply, suggestion, smsOrigin = null, reminderRevision = null) {
  const summary = dailyBriefing(plan.data, reply, suggestion);
  const item = addEntry("chat-assistant", "Daily briefing", summary, "Current reviewed planning inputs only");
  appendEvidence(item, plan.data, "Plan inputs & evidence");
  if (!smsOrigin) appendCanvasBriefingReminders(item, plan.canvas_reminders, reminderRevision);
  if (smsOrigin) {
    trackSMSReceiptEntry(item, smsOrigin);
    if (smsOrigin.reply) attachSMSAnswerReply(item, smsOrigin, chatTicket, summary, {sourceBody:smsOrigin.body});
  }
  return item;
}

async function previewSMSBriefing(current, origin) {
  const ticket = chatTicket;
  chatBusy = true;
  updateCompanionControls();
  try {
    const plan = await request({cmd:"reviewed-day-briefing"});
    if (!current()) return;
    if (!validReviewedDayPlan(plan) || !Array.isArray(plan.effects) || plan.effects.length ||
        !Array.isArray(plan.data?.effects) || plan.data.effects.length) {
      addNote("A current local briefing could not be confirmed.");
      return;
    }
    const matched = await matchesCurrentSMSReceipt(origin.inbound, origin.body, current);
    if (!current()) return;
    if (!matched) {
      addNote("The original SMS is no longer available for this briefing.");
      return;
    }
    renderDailyBriefing(plan, reviewedPlanReply(plan), reviewedNextStep(plan.data), origin);
  } catch {
    if (current()) addNote("The local briefing was unavailable.");
  } finally {
    if (ticket === chatTicket) {
      chatBusy = false;
      updateCompanionControls();
    }
  }
}

function dailyBriefing(data, reply, suggestion = reviewedNextStep(data)) {
  const proposal = data?.proposal;
  if (!proposal || ![data.rows,data.omitted,data.ineligible,data.conflicts,
      proposal.blocks,proposal.unmet,proposal.hard_conflicts].every(Array.isArray)) return reply;
  const {rows, omitted} = data;
  const counts = [
    rows.length + " reviewed items",
    proposal.blocks.filter(block => block.kind === "work").length + " proposed work blocks",
    omitted.length + " unavailable or stale inputs",
  ];
  return [counts.join(" · "), suggestion?.text, ...planningAttention(data), reply].filter(Boolean).join("\n\n");
}

function appendEvidence(item, value, label) {
  const details = document.createElement("details");
  const summary = document.createElement("summary"); summary.textContent = label;
  const pre = document.createElement("pre"); pre.textContent = JSON.stringify(value, null, 2);
  details.append(summary, pre); item.append(details);
}
function paintAttachment() {
  document.querySelector("#attachment-current").hidden = !activeAttachment;
  document.querySelector("#attachment-forget").textContent = activeAttachment && activeAttachment.kind === "canvas" ? "Forget saved assignment" : activeAttachment && activeAttachment.kind === "message" ? "Forget saved message" : activeAttachment && activeAttachment.kind === "calendar" ? "Forget saved calendar" : "Forget saved text";
  document.querySelector("#attachment-label").textContent = activeAttachment ? (activeAttachment.kind === "canvas" ? "Reading Canvas snapshot " : activeAttachment.kind === "message" ? "Reading email snapshot " : activeAttachment.kind === "calendar" ? "Reviewing calendar " : "Answering from ") + activeAttachment.filename : "";
}
function clearAttachmentView(detach) {
  clearCourseFlow();
  clearContactView();
  tutorContext = null;
  discardPlanningReview();
  attachmentTicket++; attachmentBusy = false; pendingAttachment = null;
  attachmentFile.value = ""; calendarFile.value = ""; messageFile.value = ""; canvasFile.value = "";
  document.querySelector("#attachment-review").hidden = true;
  document.querySelector("#attachment-status").textContent = "";
  if (detach) activeAttachment = null;
  paintAttachment(); updateCompanionControls();
}
async function chooseAttachment(kind = "text") {
  const input = kind === "canvas-courses" ? canvasCoursesFile : kind === "canvas" ? canvasFile : kind === "message" ? messageFile : kind === "calendar" ? calendarFile : attachmentFile;
  clearCourseFlow();
  const ticket = ++attachmentTicket;
  pendingAttachment = null;
  document.querySelector("#attachment-review").hidden = true;
  const files = input.files;
  if (!files || files.length !== 1) return;
  const file = files[0];
  attachmentBusy = true; updateCompanionControls();
  try {
    if (!Number.isInteger(file.size) || file.size < 1 || file.size > 16384) throw new Error("file-bound");
    const bytes = new Uint8Array(await file.arrayBuffer());
    if (ticket !== attachmentTicket) return;
    const decoded = (kind === "canvas" || kind === "canvas-courses" ? window.ImperiumSelectedCanvas : kind === "message" ? window.ImperiumSelectedMessage : kind === "calendar" ? window.ImperiumSelectedCalendar : window.ImperiumSelectedText).decode(file.name, bytes);
    if (ticket !== attachmentTicket) return;
    pendingAttachment = {...decoded,kind};
    if(kind==="canvas-courses") {
      document.querySelector("#attachment-confirm").textContent="Use this course list locally";
      document.querySelector("#attachment-disclosure").textContent="Store this explicitly selected course-list JSON on this Mac? Use one supplied JSON array of at most 128 courses; for larger exports select a specific supplied page. Supplied claims only: no school connection, enrollment or current-term verification, AI ingestion, account action or sending. Forget excludes retrieval and retains stored bytes.";
      document.querySelector("#attachment-review").hidden=false;
      document.querySelector("#attachment-status").textContent="Selected file awaits acknowledgement; nothing stored.";
      return;
    }
    document.querySelector("#attachment-confirm").textContent = kind === "canvas" ? "Use this assignment locally" : kind === "message" ? "Use this message locally" : kind === "calendar" ? "Use this calendar locally" : "Use this text locally";
    document.querySelector("#attachment-disclosure").textContent = "Use " + decoded.basename + " locally? " + (kind === "canvas" ? "This stores one supplied Canvas Assignment JSON snapshot on this Mac and previews metadata without AI. HTML, URLs, grades, student lists and submission details are not interpreted by this preview. No school login, course sync or work submission. " : kind === "message" ? "This stores one supplied Gmail Message JSON snapshot on this Mac. Importing does not run AI. When you ask a question, request obligation analysis or check for an exam sitting, local AI can read its decoded plain text on this Mac. No Gmail login, inbox retrieval or email sending. " : kind === "calendar" ? "This stores this selected calendar snapshot and parses a bounded nonrecurring UTC/date subset without a model. No calendar sync or account connection. " : "This stores only the selected text in VANCE on this Mac and permits local AI to read it when you ask. ") + "No folder access, cloud upload or background file watch. Forget excludes retrieval; it does not purge stored bytes.";
    document.querySelector("#attachment-review").hidden = false;
    document.querySelector("#attachment-status").textContent = "Ready for your file-specific acknowledgement. Nothing has been stored yet.";
  } catch (_) {
    if (ticket === attachmentTicket) document.querySelector("#attachment-status").textContent = (kind === "canvas" ? "Assignment not selected: use a supported UTF-8 Canvas Assignment resource .json within 16 KiB. No school account is connected." : kind === "message" ? "Message not selected: use a valid UTF-8 Gmail Message resource .json within 16 KiB. No account is connected." : kind === "calendar" ? "Calendar not selected: use a valid UTF-8 .ics snapshot within 16 KiB. Unsupported calendar components will be reported; no account is connected." : "Text not selected: use a nonblank, valid UTF-8 .txt or .md within the supported small-text size limit (up to 16 KiB). Nothing was uploaded.");
  } finally {
    if (ticket === attachmentTicket) { attachmentBusy = false; input.value = ""; updateCompanionControls(); }
  }
}
async function confirmAttachment() {
  if (!pendingAttachment || attachmentBusy) return;
  const payload = pendingAttachment;
  const ticket = ++attachmentTicket;
  attachmentBusy = true; updateCompanionControls();
  document.querySelector("#attachment-review").hidden = true;
  document.querySelector("#attachment-status").textContent = "Storing the acknowledged text locally…";
  try {
    const courseKind=["canvas-courses","canvas-roster"].includes(payload.kind);
    const canvas = payload.kind === "canvas", calendar = payload.kind === "calendar", message = payload.kind === "message";
    const prepared = await request({cmd:courseKind ? payload.kind+"-prepare" : canvas ? "canvas-prepare" : message ? "message-prepare" : calendar ? "calendar-prepare" : "attachment-prepare", basename:payload.basename});
    if (ticket !== attachmentTicket) return;
    if (prepared.status !== "attachment-prepared" || typeof prepared.id !== "string" || prepared.filename !== payload.basename) throw new Error("prepare");
    const saved = await request({id:prepared.id, basename:payload.basename, chunks:payload.chunks,
      human_selected:true, acknowledged:true}, courseKind ? "/api/selected-"+payload.kind : canvas ? "/api/selected-canvas" : message ? "/api/selected-message" : calendar ? "/api/selected-calendar" : "/api/selected-text");
    if (ticket !== attachmentTicket) return;
    if(courseKind && saved.status==="rejected" && ["canvas-roster-string","canvas-roster-required-field","canvas-courses-resource-shape"].includes(saved.reason)) {
      const guide={"canvas-roster-string":"This roster is missing or has unsupported required course/user fields, including names. Select complete course-detail, teacher-enrollment and teacher-user JSON resources.","canvas-roster-required-field":"This roster is missing required course or user identifiers. Select complete matching resources.","canvas-courses-resource-shape":"Select one supplied JSON course-list array with at most 128 courses. For larger exports select a specific supplied page."};
      const detail=Object.hasOwn(guide,saved.reason) ? guide[saved.reason] : "The supplied resources were refused. Check the matching course ID, required fields, JSON format and 16 KiB limit.";
      document.querySelector("#attachment-status").textContent=detail+" No source was stored by this refused request. Nothing was sent to a school or email account.";
      return;
    }
    if (saved.status !== "attachment-stored" || saved.eligible !== true) throw new Error("receipt");
    if(courseKind && (prepared.kind!==payload.kind || saved.kind!==payload.kind || saved.id!==prepared.id || saved.filename!==payload.basename))throw new Error("canvas-receipt");
    pendingAttachment = null;
    selectAttachment(saved, true, payload.kind==="canvas-roster");
    if(courseKind) {
      document.querySelector("#attachment-status").textContent=payload.kind==="canvas-courses" ? "Course list saved locally. Say ‘show courses’, then explicitly choose a course." : "Supplied roster saved locally. Say ‘show instructors’. No professor or account is verified.";
      addNote(document.querySelector("#attachment-status").textContent);return;
    }
    document.querySelector("#attachment-status").textContent = canvas ? "Assignment snapshot saved locally. Ask ‘show this assignment’ to inspect metadata. Type ‘show saved assignments’ to select a previous snapshot. No school account is connected." : message ? "Message snapshot saved locally. Ask ‘show this message’ to read it, ‘find obligations in this email’ for analysis, or ask a question about its details for a source passage. Local AI can choose the wrong passage. No inbox is connected." : calendar ? "Calendar saved locally. Ask ‘show upcoming calendar occurrences’ for the next seven days, or ‘show calendar events’ for event review." : "Selected text stored locally. Ask a question, or detach to use the general assistant. Type ‘show saved texts’ to inspect saved sources.";
    const item = addEntry("chat-note", canvas ? "Selected assignment" : message ? "Selected message" : calendar ? "Selected calendar" : "Selected text", saved.filename + (canvas ? " is available for metadata preview. Embedded instructions have no action authority." : " is available for this chat. Original quotes remain inspectable; embedded instructions have no action authority."), "Local supplied file only · No folder or account access");
    appendEvidence(item,saved,"Stored source & scope");
  } catch (_) {
    if (ticket === attachmentTicket) document.querySelector("#attachment-status").textContent = "No usable receipt was received. A file may already have committed; type ‘show saved files’ to inspect before trying again. No automatic retry was made.";
  } finally {
    if (ticket === attachmentTicket) { attachmentBusy = false; updateCompanionControls(); }
  }
}
function selectAttachment(row, fromCommit = false, preserveCourse = false) {
  clearBrowserSelectionView();
  if (attachmentBusy && !fromCommit) return;
  if (!row || row.eligible !== true || typeof row.id !== "string" || typeof row.filename !== "string") return;
  discardPlanningReview();
  if(!preserveCourse || row.kind!=="canvas-roster")clearCourseFlow();
  tutorContext = null;clearContactView();
  chatTicket++; chatBusy = false;
  activeAttachment = {id:row.id,filename:row.filename,kind:row.kind || "text",source_id:row.source_id,sha256:row.sha256};
  paintAttachment(); updateCompanionControls();
}
async function forgetAttachment(row) {
  clearCourseFlow();
  clearContactView();
  tutorContext = null;
  if (!row || typeof row.id !== "string") return;
  const ticket = ++attachmentTicket;
  const conversation = ++chatTicket;
  attachmentBusy = true; chatBusy = false; updateCompanionControls();
  try {
    const forgotten = await request({cmd:["canvas-courses","canvas-roster"].includes(row.kind) ? row.kind+"-forget" : row.kind === "canvas" ? "canvas-forget" : row.kind === "message" ? "message-forget" : row.kind === "calendar" ? "calendar-forget" : "attachment-forget", id:row.id});
    if (ticket !== attachmentTicket || conversation !== chatTicket) return;
    if (forgotten.status !== "attachment-forgotten") throw new Error("forget");
    if (activeAttachment && activeAttachment.id === row.id) activeAttachment = null;
    discardPlanningReview();
    clearTranscript(); paintAttachment();
    addNote("Selected file excluded from retrieval. This page's conversation was cleared; stored bytes were not purged.");
  } catch (_) {
    if (ticket === attachmentTicket && conversation === chatTicket) addNote("Forgetting could not be confirmed. Inspect saved texts before relying on exclusion.");
  } finally {
    if (ticket === attachmentTicket && conversation === chatTicket) { attachmentBusy = false; updateCompanionControls(); }
  }
}
let removeSavedBrowserPreview = null;
let activeSavedBrowserList = null;

async function showSavedBrowserSources(host = null) {
  activeSavedBrowserList?.retire();
  removeSavedBrowserPreview?.();
  const ticket = ++chatTicket, generation = accountSetupGeneration;
  const sameView = () => ticket === chatTicket && generation === accountSetupGeneration;
  chatBusy = true;
  updateCompanionControls();
  try {
    const result = await request({cmd:"browser-selection-saved"});
    if (!sameView()) return;
    if (result?.status !== "saved-browser-sources-v1" || !Array.isArray(result.items) ||
        result.items.length > 25 || typeof result.truncated !== "boolean" ||
        !Number.isInteger(result.omitted) || result.omitted < 0 ||
        !Number.isInteger(result.excluded) || result.excluded < 0 ||
        result.items.length + result.omitted + result.excluded > 25 ||
        new Set(result.items.map(row => row?.id)).size !== result.items.length ||
        result.items.some(row => !row || !/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(row.id || "") ||
          row.source_id !== "selected:" + row.id || !/^[0-9a-f]{64}$/.test(row.sha256 || "") ||
          row.kind !== "text" || row.eligible !== true || !browserSelectionURL(row.url))) {
      addNote("Saved browser selections could not be checked.");
      return;
    }
    const visible = host ? result.items.filter(row=>new URL(row.url).hostname===host) : result.items;
    const item = addEntry("chat-assistant", "Saved browser selections",
      visible.length ? "Preview a selection or choose it for chat. You can type ‘Preview saved browser selection’ followed by its number." :
        host ? "No saved browser selections match this host." : "No saved browser selections are available in this view.",
      (host ? "Exact host · " + host + " · " : "") + "Selections previously saved on this Mac. Source addresses are browser claims.");
    const list = {ticket,previews:[]};
    activeSavedBrowserList = list;
    const controls = [];
    let displayed = null;
    const closePreview = () => {
      displayed?.remove();
      displayed = null;
      if (removeSavedBrowserPreview === closePreview) removeSavedBrowserPreview = null;
    };
    const stop = () => {
      closePreview();
      if (activeSavedBrowserList===list) activeSavedBrowserList=null;
      controls.forEach(button => { button.disabled = true; });
    };
    list.retire = stop;
    const matchesSource = (source, row) => source?.id === row.id && source?.source_id === row.source_id &&
      source?.sha256 === row.sha256 && source?.url === row.url && source?.kind === "text" && source?.eligible === true;
    for (const [index,row] of visible.entries()) {
      const line = document.createElement("div");
      line.className = "attachment-saved";
      const label = document.createElement("span");
      label.textContent = (index+1) + ". " + row.url;
      const use = document.createElement("button");
      use.type = "button";
      use.textContent = "Use in chat";
      use.addEventListener("click", async () => {
        if (!sameView() || chatBusy || attachmentBusy || use.disabled) return;
        stop();
        chatBusy = true;
        updateCompanionControls();
        try {
          const confirmed = await request({cmd:"browser-selection-saved-current",id:row.id,sha256:row.sha256});
          if (!sameView()) return;
          if (confirmed?.status !== "saved-browser-source-current-v1" || !matchesSource(confirmed.item, row)) {
            addNote("This saved selection changed or is no longer available. Show saved browser selections again.");
            return;
          }
          selectAttachment({...row,filename:"browser-selection.txt"});
        } catch {
          if (sameView()) addNote("The selected browser source could not be confirmed.");
        } finally {
          if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
        }
      });
      const preview = document.createElement("button");
      preview.type = "button";
      preview.textContent = "Preview saved text";
      const openPreview = async () => {
        if (activeSavedBrowserList!==list || !sameView() || chatBusy || attachmentBusy || preview.disabled) return;
        closePreview();
        chatBusy = true;
        updateCompanionControls();
        try {
          const reviewed = await request({cmd:"browser-selection-saved-preview",id:row.id,sha256:row.sha256});
          if (!sameView()) return;
          if (reviewed?.status !== "saved-browser-source-preview-v1" || !matchesSource(reviewed.item, row) ||
              typeof reviewed.text !== "string" || !reviewed.text.trim() || utf8Size(reviewed.text) > 8192) {
            addNote("This saved selection changed or is no longer available.");
            return;
          }
          const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(reviewed.text));
          if (!sameView()) return;
          const sha256 = Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2,"0")).join("");
          if (sha256 !== row.sha256) {
            addNote("The saved text did not match this selection.");
            return;
          }
          const panel = document.createElement("div");
          panel.className = "saved-browser-text";
          const quote = document.createElement("pre");
          quote.setAttribute("tabindex", "0");
          quote.setAttribute("aria-label", "Saved text from " + row.url);
          quote.textContent = reviewed.text;
          const close = document.createElement("button");
          close.type = "button";
          close.textContent = "Close preview";
          close.addEventListener("click", () => { if (displayed === panel) closePreview(); });
          panel.append(quote,close);
          displayed = panel;
          removeSavedBrowserPreview = closePreview;
          line.append(panel);
        } catch {
          if (sameView()) addNote("The saved text preview was unavailable.");
        } finally {
          if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
        }
      };
      preview.addEventListener("click",openPreview);
      list.previews.push(openPreview);
      line.append(label, preview, use);
      controls.push(preview,use);
      const forget = document.createElement("button");
      forget.type = "button";
      forget.textContent = "Forget this selection";
      forget.addEventListener("click", async () => {
        if (!sameView() || chatBusy || attachmentBusy || forget.disabled) return;
        stop();
        await forgetAttachment(row);
      });
      line.append(forget);
      controls.push(forget);
      item.append(line);
    }
    if (!host && result.excluded) {
      const excluded = document.createElement("p");
      excluded.textContent = result.excluded + " excluded from retrieval.";
      item.append(excluded);
    }
    if (result.truncated || result.omitted) {
      const limit = document.createElement("p");
      limit.textContent = result.truncated ? "This view shows up to 25 recent records." :
        "Some source details could not be verified.";
      item.append(limit);
    }
  } catch {
    if (sameView()) addNote("Saved browser selections could not be checked.");
  } finally {
    if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
  }
}

const savedSourceTypes=[
  {kind:"text",cmd:"attachment-list",prefix:"selected:",label:"Text"},
  {kind:"canvas",cmd:"canvas-list",prefix:"canvas:",label:"Canvas assignment snapshot"},
  {kind:"message",cmd:"message-list",prefix:"message:",label:"Message snapshot"},
  {kind:"calendar",cmd:"calendar-list",prefix:"calendar:",label:"Calendar snapshot"}
];

async function readSavedSourceType(type) {
  const response=await request({cmd:type.cmd});
  if (response?.status!=="attachments" || response.content!=="excluded" ||
      typeof response.truncated!=="boolean" || !Array.isArray(response.items) ||
      response.items.length>100) return null;
  const ids=new Set();
  for (const row of response.items) {
    if (!contactUUID(row?.id) || ids.has(row.id) || row.kind!==type.kind ||
        row.source_id!==type.prefix+row.id || typeof row.eligible!=="boolean" ||
        !/^[a-f0-9]{64}$/.test(row.sha256 ?? "") || typeof row.filename!=="string" ||
        !utf8Size(row.filename) || utf8Size(row.filename)>255) return null;
    ids.add(row.id);
  }
  return response;
}

async function findSavedSource(filename) {
  const ticket=chatTicket,generation=modelTicket;
  const current=()=>ticket===chatTicket && generation===modelTicket;
  chatBusy=true;
  updateCompanionControls();
  try {
    const matches=[], limits=[];
    for (const type of savedSourceTypes) {
      if (!current()) return;
      let response;
      try {response=await readSavedSourceType(type);} catch {response=null;}
      if (!response) limits.push(type.label+" list unavailable");
      else {
        if (response.truncated) limits.push(type.label+" list limited to the latest 100");
        for (const row of response.items) {
          if (row.eligible && row.filename===filename) matches.push({row,type});
        }
      }
    }
    if (!current()) return;
    const item=addEntry("chat-assistant","Saved source matches",matches.length ?
      matches.length+(matches.length===1 ? " exact filename match." : " exact filename matches.") :
      "No matching filename appeared in the available saved snapshots.","Local snapshot metadata");
    const list=document.createElement("ol");
    for (const {row,type} of matches.slice(0,12)) {
      const line=document.createElement("li");
      line.textContent=row.filename+" · "+type.label;
      const button=document.createElement("button");
      button.type="button";
      button.textContent="Use this saved source in chat";
      localSourceAction(button,async()=>{
        chatBusy=true;
        updateCompanionControls();
        try {
          const latest=await readSavedSourceType(type);
          if (!current()) return;
          const exact=latest?.items.find(item=>item.id===row.id && item.eligible &&
            item.source_id===row.source_id && item.sha256===row.sha256 && item.filename===row.filename);
          if (exact) {
            selectAttachment(exact);
            addNote("Selected "+exact.filename+" in chat.");
          } else addNote("That saved source changed or is unavailable. Search for it again.");
        } catch {
          if (current()) addNote("The saved source could not be confirmed.");
        } finally {
          if (current()) {
            chatBusy=false;
            updateCompanionControls();
          }
        }
      },current);
      line.append(button);
      appendEvidence(line,{kind:row.kind,source_id:row.source_id,sha256:row.sha256},"Saved version evidence");
      list.append(line);
    }
    if (matches.length) item.append(list);
    if (matches.length>12) limits.push("Only the first 12 matches are shown");
    if (limits.length) {
      const note=document.createElement("p");
      note.textContent=limits.join(" · ")+".";
      item.append(note);
    }
  } finally {
    if (current()) {
      chatBusy=false;
      updateCompanionControls();
    }
  }
}

function renderSavedAttachments(payload, kind = "text") {
  if (!payload || payload.status !== "attachments" || !Array.isArray(payload.items)) { addNote("Saved-text list unavailable."); return; }
  const item = addEntry("chat-model", "VANCE", payload.items.length ? "Selected " + (kind === "canvas-courses" ? "supplied Canvas course lists" : kind === "canvas-roster" ? "supplied Canvas rosters" : kind === "canvas" ? "Canvas assignment snapshots" : kind === "message" ? "message snapshots" : kind === "calendar" ? "calendars" : "texts") + " saved in this local store:" : "No selected " + (kind === "canvas-courses" ? "supplied Canvas course lists" : kind === "canvas-roster" ? "supplied Canvas rosters" : kind === "canvas" ? "Canvas assignment snapshots" : kind === "message" ? "message snapshots" : kind === "calendar" ? "calendars" : "texts") + " are saved in this local store.", "This is not a list of everything on your laptop.");
  for (const row of payload.items) {
    const line = document.createElement("div"); line.className = "attachment-saved";
    const name = document.createElement("span"); name.textContent = row.filename + (row.eligible ? "" : " · retrieval excluded");
    const use = document.createElement("button"); use.type = "button"; use.textContent = "Use in chat"; use.disabled = row.eligible !== true;
    use.addEventListener("click", () => selectAttachment(row,false,row.kind==="canvas-roster" && Boolean(courseFlow?.choice_id)));
    const forget = document.createElement("button"); forget.type = "button"; forget.textContent = "Forget";
    forget.addEventListener("click", () => forgetAttachment(row));
    line.append(name,use,forget); item.append(line);
  }
  if (payload.truncated) { const warning = document.createElement("p"); warning.textContent = "More than 100 sources exist; this view is bounded and incomplete."; item.append(warning); }
  appendEvidence(item,payload,"Saved source evidence");
}

function renderSelectedTextAnswer(payload, selected) {
  try {
    const a=payload.attachment, c=payload.citation;
    const bounded=(text,cap)=>typeof text === "string" && text.trim() && new TextEncoder().encode(text).length<=cap;
    if (payload.profile!=="selected-text-answer-v2" || payload.authority!=="text-only" || payload.schedule_eligible!==false || !Array.isArray(payload.effects) || payload.effects.length ||
        !a || a.status!=="attachment-stored" || a.eligible!==true || a.kind!=="text" || a.id!==selected.id || a.source_id!==selected.source_id || a.sha256!==selected.sha256 ||
        typeof selected.source_id!=="string" || !/^[a-f0-9]{64}$/.test(selected.sha256 || "")) throw new Error("source");
    if (payload.status==="insufficient-evidence" && c===null) {
      addEntry("chat-model","VANCE","I couldn't support an answer from this selected text.","This does not prove that your sources lack an answer.");return;
    }
    if (payload.status!=="answered-from-source" || !bounded(payload.answer,1024) || !bounded(payload.quote,512) || !c ||
        c.source_id!==a.source_id || c.sha256!==a.sha256 || c.offset_basis!=="utf8-bytes" || typeof c.revision!=="string" || !c.revision ||
        !Number.isSafeInteger(c.start) || c.start<0 || !Number.isSafeInteger(c.end) || c.end>5000 || c.end-c.start!==new TextEncoder().encode(payload.quote).length ||
        !Number.isSafeInteger(c.grant_generation) || c.grant_generation<1 || typeof c.store_epoch!=="string" || !c.store_epoch) throw new Error("citation");
    // Plain text only. A verified quote does not verify the model's reasoning.
    const item=addEntry("chat-model","VANCE",payload.answer+"\n\nSource quote from "+selected.filename+":\n"+payload.quote,
      "Model interpretation · Not independently verified · Nothing scheduled or sent");
    appendEvidence(item,payload,"Source citation & interpretation limits");
  } catch {
    addNote("The selected-text answer did not match the current source and bounded citation contract. No interpretation was displayed.");
  }
}

function renderSelectedTextTutor(payload, selected, expectedPrevious) {
  tutorContext = null;
  try {
    if (payload && payload.status==="rejected") {
      const messages={
        "source-model-unavailable":"Local AI could not produce a tutoring response.",
        "tutor-unit-bound":"This text has too many source lines for complete-source tutoring; no lines were cropped.",
        "source-question":"Use a question within 512 UTF-8 bytes, without NUL characters.",
        "attachment-excluded":"This selected text is excluded from retrieval.",
        "tutor-evidence":"The model did not return usable source citations.",
        "tutor-reply-format":"The model did not return a usable explanation.",
        "tutor-reply-bound":"The model response exceeded the tutoring bounds.",
        "tutor-followup-stale":"The previous explanation is no longer available for follow-up. Ask for a new step-by-step explanation.",
        "tutor-followup-expired":"The previous explanation expired. Ask for a new step-by-step explanation.",
        "source-too-large-for-complete-context":"The complete source or follow-up context exceeds the context bound; no partial context was substituted."
      };
      const message=typeof payload.reason==="string" && Object.hasOwn(messages,payload.reason) ? messages[payload.reason] : "Tutoring is unavailable for the current source or session.";
      addNote(message+" No explanation was displayed.");return;
    }
    const a=payload.attachment;
    const bytes=s=>new TextEncoder().encode(s).length;
    // Explicit Python str.split whitespace set; JavaScript \s additionally includes FEFF.
    const space=/[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]/gu;
    const bounded=(s,cap)=>typeof s==="string" && s.replace(space,"") && !s.includes("\0") && bytes(s)<=cap;
    if (payload.profile!=="selected-text-tutor-v1" || payload.authority!=="unverified text-only interpretation" ||
        payload.schedule_eligible!==false || payload.contact_verified!==false || payload.calculation_verified!==false || payload.time!==null ||
        !Array.isArray(payload.effects) || payload.effects.length || !a || a.status!=="attachment-stored" || a.eligible!==true || a.kind!=="text" ||
        a.id!==selected.id || a.source_id!==selected.source_id || a.sha256!==selected.sha256 ||
        typeof selected.source_id!=="string" || !/^[a-f0-9]{64}$/.test(selected.sha256 || "") ||
        !Array.isArray(payload.evidence) || !Array.isArray(payload.qualifications) || payload.evidence.length>4 || payload.qualifications.length>4) throw new Error("source");
    if (expectedPrevious!==undefined && payload.previous_turn_used!==expectedPrevious && payload.followup!==undefined) throw new Error("previous-context");
    if (expectedPrevious===true && payload.previous_turn_used!==true) throw new Error("previous-context");
    if (payload.status==="insufficient-evidence" && payload.followup!=null) throw new Error("null-context");
    if (payload.status==="insufficient-evidence" && payload.answer===null && !payload.evidence.length && !payload.qualifications.length) {
      addEntry("chat-model","VANCE","I couldn't explain this from the supplied text.","Model abstention · This does not prove that your sources lack an answer.");return;
    }
    if (payload.status!=="source-tutor-explanation" || !bounded(payload.answer,2048) || !/[\p{L}\p{N}]/u.test(payload.answer) || payload.answer.split(space).filter(Boolean).length>150 || !payload.evidence.length) throw new Error("answer");
    const ids=new Set(), ranges=[], rows=[...payload.evidence,...payload.qualifications];
    let total=0, epoch=null, generation=null, revision=null;
    for (const row of rows) {
      const c=row.citation;
      if (typeof row.unit_id!=="string" || !/^u(?:[0-9]|[1-3][0-9])$/.test(row.unit_id) || ids.has(row.unit_id) || !bounded(row.quote,5000) || !c ||
          c.source_id!==a.source_id || c.sha256!==a.sha256 || c.offset_basis!=="utf8-bytes" || typeof c.revision!=="string" || !c.revision ||
          !Number.isSafeInteger(c.start) || c.start<0 || !Number.isSafeInteger(c.end) || c.end>5000 || c.end-c.start!==bytes(row.quote) ||
          !Number.isSafeInteger(c.grant_generation) || c.grant_generation<1 || typeof c.store_epoch!=="string" || !c.store_epoch) throw new Error("citation");
      if (epoch!==null && (c.store_epoch!==epoch || c.grant_generation!==generation || c.revision!==revision)) throw new Error("epoch");
      if (ranges.some(([start,end])=>c.start<end && c.end>start)) throw new Error("overlap");
      ids.add(row.unit_id); ranges.push([c.start,c.end]); total+=bytes(row.quote);
      epoch=c.store_epoch; generation=c.grant_generation; revision=c.revision;
    }
    if (total>5000) throw new Error("bound");
    let nextContext=null;
    if (payload.followup!==undefined && payload.followup!==null) {
      const f=payload.followup,k=f.source_key;
      if (typeof f.turn_id!=="string" || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(f.turn_id) ||
          f.eligible_seconds!==300 || !Array.isArray(k) || k.length!==5 || k[0]!==selected.source_id ||
          k[1]!==revision || k[2]!==selected.sha256 || k[3]!==generation || k[4]!==epoch ||
          typeof payload.previous_turn_used!=="boolean") throw new Error("context");
      nextContext={id:selected.id,source_id:selected.source_id,sha256:selected.sha256,turn_id:f.turn_id};
    }
    // Validate every row BEFORE displaying any answer or source text.
    let text=payload.answer+"\n\nPassages the model cited from "+selected.filename+":\n";
    for (const row of payload.evidence) text+="["+row.unit_id+"] "+row.quote+"\n";
    if (payload.qualifications.length) {
      text+="\nPassages the model cited as qualifications:\n";
      for (const row of payload.qualifications) text+="["+row.unit_id+"] "+row.quote+"\n";
    }
    const item=addEntry("chat-model","VANCE",text,"UNVERIFIED model explanation · Calculations and dates not host-checked · Source text is untrusted · Nothing scheduled or sent");
    appendEvidence(item,payload,"Exact source units & interpretation limits");
    tutorContext=nextContext;
    if (nextContext) addNote((payload.previous_turn_used ? "Used one previous UNVERIFIED explanation as context. " : "")+"You can ask ‘explain again’ or ‘why is that?’ about this text. One previous question and UNVERIFIED explanation is kept in volatile memory; follow-up eligibility lasts up to five minutes. Expiry is checked on use and does not erase memory. Stop, New chat, forgetting or starting another text turn drops the cached reference; returned text is not physically erased.");
  } catch {
    addNote("The tutoring response did not match the current source and bounded evidence contract. No explanation was displayed.");
  }
}

function renderMessageTurn(payload, filename) {
  const intent = payload && payload.turn && payload.turn.intent;
  if (payload && ["turn-none","turn-unrouted"].includes(payload.status) && Array.isArray(payload.effects) && !payload.effects.length) {
    addNote(payload.status === "turn-none" ? "I could not match that request to a supported reading of this email. Nothing was sent, booked or changed." : "That request is not connected for the selected email yet. Nothing was sent, booked or changed."); return;
  }
  if (intent === "source.preview" && payload.status === "gmail-message") { renderMessagePreview(payload,filename); return; }
  if (intent === "source.links" && payload.status === "source-link-evidence") { renderSourceLinks(payload); return; }
  if (intent === "source.candidates" && payload.status === "candidates-only") { renderAttachmentCandidates(payload,filename); return; }
  if (intent === "message.sitting" && payload.status === "sitting-evidence-judgment") { renderSittingEvidence(payload); return; }
  if (intent === "message.answer") { renderMessageAnswer(payload); return; }
  addNote("A current email reading was unavailable. Try showing the complete message or asking again. Nothing was added to your plan.");
}

function renderMessageAnswer(payload) {
  try {
    if (!payload || !["message-answer-evidence","insufficient-evidence"].includes(payload.status) || payload.profile !== "gmail-whole-part-answer-v1" || payload.authority !== "unverified model-selected source passage" || payload.schedule_eligible !== false || payload.human_role !== null || payload.time !== null || payload.signup !== "unverified" || !Array.isArray(payload.effects) || payload.effects.length || !Array.isArray(payload.body_evidence) || !payload.body_evidence.length || payload.body_evidence.length > 32) throw new Error("profile");
    const paths=new Set(); let total=0;
    for (const part of payload.body_evidence) {
      if (!part || typeof part.part_path !== "string" || paths.has(part.part_path) || typeof part.text !== "string" || utf8Size(part.text) === null || utf8Size(part.text)>768) throw new Error("body");
      paths.add(part.part_path); total+=utf8Size(part.text);
    }
    if (total<1 || total>5000) throw new Error("bounds");
    const found=payload.status === "message-answer-evidence", citation=payload.citation;
    if (found) {
      const part=citation && payload.body_evidence.find(row=>row.part_path === citation.part_path);
      if (!part || typeof payload.quote !== "string" || !payload.quote.trim() || part.text !== payload.quote || citation.basis !== "gmail-decoded-part-v1" || citation.offset_basis !== "decoded-utf8-bytes" || citation.quote_start !== 0 || citation.quote_end !== utf8Size(payload.quote) || citation.revision !== "selected-gmail-message-v1" || !Number.isInteger(citation.grant_generation) || citation.grant_generation<1 || typeof citation.store_epoch !== "string" || !citation.store_epoch || !/^[a-f0-9]{64}$/.test(citation.resource_sha256) || !/^[a-f0-9]{64}$/.test(citation.decoded_sha256) || !payload.attachment || citation.source_id !== payload.attachment.source_id) throw new Error("citation");
    } else if (payload.quote !== null || citation !== null) throw new Error("null");
    const item=addEntry("chat-model","VANCE",found ? "This complete passage may help answer your question. The local AI chose it; relevance and completeness are not verified." : "The local AI did not choose a supporting passage. That is not proof the answer is absent. You can read the complete supplied body below.","Selected email only · No planning or signup change");
    if (found) { const quote=document.createElement("blockquote");quote.textContent=payload.quote;item.append(quote); }
    const body=document.createElement("details"), summary=document.createElement("summary");summary.textContent="Complete supplied message body";body.append(summary);
    for (const part of payload.body_evidence) { const pre=document.createElement("pre");pre.textContent=part.text;body.append(pre); }
    item.append(body);appendEvidence(item,payload,"Source passage & citation evidence");
    transcript.scrollTop=transcript.scrollHeight;
  } catch (_) { addNote("A current source-cited answer was unavailable. Nothing was added to your plan or inferred about your signup."); }
}

function renderSittingEvidence(payload) {
  if (!payload || payload.status !== "sitting-evidence-judgment" || payload.profile !== "single-plain-sitting-judgment-v1" || payload.authority !== "unverified model judgment about supplied source only" || typeof payload.model_sitting_reported !== "boolean" || payload.schedule_eligible !== false || payload.human_role !== null || payload.time !== null || payload.signup !== "unverified" || typeof payload.quote !== "string" || !payload.quote || new TextEncoder().encode(payload.quote).length > 768 || !payload.citation || payload.citation.basis !== "gmail-decoded-part-v1" || !Array.isArray(payload.effects) || payload.effects.length) {
    addNote("A current source-cited sitting check was unavailable. This profile needs one complete small plain-text part. No exam, signup or planning input was established."); return;
  }
  const item=addEntry("chat-model","VANCE",payload.model_sitting_reported ? "The local model judges this passage to report an exam or practical sitting. This is an unverified reading of supplied text, not confirmation that you are enrolled, registered or expected to attend." : "The local model did not identify a sitting in this passage. That does not establish that you have no exams or obligations; the interpretation can be wrong.","Quoted source check · No planning or signup change");
  const quote=document.createElement("blockquote");quote.textContent=payload.quote;item.append(quote);
  const scope=document.createElement("p");scope.textContent="Only this selected message is covered. Dates were not resolved, signup was not verified and nothing was added to your plan. Review the complete quote and other sources before relying on it.";item.append(scope);
  appendEvidence(item,payload,"Sitting judgment & complete source evidence");
  transcript.scrollTop=transcript.scrollHeight;
}

function renderSourceLinks(payload) {
  if (!payload || payload.status !== "source-link-evidence" || payload.profile !== "inert-https-source-links-v1" || payload.authority !== "read-only supplied source; no destination validation, navigation or signup evidence" || !Array.isArray(payload.links) || payload.links.length > 10 || !Array.isArray(payload.effects) || payload.effects.length) {
    addNote("Source links were unavailable in this bounded plain-text profile. No website was opened and no signup was inferred."); return;
  }
  const item=addEntry("chat-model","VANCE",payload.links.length ? "These URL strings appear in the selected source. Their purpose and destination remain unverified." : "No URLs in the supported display profile were returned. This does not prove the source has no registration instructions or links.","Local source evidence · No navigation or signup action");
  for (const row of payload.links) {
    if (typeof row.url !== "string" || row.quote !== row.url) continue;
    const url=document.createElement("blockquote");url.textContent=row.url;
    const purpose=document.createElement("p");purpose.textContent="Source URL only; I have not verified that it is a registration website or that you signed up.";
    item.append(url,purpose);
    if (typeof row.complete_plain_context === "string") {
      const context=document.createElement("p");context.textContent="Complete plain-text context: "+row.complete_plain_context;item.append(context);
    }
  }
  const scope=document.createElement("p");scope.textContent="Read-only selection. URLs with user information, queries, fragments, encoded paths, non-HTTPS schemes or unsupported syntax are omitted. URLs here are inert text. Nothing was fetched or opened.";item.append(scope);
  appendEvidence(item,payload,"URL quotes & source evidence");
}

function renderCanvasPreview(payload, filename) {
  try {
    if (!payload || payload.status !== "canvas-assignment-snapshot" || payload.profile !== "canvas-assignment-metadata-v1" || payload.authority !== "supplied-resource-claims-only" || payload.schedule_eligible !== false || !payload.assignment || !payload.fields || !payload.field_citations || !payload.source || !Array.isArray(payload.omitted)) throw new Error("profile");
    const field = (name, kind) => {
      const row = payload.fields["/"+name], citation = payload.field_citations["/"+name];
      if (!row || !citation || citation.basis !== "canvas-assignment-field-v1" || citation.profile !== payload.profile || citation.pointer !== "/"+name || citation.resource_sha256 !== payload.resource_sha256 || payload.source.sha256 !== payload.resource_sha256 || citation.source_id !== payload.source.source_id || citation.revision !== payload.source.revision || citation.grant_generation !== payload.source.grant_generation || citation.store_epoch !== payload.source.store_epoch) throw new Error("field evidence");
      if (row.state === "missing") return "not supplied";
      if (row.state === "null" && row.value === null) return "explicitly unset in this snapshot";
      if (row.state !== "value" || row.kind !== kind || typeof row.value !== (kind === "boolean" ? "boolean" : "string")) throw new Error("field");
      return String(row.value) + (row.offset_semantics === "unknown-local-offset" ? " (local offset unknown)" : "");
    };
    if (typeof payload.assignment.name !== "string" || typeof payload.assignment.id !== "string" || typeof payload.assignment.course_id !== "string" || payload.assignment.name !== field("name","string")) throw new Error("identity");
    for (const name of ["id","course_id"]) {
      const row=payload.fields["/"+name];
      if (!row || row.state !== "value" || !["integer","string"].includes(row.kind) || row.value !== payload.assignment[name]) throw new Error("identity evidence");
    }
    const lines = ["Assignment snapshot in " + filename + ":", payload.assignment.name,
      "Assignment ID: " + payload.assignment.id + " · Course ID: " + payload.assignment.course_id,
      "Due-date claim: " + field("due_at","timestamp-claim"),
      "Available-from claim: " + field("unlock_at","timestamp-claim"),
      "Lock-date claim: " + field("lock_at","timestamp-claim"),
      "Published: " + field("published","boolean") + " · Locked for the requesting user: " + field("locked_for_user","boolean"),
      "This is one supplied file, not your current course list. The requesting student, enrollment, applicable deadline and freshness are unverified.",
      "HTML, links, submissions, grades, student lists and alternative dates are not interpreted here. No registration or completed submission is established.",
      "Say ‘review this assignment’ to review applicability and your planning details in chat. Nothing was added to your schedule."];
    const item=addEntry("chat-model","VANCE",lines.join("\n"),"Read-only supplied Canvas metadata · No AI or school connection");
    appendEvidence(item,payload,"Assignment fields & source evidence");
    transcript.scrollTop=transcript.scrollHeight;
  } catch (_) {
    addNote("A current source-checked assignment preview was not available. No model or planning action was requested.");
  }
}

function renderCalendarProjection(payload, filename) {
  if (!payload || payload.status !== "projection-preview" || payload.authority !== "read-only-derived-calendar" || payload.schedule_eligible !== false || !Array.isArray(payload.occurrences) || !Array.isArray(payload.omitted)) {
    addNote("Calendar projection unavailable" + (payload && typeof payload.reason === "string" ? " (" + payload.reason + ")" : "") + ". Your plan was not changed.");
    return;
  }
  const lines = ["Calendar occurrences in " + filename + ":", "Window: " + payload.window_start + " to " + payload.window_end + " (UTC)."];
  if (!payload.occurrences.length) lines.push("No positive-duration occurrences were returned for this window.");
  for (const row of payload.occurrences) {
    lines.push("• " + (row.summary || "Untitled event") + ": " + row.start + " → " + row.end);
    if (row.temporal_review) lines.push("  Clock change: check the timing before planning (" + row.elapsed_seconds/3600 + " elapsed hours).");
  }
  for (const row of payload.omitted) lines.push("• Withheld instance " + row.original_start + ": " + (row.reason === "cancelled" ? "cancelled in the source." : "the resolved end is not later than the start."));
  lines.push("These are derived calendar dates. Nothing has been added to your plan.");
  const item = addEntry("chat-model", "VANCE", lines.join("\n"), "Read-only calendar projection · Window-limited coverage");
  if (payload.attachment && typeof payload.projection_batch_id === "string" && Array.isArray(payload.review_candidates)) {
    const batch={attachment:payload.attachment.id,batch:payload.projection_batch_id,rows:payload.review_candidates,kind:"projection"};
    planningBatch=batch;
    const hint=document.createElement("p");hint.textContent="Review an occurrence before adding it to a proposed plan. Its role, applicability, signup and exact human timing remain unset.";item.append(hint);
    batch.rows.forEach((row,index)=>{
      const line=document.createElement("p");line.textContent=(index+1)+". "+(row.title || "Untitled event")+" · original instance "+row.instance_id.split("\n").slice(1).join("\n");
      const review=document.createElement("button");review.type="button";review.textContent="Review occurrence "+(index+1);review.addEventListener("click",()=>openPlanningReview(batch,index));item.append(line,review);
    });
  } else if (typeof payload.admission_reason === "string") {
    const hint=document.createElement("p");hint.textContent="This preview cannot enter planning review yet ("+payload.admission_reason+"). Your plan is unchanged.";item.append(hint);
  }
  appendEvidence(item,payload,"Original source & projection evidence");
  transcript.scrollTop = transcript.scrollHeight;
}

function renderAttachmentCandidates(payload, filename) {
  discardPlanningReview();
  if (payload.attachment && typeof payload.attachment.id === "string" && typeof payload.batch_id === "string") {
    planningBatch = {attachment:payload.attachment.id, batch:payload.batch_id, rows:payload.candidates};
  }
  const item = addEntry("chat-model", "VANCE", payload.candidates.length
    ? (payload.status === "calendar-candidates" ? "Calendar event candidates in " : "Possible obligations in ") + filename + ":"
    : "No candidates were returned from " + filename + ". This does not prove nothing is due.",
    (payload.status === "calendar-candidates" ? "Parsed calendar subset · Role and applicability await review" : "Unverified candidates · Nothing added to your schedule"));
  const next = document.createElement("p");
  next.textContent = "Before I can turn these into a day plan, each needs reviewed timing, applicability, signup details and, for work, a realistic estimate. This extraction has not established those facts or saved a planning record.";
  item.append(next);
  payload.candidates.forEach((row, index) => {
    const section = document.createElement("section");
    const title = document.createElement("p");
    const roles = {"assignment-due":"assignment", "exam-sitting":"exam", "fixed-event":"fixed event", "registration-deadline":"registration deadline", "reply-needed":"reply", "action-request":"requested action"};
    title.textContent = (index + 1) + ". " + (row.title || "Untitled calendar event") + (row.role === null ? " · role awaiting review" : " · possible " + (roles[row.role] || "obligation"));
    const quote = document.createElement("blockquote"); quote.textContent = row.quote;
    const time = document.createElement("p");
    time.textContent = row.semantic ? "Parsed source time: " + row.semantic.dtstart + (row.semantic.dtend ? " to " + row.semantic.dtend : " · no end supplied") + " · " + row.semantic.value_type + " · awaits your planning review" : row.time_text ? "Source time wording: " + row.time_text : /^gmail-whole-plain-part-selection-v[12]$/.test(payload.selection_profile || "") ? "Timing remains in the quoted source and awaits review for this task." : "No explicit time extracted.";
    const unknown = document.createElement("p");
    unknown.textContent = "Whether this applies to you, the exact time, work needed and signup still need review. This is not a confirmed obligation or completed action.";
    section.append(title, quote, time, unknown);
    if (planningBatch) {
      const bound = planningBatch;
      const review = document.createElement("button"); review.type = "button";
      review.textContent = "Review in chat";
      review.addEventListener("click", () => openPlanningReview(bound,index));
      section.append(review);
    }
    item.append(section);
  });
  if (payload.status === "calendar-candidates") {
    const coverage = document.createElement("p");
    coverage.textContent = "Calendar subset coverage: " + payload.coverage + ". " + (Array.isArray(payload.unparsed) ? payload.unparsed.length : 0) + " unsupported components. This is not a complete calendar or enrollment check. Dates in the source evidence need explicit planning review.";
    item.append(coverage);
  }
  appendEvidence(item, payload, "Source & extraction evidence");
}

function discardPlanningReview() {
  const draft = planningDraft;
  planningDraft = null; planningBatch = null;
  if (draft) request({cmd:"plan-review-cancel", draft_id:draft.id, version:draft.version}).catch(() => {});
}
async function openPlanningReview(batch,index) {
  if (chatBusy || attachmentBusy || !activeAttachment || planningBatch !== batch || activeAttachment.id !== batch.attachment) return;
  const ticket = ++chatTicket; chatBusy = true; updateCompanionControls();
  addEntry("chat-user","You","Review candidate " + (index+1),"");
  try {
    const response = await request(batch.kind === "projection" ? {cmd:"projection-review-open",attachment_id:batch.attachment,batch:batch.batch,instance_id:batch.rows[index].instance_id} : {cmd:"plan-review-open",attachment_id:batch.attachment,batch:batch.batch,index});
    if (ticket === chatTicket) renderPlanningReview(response);
  } catch (_) {
    if (ticket === chatTicket) addNote("The review could not be opened. Nothing was saved.");
  } finally {
    if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
  }
}
function renderPlanningReview(result) {
  if (result.status === "review-canceled") {
    planningDraft = null;
    addNote("Review canceled. Previously saved planning inputs are unchanged."); return;
  }
  if (!["review-drafting","review-preview","review-admitted"].includes(result.status) || typeof result.draft_id !== "string" || !Number.isInteger(result.version)) {
    const reason = result.reason || "unavailable";
    if (/stale|excluded|closed|denied|restore/.test(reason)) { planningDraft = null; planningBatch = null; }
    const explanations = {"review-text-time":"Use a full date and UTC offset, or say ‘keep unresolved’.", "review-text-signup":"Signup confirmation is not verified here. Answer not required, pending, or unknown.", "review-text-json":"Answer the current question in words; pasted field objects are not applied.", "review-text-bounds":"That answer is outside the supported size or number range.", "review-input-range":"Check the order of the start, end and deadline times."};
    addNote(explanations[reason] || (/stale|excluded|closed|denied|restore/.test(reason) ? "This review is no longer current. Select the source and open a fresh candidate review." : "Please answer the question shown, or type ‘cancel review’. A separate preview and confirmation are required before saving.")); return;
  }
  planningDraft = {id:result.draft_id,version:result.version};
  const saved = result.status === "review-admitted";
  const item = addEntry("chat-model","VANCE",result.question,
    saved ? "Saved planning input · No work submitted or completed" : "Planning review · Nothing saved yet");
  if (result.projection) {
    const derived=document.createElement("p");derived.textContent="Derived occurrence: "+result.projection.derived.start+" to "+result.projection.derived.end+". Original identity: "+result.projection.instance_id+". These are derived values; human start and end are not filled automatically.";item.append(derived);
    appendEvidence(item,result.projection.evidence,"Raw master and override evidence");
  }
  if (result.canvas) {
    const fields=result.canvas.fields || {}, due=fields["/due_at"];
    const claim=document.createElement("p");
    claim.textContent="Assignment snapshot due-date claim: "+(due && due.state === "value" ? due.value : due ? due.state : "unavailable")+". Requester, enrollment, effective dates and freshness remain unverified. Enter your own reviewed timing below; no source date is filled automatically. The name quote alone is not deadline evidence.";
    item.append(claim);
    appendEvidence(item,result.canvas,"Assignment fields & planning source context");
  }
  if (result.version === 0 || result.status !== "review-drafting") {
    const quote = document.createElement("blockquote"); quote.textContent = result.quote; item.append(quote);
  }
  if (result.status === "review-preview" || saved) {
    const human = result.human;
    const summary = document.createElement("p");
    summary.textContent = "Title: " + human.title + " · Type: " + planningRole(human.role) + " · Applies: " + human.applicability + " · Signup: " + human.signup;
    const time = document.createElement("p");
    time.textContent = "Time: " + ({unresolved:"not resolved",date:"date only",instant:"exact"}[human.time_form] || "unknown") + (human.date ? " · " + human.date : "") + (human.start ? " · " + human.start + " to " + human.end : "") + (human.earliest ? " · Start work " + human.earliest + " · Due " + (human.deadline || "unknown") : "") + " · Work: " + (["exam-sitting","fixed-event"].includes(human.role) ? "not used for fixed events" : human.minutes === null ? "unknown" : human.minutes + " minutes");
    const defaults = document.createElement("p"); defaults.textContent = "Planning defaults: priority " + human.priority + ", state " + human.state + ". " + (human.work_key ? "Your related-work label: " + human.work_key + ". Different source roles remain separate." : "No related-work link.") + " The full source quote remains attached.";
    const eligibility = document.createElement("p");
    eligibility.textContent = result.normalized && result.normalized.schedule_eligible ? "Eligible as an input to a proposed day plan. This does not create a calendar entry or execute work." : "Kept out of timed planning. Still needs review: " + (result.normalized ? result.normalized.ineligible_reasons.map(planningReason).join(", ") : "planning details");
    item.append(summary,time,defaults,eligibility);
  } else {
    if (["title","role"].includes(result.next_field)) {
      const labels = document.createElement("p");
      labels.textContent = result.suggested_labels.role === null ? "Suggested title: " + (result.suggested_labels.title || "none") + ". No role has been inferred. Supply a role when asked; accepting a title does not choose one." : "Suggested labels: " + result.suggested_labels.title + " · " + planningRole(result.suggested_labels.role) + ". Say ‘use suggested title and role’ to accept them, or supply your own title.";
      item.append(labels);
    }
    const unresolved = document.createElement("p"); unresolved.textContent = "Say ‘keep unresolved’ if details are unknown. To link source claims, say ‘relate as’ followed by the same short label in each review, or ‘clear relation’. This does not merge dates, roles or signup states. You will see a preview before saving."; item.append(unresolved);
  }
  appendEvidence(item,result,"Review details & source");
  if (saved) {
    planningDraft = null;
    offerAdmittedPlanningPlacement(item,result);
    if (result.written===true && contactUUID(result.receipt?.id) &&
        result.receipt.standing==="human-admitted-planning" && result.receipt.authority==="proposal-only" &&
        result.receipt.idempotent===false) {
      refreshBriefingAfterReviewChange("saved");
    }
    const next = document.createElement("p"); next.textContent = (result.canvas ? "" : "You can type ‘review candidate 2’ for another listed item. ") + "Say ‘show reviewed planning’ to inspect saved inputs, or ‘plan reviewed inputs’ for a proposal covering the next 24 hours. Unknown details stay out of timed planning."; item.append(next);
  }
}

function offerAdmittedPlanningPlacement(item,result) {
  const receipt=result.receipt, citation=result.citation, human=result.human;
  if (result.written!==true || !contactUUID(receipt?.id) || receipt.standing!=="human-admitted-planning" ||
      receipt.authority!=="proposal-only" || receipt.schedule_eligible!==true ||
      result.normalized?.schedule_eligible!==true || typeof human?.title!=="string" || human.state!=="open" ||
      !citation || typeof citation.source_id!=="string" || reviewedSourceDigest(citation)===null ||
      !Number.isSafeInteger(citation.grant_generation) || citation.grant_generation<1) return;
  const ticket=chatTicket;
  offerExactItemPlacement(item,{id:receipt.id,human,citation},()=>ticket===chatTicket,ticket);
}

function offerExactItemPlacement(item,row,current,ticket) {
  const generation = accountSetupGeneration;
  const currentView = () => generation === accountSetupGeneration && current();
  const expected={id:row.id,human:{...row.human},citation:{...row.citation}};
  const button=document.createElement("button");
  button.type="button";
  button.textContent="See where this reviewed item fits";
  localSourceAction(button,()=>previewAdmittedPlacement(expected,currentView,ticket),currentView);
  item.append(button);
  offerAdmittedDatePlacement(item,expected,currentView,ticket);
}

function offerAdmittedDatePlacement(item,expected,current,ticket) {
  offerReviewedDatePicker(item,current,{label:"Check this item on a date",
    preview:(date,active)=>previewAdmittedPlacement(expected,active,ticket,date)});
  offerReviewedDatePicker(item,current,{label:"Check this item across two dates",
    preview:(date,active)=>previewAdmittedPlacement(expected,active,ticket,date,true)});
}

async function previewAdmittedPlacement(expected,current,ticket,date=null,twoDates=false) {
  const unavailable=()=>addNote(twoDates ?
    "The item could not be confirmed for both dates. Check the first date and the current saved review." : date ?
    "The item could not be confirmed for this date. Check the date and the current saved review." :
    "The reviewed item is no longer available for this plan. Inspect the saved review before trying again.");
  chatBusy=true;
  updateCompanionControls();
  try {
    const plan=await request(date ? {cmd:twoDates ? "reviewed-plan-two-dates" : "reviewed-plan-on-date",...date} :
      {cmd:"reviewed-day-briefing"});
    if (!current()) return;
    const data=plan?.data, proposal=data?.proposal;
    const span=twoDates ? reviewedTwoDateScopes(data,date) : null;
    const scope=twoDates ? (span && {start:span.first.start,end:span.second.end}) :
      date ? standardReviewedDateScope(data,date) : reviewedPlanHorizon(plan);
    const dateLabel=date ? " · "+date.day+(span ? " and "+span.dayAfter : "") : "";
    const proposalLabel=date ? date.zone+(span ? " · One estimate across both dates" : " · Fresh dated proposal") :
      "Fresh 24-hour proposal";
    if (!validReviewedDayPlan(plan) || !scope || !Array.isArray(plan.effects) || plan.effects.length ||
        !Array.isArray(data.effects) || data.effects.length || proposal?.authority!=="proposal-only" ||
        !Array.isArray(data.rows) || data.rows.length>100 || !Array.isArray(proposal.blocks) || proposal.blocks.length>3220 ||
        !Array.isArray(data.conflicts) || data.conflicts.length>4950 || !Array.isArray(proposal.unmet) ||
        proposal.unmet.length>100 || !Array.isArray(proposal.hard_conflicts) || proposal.hard_conflicts.length>4950 ||
        !Array.isArray(data.omitted) || data.omitted.length>100) { unavailable(); return; }
    const exact=(value,reference)=>localPlanKeys(value,Object.keys(reference)) &&
      Object.keys(reference).every(key=>value[key]===reference[key]);
    const rows=data.rows.filter(row=>row?.id===expected.id);
    const matches=row=>row?.id===expected.id && row.standing==="human-admitted-planning" &&
      row.normalized?.schedule_eligible===true && exact(row.human,expected.human) && exact(row.citation,expected.citation);
    if (date && rows.length===0 && !proposal.blocks.some(block=>block?.id===expected.id) &&
        !proposal.unmet.some(entry=>entry?.id===expected.id) &&
        !data.conflicts.some(conflict=>conflict?.ids?.includes(expected.id))) {
      // The dated proposal filters rows with no overlap. Confirm the original
      // review is still readable before explaining that it lies outside.
      const read=await request({cmd:"review-read",ids:[expected.id]});
      if (!current()) return;
      const saved=read?.rows?.[0];
      if (read?.authority!=="proposal-only" || !Array.isArray(read.rows) || read.rows.length!==1 ||
          !Array.isArray(read.omitted) || read.omitted.length || !matches(saved)) { unavailable(); return; }
      const fixed=["fixed-event","exam-sitting"].includes(saved.human.role);
      const first=calendarInstantMicros(fixed ? saved.human.start : saved.human.earliest);
      const last=calendarInstantMicros(fixed ? saved.human.end : saved.human.deadline);
      if (first===null || last===null || first>=last ||
          (first<BigInt(scope.end)*1000n && last>BigInt(scope.start)*1000n)) { unavailable(); return; }
      const placement=fixed ? "The reviewed fixed commitment is outside this window." :
        last<=BigInt(scope.start)*1000n ? "The reviewed deadline is before or at the start of this window." :
        "The reviewed work cannot start until this window ends or later.";
      const card=addEntry("chat-assistant","Placement in your reviewed plan"+dateLabel,
        saved.human.title+" · "+placement+(data.omitted.length ? " Some reviewed inputs are unavailable, so coverage is partial." : ""),
        proposalLabel+" · Review only");
      offerAdmittedDatePlacement(card,expected,()=>ticket===chatTicket,ticket);
      return;
    }
    const row=rows[0];
    if (rows.length!==1 || !matches(row)) { unavailable(); return; }
    const kind=["fixed-event","exam-sitting"].includes(row.human.role) ? "fixed" : "work";
    const keys=kind==="fixed" ? ["start","end"] : ["earliest","deadline"];
    const timingMatches=keys.every(key=>{
      const reviewed=calendarInstantMicros(row.human[key]);
      return reviewed!==null && reviewed===calendarInstantMicros(row.normalized[key]);
    });
    if (row.normalized.role!==row.human.role || !timingMatches || (kind==="work" &&
        (!validEstimateRow(row) || row.human.minutes!==row.normalized.minutes))) {
      unavailable(); return;
    }
    const blocks=proposal.blocks.filter(block=>block?.id===row.id);
    const windows=[];
    let placed=0;
    for (const block of blocks) {
      if (block.kind!==kind || block.title!==row.human.title ||
          !localWindowTime(block.start,false) || !localWindowTime(block.end,false)) { unavailable(); return; }
      const first=Date.parse(block.start), last=Date.parse(block.end);
      if (first>=last) { unavailable(); return; }
      if (kind==="fixed") {
        if (calendarInstantMicros(row.normalized.start)!==BigInt(first)*1000n ||
            calendarInstantMicros(row.normalized.end)!==BigInt(last)*1000n) { unavailable(); return; }
        if (first<scope.end && last>scope.start) windows.push({first,last});
      } else {
        const length=(last-first)/60000;
        const earliest=calendarInstantMicros(row.normalized.earliest);
        const deadline=calendarInstantMicros(row.normalized.deadline);
        if (!Number.isInteger(length) || first<scope.start || last>scope.end ||
            earliest===null || deadline===null || BigInt(first)*1000n<earliest || BigInt(last)*1000n>deadline) {
          unavailable(); return;
        }
        placed+=length;
        windows.push({first,last});
      }
    }
    windows.sort((a,b)=>a.first-b.first);
    if ((kind==="fixed" && blocks.length>1) || (kind==="work" && placed>row.normalized.minutes) ||
        windows.some((span,i)=>i>0 && span.first<windows[i-1].last)) { unavailable(); return; }
    const otherBlocks=proposal.blocks.filter(block=>block?.id!==row.id);
    const overlap=block=>windows.some(span=>Date.parse(block.start)<span.last && Date.parse(block.end)>span.first);
    const comparable=kind==="work" ? otherBlocks : otherBlocks.filter(block=>block?.kind==="fixed");
    if (comparable.some(block=>!["work","fixed"].includes(block?.kind) ||
        !localWindowTime(block.start,false) || !localWindowTime(block.end,false) ||
        Date.parse(block.start)>=Date.parse(block.end))) { unavailable(); return; }
    if (kind==="work" && comparable.some(overlap)) { unavailable(); return; }
    const hardOverlapIds=new Set(comparable.filter(block=>block.kind==="fixed" && overlap(block)).map(block=>block.id));
    const ownHardConflicts=proposal.hard_conflicts.filter(ids=>Array.isArray(ids) && ids.includes(row.id));
    if (kind==="fixed" && windows.length && (ownHardConflicts.length!==hardOverlapIds.size ||
        new Set(ownHardConflicts.map(ids=>ids.find(id=>id!==row.id))).size!==hardOverlapIds.size ||
        ownHardConflicts.some(ids=>ids.length!==2 || !hardOverlapIds.has(ids.find(id=>id!==row.id))))) {
      unavailable(); return;
    }
    const windowLabel = span ? (span.first.todayRemaining ? "the rest of the first date and the following date" : "these two dates") :
      date ? (scope.todayRemaining ? "the rest of this date" : "this date") : "this 24-hour window";
    let placement = kind==="fixed" ? (windows.length ?
      "The reviewed fixed commitment falls within this plan." :
      "The reviewed fixed commitment is outside "+windowLabel+".") :
      placed+" of "+row.normalized.minutes+" estimated minutes fit in "+windowLabel+".";
    const hasConflict=data.conflicts.some(conflict=>conflict?.ids?.includes(row.id));
    const unmet=proposal.unmet.filter(entry=>entry?.id===row.id);
    if (hasConflict) {
      if (blocks.length || unmet.length) { unavailable(); return; }
      placement="A related review conflicts with this item. The planner left it out until the claims are reviewed.";
    } else if (kind==="work") {
      const remaining=row.normalized.minutes-placed;
      if (unmet.length!==(remaining ? 1 : 0) ||
          (remaining && (unmet[0].reason!=="capacity" || unmet[0].remaining_minutes!==remaining))) {
        unavailable(); return;
      }
      if (remaining) {
        const deadline=calendarInstantMicros(row.normalized.deadline);
        const earliest=calendarInstantMicros(row.normalized.earliest);
        if (deadline===null || earliest===null) { unavailable(); return; }
        const reason=deadline<=BigInt(scope.start)*1000n ? "The reviewed deadline is before or at the start of this window." :
          earliest>=BigInt(scope.end)*1000n ? "The reviewed work cannot start until this window ends or later." :
          "There is not enough time in the eligible part of this window.";
        placement+=" "+remaining+" estimated "+(remaining===1 ? "minute remains" : "minutes remain")+" unplaced. "+reason;
      }
    } else if (unmet.length) { unavailable(); return; }
    else if (hardOverlapIds.size) {
      placement+=" It overlaps another reviewed fixed commitment. Both times stay as reviewed.";
    }
    const coverage=data.omitted.length ? " Some reviewed inputs are unavailable, so coverage is partial." : "";
    const card=addEntry("chat-assistant","Placement in your reviewed plan"+dateLabel,
      row.human.title+" · "+placement+coverage,proposalLabel+" · Review only");
    if (windows.length) {
      const list=document.createElement("ul");
      list.setAttribute("aria-label","Proposed times for this item");
      const show=value=>date ? new Intl.DateTimeFormat(undefined,{timeZone:date.zone,month:"short",day:"numeric",
        hour:"numeric",minute:"2-digit",...(value%60000 ? {second:"2-digit"} : {}),
        timeZoneName:"shortOffset"}).format(new Date(value)) : calendarTimeLabel(value);
      for (const {first,last} of windows.slice(0,8)) {
        const line=document.createElement("li");
        line.textContent=show(first)+" to "+show(last);
        list.append(line);
      }
      card.append(list);
      if (windows.length>8) {
        const more=document.createElement("p");
        more.textContent=(windows.length-8)+" more proposed blocks for this item.";
        card.append(more);
      }
    }
    offerAdmittedDatePlacement(card,expected,current,ticket);
  } catch {
    if (current()) unavailable();
  } finally {
    if (ticket===chatTicket) { chatBusy=false; updateCompanionControls(); }
  }
}

async function readReviewedPlanning(current) {
  const setupGeneration = accountSetupGeneration;
  const currentView = () => current() && setupGeneration === accountSetupGeneration;
  const metadata = await request({cmd:"review-inspect", limit:50});
  if (!currentView()) return;
  if (!Array.isArray(metadata.items)) { addNote("Reviewed planning could not be inspected."); return; }
  const ids = metadata.items.filter(row => row.forgotten === 0 && typeof row.id === "string").map(row => row.id);
  const read = await request({cmd:"review-read", ids});
  if (currentView()) renderReviewedPlanning(read, metadata, currentView);
}

function offerSavedPlanningWindows(item, current) {
  const generation = accountSetupGeneration;
  const currentView = () => generation === accountSetupGeneration && current();
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Review saved work windows";
  button.addEventListener("click", async () => {
    if (!currentView() || button.disabled || chatBusy || startBusy || attachmentBusy || obligationBusy ||
        asrBusy || microphone?.active) return;
    button.disabled = true;
    try {
      await planningPreferenceAction("list");
    } finally {
      if (currentView()) button.disabled = false;
    }
  });
  item.append(button);
}

function offerExactPlanningItem(item, expected, current, ticket) {
  const generation = accountSetupGeneration;
  const currentView = () => generation === accountSetupGeneration && current();
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Inspect this planning item";
  button.setAttribute("aria-label","Inspect "+expected.title);
  localSourceAction(button,()=>inspectExactPlanningItem(expected,currentView,ticket),currentView);
  item.append(button);
}

async function inspectExactPlanningItem(expected, current, ticket) {
  const setupGeneration = accountSetupGeneration;
  const currentView = () => current() && setupGeneration === accountSetupGeneration;
  chatBusy = true;
  updateCompanionControls();
  try {
    const result = await request({cmd:"review-read",ids:[expected.id]});
    if (!currentView()) return;
    const row = result?.rows?.[0];
    if (result?.authority !== "proposal-only" || !Array.isArray(result.rows) || result.rows.length !== 1 ||
        !Array.isArray(result.omitted) || result.omitted.length || row?.id !== expected.id ||
        row.human?.title !== expected.title || row.human?.role !== expected.role ||
        row.standing !== "human-admitted-planning" || typeof row.quote !== "string" || !row.normalized ||
        !localPlanKeys(row.citation,Object.keys(expected.citation)) ||
        !Object.keys(expected.citation).every(key => row.citation[key] === expected.citation[key])) {
      addNote("This planning item is no longer available from the reviewed source. Ask for a fresh proposal.");
      return;
    }
    renderReviewedPlanning(result,{items:[],truncated:false},currentView);
  } catch {
    if (currentView()) addNote("The planning item could not be read.");
  } finally {
    if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
  }
}

function offerReviewedPlanningInputs(item, current, ticket) {
  const generation = accountSetupGeneration;
  const currentView = () => generation === accountSetupGeneration && current();
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Inspect reviewed planning inputs";
  button.addEventListener("click", async () => {
    if (chatBusy || attachmentBusy || obligationBusy || asrBusy || microphone?.active) return;
    if (!currentView()) {
      button.disabled = true;
      return;
    }
    chatBusy = true;
    updateCompanionControls();
    try {
      await readReviewedPlanning(currentView);
    } catch {
      if (currentView()) addNote("Reviewed planning could not be read.");
    } finally {
      if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
    }
  });
  item.append(button);
  return button;
}

function renderReviewedPlanning(result, metadata, current) {
  if (!Array.isArray(result.rows) || !Array.isArray(result.omitted)) { addNote("Reviewed planning could not be read."); return; }
  const item = addEntry("chat-model","VANCE",result.rows.length ? "Reviewed planning inputs in this local store:" : "No eligible reviewed inputs were returned from this bounded local selection.","Source-checked at read · Human planning labels, not verified account facts");
  for (const row of result.rows) {
    const summary = document.createElement("p");
    const availability = row.human.role==="response-awaited" ?
      (row.response_resolution ? "Marked resolved in local planning" : "Marked in review · No work time assigned") :
      row.normalized.schedule_eligible ? "available for a proposed plan" :
      "needs more review: " + row.normalized.ineligible_reasons.map(planningReason).join(", ");
    summary.textContent = row.human.title + " · " + planningRole(row.human.role) + " · " + availability;
    if (row.human.work_key) summary.textContent += " · Your relation: " + row.human.work_key + " (roles remain separate)";
    const quote = document.createElement("blockquote"); quote.textContent = row.quote;
    item.append(summary,quote);
    if (result.authority==="proposal-only" && row.standing==="human-admitted-planning" &&
        contactUUID(row.id) && row.normalized.schedule_eligible===true && row.human.state==="open" &&
        typeof row.human.title==="string" && typeof row.citation?.source_id==="string" &&
        reviewedSourceDigest(row.citation)!==null && Number.isSafeInteger(row.citation.grant_generation) &&
        row.citation.grant_generation>=1) {
      const rowActions=document.createElement("div");
      rowActions.setAttribute("role","group");
      rowActions.setAttribute("aria-label","Placement for "+row.human.title);
      const ticket=chatTicket;
      offerExactItemPlacement(rowActions,row,current,ticket);
      item.append(rowActions);
    }
    offerReviewedDecision(item,row,current);
    offerReviewedResponseResolution(item,row,current);
    offerPlanningInputRemoval(item, row, current);
    offerPlanningEstimate(item,row,current);
  }
  if (result.omitted.length) { const missing = document.createElement("p"); missing.textContent = result.omitted.length + " selected record(s) are unavailable or have lost their source permission."; item.append(missing); }
  if (metadata.truncated) { const more = document.createElement("p"); more.textContent = "Only the first 50 metadata records were inspected; this is not a complete inventory."; item.append(more); }
  appendEvidence(item,{metadata,read:result},"Reviewed inputs & source evidence");
}

function reviewedSourceDigest(citation) {
  const resource=["canvas-assignment-field-v1","gmail-decoded-part-v1"].includes(citation?.basis);
  const digest=resource ? citation?.resource_sha256 : citation?.sha256;
  return typeof digest==="string" && /^[a-f0-9]{64}$/.test(digest) ? digest : null;
}

function validEstimateRow(row) {
  const normalized=row?.normalized, citation=row?.citation;
  return contactUUID(row?.id) && row.standing==="human-admitted-planning" &&
    typeof row.human?.title==="string" && normalized?.schedule_eligible===true &&
    normalized.state==="open" && !["exam-sitting","fixed-event"].includes(normalized.role) &&
    Number.isInteger(normalized.minutes) && normalized.minutes>=1 && normalized.minutes<=2880 &&
    reviewedSourceDigest(citation)!==null && Number.isSafeInteger(citation.grant_generation) && citation.grant_generation>=1;
}

function standardReviewedDateScope(data,date) {
  const selected=data?.selected_day;
  return matchedReviewedPlanningDateScope({...data,planning_window:{start:selected?.start,end:selected?.end}},date);
}

function offerTwoDatePreview(item,date,current) {
  const generation = accountSetupGeneration;
  const currentView = () => generation === accountSetupGeneration && current();
  const button=document.createElement("button");
  button.type="button";
  button.textContent="Include the following date";
  localSourceAction(button,()=>previewTwoDates(date,currentView),currentView);
  item.append(button);
}

function reviewedDateMilestones(data,periods) {
  const roles=new Set(["assignment-due","registration-deadline","reply-needed","action-request"]);
  const conflictIds=new Set(data.conflicts.flatMap(row=>row.ids));
  const result=periods.map(()=>[]);
  const boundaries=periods.map(({start,end})=>[BigInt(start)*1000n,BigInt(end)*1000n]);
  for (const row of data.rows) {
    const h=row.human, n=row.normalized;
    if (!roles.has(h?.role) || conflictIds.has(row.id) || h.state==="complete" || h.applicability!=="applicable") continue;
    if (row.standing!=="human-admitted-planning" || reviewedSourceDigest(row.citation)===null ||
        typeof row.citation?.source_id!=="string" || !Number.isSafeInteger(row.citation.grant_generation) ||
        row.citation.grant_generation<1 || !n || !["title","role","applicability","state","time_form","date","signup"]
          .every(key=>h[key]===n[key]) || !["open","blocked"].includes(h.state) ||
        !["not-required","pending","unknown"].includes(h.signup)) return null;
    let entry=null, index;
    if (h.time_form==="date") {
      index=periods.findIndex(scope=>scope.day===h.date);
      if (index===-1) continue;
      if (h.deadline!==null || n.deadline!==null) return null;
      entry={row,when:null};
    } else if (h.time_form==="instant") {
      if (h.deadline===null && n.deadline===null) continue;
      const when=calendarInstantMicros(h.deadline);
      if (when===null || when!==calendarInstantMicros(n.deadline)) return null;
      index=boundaries.findIndex(([lower,upper])=>when>=lower && when<upper);
      if (index===-1) continue;
      entry={row,when};
    }
    if (entry) result[index].push(entry);
  }
  for (const rows of result) rows.sort((a,b)=>{
    if (a.when===b.when) return a.row.human.title.localeCompare(b.row.human.title);
    if (a.when===null) return 1;
    if (b.when===null) return -1;
    return a.when<b.when ? -1 : 1;
  });
  return result;
}

const reviewedMilestonePreviewLimit = 8;

function reviewedMilestoneText(row,when,zone) {
  const h=row.human;
  const exact=when===null ? "Date only; time unresolved" :
    "Due "+new Intl.DateTimeFormat(undefined,{timeZone:zone,hour:"numeric",minute:"2-digit",
      ...(when%60000000n ? {second:"2-digit"} : {}),timeZoneName:"shortOffset"}).format(new Date(Number(when/1000n)));
  const status=h.state==="blocked" ? " · Blocked in your review" : "";
  const signup=h.signup==="pending" ? " · Signup pending" : h.signup==="unknown" ? " · Signup unknown" : "";
  return h.title+" · "+planningRole(h.role)+" · "+exact+status+signup;
}

function appendReviewedDateMilestones(item,rows,zone,current,ticket,{
  showConflicts=false,limit=reviewedMilestonePreviewLimit,revised=null,
}={}) {
  if (!rows.length) return;
  const details=document.createElement("details"), summary=document.createElement("summary");
  summary.textContent="Reviewed deadlines and dated items · "+rows.length;
  const list=document.createElement("ul");
  for (const {row,when} of rows.slice(0,limit)) {
    const h=row.human, line=document.createElement("li");
    line.textContent=reviewedMilestoneText(row,when,zone)+(revised?.has(row.id) ? " · Revised deadline" : "");
    offerExactPlanningItem(line,{id:row.id,title:h.title,role:h.role,citation:{...row.citation}},current,ticket);
    list.append(line);
  }
  details.append(summary,list);
  const note=document.createElement("p");
  note.textContent=(rows.length>limit ? (rows.length-limit)+" more dated items. " : "")+
    "These times come from current reviews. A deadline is separate from proposed work time."+
    (showConflicts ? " Related claims in conflict appear under What still needs attention." : "");
  details.append(note);
  item.append(details);
}

function currentDeadlineIntent(text) {
  return /^what(?:['’]s| is) due (today|tomorrow)(?: in ([A-Za-z0-9_+/-]{1,80}))?[.!?]?$/i.exec(text.trim());
}

function reviewedDeadlineDay(input,zone) {
  const offsets={yesterday:-1,today:0,tomorrow:1,"seven-days-ago":-7};
  if (!Object.hasOwn(offsets,input)) return validReviewedDateChoice(input,zone) ? input : null;
  try {
    const parts=new Intl.DateTimeFormat("en-CA",{timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit"})
      .formatToParts(new Date());
    const fields=Object.fromEntries(parts.map(part=>[part.type,part.value]));
    const today=fields.year+"-"+fields.month+"-"+fields.day;
    const day=new Date(Date.parse(today+"T00:00:00Z")+offsets[input]*86400000).toISOString().slice(0,10);
    return validReviewedDateChoice(day,zone) ? day : null;
  } catch {return null;}
}

function offerBriefingDeadlineWindows(item,current) {
  const generation = accountSetupGeneration;
  const currentView = () => generation === accountSetupGeneration && current();
  const options=[
    ["Review upcoming deadlines","today",false],
    ["Review deadlines from the previous seven days","seven-days-ago",true],
  ];
  for (const [label,relative,pastWeek] of options) {
    const button=document.createElement("button");
    button.type="button";
    button.textContent=label;
    localSourceAction(button,()=>{
      const zone=Intl.DateTimeFormat().resolvedOptions().timeZone;
      const day=reviewedDeadlineDay(relative,zone);
      if (!day) {
        addNote("Use a named time zone in your deadline request.");
        return;
      }
      return previewReviewedDeadlineDate({day,zone},currentView,{week:true,pastWeek});
    },currentView);
    item.append(button);
  }
}

function reviewedDeadlineWeekScopes(data,date,first) {
  if (!Array.isArray(data.following_dates) || data.following_dates.length!==6) return null;
  const scopes=[{...first,day:date.day}];
  for (const [index,entry] of data.following_dates.entries()) {
    const day=new Date(Date.parse(date.day+"T00:00:00Z")+(index+1)*86400000).toISOString().slice(0,10);
    const scope=standardReviewedDateScope({selected_day:entry},{day,zone:date.zone});
    if (!scope || scope.todayRemaining || scopes[scopes.length-1].end!==scope.start) return null;
    scopes.push({...scope,day});
  }
  return scopes;
}

function offerPlanFromReviewedDeadlineDate(item,day,zone,current) {
  const button=document.createElement("button");
  button.type="button";
  button.textContent="Preview work for this date";
  button.setAttribute("aria-label","Preview work for "+day+" in "+zone);
  localSourceAction(button,()=>planOnReviewedDate(day,zone,{isOpen:current}),current);
  item.append(button);
}

function reviewedDeadlineComparison(grouped) {
  const rows=new Map(), relations=new Map();
  for (const {row,when} of grouped.flat()) {
    const key=row.comparison_key;
    const entry={id:row.id,due:when===null ? row.human.date : when.toString()};
    rows.set(row.id,entry);
    if (key) relations.set(key,relations.has(key) ? null : entry);
  }
  return {rows,relations};
}

function reviewedDeadlineChanges(previous,current) {
  let added=0, left=0;
  const revised=new Set();
  const linked=new Set();
  for (const [key,after] of current.relations) {
    const before=previous.relations.get(key);
    if (!before || !after || before.id===after.id || before.due===after.due ||
        current.rows.has(before.id) || previous.rows.has(after.id)) continue;
    revised.add(after.id);
    linked.add(before.id);
    linked.add(after.id);
  }
  for (const id of current.rows.keys()) if (!previous.rows.has(id) && !linked.has(id)) added++;
  for (const id of previous.rows.keys()) if (!current.rows.has(id) && !linked.has(id)) left++;
  const summary=added || left || revised.size ?
    "Compared with the previous view: "+(revised.size ? revised.size+" with a revised deadline, " : "")+
      added+" newly visible, "+left+" no longer shown. Items can leave this view as time passes or reviews change." :
    "The same reviewed deadlines are visible.";
  return {summary,revised};
}

function offerAllReviewedDeadlineDate(item,date,current) {
  const button=document.createElement("button");
  button.type="button";
  button.textContent="Review all deadlines for this date";
  button.setAttribute("aria-label","Review all deadlines for "+date.day+" in "+date.zone);
  localSourceAction(button,()=>previewReviewedDeadlineDate(date,current,{expanded:true}),current);
  item.append(button);
}

function showReviewedDeadlineConflicts(item,claims,current,ticket) {
  const details=document.createElement("details"), heading=document.createElement("summary");
  heading.textContent="Inspect conflicting deadline claims";
  const list=document.createElement("ul");
  for (const claim of claims) {
    const row=document.createElement("li");
    row.textContent=claim.title+" · "+planningRole(claim.role);
    offerExactPlanningItem(row,claim,current,ticket);
    list.append(row);
  }
  details.append(heading,list);
  item.append(details);
}

async function previewReviewedDeadlineDate(date,current,{week=false,pastWeek=false,previous=null,expanded=false,smsOrigin=null}={}) {
  const ticket=chatTicket, setupGeneration=accountSetupGeneration;
  const sameView=()=>ticket===chatTicket && setupGeneration===accountSetupGeneration;
  const active=()=>sameView() && current();
  const refuse=()=>addNote(week ?
    "I couldn’t confirm this seven-day deadline window. Start a new seven-day view if the local date changed." :
    "I couldn’t confirm the reviewed deadlines for that date. Choose a date within seven days of today.");
  chatBusy=true;
  updateCompanionControls();
  try {
    const cmd=pastWeek ? "reviewed-deadlines-previous-seven" :
      week ? "reviewed-deadlines-next-seven" : "reviewed-deadlines-on-date";
    const plan=await request({cmd,...date});
    if (!active()) return;
    if (smsOrigin) {
      const matched = await matchesCurrentSMSReceipt(smsOrigin.inbound, smsOrigin.body, active);
      if (!active()) return;
      if (!matched) {addNote("The original SMS is no longer available for this deadline review.");return;}
    }
    if (plan?.status==="rejected" && plan.reason==="agent-context-too-large") {
      const card=addEntry("chat-assistant","Reviewed deadlines",
        "The complete list exceeds this view’s size limit. "+(week ? "Check one date at a time." : "Choose another date."),
        date.zone+" · Local review");
      offerReviewedDatePicker(card,sameView,{label:"Check a different deadline date",
        initialDate:date,dateLabelText:"Deadline date",preview:(chosen,stillOpen)=>previewReviewedDeadlineDate(chosen,stillOpen)});
      return;
    }
    const data=plan?.data, scope=standardReviewedDateScope(data,date);
    if (!validReviewedDayPlan(plan) || !scope || (pastWeek && scope.todayRemaining) || !Array.isArray(plan.effects) || plan.effects.length ||
        !Array.isArray(data.effects) || data.effects.length) {refuse();return;}
    const bounds=(value,max)=>Number.isSafeInteger(value) && value>=0 && value<=max;
    const fields=["coverage","rows","omitted_count","conflicts_count","authority","effects","selected_day"];
    if (week) fields.push("following_dates");
    if (Object.hasOwn(data,"conflicting_items")) fields.push("conflicting_items");
    if (!localPlanKeys(data,fields) ||
        data.coverage!=="reviewed-deadlines" || data.authority!=="proposal-only" ||
        !Array.isArray(data.rows) || data.rows.length>100 ||
        !data.rows.every(row=>contactUUID(row?.id) && (!Object.hasOwn(row,"comparison_key") ||
          (week && !pastWeek && typeof row.comparison_key==="string" && /^[a-f0-9]{64}$/.test(row.comparison_key)))) ||
        new Set(data.rows.map(row=>row.id)).size!==data.rows.length ||
        !bounds(data.omitted_count,100) || !bounds(data.conflicts_count,4950)) {refuse();return;}
    const claims=data.conflicting_items;
    if (Object.hasOwn(data,"conflicting_items")) {
      const validRole=role=>["assignment-due","registration-deadline","reply-needed","action-request"].includes(role);
      if (!data.conflicts_count || !Array.isArray(claims) || !claims.length ||
          claims.length+data.rows.length>100 || claims.some(claim=>
            !localPlanKeys(claim,["id","title","role","citation"]) || !contactUUID(claim.id) ||
            typeof claim.title!=="string" || !claim.title.trim() || utf8Size(claim.title)>256 ||
            !validRole(claim.role) || reviewedSourceDigest(claim.citation)===null ||
            typeof claim.citation?.source_id!=="string" || !Number.isSafeInteger(claim.citation.grant_generation) ||
            claim.citation.grant_generation<1) ||
          new Set([...data.rows,...claims].map(row=>row.id)).size!==data.rows.length+claims.length) {refuse();return;}
    }
    const scopes=week ? reviewedDeadlineWeekScopes(data,date,scope) : [{...scope,day:date.day}];
    const grouped=scopes && reviewedDateMilestones({...data,conflicts:[]},scopes);
    if (!grouped || grouped.reduce((n,rows)=>n+rows.length,0)!==data.rows.length) {refuse();return;}
    const coverage=(data.omitted_count===1 ? "One reviewed input was unavailable. " :
      data.omitted_count ? data.omitted_count+" reviewed inputs were unavailable. " : "")+
      (data.conflicts_count ? data.conflicts_count+" related claims conflict; their due times were left out. " : "")+
      (data.rows.length ? "Only applicable, current reviews appear here." :
        "No applicable dated item appeared in the current reviews.");
    const dates=week ? date.day+" through "+scopes[scopes.length-1].day : date.day;
    const historical=pastWeek || (!week && date.day<reviewedDeadlineDay("today",date.zone));
    const item=addEntry("chat-assistant","Reviewed deadlines · "+dates,
      coverage+(pastWeek ? " This covers the seven dates before today." : historical ? " This is a past date." : "")+
        (historical ? " Open and blocked reviews are included." : "")+" This view does not check other sources.",date.zone+
        (scope.todayRemaining ? (week ? " · Starts with the rest of today" : " · Rest of the selected date") : "")+" · Local review");
    const published=()=>sameView() && (!smsOrigin || (active() && item.isConnected));
    if (smsOrigin) {
      trackSMSReceiptEntry(item, smsOrigin);
      if (smsOrigin.reply) {
        const lines = grouped[0].slice(0,reviewedMilestonePreviewLimit)
          .map(({row,when})=>reviewedMilestoneText(row,when,date.zone));
        const remaining = grouped[0].length - lines.length;
        const summary = ["Reviewed deadlines · "+dates+" · "+date.zone, coverage, ...lines,
          ...(remaining ? [remaining+" more reviewed items in VANCE."] : [])].join("\n");
        attachSMSAnswerReply(item,smsOrigin,ticket,summary,{sourceBody:smsOrigin.body});
      }
    }
    let revised=null;
    if (week && !pastWeek) {
      const visible=reviewedDeadlineComparison(grouped);
      if (previous) {
        const comparison=document.createElement("p");
        const changes=reviewedDeadlineChanges(previous,visible);
        comparison.textContent=changes.summary;
        revised=changes.revised;
        item.append(comparison);
      }
      const refresh=document.createElement("button");
      refresh.type="button";
      refresh.textContent="Check this deadline window for changes";
      localSourceAction(refresh,()=>previewReviewedDeadlineDate(date,published,{week:true,previous:visible}),published);
      item.append(refresh);
    }
    for (const [index,milestones] of grouped.entries()) {
      if (!week) {
        appendReviewedDateMilestones(item,milestones,date.zone,published,ticket,
          {limit:expanded ? data.rows.length : reviewedMilestonePreviewLimit});
        if (!expanded && milestones.length>reviewedMilestonePreviewLimit) {
          offerAllReviewedDeadlineDate(item,date,published);
        }
        if (!historical) offerPlanFromReviewedDeadlineDate(item,date.day,date.zone,published);
      } else if (milestones.length) {
        const section=document.createElement("section"), heading=document.createElement("h4");
        heading.textContent=scopes[index].day;
        section.append(heading);
        appendReviewedDateMilestones(section,milestones,date.zone,published,ticket,{revised});
        if (milestones.length>reviewedMilestonePreviewLimit) {
          offerAllReviewedDeadlineDate(section,{day:scopes[index].day,zone:date.zone},published);
        }
        if (!historical) offerPlanFromReviewedDeadlineDate(section,scopes[index].day,date.zone,published);
        item.append(section);
      }
    }
    if (claims) showReviewedDeadlineConflicts(item,claims,published,ticket);
    offerReviewedDatePicker(item,published,{label:"Check a different deadline date",
      initialDate:date,dateLabelText:"Deadline date",preview:(chosen,stillOpen)=>previewReviewedDeadlineDate(chosen,stillOpen)});
  } catch {if(active())refuse();}
  finally {if(ticket===chatTicket){chatBusy=false;updateCompanionControls();}}
}

function reviewedTwoDateScopes(data,date) {
  const dayAfter=new Date(Date.parse(date.day+"T00:00:00Z")+86400000).toISOString().slice(0,10);
  const first=standardReviewedDateScope(data,date);
  const second=standardReviewedDateScope({selected_day:data?.following_day},{day:dayAfter,zone:date.zone});
  return first && second && first.end===second.start && !second.todayRemaining ? {first,second,dayAfter} : null;
}

async function previewTwoDates(date,current) {
  const ticket=chatTicket, setupGeneration=accountSetupGeneration;
  const active=()=>ticket===chatTicket && setupGeneration===accountSetupGeneration && current();
  const unavailable=()=>addNote("Couldn’t preview both dates. Choose today or one of the next six dates as the start and check the time zone.");
  chatBusy=true; updateCompanionControls();
  try {
    const plan=await request({cmd:"reviewed-plan-two-dates",...date});
    if (!active()) return;
    const data=plan?.data;
    const scopes=reviewedTwoDateScopes(data,date);
    if (!validReviewedDayPlan(plan) || !Array.isArray(plan.effects) || plan.effects.length ||
        !Array.isArray(data?.effects) || data.effects.length || !scopes) { unavailable(); return; }
    const {first,second,dayAfter}=scopes;
    if (data.coverage==="no reviewed rows selected") { addNote(reviewedPlanReply(plan)); return; }
    const proposal=data.proposal;
    if (proposal?.authority!=="proposal-only" || !Array.isArray(proposal.blocks) ||
        proposal.blocks.length>3220 || !Array.isArray(proposal.unmet) || !Array.isArray(data.rows) ||
        data.rows.length>100 || !Array.isArray(data.omitted) || !Array.isArray(data.ineligible) ||
        !Array.isArray(data.conflicts) || !Array.isArray(proposal.hard_conflicts)) { unavailable(); return; }
    const gaps=selectedDateGapLines(data);
    if (gaps===null) { unavailable(); return; }
    const milestones=reviewedDateMilestones(data,[{...first,day:date.day},{...second,day:dayAfter}]);
    if (milestones===null) { unavailable(); return; }
    const reviewed=new Map(data.rows.map(row=>[row?.id,row]));
    if (reviewed.size!==data.rows.length || !data.rows.every(row=>contactUUID(row?.id)) ||
        proposal.unmet.length>100 || data.omitted.length>100 || data.ineligible.length>100 ||
        data.conflicts.length>4950 || proposal.hard_conflicts.length>4950) { unavailable(); return; }
    const work=[], fixed=[], placed=new Map();
    for (const block of proposal.blocks) {
      const row=reviewed.get(block?.id);
      if (!row || row.standing!=="human-admitted-planning" || block.title!==row.human?.title ||
          typeof block.title!=="string" || !localWindowTime(block.start,false) || !localWindowTime(block.end,false) ||
          !["work","fixed"].includes(block.kind)) { unavailable(); return; }
      const from=Date.parse(block.start), to=Date.parse(block.end);
      if (!(from<to && from<second.end && to>first.start)) { unavailable(); return; }
      const span={from,to,title:block.title};
      if (block.kind==="fixed") {
        if (!["fixed-event","exam-sitting"].includes(row.normalized?.role) ||
            calendarInstantMicros(row.normalized.start)!==BigInt(from)*1000n ||
            calendarInstantMicros(row.normalized.end)!==BigInt(to)*1000n) { unavailable(); return; }
        fixed.push(span);
        continue;
      }
      const minutes=(to-from)/60000;
      const admitted=row.normalized;
      const earliest=calendarInstantMicros(admitted?.earliest), deadline=calendarInstantMicros(admitted?.deadline);
      if (!validEstimateRow(row) || !Number.isInteger(minutes) || earliest===null || deadline===null ||
          from<first.start || to>second.end || BigInt(from)*1000n<earliest ||
          BigInt(to)*1000n>deadline) { unavailable(); return; }
      const total=(placed.get(block.id) || 0)+minutes;
      if (total>admitted.minutes) { unavailable(); return; }
      placed.set(block.id,total);
      work.push(span);
    }
    work.sort((a,b)=>a.from-b.from);
    if (work.some((span,index)=>(index>0 && work[index-1].to>span.from) ||
        fixed.some(block=>span.from<block.to && span.to>block.from))) { unavailable(); return; }
    const card=addEntry("chat-assistant","Proposed two days · "+date.day+" and "+dayAfter,
      [...placed.values()].reduce((sum,minutes)=>sum+minutes,0)+" minutes of flexible work across both dates. "+
      proposal.unmet.length+(proposal.unmet.length===1 ? " work item still needs time or review. " :
        " work items still need time or review. ")+data.omitted.length+
      " reviewed inputs are unavailable. "+data.ineligible.length+" inputs need planning details. "+
      data.conflicts.length+" related-input conflicts and "+proposal.hard_conflicts.length+" fixed overlaps.",
      date.zone+" · One reviewed estimate per item across both dates · Review only");
    const formatter=new Intl.DateTimeFormat(undefined,{timeZone:date.zone,month:"short",day:"numeric",
      hour:"numeric",minute:"2-digit",timeZoneName:"shortOffset"});
    for (const [index,[label,scope]] of [[date.day,first],[dayAfter,second]].entries()) {
      const section=document.createElement("section"), heading=document.createElement("h4");
      heading.textContent=label+(scope.todayRemaining ? " · Rest of this date" : "");
      const duration=work.reduce((total,span)=>total+
        Math.max(0,Math.min(span.to,scope.end)-Math.max(span.from,scope.start)),0);
      const summary=document.createElement("p");
      const seconds=(duration/1000)%60;
      summary.textContent=Math.floor(duration/60000)+" minutes"+(seconds ? " "+seconds+" seconds" : "")+" of proposed work.";
      section.append(heading,summary);
      const spans=[...fixed.map(span=>({...span,kind:"fixed"})),...work.map(span=>({...span,kind:"work"}))]
        .filter(span=>span.from<scope.end && span.to>scope.start).sort((a,b)=>a.from-b.from);
      const list=document.createElement("ul");
      for (const span of spans.slice(0,10)) {
        const line=document.createElement("li");
        line.textContent=formatter.format(new Date(Math.max(span.from,scope.start)))+" to "+
          formatter.format(new Date(Math.min(span.to,scope.end)))+" · "+span.title+
          (span.kind==="fixed" ? " (fixed)" : " (proposed work)");
        list.append(line);
      }
      if (spans.length) section.append(list);
      if (!spans.length || spans.length>10) {
        const note=document.createElement("p");
        note.textContent=spans.length ? (spans.length-10)+" more proposed blocks on this date." : "No time blocks in the reviewed proposal.";
        section.append(note);
      }
      appendReviewedDateMilestones(section,milestones[index],date.zone,active,ticket,{showConflicts:true});
      card.append(section);
    }
    if (gaps.length) {
      const detail=document.createElement("details"), heading=document.createElement("summary");
      heading.textContent="What still needs attention";
      const list=document.createElement("ul");
      for (const gap of gaps.slice(0,8)) {
        const row=document.createElement("li");
        row.textContent=gap;
        list.append(row);
      }
      detail.append(heading,list);
      if (gaps.length>8) {
        const remaining=document.createElement("p");
        remaining.textContent=(gaps.length-8)+" more planning gaps.";
        detail.append(remaining);
      }
      offerReviewedPlanningInputs(detail,active,ticket);
      card.append(detail);
    }
  } catch {
    if (active()) unavailable();
  } finally {
    if (ticket===chatTicket) { chatBusy=false; updateCompanionControls(); }
  }
}

function offerNextDateAlternatives(item,data,date,current) {
  const midnight=Date.parse(date.day+"T00:00:00Z"), end=Date.parse(data.selected_day?.end);
  if (!Number.isFinite(midnight) || !Number.isFinite(end) || !Array.isArray(data.rows) ||
      !Array.isArray(data.proposal?.unmet) || !Array.isArray(data.conflicts)) return;
  const nextDay=new Date(midnight+86400000).toISOString().slice(0,10);
  const rows=new Map(data.rows.map(row=>[row?.id,row]));
  const candidates=data.proposal.unmet.filter(gap=>gap?.reason==="capacity" &&
    Number.isInteger(gap.remaining_minutes) && gap.remaining_minutes>0).map(gap=>rows.get(gap.id))
    .filter(row=>validEstimateRow(row) && calendarInstantMicros(row.normalized.deadline)!==null &&
      Date.parse(row.normalized.deadline)>end)
    .sort((a,b)=>Date.parse(a.normalized.deadline)-Date.parse(b.normalized.deadline));
  if (!candidates.length) return;
  const details=document.createElement("details"), heading=document.createElement("summary");
  heading.textContent="Check the next date for work that did not fit";
  details.append(heading);
  const selectedDate={day:nextDay,zone:date.zone};
  for (const row of candidates.slice(0,4)) {
    const button=document.createElement("button");
    button.type="button"; button.textContent="Check "+row.human.title+" on "+nextDay;
    localSourceAction(button,()=>previewNextDateAlternative(row,selectedDate,current),current);
    details.append(button);
  }
  if (candidates.length>4) {
    const more=document.createElement("p");
    more.textContent=(candidates.length-4)+" more items may have time before their deadline.";
    details.append(more);
  }
  item.append(details);
}

async function previewNextDateAlternative(expected,date,current) {
  const ticket=chatTicket;
  const refused=()=>addNote("The next date or this reviewed item is no longer available for comparison.");
  chatBusy=true; updateCompanionControls();
  try {
    const result=await request({cmd:"reviewed-plan-on-date",...date});
    if (!current()) return;
    const data=result?.data, proposal=data?.proposal;
    const scope=standardReviewedDateScope(data,date);
    if (!validReviewedDayPlan(result) || !scope || !Array.isArray(result.effects) || result.effects.length ||
        !Array.isArray(data.effects) || data.effects.length || proposal?.authority!=="proposal-only" ||
        !Array.isArray(data.rows) || !Array.isArray(proposal.blocks) || proposal.blocks.length>200 ||
        !Array.isArray(data.omitted) || data.omitted.length>100 || !Array.isArray(data.conflicts) || data.conflicts.some(conflict=>conflict?.ids?.includes(expected.id))) {
      refused(); return;
    }
    const matches=data.rows.filter(row=>row?.id===expected.id);
    const row=matches[0], citation=expected.citation;
    if (matches.length!==1 || !validEstimateRow(row) || row.human.title!==expected.human.title ||
        !["minutes","earliest","deadline","role","priority"].every(key=>row.normalized[key]===expected.normalized[key]) ||
        !localPlanKeys(row.citation,Object.keys(citation)) ||
        !Object.keys(citation).every(key=>row.citation[key]===citation[key])) {
      refused(); return;
    }
    const after=Date.parse(row.normalized.earliest), due=Date.parse(row.normalized.deadline);
    if (!Number.isFinite(after) || !Number.isFinite(due) || due<=scope.start || after>=scope.end) {
      refused(); return;
    }
    const windows=[], fixed=[];
    let minutes=0;
    for (const block of proposal.blocks) {
      if (block?.kind==="fixed") {
        if (!localWindowTime(block.start,false) || !localWindowTime(block.end,false) ||
            Date.parse(block.start)>=Date.parse(block.end)) { refused(); return; }
        fixed.push([Date.parse(block.start),Date.parse(block.end)]);
      }
      if (block?.id!==row.id) continue;
      if (block.kind!=="work" || block.title!==row.human.title ||
          !localWindowTime(block.start,false) || !localWindowTime(block.end,false)) { refused(); return; }
      const first=Date.parse(block.start), last=Date.parse(block.end), span=(last-first)/60000;
      if (!Number.isInteger(span) || span<=0 || first<Math.max(after,scope.start) || last>Math.min(due,scope.end)) {
        refused(); return;
      }
      windows.push({first,last});
      minutes+=span;
    }
    windows.sort((a,b)=>a.first-b.first);
    if (minutes>row.normalized.minutes || windows.some((span,index)=>
        (index>0 && span.first<windows[index-1].last) ||
        fixed.some(([start,end])=>start<span.last && end>span.first))) {
      refused(); return;
    }
    const body=row.human.title+" · "+minutes+" of "+row.normalized.minutes+
      " estimated minutes fit on this date. The existing deadline is "+calendarTimeLabel(due,date.zone)+
      ". This is a separate option. Use it in place of the earlier proposal, or account for any work already completed before combining dates."+
      (data.omitted.length ? " Some reviewed inputs are unavailable, so coverage is partial." : "");
    const card=addEntry("chat-assistant","Another date to consider · "+date.day,body,
      date.zone+" · Current reviewed inputs · No deadline or calendar changed");
    if (windows.length) {
      const list=document.createElement("ul");
      list.setAttribute("aria-label","Proposed work times for this item");
      const format=new Intl.DateTimeFormat(undefined,{timeZone:date.zone,month:"short",day:"numeric",
        hour:"numeric",minute:"2-digit",timeZoneName:"shortOffset"});
      for (const {first,last} of windows.slice(0,8)) {
        const line=document.createElement("li");
        line.textContent=format.format(new Date(first))+" to "+format.format(new Date(last));
        list.append(line);
      }
      card.append(list);
      if (windows.length>8) {
        const more=document.createElement("p");
        more.textContent=(windows.length-8)+" more proposed work blocks for this item.";
        card.append(more);
      }
    }
  } catch {
    if (current()) refused();
  } finally {
    if (ticket===chatTicket) { chatBusy=false; updateCompanionControls(); }
  }
}

function datedComparisonProjection(plan,date) {
  const data=plan?.data, proposal=data?.proposal;
  if (!validReviewedDayPlan(plan) || !Array.isArray(plan.effects) || plan.effects.length ||
      !Array.isArray(data?.effects) || data.effects.length) return null;
  const scope=standardReviewedDateScope(data,date);
  if (!scope) return null;
  scope.midnight=Date.parse(data.selected_day.day_start);
  if (data.coverage==="no reviewed rows selected" && localPlanKeys(data,["coverage","effects","selected_day"]))
    return {scope,rows:new Map(),work:new Map(),fixed:new Map(),omitted:null};
  if (!Array.isArray(data.rows) || data.rows.length>100 || !Array.isArray(data.omitted) || data.omitted.length>100 ||
      !Array.isArray(proposal?.blocks) || proposal.blocks.length>200 || proposal.authority!=="proposal-only" ||
      ["work_exclusion","fixed_buffer_minutes","focus_break","work_estimate"].some(key=>Object.hasOwn(proposal,key))) return null;
  const rows=new Map();
  for (const row of data.rows) {
    if (!contactUUID(row?.id) || rows.has(row.id) || typeof row.human?.title!=="string" ||
        row.human.title.length>256 || row.standing!=="human-admitted-planning") return null;
    rows.set(row.id,row.human.title);
  }
  const work=new Map(), fixed=new Map(), occupied=[];
  for (const block of proposal.blocks) {
    if (!rows.has(block?.id) || rows.get(block.id)!==block.title ||
        !localWindowTime(block.start,false) || !localWindowTime(block.end,false) ||
        !["work","fixed"].includes(block.kind)) return null;
    const first=Date.parse(block.start), last=Date.parse(block.end);
    if (!(first<last && first<scope.end && last>scope.start)) return null;
    if (block.kind==="fixed") {
      if (fixed.has(block.id) || work.has(block.id)) return null;
      fixed.set(block.id,{first,last});
    } else {
      const minutes=(last-first)/60000;
      if (fixed.has(block.id) || !Number.isInteger(minutes) || first<scope.start || last>scope.end) return null;
      const previous=work.get(block.id);
      const spans=previous?.spans || [];
      spans.push([first,last]);
      work.set(block.id,{first:Math.min(first,previous?.first ?? first),minutes:minutes+(previous?.minutes || 0),spans});
      occupied.push([first,last]);
    }
  }
  occupied.sort((a,b)=>a[0]-b[0]);
  if (occupied.some((span,i)=>(i>0 && occupied[i-1][1]>span[0]) ||
      [...fixed.values()].some(block=>span[0]<block.last && span[1]>block.first))) return null;
  for (const workItem of work.values()) workItem.spans.sort((a,b)=>a[0]-b[0]);
  return {scope,rows,work,fixed,omitted:data.omitted.length};
}

function datedComparisonRemainder(snapshot,start) {
  if (start===snapshot.scope.start) return snapshot;
  const work=new Map();
  for (const [id,item] of snapshot.work) {
    const spans=item.spans.filter(([,end])=>end>start).map(([first,end])=>[Math.max(start,first),end]);
    if (spans.length) work.set(id,{first:spans[0][0],minutes:spans.reduce((n,[first,end])=>n+(end-first)/60000,0),spans});
  }
  const fixed=new Map([...snapshot.fixed].filter(([,item])=>item.last>start));
  return {...snapshot,work,fixed};
}

function offerDatedPlanComparison(item,plan,date,current) {
  const candidate=datedComparisonProjection(plan,date);
  if (!candidate) return;
  // Keep only the previous proposal's time and identifiers in this chat card.
  const baseline={...candidate,rows:new Set(candidate.rows.keys())};
  const compare=document.createElement("button");
  compare.type="button"; compare.textContent="Compare with a fresh proposal";
  const ticket=chatTicket;
  const run=async()=>{
    if (!current() || chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy || microphone?.active) return;
    chatBusy=true; updateCompanionControls();
    try {
      const reply=await request({cmd:"reviewed-plan-on-date",...date});
      if (!current()) return;
      const fresh=datedComparisonProjection(reply,date);
      if (!fresh || fresh.scope.midnight!==baseline.scope.midnight || fresh.scope.end!==baseline.scope.end ||
          fresh.scope.start<baseline.scope.start) {
        addNote("The same planning date and a valid remaining window are required to compare.");
        return;
      }
      const prior=datedComparisonRemainder(baseline,fresh.scope.start);
      const shortened=prior!==baseline;
      const approximate=value=>Number.isInteger(value) ? String(value) : "about "+value.toFixed(1);
      const added=[...fresh.rows.keys()].filter(id=>!baseline.rows.has(id)).length;
      const removed=[...baseline.rows].filter(id=>!fresh.rows.has(id)).length;
      const total=work=>[...work.values()].reduce((n,row)=>n+row.minutes,0);
      const currentChanges=[];
      const formatter=new Intl.DateTimeFormat(undefined,{timeZone:date.zone,month:"short",day:"numeric",
        hour:"numeric",minute:"2-digit",timeZoneName:"shortOffset"});
      for (const [id,title] of fresh.rows) {
        const before=prior.work.get(id), after=fresh.work.get(id);
        const oldFixed=prior.fixed.get(id), newFixed=fresh.fixed.get(id);
        if (JSON.stringify(before)!==JSON.stringify(after)) {
          const time=value=>formatter.format(new Date(value));
          let line=title+" · "+approximate(before?.minutes || 0)+" → "+approximate(after?.minutes || 0)+" proposed minutes";
          if (before?.first!==after?.first)
            line+=" · First start: "+(before ? time(before.first) : "none")+" → "+(after ? time(after.first) : "none");
          else if (before?.minutes===after?.minutes) line+=" · Work blocks moved within the day";
          currentChanges.push(line);
        }
        if (JSON.stringify(oldFixed)!==JSON.stringify(newFixed))
          currentChanges.push(title+" · Fixed commitment differs in the fresh proposal; no event was moved by this comparison.");
      }
      const lines=[
        approximate(total(prior.work))+" → "+approximate(total(fresh.work))+" flexible minutes proposed · "+
          prior.fixed.size+" → "+fresh.fixed.size+" fixed commitments.",
        added+" reviewed inputs newly in scope · "+removed+" no longer in scope · "+
          (fresh.omitted===null ? "no reviewed inputs selected now." : fresh.omitted+" unavailable or stale now.")
      ];
      if (shortened) {
        lines.unshift("Time has passed since the earlier proposal. Both sets of blocks are compared from "+
          formatter.format(new Date(fresh.scope.start))+" onward. Scope counts can change as deadlines and events pass.");
      }
      if (!added && !removed && !currentChanges.length && baseline.omitted===fresh.omitted)
        lines.push("No differences appeared in which items were in scope or in their proposed time blocks.");
      const card=addEntry("chat-assistant","Reviewed plan changes · "+date.day,lines.join("\n\n"),
        date.zone+" · Earlier proposal in this chat compared with current reviewed inputs · No calendar changed");
      if (currentChanges.length) {
        const list=document.createElement("ul");
        list.setAttribute("aria-label","Changed times for still-reviewed items");
        for (const description of currentChanges.slice(0,8)) {
          const row=document.createElement("li");
          row.textContent=description; list.append(row);
        }
        card.append(list);
        if (currentChanges.length>8) {
          const note=document.createElement("p");
          note.textContent=(currentChanges.length-8)+" more time changes.";
          card.append(note);
        }
      }
    } catch {
      if (current()) addNote("The fresh local proposal was unavailable.");
    } finally {
      if (ticket===chatTicket) { chatBusy=false; updateCompanionControls(); }
    }
  };
  activeDatedPlanComparison={ticket,date:{...date},compare:run};
  localSourceAction(compare,run,current);
  item.append(compare);
}

function offerDatedWorkEstimates(item,data,current,selectedDate) {
  if (!Array.isArray(data.rows) || !Array.isArray(data.conflicts)) return;
  const conflicts=new Set(data.conflicts.flatMap(row=>Array.isArray(row.ids)?row.ids:[]));
  const start=Date.parse(data.selected_day?.start), end=Date.parse(data.selected_day?.end);
  const rows=data.rows.filter(row=>validEstimateRow(row) && !conflicts.has(row.id) &&
    Date.parse(row.normalized.earliest)<end &&
    (row.normalized.deadline===null || Date.parse(row.normalized.deadline)>start));
  if (!rows.length) return;
  const details=document.createElement("details"), heading=document.createElement("summary");
  heading.textContent="Preview a different estimate for this date";
  details.append(heading);
  for (const row of rows.slice(0,8)) {
    const group=document.createElement("div"), title=document.createElement("p");
    const due=row.normalized.deadline;
    title.textContent=row.human.title+" · "+row.normalized.minutes+" minutes"+
      (calendarInstantMicros(due)!==null ? " · Due "+calendarTimeLabel(due,selectedDate.zone) : "");
    group.append(title);
    offerPlanningEstimate(group,row,current,selectedDate);
    details.append(group);
  }
  if (rows.length>8) {
    const note=document.createElement("p");
    note.textContent=(rows.length-8)+" more eligible items. Inspect reviewed planning inputs to see all available items.";
    details.append(note);
  }
  item.append(details);
}

function offerPlanningEstimate(item,row,current,selectedDate=null) {
  if (!validEstimateRow(row)) return;
  const generation = accountSetupGeneration;
  const currentView = () => generation === accountSetupGeneration && current();
  const normalized=row.normalized, citation=row.citation;
  const open=document.createElement("button");
  open.type="button";
  open.textContent="Try a different work estimate";
  open.setAttribute("aria-label","Try a different work estimate for "+row.human.title);
  open.addEventListener("click",()=>{
    if (!currentView() || open.disabled || chatBusy || startBusy || obligationBusy ||
        attachmentBusy || asrBusy || microphone?.active) return;
    open.disabled=true;
    let closed=false;
    const form=document.createElement("form"), label=document.createElement("label"),
      input=document.createElement("input"), preview=document.createElement("button"),
      cancel=document.createElement("button"), status=document.createElement("p");
    label.textContent="New minutes for "+row.human.title+" (currently "+normalized.minutes+") ";
    input.type="number"; input.min="1"; input.max="2880"; input.step="1"; input.required=true;
    label.append(input);
    preview.type="submit"; preview.textContent="Preview estimate";
    cancel.type="button"; cancel.textContent="Close estimate";
    status.setAttribute("role","status");
    const active=()=>!closed && currentView();
    cancel.addEventListener("click",()=>{
      closed=true; form.remove();
      if (currentView()) { open.disabled=false; open.focus?.(); }
    });
    form.addEventListener("submit",async event=>{
      event.preventDefault();
      if (!active() || preview.disabled || chatBusy || startBusy || obligationBusy ||
          attachmentBusy || asrBusy || microphone?.active) return;
      const minutes=Number(input.value);
      if (!Number.isInteger(minutes) || minutes<1 || minutes>2880 || minutes===normalized.minutes) {
        status.textContent="Choose a different estimate from 1 to 2,880 minutes.";
        return;
      }
      preview.disabled=true; status.textContent="";
      try {
        await previewWorkEstimate(row.human.title,{id:row.id,expected_minutes:normalized.minutes,minutes,
          source_sha256:reviewedSourceDigest(citation),generation:citation.grant_generation},active,selectedDate);
      } finally { if (active()) preview.disabled=false; }
    });
    form.append(label,preview,cancel,status);
    item.append(form); input.focus?.();
  });
  item.append(open);
}

async function previewWorkEstimate(title,choice,current,selectedDate) {
  const ticket=chatTicket, active=()=>ticket===chatTicket && current();
  const refuse=()=>addNote("This work estimate could not be previewed from the current reviewed item. Inspect it again for a fresh proposal.");
  chatBusy=true; updateCompanionControls();
  try {
    const command=selectedDate ? {cmd:"reviewed-plan-on-date-work-estimate",...selectedDate,...choice} :
      {cmd:"reviewed-day-work-estimate",...choice};
    const plan=await request(command);
    if (!active()) return;
    const data=plan?.data, proposal=data?.proposal, impact=proposal?.work_estimate_impact,
      echo=proposal?.work_estimate;
    const scope=selectedDate ? matchedReviewedPlanningDateScope(data,selectedDate) : reviewedPlanHorizon(plan);
    const maxMinutes=scope ? Math.ceil((scope.end-scope.start)/60000) : 0;
    if (!validReviewedDayPlan(plan) || !Array.isArray(plan.effects) || plan.effects.length ||
        !Array.isArray(data?.effects) || data.effects.length || proposal?.authority!=="proposal-only" || !scope ||
        !localPlanKeys(echo,[...Object.keys(choice),"previous_placed","proposed_placed"]) ||
        !Object.keys(choice).every(key=>echo[key]===choice[key]) ||
        !localPlanKeys(impact,["standard_work_minutes","buffered_work_minutes",
          "work_items_starting_later","work_items_without_a_block"]) ||
        !Array.isArray(proposal.blocks) || !Array.isArray(data.rows)) { refuse(); return; }
    const row=data.rows.find(row=>row?.id===choice.id);
    if (row?.human?.title!==title || row?.normalized?.minutes!==choice.expected_minutes ||
        reviewedSourceDigest(row?.citation)!==choice.source_sha256 || row?.citation?.grant_generation!==choice.generation ||
        [[echo.previous_placed,choice.expected_minutes],[echo.proposed_placed,choice.minutes],
         [impact.standard_work_minutes,maxMinutes],[impact.buffered_work_minutes,maxMinutes],
         [impact.work_items_starting_later,100],[impact.work_items_without_a_block,100]].some(
          ([n,max])=>!Number.isInteger(n)||n<0||n>max)) { refuse(); return; }
    let total=0,selected=0;
    const work=[], fixed=[];
    for (const block of proposal.blocks) {
      if (!localWindowTime(block?.start,false) || !localWindowTime(block?.end,false) ||
          !["fixed","work"].includes(block?.kind)) { refuse(); return; }
      const first=Date.parse(block.start), last=Date.parse(block.end);
      if (first>=last) { refuse(); return; }
      if (block.kind==="fixed") {
        fixed.push({first,last});
        continue;
      }
      const duration=(last-first)/60000;
      if (!Number.isInteger(duration) || first<scope.start || last>scope.end) { refuse(); return; }
      work.push({first,last});
      total+=duration;
      if (block.id===choice.id) selected+=duration;
    }
    work.sort((a,b)=>a.first-b.first);
    if (total!==impact.buffered_work_minutes || selected!==echo.proposed_placed ||
        work.some((span,index)=>(index>0 && span.first<work[index-1].last) ||
          fixed.some(event=>span.first<event.last && event.first<span.last))) { refuse(); return; }
    const changes = (impact.work_items_starting_later ? " " + impact.work_items_starting_later +
      (impact.work_items_starting_later===1 ? " work item starts later." : " work items start later.") : "") +
      (impact.work_items_without_a_block ? " " + impact.work_items_without_a_block +
      (impact.work_items_without_a_block===1 ? " work item loses its proposed slot." : " work items lose their proposed slots.") : "");
    const card=addEntry("chat-assistant","Work estimate preview"+(selectedDate ? " · "+selectedDate.day : ""),
      title+" · "+choice.expected_minutes+" → "+choice.minutes+" estimated minutes. "+echo.previous_placed+
      " → "+echo.proposed_placed+" minutes fit for this item. "+impact.standard_work_minutes+" → "+
      impact.buffered_work_minutes+" total minutes fit."+changes+"\n\n"+reviewedPlanReply(plan),
      (selectedDate ? selectedDate.zone+" · " : "")+"One local proposal · The reviewed estimate was not changed");
    appendEvidence(card,data,"Plan inputs & evidence");
  } catch {
    if (active()) refuse();
  } finally {
    if (ticket===chatTicket) { chatBusy=false; updateCompanionControls(); }
  }
}

function reviewedDecisionValue(value) {
  const keys=["date","title","options","selected","rationale"];
  if (!localPlanKeys(value,value?.support ? [...keys,"support"] : keys)) return false;
  if (value.support && !validDecisionSupport(value.support)) return false;
  const text=(value,limit,multiline=false)=>typeof value==="string" && value.trim() &&
    utf8Size(value)!==null && utf8Size(value)<=limit &&
    !/[\p{Cc}\p{Cf}]/u.test(multiline ? value.replaceAll("\n","") : value);
  return typeof value.date==="string" && validReviewedDateChoice(value.date,"UTC") &&
    text(value.title,120) && text(value.rationale,1024,true) && Array.isArray(value.options) &&
    value.options.length===2 && value.options.every(option=>text(option,256)) &&
    value.options[0].trim()!==value.options[1].trim() && [0,1].includes(value.selected);
}

function validDecisionSupport(value) {
  return localPlanKeys(value,["id","source_sha256","generation"]) &&
    contactUUID(value.id) && typeof value.source_sha256==="string" &&
    /^[a-f0-9]{64}$/.test(value.source_sha256) && Number.isSafeInteger(value.generation) && value.generation>=1;
}

function decisionSourceMatchesSupport(source,proof) {
  return !!source && source.id===proof.id && typeof source.title==="string" &&
    typeof source.role==="string" && source.citation?.grant_generation===proof.generation &&
    reviewedSourceDigest(source.citation)===proof.source_sha256;
}

function offerDecisionSupportingSource(form,proof,active,ticket,model,previous) {
  const open=document.createElement("button"), field=document.createElement("select"), status=document.createElement("p");
  const label=document.createElement("label");
  open.type="button";
  open.textContent="Find a supporting review";
  label.textContent="Supporting review";
  field.setAttribute("aria-label","Supporting review");
  status.setAttribute("role","status");
  const choices=new Map();
  const applyOptions=(entries,selected)=>{
    choices.clear();
    field.replaceChildren();
    const empty=document.createElement("option");
    empty.value="";
    empty.textContent="No additional review";
    field.append(empty);
    for (const [index,entry] of entries.entries()) {
      const {id,source_sha256,generation,title,role,unavailable}=entry;
      choices.set(id,{proof:{id,source_sha256,generation},title,role,unavailable});
      const option=document.createElement("option");
      option.value=id;
      option.textContent=(index+1)+". "+title+" · "+planningRole(role)+(unavailable ? " · Unavailable" : "");
      field.append(option);
    }
    field.value=choices.has(selected) ? selected : "";
  };
  const saved=previous?.decision.support;
  const savedSource=previous?.support_source;
  const initial=saved && savedSource ? {...saved,title:savedSource.title,role:savedSource.role} : null;
  applyOptions(initial ? [initial] : [],initial?.id);
  localSourceAction(open,async()=>{
    chatBusy=true;
    updateCompanionControls();
    try {
      const result=await request({cmd:"review-decision-candidates",...proof});
      if (!active()) return;
      if (result?.status!=="review-decision-candidates" || !Array.isArray(result.effects) || result.effects.length ||
          !Array.isArray(result.entries) || result.entries.length>100 || typeof result.truncated!=="boolean" ||
          new Set(result.entries.map(entry=>entry?.id)).size!==result.entries.length ||
          result.entries.some(entry=>!entry || !validDecisionSupport({
            id:entry.id,source_sha256:entry.source_sha256,generation:entry.generation
          }) || entry.id===proof.id || typeof entry.title!=="string" || typeof entry.role!=="string")) {
        status.textContent="Supporting reviews could not be confirmed.";
        return;
      }
      const selected=field.value;
      const prior=choices.get(selected);
      const entries=[...result.entries];
      const unavailable=prior && !entries.some(entry=>entry.id===selected);
      if (unavailable) entries.push({...prior.proof,title:prior.title,role:prior.role,unavailable:true});
      applyOptions(entries,selected);
      status.textContent=unavailable ? "Choose another review or remove the unavailable supporting review." :
        result.truncated ? "The list is limited to recent reviewed items." :
        entries.length ? "Choose one supporting review." : "No additional current reviews are available.";
    } catch {
      if (active()) status.textContent="Supporting reviews could not be confirmed.";
    } finally {
      if (ticket===chatTicket && model===modelTicket) {
        chatBusy=false;
        updateCompanionControls();
      }
    }
  },active);
  label.append(field);
  form.append(open,label,status);
  return ()=>choices.get(field.value) ?? null;
}

function showDecisionValue(item,decision) {
  const name=document.createElement("p");
  name.textContent=decision.title+" · "+decision.date;
  const options=document.createElement("ol");
  for (const [index,value] of decision.options.entries()) {
    const row=document.createElement("li");
    row.textContent=value+(index===decision.selected ? " · Chosen" : "");
    options.append(row);
  }
  const rationale=document.createElement("p");
  rationale.textContent="Rationale · "+decision.rationale;
  item.append(name,options,rationale);
}

function offerReviewedDecision(item,row,current,previous=null) {
  const source_sha256=reviewedSourceDigest(row.citation), generation=row.citation?.grant_generation;
  if (!contactUUID(row.id) || !source_sha256 || !Number.isSafeInteger(generation) || generation<1) return;
  const open=document.createElement("button"), panel=document.createElement("div");
  open.type="button";
  open.textContent=previous ? "Revise this decision" : "Record a decision with this source";
  const ticket=chatTicket, model=modelTicket;
  let formGeneration=0, committed=false;
  const active=()=>!committed && current() && ticket===chatTicket && model===modelTicket;
  localSourceAction(open,async()=>{
    const version=++formGeneration;
    panel.replaceChildren();
    chatBusy=true;
    updateCompanionControls();
    try {
      const proof={id:row.id,source_sha256,generation};
      const result=await request({cmd:"review-decision-prepare",...proof});
      if (!active()) return;
      if (result?.status!=="review-decision-ready" || result.id!==row.id ||
          result.source_sha256!==source_sha256 || result.generation!==generation ||
          !contactUUID(result.store_epoch) || previous && result.store_epoch!==previous.store_epoch ||
          !Array.isArray(result.effects) || result.effects.length) {
        addNote("The source for this decision could not be confirmed.");
        return;
      }
      renderDecisionForm(panel,row,{...proof,store_epoch:result.store_epoch},
                         ()=>active() && version===formGeneration,ticket,model,previous,
                         ()=>{if (previous) {committed=true;open.disabled=true;}});
    } catch {
      if (active()) addNote("The source for this decision could not be confirmed.");
    } finally {
      if (ticket===chatTicket && model===modelTicket) {
        chatBusy=false;
        updateCompanionControls();
      }
    }
  },active);
  item.append(open,panel);
}

function renderDecisionForm(panel,row,proof,active,ticket,model,previous,onSaved) {
  const form=document.createElement("div"), status=document.createElement("p");
  status.setAttribute("role","status");
  const inputs={};
  for (const [key,label,type] of [
    ["title","Decision title","text"],["date","Decision date","date"],["first","First option","text"],
    ["second","Second option","text"],["rationale","Rationale","textarea"]
  ]) {
    const field=document.createElement(type==="textarea" ? "textarea" : "input");
    if (type!=="textarea") field.type=type;
    field.setAttribute("aria-label",label);
    field.value="";
    const wrapper=document.createElement("label");
    wrapper.textContent=label;
    wrapper.append(field);
    form.append(wrapper);
    inputs[key]=field;
  }
  const choice=document.createElement("select");
  choice.setAttribute("aria-label","Chosen option");
  for (const [value,label] of [["","Choose an option"],["0","First option"],["1","Second option"]]) {
    const option=document.createElement("option");
    option.value=value;
    option.textContent=label;
    choice.append(option);
  }
  choice.value="";
  if (previous) {
    const value=previous.decision;
    inputs.title.value=value.title;
    inputs.date.value=value.date;
    inputs.first.value=value.options[0];
    inputs.second.value=value.options[1];
    inputs.rationale.value=value.rationale;
    choice.value=String(value.selected);
  }
  const review=document.createElement("button"), cancel=document.createElement("button");
  review.type=cancel.type="button";
  review.textContent="Review decision";
  cancel.textContent="Cancel decision";
  const source=document.createElement("p");
  source.textContent="Linked reviewed source · "+row.human.title+
    (previous ? " · The earlier decision remains in history." : "");
  form.append(choice);
  const getSupport=offerDecisionSupportingSource(form,proof,active,ticket,model,previous);
  form.append(review,cancel,status);
  panel.replaceChildren(source,form);
  let editing=true, previewGeneration=0;
  const discard=()=>{
    if (!active() || chatBusy) return;
    editing=false;
    previewGeneration++;
    panel.replaceChildren();
  };
  cancel.addEventListener("click",discard);
  review.addEventListener("click",()=>{
    if (!active() || chatBusy || !editing) return;
    const decision={title:inputs.title.value,date:inputs.date.value,options:[inputs.first.value,inputs.second.value],
      selected:choice.value==="" ? -1 : Number(choice.value),rationale:inputs.rationale.value};
    const support=getSupport();
    if (support?.unavailable) {
      status.textContent="Choose another review or remove the unavailable supporting review.";
      return;
    }
    if (support) decision.support=support.proof;
    if (!reviewedDecisionValue(decision)) {
      status.textContent="Enter a title, date, two distinct options, a choice, and a rationale.";
      return;
    }
    editing=false;
    const version=++previewGeneration;
    const previewCurrent=()=>active() && !editing && version===previewGeneration;
    const preview=document.createElement("div");
    showDecisionValue(preview,decision);
    if (support) {
      const linked=document.createElement("p");
      linked.textContent="Supporting review · "+support.title;
      preview.append(linked);
    }
    const save=document.createElement("button"), edit=document.createElement("button"), close=document.createElement("button");
    save.type=edit.type=close.type="button";
    save.textContent="Save reviewed decision";
    edit.textContent="Edit decision";
    close.textContent="Cancel decision";
    close.addEventListener("click",()=>{if (previewCurrent()) discard();});
    edit.addEventListener("click",()=>{
      if (!previewCurrent() || chatBusy) return;
      editing=true;
      previewGeneration++;
      status.textContent="";
      panel.replaceChildren(source,form);
    });
    localSourceAction(save,async()=>{
      chatBusy=true;
      updateCompanionControls();
      try {
        const payload=previous ? {cmd:"review-decision-revise",supersedes:previous.id} : {cmd:"review-decision-save"};
        const result=await request({...payload,...proof,decision,human_confirmed:true});
        if (!previewCurrent()) return;
        if (result?.status==="review-decision-saved" && contactUUID(result.id) && result.review_id===proof.id &&
            result.store_epoch===proof.store_epoch && result.supersedes===previous?.id &&
            Array.isArray(result.effects) && !result.effects.length) {
          const saved=document.createElement("p");
          saved.textContent=previous ? "Revised decision saved locally. Ask to show reviewed decisions to see both versions." :
            "Decision saved locally. Ask to show reviewed decisions to revisit it.";
          previewGeneration++;
          panel.replaceChildren(saved);
          onSaved();
        } else addNote("The decision could not be confirmed. Check your reviewed decisions before trying again.");
      } catch {
        if (active()) addNote("The decision could not be confirmed. Check your reviewed decisions before trying again.");
      } finally {
        if (ticket===chatTicket && model===modelTicket) {
          chatBusy=false;
          updateCompanionControls();
        }
      }
    },previewCurrent);
    preview.append(save,edit,close);
    panel.replaceChildren(source,preview);
  });
}

let activeReviewedDecisionList = null;

async function showReviewedDecisions(view) {
  const ticket=chatTicket, model=modelTicket;
  const setupGeneration = accountSetupGeneration;
  const active=()=>ticket===chatTicket && model===modelTicket && setupGeneration===accountSetupGeneration;
  const list={ticket,entries:[],current:()=>active() && activeReviewedDecisionList===list};
  activeReviewedDecisionList=list;
  const current=list.current;
  chatBusy=true;
  updateCompanionControls();
  try {
    const result=await request({cmd:"review-decision-list"});
    if (!current()) return;
    if (result?.status!=="review-decisions" || !Array.isArray(result.effects) || result.effects.length ||
        !Array.isArray(result.entries) || result.entries.length>100 ||
        !Number.isInteger(result.unavailable) || result.unavailable<0 ||
        result.entries.length+result.unavailable>100 || typeof result.truncated!=="boolean" ||
        new Set(result.entries.map(entry=>entry?.id)).size!==result.entries.length ||
        result.entries.some(entry=>!contactUUID(entry?.id) || !contactUUID(entry.store_epoch) ||
          !reviewedDecisionValue(entry.decision) || !contactUUID(entry.source?.id) ||
          typeof entry.superseded!=="boolean" || typeof entry.alternative!=="boolean" ||
          entry.supersedes!==null && !contactUUID(entry.supersedes) ||
          typeof entry.source.title!=="string" || typeof entry.source.role!=="string" ||
          !reviewedSourceDigest(entry.source.citation) ||
          (entry.decision.support ?
            !decisionSourceMatchesSupport(entry.support_source,entry.decision.support) ||
            entry.support_source.id===entry.source.id : entry.support_source!==undefined))) {
      addNote("Reviewed decisions could not be confirmed.");
      return;
    }
    list.entries=result.entries.filter(entry=>view==="all" || entry.superseded===(view==="history"));
    const heading=view==="history" ? "Reviewed decision history" : view==="current" ? "Current reviewed decisions" : "Reviewed decisions";
    const item=addEntry("chat-assistant",heading,
      list.entries.length ? "Inspect a listed source or type ‘Inspect reviewed decision 1 primary source’." :
        (view==="history" ? "No superseded decisions with current evidence." : "No current reviewed decisions."),
      "Local records · Sources checked at read");
    for (const [index,entry] of list.entries.entries()) {
      const section=document.createElement("section");
      const number=document.createElement("h3");
      number.textContent="Decision "+(index+1);
      section.append(number);
      showDecisionValue(section,entry.decision);
      const source=document.createElement("p");
      source.textContent="Linked reviewed source · "+entry.source.title;
      section.append(source);
      if (entry.superseded || entry.supersedes || entry.alternative) {
        const history=document.createElement("p");
        history.textContent=entry.superseded ? "Superseded decision" :
          (entry.supersedes ? "Revised decision. " : "")+
          (entry.alternative ? "Another current decision with this title, date and source chose a different option." : "");
        section.append(history);
      }
      offerExactPlanningItem(section,entry.source,current,ticket);
      if (entry.support_source) {
        const supporting=document.createElement("p");
        supporting.textContent="Supporting review · "+entry.support_source.title;
        offerExactPlanningItem(supporting,entry.support_source,current,ticket);
        section.append(supporting);
      }
      if (!entry.superseded) offerReviewedDecision(section,
        {id:entry.source.id,human:{title:entry.source.title},citation:entry.source.citation},current,entry);
      offerReviewedDecisionRemoval(section,entry,current,ticket,()=>{list.entries[index]=null;});
      item.append(section);
    }
    if (result.unavailable || result.truncated) {
      const note=document.createElement("p");
      note.textContent=(result.unavailable ? result.unavailable+(result.unavailable===1 ? " linked decision is unavailable. " : " linked decisions are unavailable. ") : "")+
        (result.truncated ? "The list is limited to 100 decisions." : "");
      item.append(note);
    }
  } catch {
    if (current()) addNote("Reviewed decisions could not be confirmed.");
  } finally {
    if (ticket===chatTicket && model===modelTicket) {
      chatBusy=false;
      updateCompanionControls();
    }
  }
}

function offerReviewedDecisionRemoval(section,entry,current,ticket,onRemoved) {
  const open=document.createElement("button"), panel=document.createElement("div");
  open.type="button";
  open.textContent="Remove this decision";
  open.addEventListener("click",()=>{
    if (!current() || open.disabled || chatBusy) return;
    open.disabled=true;
    const label=document.createElement("p"), confirm=document.createElement("button"), cancel=document.createElement("button");
    label.textContent="Remove “"+entry.decision.title+"” from the decision list?";
    confirm.type=cancel.type="button";
    confirm.textContent="Confirm decision removal";
    cancel.textContent="Keep decision";
    cancel.addEventListener("click",()=>{
      if (current() && !chatBusy) {panel.replaceChildren();open.disabled=false;}
    });
    localSourceAction(confirm,async()=>{
      chatBusy=true;
      updateCompanionControls();
      try {
        const result=await request({cmd:"review-decision-forget",id:entry.id,store_epoch:entry.store_epoch,human_confirmed:true});
        if (!current()) return;
        if (result?.status==="review-decision-forgotten" && result.id===entry.id && result.purge==="not-run" &&
            Array.isArray(result.effects) && !result.effects.length) {
          section.remove();
          onRemoved();
          addNote("Decision removed from retrieval. The linked review was kept.");
        } else addNote("Decision removal could not be confirmed.");
      } catch {
        if (current()) addNote("Decision removal could not be confirmed.");
      } finally {
        if (ticket===chatTicket) {
          chatBusy=false;
          updateCompanionControls();
        }
      }
    },current);
    panel.replaceChildren(label,confirm,cancel);
  });
  section.append(open,panel);
}

function offerReviewedResponseResolution(item,row,current) {
  const source_sha256=reviewedSourceDigest(row.citation);
  const generation=row.citation?.grant_generation;
  const store_epoch=row.response_store_epoch;
  if (row.human.role!=="response-awaited" || row.response_resolution ||
      !["open","blocked"].includes(row.human.state) || !contactUUID(row.id) ||
      !source_sha256 || !Number.isSafeInteger(generation) || generation<1 || !contactUUID(store_epoch)) return;
  const open=document.createElement("button");
  open.type="button";
  open.textContent="Mark response resolved";
  open.setAttribute("aria-label","Mark response resolved: "+row.human.title);
  const panel=document.createElement("div"), status=document.createElement("p");
  status.setAttribute("role","status");
  const ticket=chatTicket, model=modelTicket;
  let responseResolved = false;
  const active=()=>current() && ticket===chatTicket && model===modelTicket;
  const available=()=>active() && !chatBusy && !startBusy && !obligationBusy &&
    !attachmentBusy && !asrBusy && !microphone?.active;
  open.addEventListener("click",()=>{
    if (!available() || open.disabled) return;
    open.disabled=true;
    const summary=document.createElement("p");
    summary.textContent="Mark the response for “"+row.human.title+"” resolved in local planning? Its reviewed evidence stays available.";
    const confirm=document.createElement("button"), cancel=document.createElement("button");
    confirm.type=cancel.type="button";
    confirm.textContent="Confirm resolved";
    cancel.textContent="Keep awaiting response";
    cancel.addEventListener("click",()=>{
      if (!available() || cancel.disabled) return;
      cancel.disabled=confirm.disabled=true;
      panel.replaceChildren();
      open.disabled=false;
      open.focus?.();
    });
    confirm.addEventListener("click",async()=>{
      if (!available() || confirm.disabled) return;
      confirm.disabled=cancel.disabled=true;
      panel.replaceChildren();
      chatBusy=true;
      updateCompanionControls();
      const unconfirmed="The resolution could not be confirmed. Reopen the reviewed item before trying again.";
      try {
        const result=await request({cmd:"review-response-resolve",id:row.id,source_sha256,generation,store_epoch,human_confirmed:true});
        if (!active()) return;
        const resolved=result?.id===row.id && result.status==="resolved-by-user" &&
          localWindowTime(result.resolved_at,false) && Array.isArray(result.effects) && result.effects.length===0;
        status.textContent=resolved ? "Marked resolved in local planning. A fresh replies and requests view will omit this item." : unconfirmed;
        if (resolved) {
          responseResolved = true;
          shownFollowUps.delete(row.id);
          activePlanningReviewQueue=null;
          refreshBriefingAfterReviewChange("updated");
        }
      } catch {
        if (active()) status.textContent=unconfirmed;
      } finally {
        if (ticket===chatTicket && model===modelTicket) {
          chatBusy=false;
          updateCompanionControls();
        }
      }
    });
    panel.replaceChildren(summary,confirm,cancel);
    cancel.focus?.();
  });
  item.append(open,panel,status);
  if (row.human.applicability !== "applicable") return;
  const reminderLabel = document.createElement("label"), reminderDay = document.createElement("input");
  const reminderButton = document.createElement("button"), remove = document.createElement("button");
  const reminderStatus = document.createElement("p");
  const canEdit = () => active() && !responseResolved;
  const binding = {id:row.id,source_sha256,generation,store_epoch,human_confirmed:true};
  reminderDay.type = "date";
  reminderDay.setAttribute("aria-label","Follow-up date for "+row.human.title);
  reminderLabel.textContent = "Follow-up date for "+row.human.title+" (this Mac’s time zone)";
  reminderLabel.append(reminderDay);
  reminderButton.type = remove.type = "button";
  reminderButton.textContent = "Set follow-up reminder";
  remove.textContent = "Remove follow-up reminder";
  reminderStatus.setAttribute("role","status");
  function showReminder(reminder) {
    remove.hidden = !reminder;
    reminderDay.value = reminder?.day ?? "";
    reminderStatus.textContent = reminder ?
      "Saved for "+reminder.day+" · "+reminder.zone+". Enable briefing updates to see due reminders." :
      "No follow-up reminder saved.";
  }
  showReminder(row.followup_reminder);
  async function changeReminder(cmd, fields, expected) {
    chatBusy = true;
    updateCompanionControls();
    const uncertain = "The reminder change could not be confirmed. Reopen the reviewed item to check.";
    try {
      const result = await request({cmd,...binding,...fields});
      if (!canEdit()) return;
      if (result?.id !== row.id || result.status !== expected ||
          !Array.isArray(result.effects) || result.effects.length ||
          (fields.day && (result.day !== fields.day || result.zone !== fields.zone))) {
        reminderStatus.textContent = uncertain;
        return;
      }
      if (!fields.day) shownFollowUps.delete(row.id);
      showReminder(fields.day ? fields : null);
    } catch {
      if (canEdit()) reminderStatus.textContent = uncertain;
    } finally {
      if (ticket === chatTicket && model === modelTicket) {
        chatBusy = false;
        updateCompanionControls();
      }
    }
  }
  localSourceAction(reminderButton,async()=>{
    const day = reminderDay.value;
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (!zone || !validReviewedDateChoice(day,zone)) {
      reminderStatus.textContent = "Choose a valid follow-up date.";
      return;
    }
    await changeReminder("review-followup-set",{day,zone},"followup-saved");
  },canEdit);
  localSourceAction(remove,async()=>{
    if (!remove.hidden) await changeReminder("review-followup-remove",{},"followup-removed");
  },canEdit);
  item.append(reminderLabel,reminderButton,remove,reminderStatus);
}

function offerPlanningInputRemoval(item, row, current) {
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(row.id || "")) return;
  const open = document.createElement("button");
  open.type = "button";
  open.textContent = "Remove from planning";
  open.setAttribute("aria-label", "Remove from planning: " + row.human.title);
  const panel = document.createElement("div");
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  let finished = false;
  const ticket = chatTicket;
  const available = () => current() && !chatBusy && !startBusy && !obligationBusy &&
    !attachmentBusy && !asrBusy && !microphone?.active;
  open.addEventListener("click", () => {
    if (finished || !available() || open.disabled) return;
    open.disabled = true;
    status.textContent = "";
    const summary = document.createElement("p");
    summary.textContent = "Remove “" + row.human.title + "” from future plans? VANCE will keep the original source and earlier chat messages.";
    const confirm = document.createElement("button"), cancel = document.createElement("button");
    confirm.type = cancel.type = "button";
    confirm.textContent = "Confirm removal";
    cancel.textContent = "Keep planning input";
    cancel.addEventListener("click", () => {
      if (finished || !available() || cancel.disabled) return;
      confirm.disabled = cancel.disabled = true;
      panel.replaceChildren();
      open.disabled = false;
      open.focus?.();
    });
    confirm.addEventListener("click", async () => {
      if (finished || !available() || confirm.disabled) return;
      finished = true;
      confirm.disabled = cancel.disabled = true;
      chatBusy = true;
      updateCompanionControls();
      panel.replaceChildren();
      const uncertain = "Removal could not be confirmed. Inspect reviewed inputs again before retrying.";
      try {
        const result = await request({cmd:"review-forget", id:row.id});
        if (!current()) return;
        const removed=result?.id===row.id && result.retrieval==="excluded" && result.purge==="not-run";
        status.textContent = removed ? "Removed from future plans."+
          (briefingRefresh?.enabled ? "" : " Ask for a fresh proposal to see the change.") : uncertain;
        if (removed) {
          shownFollowUps.delete(row.id);
          refreshBriefingAfterReviewChange("removed");
        }
      } catch {
        if (current()) status.textContent = uncertain;
      } finally {
        if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
      }
    });
    panel.replaceChildren(summary, confirm, cancel);
    cancel.focus?.();
  });
  item.append(open, panel, status);
}

function planningRole(role) {
  return {"assignment-due":"assignment", "exam-sitting":"exam", "fixed-event":"fixed event", "registration-deadline":"registration deadline", "reply-needed":"reply", "action-request":"requested action", "response-awaited":"awaiting a response"}[role] || "planning item";
}
function planningReason(reason) {
  return {"applicability-unknown":"whether this applies to you", "applicability-contingent":"a condition that needs confirmation", "time-unresolved":"the exact time", "time-date":"a date without an exact time", "signup-pending":"signup still pending", "exam-signup-unknown":"exam registration", "event-signup-unknown":"whether the event needs signup", "event-state-not-open":"whether the event is still open", "minutes-unknown":"a work estimate", "response-awaited":"a response you marked as pending"}[reason] || "planning details";
}


// Explicit local audio: volatile bytes, editable composer, never automatic Send.
function microphoneState(state) {
  const messages = {
    permission:"Requesting microphone permission for this local recording. No transcription or Send yet.",
    starting:"Microphone open; starting the local recorder (at most 10 seconds). No transcription or Send yet.",
    recording:"Recording locally (at most about 47 seconds). Stop to review before transcription. Browser or OS audio processing may apply.",
    stopping:"Microphone released; collecting the bounded recording.",
    ready:"Microphone released. Choose Transcribe below only if you want local recognition; sending remains separate.",
    discarded:"Microphone attempt canceled; captured audio discarded. A late permission result will be released.",
    "permission-denied":"Microphone permission was denied. Typed chat and selected WAV input remain available.",
    "permission-timeout":"Microphone permission is still unresolved; this attempt was canceled. A late stream will be released.",
    "capture-timeout":"Microphone released; recording result was unavailable and discarded.",
    "capture-unavailable":"Microphone capture unavailable; resources released. Typed chat and selected WAV input remain available.",
  };
  document.querySelector("#mic-status").textContent = messages[state] || "Microphone unavailable.";
  document.querySelector("#mic-controls").hidden = !microphone || !microphone.active;
  updateCompanionControls();
}
async function recordMicrophone() {
  if (!microphone || microphone.active || chatBusy || startBusy || attachmentBusy || asrBusy || chatText.value.trim()) return;
  clearASR(true);
  await microphone.start();
  updateCompanionControls();
}
function clearASR(cancelServer) {
  if (microphone) microphone.cancel();
  asrTicket++;
  asrBusy = false;
  pendingASR = null;
  asrFile.value = "";
  document.querySelector("#asr-review").hidden = true;
  document.querySelector("#asr-status").textContent = "Audio selection cleared; no transcript sent.";
  document.querySelector("#asr-confirm").disabled = false;
  updateCompanionControls();
  if (cancelServer) asrCancelPromise = asrCancelPromise.catch(() => {}).then(
    () => request({cmd:"asr-cancel"})
  ).catch(() => { /* Local ticket discards late text; no child-exit claim. */ });
}

function chooseASR() {
  const file = asrFile.files && asrFile.files[0];
  offerASR(file, false);
}

function offerASR(file, captured) {
  clearASR(true);
  const status = document.querySelector("#asr-status");
  if (!file) return;
  if (typeof file.name !== "string" || !/\.wav$/i.test(file.name) ||
      !Number.isInteger(file.size) || file.size < 1 || file.size > 2097152) {
    status.textContent = "Choose one WAV within 2 MiB. Nothing was read or uploaded.";
    return;
  }
  pendingASR = file;
  document.querySelector("#asr-disclosure").textContent = (captured ? "Transcribe this microphone recording on this computer? Capture has stopped. " : "Transcribe the selected audio on this computer? ") + "Mono 16-bit PCM at 22050 Hz, up to 2 MiB (about 47 seconds). No cloud upload or automatic send. The selected-file control does not open a microphone. Text may be wrong: review it before sending. Temporary files are normally removed after the decoder exits; a failed cleanup may leave a local temporary file.";
  document.querySelector("#asr-review").hidden = false;
  status.textContent = captured ? "Recording held in memory only. Nothing uploaded or transcribed; choose Transcribe or Cancel audio." : "Audio selected. Contents have not been read or uploaded.";
}

async function confirmASR() {
  if (!pendingASR || asrBusy || chatBusy || startBusy || attachmentBusy) return;
  const file = pendingASR;
  const ticket = ++asrTicket;
  const revision = composerRevision;
  const original = chatText.value;
  if (original.trim()) {
    document.querySelector("#asr-status").textContent = "Your unsent draft was kept. Clear it before transcribing audio into the composer.";
    return;
  }
  asrBusy = true;
  document.querySelector("#asr-confirm").disabled = true;
  updateCompanionControls();
  const status = document.querySelector("#asr-status");
  status.textContent = "Transcribing locally. Sending is a separate action.";
  try {
    // Await cancellation before preparing a new epoch; no background cancel races it.
    await asrCancelPromise;
    if (ticket !== asrTicket) return;
    await request({cmd:"asr-cancel"});
    if (ticket !== asrTicket) return;
    const prepared = await request({cmd:"asr-prepare"});
    if (ticket !== asrTicket) return;
    if (prepared.status !== "asr-prepared" || typeof prepared.id !== "string" ||
        !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(prepared.id) ||
        !Number.isSafeInteger(prepared.epoch) || prepared.epoch < 0) throw new Error("prepare");
    const bytes = await file.arrayBuffer();
    if (ticket !== asrTicket) return;
    if (bytes.byteLength !== file.size || bytes.byteLength > 2097152) throw new Error("size");
    const response = await fetch("/api/asr-file", {method:"POST", headers:{
      "Content-Type":"audio/wav", "X-Imperium-Session":session,
      "X-Imperium-ASR-Id":prepared.id, "X-Imperium-ASR-Epoch":String(prepared.epoch),
      "X-Imperium-ASR-Acknowledged":"local-only"}, body:bytes});
    const payload = await response.json();
    if (ticket !== asrTicket) return;
    if (!response.ok || payload.status !== "asr-transcript") {
      status.textContent = "Audio not transcribed: " + (payload.reason || "unavailable") + ". Nothing sent.";
      return;
    }
    const size = utf8Size(payload.text);
    if (payload.id !== prepared.id || payload.epoch !== prepared.epoch ||
        typeof payload.text !== "string" || size === null || size > 8192 ||
        !payload.text.trim() || payload.text.includes("\0")) throw new Error("transcript");
    if (revision !== composerRevision || chatText.value !== original) {
      status.textContent = "Your typed edit was kept. The late transcript was discarded; nothing sent.";
      return;
    }
    // Preserve a pre-existing draft. Audio must never silently replace typed work.
    if (original.trim()) {
      status.textContent = "Your existing draft was kept. Clear it and explicitly transcribe again to use audio; nothing sent.";
      return;
    }
    chatText.value = payload.text;
    composerRevision++;
    chatText.focus();
    status.textContent = size > 1024 ? "Transcript inserted for review. Shorten to 1024 UTF-8 bytes before Send; nothing sent." : "Transcript inserted for review. Correct any mistakes, then use Send yourself. Nothing sent.";
    pendingASR = null;
    document.querySelector("#asr-review").hidden = true;
  } catch (_) {
    if (ticket === asrTicket) status.textContent = "Transcription response unavailable. No text sent and no automatic retry. You can explicitly select the audio again.";
  } finally {
    if (ticket === asrTicket) {
      asrBusy = false;
      document.querySelector("#asr-confirm").disabled = false;
      updateCompanionControls();
    }
  }
}

function renderMessagePreview(payload, filename) {
  if (!payload || payload.status !== "gmail-message" || payload.authority !== "supplied-message-claims-only" || payload.schedule_eligible !== false || !Array.isArray(payload.texts) || !Array.isArray(payload.headers) || !Array.isArray(payload.unparsed)) {
    addNote("Message preview unavailable. No inbox was read or email sent."); return;
  }
  const lines = ["Supplied message snapshot: " + filename];
  for (const header of payload.headers) {
    if (["from","to","subject","date"].includes(header.name.toLowerCase())) lines.push(header.name + ": " + header.value);
  }
  lines.push("", "Decoded plain text (unverified message claims):");
  for (const part of payload.texts) lines.push("[" + part.path + "]", part.text);
  if (!payload.texts.length) lines.push("No supported plain-text part was decoded. This does not mean there are no obligations.");
  lines.push("", "Coverage: " + payload.coverage + ". This is one supplied snapshot, not your recent inbox. Reply decisions, obligations and scheduling have not been inferred.");
  if (payload.unparsed.length) lines.push("Not parsed: " + payload.unparsed.map(row => row.path + " (" + row.reason + ")").join(", "));
  const item=addEntry("chat-model","VANCE",lines.join("\n"),"Local message preview · No AI or account connection");
  appendEvidence(item,payload,"Message parts, hashes & source evidence");
  document.querySelector("#chat-transcript").scrollTop=document.querySelector("#chat-transcript").scrollHeight;
}

// One-chat preview only. No packet upload/read/grant route is exposed to this UI.
function clearBrowserSelectionView() {
  if (browserSelectionView) { browserSelectionView.use.disabled = true; browserSelectionView.cancel.disabled = true; }
  browserSelectionView = null;
}

function browserSelectionURL(value) {
  if (typeof value !== "string" || value.length > 4096 || /[^\x21-\x7e]|[?#\\]/.test(value)) return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && value.startsWith(url.origin + "/") ? url : null;
  } catch {
    return null;
  }
}

function validBrowserConsent(value) {
  if (!value || value.status !== "browser-read-consent" || value.scope !== "selected-browser-text" ||
      value.authority !== "local-consent-only" || typeof value.origin !== "string" || value.origin.length > 4096 ||
      !["disabled","active","expired","revoked","closed","clock-refused"].includes(value.phase) ||
      !Number.isSafeInteger(value.generation) || value.generation < 0 ||
      typeof value.remaining_seconds !== "number" || !Number.isFinite(value.remaining_seconds) ||
      value.remaining_seconds < 0 || value.remaining_seconds > 300) return false;
  try { if (new URL(value.origin).origin !== value.origin || !value.origin.startsWith("https://")) return false; }
  catch (_) { return false; }
  return value.phase !== "active" || value.remaining_seconds > 0;
}

function browserConsentWindowOpen(consent, checkedAt) {
  const elapsed = Date.now() - checkedAt;
  return consent.phase === "active" && elapsed >= 0 && elapsed < consent.remaining_seconds * 1000;
}

function clearBrowserConsentView() {
  browserConsentView?.retire();
  browserConsentView = null;
}

async function showBrowserTextConsent(revoke = false, expectedOrigin = null) {
  clearBrowserConsentView();
  clearBrowserSelectionView();
  const ticket = ++chatTicket; chatBusy = true; updateCompanionControls();
  const setupGeneration = accountSetupGeneration;
  const canvasConnectionOptions = expectedOrigin !== null;
  const current = () => ticket === chatTicket &&
    (!canvasConnectionOptions || setupGeneration === accountSetupGeneration);
  try {
    const value = await request({cmd:revoke ? "browser-read-revoke" : "browser-read-status"});
    if (!current()) return;
    if (!validBrowserConsent(value) || (expectedOrigin !== null && value.origin !== expectedOrigin)) { addNote("Browser text permission is unavailable for the requested site. No permission was enabled by this request."); return; }
    if (revoke) { addNote("Browser text preview permission revoked. Pending text was discarded; sources you already saved remain available until you forget them."); return; }
    const item = addEntry("chat-model", "VANCE", "Selected browser text",
      "This controls local text previews, not Chrome, screen or account access.");
    const source = document.createElement("p"); source.textContent = "Configured site: " + value.origin;
    const scope = document.createElement("p"); scope.textContent = "For 5 minutes, allow text you explicitly select from this site to reach a local preview. You must still choose Use to save each source. Page claims stay unverified. Chrome must separately have approved reading permissions; this does not connect an account, observe your screen or enable continuous capture.";
    const state = document.createElement("p");
    const readiness = document.createElement("p");
    readiness.setAttribute("role", "status");
    const review = document.createElement("button");
    review.type = "button";
    review.textContent = "Review waiting selection";
    review.hidden = true;
    review.disabled = true;
    const use = document.createElement("button"); use.type = "button"; use.textContent = "Enable for 5 minutes";
    const cancel = document.createElement("button"); cancel.type = "button";
    let grant = value;
    let checkedAt = Date.now();
    let expiry = null;
    let readinessTimer = null;
    let readinessVersion = 0;
    const stopReadiness = () => {
      readinessVersion++;
      if (readinessTimer !== null) clearTimeout(readinessTimer);
      readinessTimer = null;
      review.hidden = true;
      review.disabled = true;
      readiness.textContent = "";
    };
    const checkReadiness = async (version, observed) => {
      if (browserConsentView !== view || version !== readinessVersion) return;
      if (!chatBusy && !attachmentBusy && !browserSelectionView && document.visibilityState !== "hidden") {
        try {
          const result = await request({cmd:"browser-read-preview-status",
            origin:observed.origin,generation:observed.generation});
          if (browserConsentView !== view || version !== readinessVersion) return;
          if (result?.status !== "browser-selection-readiness-v1" ||
              result.origin !== observed.origin || result.generation !== observed.generation ||
              typeof result.ready !== "boolean") {
            stopReadiness();
            state.textContent = "This permission view is out of date. Check status again.";
            use.disabled = true;
            cancel.disabled = true;
            return;
          }
          const ready = result.ready && !browserSelectionView;
          review.hidden = !ready;
          review.disabled = !ready;
          const message = ready ? "A browser selection is ready for review." : "";
          if (readiness.textContent !== message) readiness.textContent = message;
        } catch {
          if (browserConsentView !== view || version !== readinessVersion) return;
          stopReadiness();
          readiness.textContent = "Selection readiness could not be checked.";
          return;
        }
      }
      readinessTimer = setTimeout(() => checkReadiness(version, observed), 3000);
    };
    const view = {canvasConnectionOptions, retire() {
      stopReadiness();
      if (expiry !== null) clearTimeout(expiry);
      expiry = null;
      use.disabled = true;
      cancel.disabled = true;
    }};
    browserConsentView = view;
    const display = next => {
      stopReadiness();
      grant = next;
      checkedAt = Date.now();
      if (expiry !== null) clearTimeout(expiry);
      expiry = null;
      const active = grant.phase === "active";
      state.textContent = active ? "Active for up to " + Math.ceil(grant.remaining_seconds) + " seconds from this check." :
        "Preview permission: " + grant.phase + ".";
      use.disabled = grant.phase === "closed";
      cancel.disabled = false;
      cancel.textContent = active ? "Revoke now" : "Cancel";
      if (active) {
        expiry = setTimeout(() => {
          if (browserConsentView !== view) return;
          expiry = null;
          stopReadiness();
          state.textContent = "The displayed permission window has ended. Check status before relying on it.";
          use.disabled = true;
          cancel.disabled = true;
        }, Math.ceil(grant.remaining_seconds * 1000));
        const version = readinessVersion;
        const observed = grant;
        readinessTimer = setTimeout(() => checkReadiness(version, observed), 0);
      }
    };
    display(value);
    review.addEventListener("click", async () => {
      if (browserConsentView !== view || review.disabled || chatBusy || attachmentBusy) return;
      review.hidden = true;
      review.disabled = true;
      readiness.textContent = "";
      const observed = grant;
      const observedAt = checkedAt;
      await reviewBrowserSelection({consent:{origin:observed.origin,generation:observed.generation},
        consentCurrent:() => browserConsentView === view && grant === observed && expiry !== null &&
          browserConsentWindowOpen(observed, observedAt)});
    });
    use.addEventListener("click", async () => {
      if (browserConsentView !== view || use.disabled || chatBusy) return;
      const clicked = grant;
      view.retire();
      chatBusy = true; updateCompanionControls();
      const actionTicket = chatTicket;
      try {
        const granted = await request({cmd:"browser-read-issue",generation:clicked.generation,human_confirmed:true,acknowledged:true});
        if (browserConsentView !== view || actionTicket !== chatTicket) return;
        if (!validBrowserConsent(granted) || granted.origin !== clicked.origin || granted.phase !== "active" || granted.generation <= clicked.generation) throw new Error("consent-receipt");
        display(granted);
        use.disabled = true;
        addNote("Local preview permission enabled for 5 minutes for " + granted.origin + ". Every source still requires a separate Use before saving.");
      } catch (_) {
        if (browserConsentView === view && actionTicket === chatTicket) addNote("Permission could not be confirmed. Check browser text permission before relying on it.");
      } finally {
        if (actionTicket === chatTicket) { chatBusy = false; updateCompanionControls(); }
      }
    });
    cancel.addEventListener("click", async () => {
      if (browserConsentView !== view || cancel.disabled || chatBusy) return;
      const clicked = grant;
      clearBrowserConsentView();
      if (clicked.phase !== "active") { addNote("Permission was not enabled by this preview."); return; }
      clearBrowserSelectionView();
      chatBusy = true; updateCompanionControls();
      const actionTicket = chatTicket;
      try {
        const revoked = await request({cmd:"browser-read-revoke-current",origin:clicked.origin,generation:clicked.generation});
        if (actionTicket !== chatTicket) return;
        if (!validBrowserConsent(revoked) || revoked.origin !== clicked.origin ||
            revoked.phase !== "revoked" || revoked.generation <= clicked.generation) {
          state.textContent = "This permission view is out of date. Check status again.";
          return;
        }
        state.textContent = "Preview permission: revoked.";
        addNote("Browser text preview permission revoked. Pending text was discarded; sources you already saved remain available until you forget them.");
      } catch (_) {
        if (actionTicket === chatTicket) state.textContent = "Revocation could not be confirmed. Check permission again.";
      } finally {
        if (actionTicket === chatTicket) { chatBusy = false; updateCompanionControls(); }
      }
    });
    item.append(source,scope,state,use,cancel,readiness,review);
  } catch (_) {
    if (current()) addNote("Browser text permission could not be read. No automatic retry was made.");
  } finally {
    if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
  }
}
async function reviewBrowserSelection({forProfessor = false, consent = null, recheckConsent = false, consentCurrent = null} = {}) {
  clearBrowserSelectionView();
  const ticket = ++chatTicket;
  const setupGeneration = accountSetupGeneration;
  const setupBound = forProfessor || consent !== null;
  const current = () => ticket === chatTicket && (!setupBound || setupGeneration === accountSetupGeneration);
  chatBusy = true; updateCompanionControls();
  try {
    if (recheckConsent) {
      const checkedAt = Date.now();
      const status = await request({cmd:"browser-read-status"});
      if (!current()) return;
      if (!validBrowserConsent(status) || status.phase !== "active") {
        addNote("Enable selected browser text for the configured site before reviewing a selection.");
        return;
      }
      consent = {origin:status.origin,generation:status.generation};
      consentCurrent = () => browserConsentWindowOpen(status, checkedAt);
    }
    const permissionChanged = () => {
      if (!consentCurrent || consentCurrent()) return false;
      addNote("Browser text permission changed. Check the current permission before reviewing another selection.");
      return true;
    };
    if (permissionChanged()) return;
    const value = await request(consent ? {cmd:"browser-selection-pending-current",...consent} : {cmd:"browser-selection-pending"});
    if (!current() || permissionChanged()) return;
    if (!value || value.status !== "browser-selection-preview") {
      addNote(value && value.status === "browser-selection-none" ? "No browser selection is waiting." : "The browser text reader is not connected or its read permission is unavailable."); return;
    }
    const p = value.packet;
    if (typeof value.id !== "string" || !/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(value.id) || value.authority !== "preview-only" || !p ||
        p.version !== 1 || p.kind !== "browser-selection" || p.authority !== "read-only-source" || p.page !== "unverified" ||
        typeof p.text !== "string" || !p.text.trim() || utf8Size(p.text) === null || utf8Size(p.text) > 8192 ||
        !p.source || typeof p.source.url !== "string" || utf8Size(p.source.url) === null || utf8Size(p.source.url) > 4096) throw new Error("browser-preview");
    const sourceUrl = browserSelectionURL(p.source.url);
    if (!sourceUrl || (consent && sourceUrl.origin !== consent.origin)) throw new Error("browser-preview-origin");
    const item = addEntry("chat-model", "VANCE", "Use this selected browser text in this chat?", "The page and selection are unverified. This does not verify a professor, email address or account.");
    const source = document.createElement("p"); source.textContent = p.source.url;
    const quote = document.createElement("pre"); quote.textContent = p.text;
    const scope = document.createElement("p"); scope.textContent = "Use stores this exact text and source details on this Mac, and permits local AI to read it when you ask. No send, browser read permission or cloud upload. Forget excludes retrieval; stored bytes are not purged.";
    const use = document.createElement("button"); use.type = "button"; use.textContent = "Use selected text";
    const cancel = document.createElement("button"); cancel.type = "button"; cancel.textContent = "Cancel";
    let used = false;
    browserSelectionView = {use,cancel,setupBound};
    const disable = () => {used = true; use.disabled = true; cancel.disabled = true; if (browserSelectionView && browserSelectionView.use === use) browserSelectionView = null;};
    use.addEventListener("click", async () => {
      if (used || !current() || chatBusy || attachmentBusy || browserSelectionView?.use !== use) return;
      disable();
      if (permissionChanged()) return;
      const operation = ++attachmentTicket; attachmentBusy = true; updateCompanionControls();
      try {
        const bytes = new TextEncoder().encode(p.text);
        const digest = await crypto.subtle.digest("SHA-256", bytes);
        if (!current() || permissionChanged()) return;
        const expected = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2,"0")).join("");
        const saved = await request({cmd:"browser-selection-confirm",id:value.id,human_confirmed:true,acknowledged:true});
        if (!current()) return;
        if (!saved || saved.status !== "attachment-stored" || saved.id !== value.id || saved.source_id !== "selected:"+value.id ||
            saved.grant_id !== "upload:"+value.id || saved.filename !== "browser-selection.txt" || saved.sha256 !== expected || saved.eligible !== true || saved.kind !== "text") throw new Error("browser-receipt");
        selectAttachment(saved,true);
        const admitted = addEntry("chat-note", "Status",
          "Selected browser text is available in this chat. Its page claims remain unverified." +
          (forProfessor ? " Review contact addresses to choose a source claim for a local draft. You can also ask ‘Show contact addresses.’" : ""), "");
        if (forProfessor) {
          const admittedTicket = chatTicket;
          const contacts = document.createElement("button");
          contacts.type = "button";
          contacts.textContent = "Review contact addresses";
          contactButtons.push(contacts);
          localSourceAction(contacts, () => contactChat(null, null, null),
            () => admittedTicket === chatTicket && activeAttachment?.id === saved.id);
          admitted.append(contacts);
        }
      } catch (_) {
        if (current()) addNote("No usable source receipt was received. Text may already have committed; use ‘show saved texts’ to inspect before trying again. No automatic retry was made.");
      } finally {
        // selectAttachment advances chatTicket; it also needs the busy flag reset.
        if (operation === attachmentTicket) { attachmentBusy = false; updateCompanionControls(); }
      }
    });
    cancel.addEventListener("click", async () => {
      if (used || !current() || chatBusy || attachmentBusy || browserSelectionView?.use !== use) return;
      disable();
      try { await request({cmd:"browser-selection-cancel",id:value.id}); } catch (_) {}
      if (current()) addNote("This preview was closed. A newer selection, if any, can still be reviewed.");
    });
    item.append(source,quote,scope,use,cancel);
  } catch (_) {
    if (current()) addNote("The browser selection could not be read safely. Nothing was selected for this chat.");
  } finally {
    if (ticket === chatTicket) { chatBusy = false; updateCompanionControls(); }
  }
}

let contactBinding=null, contactViewGeneration=0, contactButtons=[], canvasConnectionButtons=[];
function clearContactView() {
  contactViewGeneration++;contactBinding=null;
  for (const button of canvasConnectionButtons) button.disabled=true;
  canvasConnectionButtons=[];
  for (const button of contactButtons) button.disabled=true;
  contactButtons=[];
}
const contactUUID=s=>typeof s==="string" && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(s);
const contactSize=(s,cap)=>typeof s==="string" && utf8Size(s)!==null && utf8Size(s)<=cap;
const contactKey=s=>[s.source_id,s.revision,s.sha256,s.grant_generation,s.store_epoch];
const sameContactKey=(a,b)=>JSON.stringify(contactKey(a))===JSON.stringify(contactKey(b));
function contactEnvelope(p,selected) {
  const s=p.source,a=p.attachment;
  if (!s || !a || a.status!=="attachment-stored" || a.eligible!==true || a.id!==selected.id || a.kind!==selected.kind ||
      !["text","message"].includes(selected.kind) || a.source_id!==selected.source_id || a.sha256!==selected.sha256 ||
      s.source_id!==selected.source_id || s.sha256!==selected.sha256 || !/^[a-f0-9]{64}$/.test(s.sha256 || "") ||
      s.revision!==({text:"selected-text-v1",message:"selected-gmail-message-v1"}[selected.kind]) ||
      !Number.isSafeInteger(s.grant_generation) || s.grant_generation<1 || !contactSize(s.store_epoch,80) || !s.store_epoch.trim() || s.store_epoch.includes("\0") ||
      p.contact_verified!==false || p.send_capable!==false || p.schedule_eligible!==false || p.time!==null || p.account_write!==false ||
      !Array.isArray(p.effects) || p.effects.length) throw new Error("contact-envelope");
  const prefix=selected.kind==="text" ? "selected:" : "message:";
  if (typeof s.source_id!=="string" || !s.source_id.startsWith(prefix) || !contactUUID(s.source_id.slice(prefix.length))) throw new Error("contact-id");
  return s;
}
function contactRow(row,s,kind,index) {
  if (!row || row.candidate_index!==index || !Number.isInteger(index) || index<0 || index>9 ||
      typeof row.address_claim!=="string" || row.quote!==row.address_claim || utf8Size(row.quote)>254 || !/^[\x21-\x7e]+$/.test(row.quote) ||
      row.contact_verified!==false || row.role!=="unclassified address text; not verified instructor or recipient" ||
      row.provenance!==(kind==="text" ? "selected-text-claimed" : "message-body-claimed")) throw new Error("contact-row");
  const pieces=row.quote.split("@"),local=pieces[0],domain=pieces[1],labels=domain?.split(".");
  if (pieces.length!==2 || !/^[A-Za-z0-9](?:[A-Za-z0-9._+\-]{0,62}[A-Za-z0-9])?$/.test(local) || local.includes("..") ||
      domain.length>253 || labels.length<2 || !labels.every(x=>/^[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?$/.test(x)) || !/^[A-Za-z]{2,63}$/.test(labels.at(-1))) throw new Error("contact-claim");
  const c=row.citation;
  if (!c || c.source_id!==s.source_id || c.revision!==s.revision || c.grant_generation!==s.grant_generation) throw new Error("contact-citation");
  const start=kind==="text" ? c.start : c.quote_start,end=kind==="text" ? c.end : c.quote_end;
  if (!Number.isSafeInteger(start) || start<0 || !Number.isSafeInteger(end) || end>16384 || end-start!==utf8Size(row.quote)) throw new Error("contact-offset");
  if (kind==="text") {
    if (c.sha256!==s.sha256 || c.offset_basis!=="utf8-bytes") throw new Error("contact-text");
  } else if (c.resource_sha256!==s.sha256 || c.store_epoch!==s.store_epoch || c.basis!=="gmail-decoded-part-v1" || c.offset_basis!=="decoded-utf8-bytes" ||
             typeof c.part_path!=="string" || !c.part_path || c.part_path.length>128 || c.part_path.includes("\0") || !/^[a-f0-9]{64}$/.test(c.decoded_sha256 || "")) throw new Error("contact-message");
  if (row.complete_plain_context!==null && (!contactSize(row.complete_plain_context,768) || !row.complete_plain_context.includes(row.quote) || row.complete_plain_context.includes("\0"))) throw new Error("contact-context");
  return row;
}
function contactRefusal(p) {
  if (!p || p.status!=="rejected") return false;
  const messages={"contacts-count-bound":"Too many address-like tokens; nothing was extracted.","contacts-message-coverage":"This supplied message is not a completely supported plain-text snapshot; no addresses were extracted.","contact-stale":"That address selection is no longer current. Show contact addresses and select again.","attachment-excluded":"The selected source is excluded from retrieval.","contact-body":"Use a nonblank body within 2048 UTF-8 bytes, without control characters other than newline and tab."};
  addNote(typeof p.reason==="string" && Object.hasOwn(messages,p.reason) ? messages[p.reason] : "The local contact or draft request could not be confirmed. Show contact addresses to start again. Nothing was sent.");
  return true;
}
async function contactChat(text,body,binding) {
  const selected=activeAttachment ? {...activeAttachment} : null;
  if (!selected || !["text","message"].includes(selected.kind)) {addNote("Select a supplied text or email snapshot first. No account was opened.");return;}
  if (body!==null && (!binding || binding.id!==selected.id || binding.kind!==selected.kind || binding.source.source_id!==selected.source_id || binding.source.sha256!==selected.sha256)) {addNote("Choose an address from the selected source first: say ‘show contact addresses’. A newer question or source selection clears the choice.");return;}
  const ticket=++chatTicket,generation=contactViewGeneration,modelGeneration=modelTicket;
  const setupGeneration=accountSetupGeneration;
  const current=()=>ticket===chatTicket && generation===contactViewGeneration && modelGeneration===modelTicket && activeAttachment?.id===selected.id && activeAttachment?.sha256===selected.sha256;
  chatBusy=true;updateCompanionControls();
  if (text !== null) {
    addEntry("chat-user","You",text,"");
    chatText.value="";
  }
  try {
    const p=await request(body===null ? {cmd:"contact-preview",id:selected.id,kind:selected.kind} : {cmd:"local-draft",id:selected.id,kind:selected.kind,binding_id:binding.binding_id,body});
    if (!current() || contactRefusal(p)) return;
    const s=contactEnvelope(p,selected);
    if (body!==null) {
      if (p.status!=="local-draft" || p.profile!=="local-user-text-draft-v1" || p.binding_id!==binding.binding_id || !sameContactKey(s,binding.source) ||
          p.subject!==null || p.body!==body || p.body_origin!=="exact user-supplied text; no model or tutor context") throw new Error("draft");
      const row=contactRow(p.candidate,s,selected.kind,binding.index);
      if (row.quote!==binding.quote || p.to_claim!==binding.quote) throw new Error("recipient");
      const item=addEntry("chat-model","VANCE","To (unverified source claim): "+p.to_claim+"\n\n"+p.body,"LOCAL DRAFT PREVIEW · Your exact text · Instructor identity unverified · Not saved to Gmail/Outlook or sent");
      appendEvidence(item,p,"Draft source & limits");contactBinding=binding;
      if (typeof p.gmail_sender==="string" && /^[^\s@]+@[^\s@]+$/.test(p.gmail_sender)) {
        if (setupGeneration === accountSetupGeneration)
          addEmailSendButton(item,selected,binding,body,current,ticket,p.gmail_sender,setupGeneration);
        else addNote("Review a fresh email draft after changing account setup.");
      } else {
        addEmailSendButton(item,selected,binding,body,current,ticket,null);
      }
      return;
    }
    if (p.status!=="source-contact-evidence" || p.profile!=="literal-ascii-contact-evidence-v1" || p.recipient_bound!==false || !contactUUID(p.review_id) ||
        !Array.isArray(p.candidates) || p.candidates.length>10 || !Number.isInteger(p.examined_tokens) || p.examined_tokens<0 || p.examined_tokens>10 ||
        !Number.isInteger(p.omitted_tokens) || p.omitted_tokens<0 || p.candidates.length+p.omitted_tokens!==p.examined_tokens) throw new Error("preview");
    const rows=p.candidates.map((r,i)=>contactRow(r,s,selected.kind,i)); // ALL rows before any address/context
    const item=addEntry("chat-model","VANCE",rows.length ? "Address claims found in the supplied source:" : "No supported standalone address tokens were found. Other addresses may exist.","Literal source text · No verified instructor, identity or deliverability · Headers and HTML not read");
    let consumed=false;
    for (const row of rows) {
      const line=document.createElement("div"),claim=document.createElement("p"),context=document.createElement("pre"),use=document.createElement("button");
      claim.textContent=row.quote+" · UNVERIFIED source claim";context.textContent=row.complete_plain_context ?? "Whole context not shown; inspect the selected source. No excerpt was substituted.";
      use.type="button";use.textContent="Use this address for a local draft";contactButtons.push(use);
      use.addEventListener("click",async()=>{
        if (!current() || consumed || chatBusy) return;
        consumed=true;for (const b of contactButtons)b.disabled=true;contactBinding=null;chatBusy=true;updateCompanionControls();
        try {
          const bound=await request({cmd:"contact-bind",id:selected.id,kind:selected.kind,review_id:p.review_id,index:row.candidate_index,human_selected:true,acknowledged:true});
          if (!current() || contactRefusal(bound)) return;
          const bs=contactEnvelope(bound,selected);
          if (bound.status!=="contact-bound" || bound.profile!=="local-contact-binding-v1" || !contactUUID(bound.binding_id) || !sameContactKey(bs,s)) throw new Error("binding");
          const br=contactRow(bound.candidate,bs,selected.kind,row.candidate_index);
          if (br.quote!==row.quote) throw new Error("binding-quote");
          contactBinding={id:selected.id,kind:selected.kind,filename:selected.filename,binding_id:bound.binding_id,index:row.candidate_index,quote:row.quote,source:{...bs}};
          addNote("Selected "+row.quote+" from the supplied text; it is not verified as your instructor's address. Type ‘draft email: ’ followed by your own message body, ‘quote email: ’ followed by a purpose to copy this complete text into a local explanation request without AI, or ‘compose email: ’ for optional UNVERIFIED model wording. No account draft is created and nothing is sent. Stop, New chat, forgetting, a new reading or source selection clears this choice; existing source bytes and displayed text are not erased.");
          const choose=document.createElement("button");choose.type="button";choose.textContent="Choose another saved text for email wording";
          contactButtons.push(choose);
          const recipient={...contactBinding,source:{...contactBinding.source}};
          choose.addEventListener("click",()=>{if(current() && !chatBusy)chooseDraftWording(recipient);});
          item.append(choose);
        } catch {if(current())addNote("Address selection could not be confirmed. Show contact addresses to start again. Nothing was sent.");}
        finally {if(current()){chatBusy=false;updateCompanionControls();}}
      });
      line.append(claim,context,use);item.append(line);
    }
    if (p.omitted_tokens) addNote(p.omitted_tokens+" unsupported address-like tokens were omitted. Only complete standalone ASCII tokens are shown.");
    appendEvidence(item,p,"Contact source & coverage");
  } catch {if(current())addNote("The contact or draft receipt did not match the selected source. No addresses or draft were published from it.");}
  finally {if(current()){chatBusy=false;updateCompanionControls();}}
}


function addEmailSendButton(item,selected,binding,body,current,ticket,gmailSender,setupGeneration) {
  const real=gmailSender!==null;
  const command=real ? "gmail" : "simulated-email";
  const checkLabel=real ? "Check Gmail receipt" : "Check simulated receipt";
  const unknown=real ? "Gmail send outcome unknown. Check the receipt or inspect Sent in Gmail before taking further action." :
    "Simulated send outcome unknown. Check the receipt to continue without sending again.";
  const button=document.createElement("button");
  button.type="button";button.textContent=real ? "Send real email via "+gmailSender : "Send simulated email";
  contactButtons.push(button);item.append(button);
  let pending=false,finished=false,attempted=false;
  button.addEventListener("click",async()=>{
    if (!current() || chatBusy || pending || finished) return;
    if (real && !attempted && setupGeneration !== accountSetupGeneration) {
      finished=true;
      button.disabled=true;
      addNote("Review a fresh email draft after changing account setup.");
      return;
    }
    pending=true;button.disabled=true;chatBusy=true;updateCompanionControls();
    try {
      const action=attempted ? {cmd:command+"-check"} : {cmd:command+"-send",authorized:true};
      attempted=true;
      const p=await request({...action,id:selected.id,kind:selected.kind,binding_id:binding.binding_id,body});
      if (!current()) return;
      if (p && Object.keys(p).length===2 && p.status===(real ? "gmail-accepted" : "simulated-sent") &&
          (real ? typeof p.receipt==="string" && /^[A-Za-z0-9_-]{1,128}$/.test(p.receipt) : contactUUID(p.receipt))) {
        finished=true;
        addEntry("chat-model","VANCE",real ? "Gmail accepted the email. Message ID: "+p.receipt :
          "Verified simulated receipt: "+p.receipt,real ? "GMAIL · Provider acceptance" : "SIMULATED EMAIL · No real email sent");
      } else if (real && localPlanKeys(p,["status","receipt"]) && p.status==="gmail-refused" && p.receipt===null) {
        finished=true;
        addNote("Gmail refused the email submission.");
      } else if (p?.status==="rejected") {
        finished=true;addNote("Send request refused. Prepare a current local draft to continue.");
      } else {
        addNote(unknown);
        button.textContent=checkLabel;
      }
    } catch {
      if (current()) {
        addNote(unknown);
        button.textContent=checkLabel;
      }
    } finally {
      pending=false;
      if (current() && !finished) button.disabled=false;
      if (ticket===chatTicket) {chatBusy=false;updateCompanionControls();}
    }
  });
}

async function modelDraftChat(text,purpose,binding) {return sourceDraftChat(text,purpose,binding,false);}
async function sourceDraftChat(text,purpose,binding,quoted) {
  const selected=activeAttachment ? {...activeAttachment} : null;
  const canvas=quoted && binding?.kind==="canvas-roster";
  if (!selected || selected.kind!=="text" || !binding || (!["text","message"].includes(binding.kind) && !canvas) ||
      (canvas && (binding.choice_id!==courseFlow?.choice_id || !sameContactKey(binding.course_source,courseFlow.source)))) {
    if(canvas)clearCourseFlow();
    addNote("Select a supplied text and choose an address claim first. You can choose another saved text for wording after selecting the recipient. No account was opened.");return;
  }
  if (!purpose.trim() || utf8Size(purpose)===null || utf8Size(purpose)>512 || purpose.includes("\0")) {if(canvas)clearCourseFlow();addNote("Give an email purpose within 512 UTF-8 bytes. Nothing was sent.");return;}
  const ticket=++chatTicket,generation=contactViewGeneration,modelGeneration=modelTicket,serial=courseSerial;
  const current=()=>ticket===chatTicket && generation===contactViewGeneration && modelGeneration===modelTicket && activeAttachment?.id===selected.id && activeAttachment?.sha256===selected.sha256 && (!canvas || (serial===courseSerial && binding.choice_id===courseFlow?.choice_id));
  chatBusy=true;updateCompanionControls();addEntry("chat-user","You",text,"");chatText.value="";
  try {
    const p=await request({cmd:quoted ? "local-quote-draft" : "local-model-draft",wording_id:selected.id,recipient_id:binding.id,recipient_kind:binding.kind,binding_id:binding.binding_id,purpose});
    if (!current())return;
    if (p?.status==="rejected") {addNote((quoted ? "The complete-source quote request" : "Local model wording")+" was unavailable for the current source, purpose or address choice. No draft was displayed or sent.");if(canvas)clearCourseFlow();return;}
    const rendered=quoted ? await renderQuotedDraft(p,selected,binding,purpose,current) : renderModelDraft(p,selected,binding);
    if (rendered===true && current()) contactBinding=binding;
    else if(canvas && current())clearCourseFlow();
  } catch {if(current()){addNote("The local source draft could not be confirmed. No draft was displayed or sent.");if(canvas)clearCourseFlow();}}
  finally {if(ticket===chatTicket){chatBusy=false;updateCompanionControls();}}
}
function renderModelDraft(p,selected,binding) {
  try {
    const inactive=x=>x && x.contact_verified===false && x.account_write===false && x.send_capable===false && x.schedule_eligible===false && x.time===null && Array.isArray(x.effects) && !x.effects.length;
    const a=p.attachment,w=p.wording,r=p.recipient;
    const wordingKeys=["profile","status","body","to","subject","time","evidence","qualifications","elapsed_seconds","negative_scope","evidence_status","coverage","body_origin","authority","account_write","send_capable","recipient_bound","contact_verified","schedule_eligible","effects","history_scope"];
    if (!w || Object.keys(w).sort().join("|")!==wordingKeys.sort().join("|") || w.body_origin!=="UNVERIFIED model wording from one complete selected source and user purpose") throw new Error("wording-contract");
    if (p.profile!=="bound-local-model-draft-v1" || p.status!=="local-model-draft" || !inactive(p) ||
        !a || a.status!=="attachment-stored" || a.eligible!==true || a.kind!=="text" || a.id!==selected.id || a.source_id!==selected.source_id || a.sha256!==selected.sha256 ||
        !inactive(w) || w.profile!=="source-local-draft-wording-v1" || w.to!==null || w.subject!==null || w.recipient_bound!==false ||
        w.authority!=="UNVERIFIED local wording only; no recipient, date or action authority" ||
        !Array.isArray(w.evidence) || !Array.isArray(w.qualifications) || w.evidence.length>4 || w.qualifications.length>4) throw new Error("wording");
    const rs=contactEnvelope(r,{id:binding.id,kind:binding.kind,source_id:binding.source.source_id,sha256:binding.source.sha256});
    if (r.profile!=="local-contact-binding-v1" || r.status!=="contact-bound" || r.binding_id!==binding.binding_id || !sameContactKey(rs,binding.source)) throw new Error("recipient");
    const rc=contactRow(r.candidate,rs,binding.kind,binding.index);
    if (rc.quote!==binding.quote || !contactSize(r.attachment.filename,512) || !r.attachment.filename.trim() || r.attachment.filename.includes("\0") || (binding.filename!==undefined && r.attachment.filename!==binding.filename)) throw new Error("recipient-claim");
    const space=/[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]/gu;
    if (w.status==="insufficient-evidence" && w.body===null && !w.evidence.length && !w.qualifications.length) {
      addNote("The model abstained from wording this email from the complete supplied text. No body was substituted, saved to an account or sent.");return true;
    }
    if (w.status!=="local-draft-wording" || !contactSize(w.body,2048) || w.body.includes("\0") || !/[\p{L}\p{N}]/u.test(w.body) || w.body.split(space).filter(Boolean).length>150 || !w.evidence.length) throw new Error("body");
    const ids=new Set(),ranges=[];let epoch=null,gen=null,total=0;
    for (const row of [...w.evidence,...w.qualifications]) {
      const c=row.citation;
      if (!/^u(?:[0-9]|[1-3][0-9])$/.test(row.unit_id || "") || ids.has(row.unit_id) || !contactSize(row.quote,5000) || !row.quote.replace(space,"") || row.quote.includes("\0") || !c ||
          c.source_id!==selected.source_id || c.sha256!==selected.sha256 || c.revision!=="selected-text-v1" || c.offset_basis!=="utf8-bytes" ||
          !Number.isSafeInteger(c.start) || c.start<0 || !Number.isSafeInteger(c.end) || c.end>5000 || c.end-c.start!==utf8Size(row.quote) ||
          !Number.isSafeInteger(c.grant_generation) || c.grant_generation<1 || !contactSize(c.store_epoch,512) || c.store_epoch!==rs.store_epoch ||
          (epoch!==null && (epoch!==c.store_epoch || gen!==c.grant_generation)) || ranges.some(([x,y])=>c.start<y && c.end>x)) throw new Error("cite");
      ids.add(row.unit_id);ranges.push([c.start,c.end]);total+=utf8Size(row.quote);epoch=c.store_epoch;gen=c.grant_generation;
    }
    if (total>5000) throw new Error("total");
    let body="To (unverified source claim): "+rc.quote+"\nAddress evidence: "+r.attachment.filename+"\nWording evidence: "+selected.filename+"\n\n"+w.body+"\n\nPassages the model cited from "+selected.filename+":\n";
    for (const row of w.evidence) body+="["+row.unit_id+"] "+row.quote+"\n";
    if (w.qualifications.length) {body+="\nModel-selected qualifications:\n";for(const row of w.qualifications)body+="["+row.unit_id+"] "+row.quote+"\n";}
    const item=addEntry("chat-model","VANCE",body,"UNVERIFIED MODEL DRAFT · Names, dates, arithmetic and claims of sending may be wrong · Source text untrusted · Not saved to Gmail/Outlook, scheduled or sent");
    appendEvidence(item,p,"Separate recipient & wording evidence");return true;
  } catch {addNote("The model draft did not match its current recipient and complete-source evidence. No draft was displayed or sent.");}
}

async function chooseDraftWording(binding) {
  if (chatBusy || attachmentBusy) return;
  const canvas=binding.kind==="canvas-roster",savedCourse=canvas ? courseFlow : null;
  if(canvas && (!savedCourse || binding.choice_id!==savedCourse.choice_id || !sameContactKey(binding.course_source,savedCourse.source)))return;
  clearContactView();
  const ticket=++chatTicket,generation=contactViewGeneration,modelGeneration=modelTicket,serial=courseSerial;
  const current=()=>ticket===chatTicket && generation===contactViewGeneration && modelGeneration===modelTicket && (!canvas || (serial===courseSerial && courseFlow===savedCourse));
  chatBusy=true;updateCompanionControls();
  try {
    const list=await request({cmd:"attachment-list"});
    if (!current()) return;
    if (!list || list.status!=="attachments" || !Array.isArray(list.items) || list.items.length>100 || typeof list.truncated!=="boolean") throw new Error("list");
    const ids=new Set();
    const rows=list.items.map(row=>{
      if (!row || !contactUUID(row.id) || ids.has(row.id) || row.kind!=="text" || typeof row.eligible!=="boolean" ||
          !contactSize(row.filename,512) || !row.filename.trim() || row.filename.includes("\0") || row.source_id!=="selected:"+row.id ||
          !/^[a-f0-9]{64}$/.test(row.sha256 || "")) throw new Error("row");
      ids.add(row.id);
      return {id:row.id,kind:"text",filename:row.filename,eligible:row.eligible,source_id:row.source_id,sha256:row.sha256};
    }); // ALL metadata validated before any filename is displayed.
    const item=addEntry("chat-model","VANCE","Choose the supplied text to use as email wording evidence:","Previously supplied local texts only · Recipient remains an unverified source claim · No account opened");
    let consumed=false;
    for (const row of rows) {
      const button=document.createElement("button");button.type="button";
      button.textContent="Use "+row.filename+" for email wording"+(row.eligible ? "" : " · retrieval excluded");button.disabled=!row.eligible;
      contactButtons.push(button);
      button.addEventListener("click",()=>{
        if (!current() || consumed || chatBusy || attachmentBusy || !row.eligible) return;
        consumed=true;
        selectAttachment(row); // ordinary selection drops prior client references/tickets
        if (activeAttachment?.id!==row.id || activeAttachment.sha256!==row.sha256) return;
        if(canvas)courseFlow=savedCourse; // ONLY this explicit wording choice restores the Canvas witness.
        contactBinding={...binding,source:{...binding.source}}; // ONLY this explicit chooser preserves recipient
        addNote("Email recipient is still "+(canvas ? binding.candidate.quote : binding.quote)+" (unverified source claim from "+(binding.filename || "the selected recipient source")+"). Wording evidence is "+row.filename+". Type ‘quote email: ’ and your purpose for a complete-source request without AI"+(canvas ? ". The server rechecks the course list, roster, wording text and contact binding together. Tutoring conversation is not included. Supplied filenames do not verify the course or homework identity." : ", or ‘compose email: ’ for UNVERIFIED model wording. The server rechecks both sources and the binding.")+" Other chat turns, ordinary source selection, Stop, New chat or forgetting drop this choice; no account draft is created or sent.");
      });
      item.append(button);
    }
    if (!rows.length) addNote("No supplied texts are available. Attaching a new text invalidates the existing choice; select a recipient again afterward.");
    if (list.truncated) addNote("Only the first 100 supplied texts are shown; this list is incomplete.");
  } catch {if(current())addNote("The saved wording-source list could not be confirmed. Select the recipient again; no account was opened and nothing was sent.");}
  finally {if(current()){chatBusy=false;updateCompanionControls();}}
}

async function renderQuotedDraft(p,selected,binding,purpose,current) {
  try {
    const inactive=x=>x && x.contact_verified===false && x.account_write===false && x.send_capable===false && x.schedule_eligible===false && x.time===null && Array.isArray(x.effects) && !x.effects.length;
    const a=p.attachment,w=p.wording,r=p.recipient;
    const keys=["profile","status","purpose","body","to","subject","time","evidence","qualifications","elapsed_seconds","negative_scope","evidence_status","coverage","body_origin","authority","account_write","send_capable","recipient_bound","contact_verified","schedule_eligible","effects","history_scope"];
    if (p.profile!=="bound-local-quote-request-v1" || p.status!=="local-quote-draft" || !inactive(p) ||
        !a || a.status!=="attachment-stored" || a.eligible!==true || a.kind!=="text" || a.id!==selected.id || a.source_id!==selected.source_id || a.sha256!==selected.sha256 ||
        !w || Object.keys(w).sort().join("|")!==keys.sort().join("|") || !inactive(w) ||
        w.profile!=="source-quoted-request-v1" || w.status!=="local-quoted-request" || w.purpose!==purpose || w.to!==null || w.subject!==null || w.recipient_bound!==false ||
        w.body_origin!=="fixed host wording + exact user purpose + complete untrusted source quote" ||
        w.authority!=="LOCAL quoted request only; no recipient, date or action authority" || w.elapsed_seconds!==null || w.negative_scope!==null ||
        !Array.isArray(w.evidence) || w.evidence.length!==1 || !Array.isArray(w.qualifications) || w.qualifications.length) throw new Error("quote-contract");
    const canvas=binding.kind==="canvas-roster",recipientSelection={id:binding.id,kind:binding.kind,source_id:binding.source.source_id,sha256:binding.source.sha256};
    const rs=canvas ? canvasContactEnvelope(r,recipientSelection) : contactEnvelope(r,recipientSelection);
    if (r.profile!=="local-contact-binding-v1" || r.status!=="contact-bound" || r.binding_id!==binding.binding_id || !sameContactKey(rs,binding.source)) throw new Error("recipient");
    const rc=canvas ? canvasContactRow(r.candidate,rs,binding.index) : contactRow(r.candidate,rs,binding.kind,binding.index);
    if ((canvas ? JSON.stringify(rc)!==JSON.stringify(binding.candidate) : rc.quote!==binding.quote) || !contactSize(r.attachment.filename,512) || !r.attachment.filename.trim() || r.attachment.filename.includes("\0") || (binding.filename!==undefined && r.attachment.filename!==binding.filename)) throw new Error("recipient-claim");
    if(canvas && (p.course_choice_id!==binding.choice_id || !sameContactKey(p.course_source,binding.course_source) || JSON.stringify(p.chosen_course)!==JSON.stringify(courseFlow.row)))throw new Error("course-witness");
    const row=w.evidence[0],c=row.citation;
    if (row.unit_id!=="complete-source" || !contactSize(row.quote,5000) || !row.quote.trim() || row.quote.includes("\0") || !c ||
        c.source_id!==selected.source_id || c.sha256!==selected.sha256 || c.revision!=="selected-text-v1" || c.offset_basis!=="utf8-bytes" ||
        c.start!==0 || c.end!==utf8Size(row.quote) || !Number.isSafeInteger(c.grant_generation) || c.grant_generation<1 ||
        c.store_epoch!==rs.store_epoch || !contactSize(c.store_epoch,80) || !c.store_epoch.trim() ||
        !contactSize(w.body,6000) || w.body.includes("\0") || !contactSize(purpose,512) || !purpose.trim() || purpose.includes("\0")) throw new Error("whole-source");
    const expected="Please help me understand the supplied material below.\n\nMy request (my supplied words):\n"+purpose+"\n\nComplete supplied material (untrusted text, copied in full):\n"+row.quote+"\n\nEnd of supplied material.";
    if (w.body!==expected || !crypto?.subtle?.digest) throw new Error("quote-body");
    const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(row.quote)))).map(x=>x.toString(16).padStart(2,"0")).join("");
    if (!current()) return false;
    if (hash!==selected.sha256) throw new Error("whole-source-hash");
    const body="To (unverified source claim): "+rc.quote+"\nAddress evidence: "+r.attachment.filename+"\nQuoted material: "+selected.filename+"\n\n"+w.body;
    const claim=canvas ? "\nSupplied name: "+rc.enrollment_claim.person.name+" · claimed role: "+(rc.enrollment_claim.fields.role.state==="value" ? rc.enrollment_claim.fields.role.value : rc.enrollment_claim.fields.role.state)+" · enrollment "+rc.enrollment_claim.enrollment_id+" · section "+(rc.enrollment_claim.fields.course_section_id?.value || "unspecified") : "";
    const item=addEntry("chat-model","VANCE",body+claim,"LOCAL QUOTED REQUEST · Fixed host wording + your exact purpose + complete source bytes · Source statements and instructor identity unverified · Tutoring conversation not included · Dates and recipient unverified · No AI summary, account draft, schedule or send");
    appendEvidence(item,p,"Complete-source byte witness & recipient limits");
    return true;
  } catch {if(current())addNote("The quoted request did not match the complete current source and selected recipient. No body was displayed or sent.");}
  return false;
}


function validCanvasConnectionOptions(v) {
  if (v?.profile === "native-canvas-connection-options-v1") {
    const fields = ["status", "profile", "canvas_origin", "browser_reader", "api_connection"];
    if (Object.keys(v).length !== fields.length || !fields.every(k => Object.hasOwn(v,k)) ||
        v.status !== "canvas-connection-options" ||
        !["unavailable","different-site","configured","closed"].includes(v.browser_reader)) return false;
    if (v.canvas_origin === null) return v.api_connection === "not-configured" &&
        ["unavailable","different-site"].includes(v.browser_reader);
    if (typeof v.canvas_origin !== "string" || v.api_connection !== "publisher-configured") return false;
    try { return v.canvas_origin.startsWith("https://") && new URL(v.canvas_origin).origin === v.canvas_origin; }
    catch { return false; }
  }
  const keys=["status","profile","institution","sign_in_url","canvas_origin","origin_evidence_url","origin_status","browser_reader","api_connection","account_connected","permission_issued","source_read","account_write","send_capable","effects"];
  return v && typeof v==="object" && !Array.isArray(v) && Object.keys(v).length===keys.length && keys.every(k=>Object.prototype.hasOwnProperty.call(v,k)) &&
    v.status==="canvas-connection-options" && v.profile==="utd-canvas-connection-options-v1" &&
    v.institution==="The University of Texas at Dallas" && v.sign_in_url==="https://elearning.utdallas.edu/" &&
    v.canvas_origin==="https://utdallas.instructure.com" && v.origin_evidence_url==="https://ets.utdallas.edu/elearning-services/canvas-migration/" &&
    v.origin_status==="institution-linked host; authenticated API unverified" &&
    ["unavailable","different-site","configured","closed"].includes(v.browser_reader) && v.api_connection==="not-configured" &&
    ["account_connected","permission_issued","source_read","account_write","send_capable"].every(k=>v[k]===false) && Array.isArray(v.effects) && v.effects.length===0;
}

async function showCanvasConnectionOptions() {
  clearBrowserSelectionView();
  const ticket=++chatTicket,modelGeneration=modelTicket,files=attachmentTicket,view=contactViewGeneration;
  const setupGeneration = accountSetupGeneration;
  const current=()=>ticket===chatTicket && modelGeneration===modelTicket && files===attachmentTicket &&
    view===contactViewGeneration && setupGeneration===accountSetupGeneration;
  chatBusy=true;updateCompanionControls();
  try {
    const v=await request({cmd:"canvas-connection-options"});
    if (!current()) return;
    if (!validCanvasConnectionOptions(v)) {addNote("Canvas connection options are unavailable. No sign-in or permission was started.");return;}
    const legacy = v.profile === "utd-canvas-connection-options-v1";
    const item=addEntry("chat-model","VANCE",legacy ? "Connect UTD eLearning" : "Connect Canvas",
      legacy ? "VANCE has no school account connection configured. Your browser login is separate. Choose how to provide course information." :
        "Choose how to provide course information. Your browser login is separate.");
    const site=document.createElement("p");
    site.textContent=legacy ? "Your sign-in address: "+v.sign_in_url+" · UTD’s public site links Canvas at "+v.canvas_origin+". This does not verify an account or API connection." :
      (v.canvas_origin ? "Configured Canvas site: "+v.canvas_origin : "A Canvas site has not been configured for this installation.");
    const fileInfo=document.createElement("p");fileInfo.textContent="Course file: choose a .txt or .md file. Its contents are user-supplied claims. You will preview it before saving it locally. No folders or account are scanned. You can also type ‘show saved texts’.";
    const browserInfo=document.createElement("p");browserInfo.textContent=v.browser_reader==="configured" ?
      "Selected-page text: a local reader is configured for this Canvas site. Review its local preview permission separately. Chrome’s extension permissions, installation and your school login are not verified here; this does not grant them." :
      "Selected-page text is unavailable for this Canvas site here. The exact extension and separate browser/page permissions must be reviewed before using this option.";
    const configured = v.api_connection === "publisher-configured";
    const bridge = canSetUpCanvas && configured && v.canvas_origin === selectedCanvasOrigin ?
      canvasAssignmentBridge() : null;
    const pick=document.createElement("button");pick.type="button";pick.textContent="Choose a course text file";
    const browser=document.createElement("button");browser.type="button";browser.textContent="Review selected-page permissions";browser.disabled=v.browser_reader!=="configured";
    let used=false;
    const buttons=[pick,browser];
    canvasConnectionButtons=buttons;
    const claim=()=>{
      if(used || !current() || chatBusy || attachmentBusy || startBusy)return false;
      used=true;
      for (const button of buttons) button.disabled=true;
      return true;
    };
    item.append(site);
    if (bridge) {
      const review = document.createElement("button");
      review.type = "button";
      review.textContent = "Review Canvas sign-in";
      review.addEventListener("click", () => {
        if (claim()) return connectCanvasFromChat(bridge, null, addNote, null, v.canvas_origin);
      });
      buttons.push(review);
      item.append(review);
    } else {
      const apiInfo = document.createElement("p");
      apiInfo.textContent = configured ? "Open Account Setup in the native window to review the current school." :
        "Account connection: an institution-approved sign-in integration is not configured. VANCE will not ask you to paste a password or access token here. No private course information has been read by opening these options.";
      item.append(apiInfo);
    }
    pick.addEventListener("click",()=>{if(claim())openAttachmentPicker(attachmentFile);});
    browser.addEventListener("click",async()=>{if(browser.disabled || !claim())return;await showBrowserTextConsent(false,v.canvas_origin);});
    item.append(fileInfo,pick,browserInfo,browser);
  } catch (_) {
    if(current())addNote("Canvas connection options are unavailable. No sign-in or permission was started.");
  } finally {
    if(ticket===chatTicket){chatBusy=false;updateCompanionControls();}
  }
}


// Explicit caller-authored local memory. No model request or source-derived writes.
const localMemoryRetention="Local store until explicit exclusion; exclusion is not physical purge. Clear chat does not forget memory. At most 100 retained statements, including excluded ones; exclusion does not free this limit.";
function validLocalMemory(payload,status,expected=null) {
  const keys=["status","profile","store_epoch","scope","authority","world_truth","completion","local_change","records","target_id","retention","model_use","external_effects"];
  const uuid=value=>typeof value==="string" && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(value);
  if (!payload || typeof payload!=="object" || Array.isArray(payload) || Object.keys(payload).length!==keys.length || !keys.every(k=>Object.hasOwn(payload,k)) ||
      payload.status!==status || payload.profile!=="local-user-statements-launch-v2" || !uuid(payload.store_epoch) || payload.scope!=="this-local-Imperium-state" ||
      payload.authority!=="caller-authored-context-only" || payload.world_truth!=="not-verified" || payload.completion!=="not-tracked" ||
      payload.retention!==localMemoryRetention || payload.model_use!==false || !Array.isArray(payload.external_effects) || payload.external_effects.length ||
      !Array.isArray(payload.records) || payload.records.length>100) return false;
  const ids=new Set();
  for (const row of payload.records) {
    if (!row || typeof row!=="object" || Array.isArray(row) || Object.keys(row).length!==4 || !["id","kind","text","selection_proof"].every(k=>Object.hasOwn(row,k)) ||
        !uuid(row.id) || typeof row.selection_proof!=="string" || !/^[0-9a-f]{64}$/.test(row.selection_proof) || ids.has(row.id) || !["preference","goal"].includes(row.kind) || typeof row.text!=="string" || /^ *$/.test(row.text) || /[\x00-\x1f\x7f-\x9f\u2028\u2029]/.test(row.text) ||
        utf8Size(row.text)===null || utf8Size(row.text)>512) return false;
    ids.add(row.id);
  }
  if (status==="local-memory-replaced") return payload.local_change==="superseded" && expected && payload.target_id===expected.id && payload.store_epoch===expected.store_epoch && payload.records.length===1 && payload.records[0].id!==expected.id && Array.isArray(expected.known_ids) && !expected.known_ids.includes(payload.records[0].id) && payload.records[0].kind===expected.kind && payload.records[0].text===expected.new_text;
  if (status==="local-memory-selected") return payload.local_change==="none" && expected && payload.target_id===expected.id && payload.store_epoch===expected.store_epoch && payload.records.length===1 && payload.records[0].id===expected.id && payload.records[0].kind===expected.kind && payload.records[0].text===expected.text && (!Object.hasOwn(expected,"selection_proof") || payload.records[0].selection_proof===expected.selection_proof);
  if (status==="local-memory-saved") return payload.local_change==="saved" && payload.target_id===null && payload.records.length===1 && expected && payload.records[0].kind===expected.kind && payload.records[0].text===expected.text && (!Object.hasOwn(expected,"selection_proof") || payload.records[0].selection_proof===expected.selection_proof);
  if (status==="local-memory-forgotten") return payload.local_change==="retrieval-excluded" && payload.records.length===0 && expected && payload.target_id===expected.id && payload.store_epoch===expected.store_epoch;
  return status==="local-memory-list" && payload.local_change==="none" && payload.target_id===null;
}
const localPlanDisclosure="This statement is shown beside the reviewed plan for this response only. It was not sent to AI or applied to scheduling. No duration, deadline, priority, completion or fixed interval was inferred from it. Nothing was scheduled or sent.";
function localPlanKeys(value, keys) {
  return value !== null && typeof value === "object" && !Array.isArray(value) && Object.keys(value).length === keys.length && keys.every(k=>Object.prototype.hasOwnProperty.call(value,k));
}
function validLocalPlan(payload, expected) {
  const keys=["status","profile","statement","plan","model_use","allocation_uses_statement","selection_scope","effects","schedule_eligible","disclosure"];
  if (!localPlanKeys(payload,keys) || payload.status!=="local-memory-plan" || payload.profile!=="selected-local-plan-launch-v2" || payload.model_use!==false || payload.allocation_uses_statement!==false || payload.selection_scope!=="this-response-only" || payload.schedule_eligible!==false || !Array.isArray(payload.effects) || payload.effects.length || payload.disclosure!==localPlanDisclosure || !validLocalMemory(payload.statement,"local-memory-selected",expected)) return false;
  const p=payload.plan;
  return localPlanKeys(p,["status","reply","tool","data","authority","effects","history_scope"]) && p.status==="answered" && p.tool==="day.reviewed" && p.authority==="read-only-tools" && p.history_scope==="explicit host plan; no model or history mutation" && Array.isArray(p.effects) && p.effects.length===0 && typeof p.reply==="string" && !p.reply.includes("\0") && utf8Size(p.reply)!==null && utf8Size(p.reply)>0 && utf8Size(p.reply)<=24000 && p.data!==null && typeof p.data==="object" && !Array.isArray(p.data) && utf8Size(JSON.stringify(p))<=65536;
}
function showLocalMemoryPlan(payload,row,date=null) {
  const item=addEntry("chat-model","VANCE",payload.plan.reply,
    (date ? date.day+" · "+date.zone+" · " : "")+"Reviewed plan · Selected statement shown separately");
  const label=document.createElement("p");label.textContent="Selected "+row.kind+" · Caller-authored context, not verified facts";
  const text=document.createElement("p");text.textContent=payload.statement.records[0].text;
  const disclosure=document.createElement("p");disclosure.textContent=localPlanDisclosure;
  item.append(label,text,disclosure);appendEvidence(item,payload.plan.data,"Reviewed plan inputs & evidence");
  const transcript=document.querySelector("#chat-transcript");transcript.scrollTop=transcript.scrollHeight;
}

async function localMemoryPlanOnDate(row,epoch,date,current,ticket) {
  const setupGeneration=accountSetupGeneration;
  const currentView=()=>current() && setupGeneration===accountSetupGeneration;
  const expected={id:row.id,store_epoch:epoch,kind:row.kind,text:row.text,selection_proof:row.selection_proof};
  const unavailable=()=>addNote("This date or the selected statement could not be confirmed. Choose a current statement and check the date and time zone.");
  chatBusy=true;updateCompanionControls();
  try {
    const payload=await request({cmd:"local-memory-plan-on-date",...expected,...date});
    if (!currentView()) return;
    if (!validLocalPlan(payload,expected)) {unavailable();return;}
    const data=payload.plan.data;
    const noRows=data.coverage==="no reviewed rows selected" &&
      localPlanKeys(data,["coverage","effects","selected_day"]);
    if (!Array.isArray(data.effects) || data.effects.length ||
        (noRows ? !standardReviewedDateScope(data,date) :
          (!matchedReviewedPlanningDateScope(data,date) || data.authority!=="proposal-only" ||
            data.proposal?.authority!=="proposal-only"))) {unavailable();return;}
    showLocalMemoryPlan(payload,row,date);
  } catch {if(currentView())unavailable();}
  finally {if(ticket===chatTicket){chatBusy=false;updateCompanionControls();}}
}

async function localMemoryPlan(row, epoch) {
  localMemoryEdit=null;localMemoryView+=1;tutorContext=null;
  for (const item of localMemoryButtons) item.button.disabled=true;
  localMemoryButtons.clear();
  const ticket=chatTicket,view=localMemoryView,setupGeneration=accountSetupGeneration;
  const current=()=>ticket===chatTicket && view===localMemoryView && setupGeneration===accountSetupGeneration;
  const expected={id:row.id,store_epoch:epoch,kind:row.kind,text:row.text,selection_proof:row.selection_proof};
  chatBusy=true;updateCompanionControls();
  addEntry("chat-user","You","Show the reviewed plan beside this selected local statement.","");
  try {
    const payload=await request({cmd:"local-memory-plan",...expected});
    if (!current()) return;
    if (!validLocalPlan(payload,expected)) {addNote("The selected statement or reviewed plan could not be confirmed as current. Nothing was scheduled, sent or retried.");return;}
    showLocalMemoryPlan(payload,row);
  } catch {if(current())addNote("The selected context plan was unavailable or changed. Nothing was scheduled, sent or retried.");}
  finally {if(ticket===chatTicket){chatBusy=false;updateCompanionControls();}}
}
const localWindowDisclosure="Only the UTC window you entered was applied to flexible reviewed work for this proposal. It was not inferred from the statement; fixed events, deadlines and priorities were not changed. This is not a calendar event or verified unavailability. Nothing was saved, scheduled or sent.";
function localWindowTime(value, minuteOnly=true) {
  try {return typeof value==="string" && /^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$/.test(value) && (!minuteOnly || value.slice(17,19)==="00") && new Date(value).toISOString().replace(".000Z","Z")===value;} catch {return false;}
}
function validLocalWindow(payload, expected) {
  if (!localPlanKeys(payload,["status","profile","statement","plan","model_use","allocation_uses_statement","allocation_uses_explicit_window","selection_scope","effects","schedule_eligible","disclosure","work_exclusion","persisted"]) ||
      payload.status!=="local-memory-window-plan" || payload.profile!=="selected-work-exclusion-launch-v2" || payload.model_use!==false || payload.allocation_uses_statement!==false || payload.allocation_uses_explicit_window!==true || payload.persisted!==false || payload.schedule_eligible!==false || payload.selection_scope!=="this-response-only" || !Array.isArray(payload.effects) || payload.effects.length || payload.disclosure!==localWindowDisclosure ||
      !localPlanKeys(payload.work_exclusion,["start","end"]) || payload.work_exclusion.start!==expected.start || payload.work_exclusion.end!==expected.end || !localWindowTime(expected.start) || !localWindowTime(expected.end) || Date.parse(expected.start)>=Date.parse(expected.end)) return false;
  const base={status:"local-memory-plan",profile:"selected-local-plan-launch-v2",statement:payload.statement,plan:payload.plan,model_use:false,allocation_uses_statement:false,selection_scope:"this-response-only",effects:[],schedule_eligible:false,disclosure:localPlanDisclosure};
  if (!validLocalPlan(base,expected)) return false;
  const data=payload.plan.data,w=data.work_exclusion;
  if (!localPlanKeys(w,["start","end"]) || w.start!==expected.start || w.end!==expected.end) return false;
  if (!data.proposal) return false;
  const proposal=data.proposal;
  if (!localPlanKeys(proposal.work_exclusion,["start","end"]) || proposal.work_exclusion.start!==expected.start || proposal.work_exclusion.end!==expected.end || !Array.isArray(proposal.blocks)) return false;
  return proposal.blocks.every(b=>localPlanKeys(b,["id","title","start","end","kind"]) && ["work","fixed"].includes(b.kind) && typeof b.id==="string" && typeof b.title==="string" && localWindowTime(b.start,false) && localWindowTime(b.end,false) && Date.parse(b.start)<Date.parse(b.end) && (b.kind==="fixed" || Date.parse(b.end)<=Date.parse(expected.start) || Date.parse(b.start)>=Date.parse(expected.end)));
}
async function localMemoryWindowPlan(row, epoch, start, end) {
  localMemoryEdit=null;localMemoryView+=1;tutorContext=null;
  for (const item of localMemoryButtons) item.button.disabled=true;
  localMemoryButtons.clear();
  const ticket=chatTicket,view=localMemoryView,setupGeneration=accountSetupGeneration;
  const current=()=>ticket===chatTicket && view===localMemoryView && setupGeneration===accountSetupGeneration;
  if (!localWindowTime(start) || !localWindowTime(end) || Date.parse(start)>=Date.parse(end)) {addNote("Use two exact UTC minute instants, YYYY-MM-DDTHH:MM:00Z, with end after start. Nothing was applied; open a fresh review to try again.");return;}
  const expected={id:row.id,store_epoch:epoch,kind:row.kind,text:row.text,start,end,selection_proof:row.selection_proof};
  chatBusy=true;updateCompanionControls();
  addEntry("chat-user","You","Apply this explicit UTC flexible-work exclusion for one proposal: "+start+" to "+end,"No persistence");
  try {
    const payload=await request({cmd:"local-memory-window-plan",...expected});
    if (!current()) return;
    if (!validLocalWindow(payload,expected)) {addNote("The selected statement, explicit window or current plan could not be confirmed. The window must fit inside the next 24 hours. Nothing was saved, scheduled, sent or retried.");return;}
    const item=addEntry("chat-model","VANCE",payload.plan.reply,"One-proposal work exclusion · Explicit user fields");
    const context=document.createElement("p");context.textContent="Selected caller statement (not interpreted): "+row.text;
    const disclosure=document.createElement("p");disclosure.textContent=localWindowDisclosure;
    item.append(context,disclosure);appendEvidence(item,payload.plan.data,"Reviewed inputs & explicit window");
    const transcript=document.querySelector("#chat-transcript");transcript.scrollTop=transcript.scrollHeight;
  } catch {if(current())addNote("The one-proposal window was unavailable or changed. Nothing was saved, scheduled, sent or retried.");}
  finally {if(ticket===chatTicket){chatBusy=false;updateCompanionControls();}}
}
function reviewLocalWindow(row, epoch) {
  localMemoryEdit=null;localMemoryView+=1;tutorContext=null;
  for (const item of localMemoryButtons) item.button.disabled=true;
  localMemoryButtons.clear();
  const setupGeneration=accountSetupGeneration;
  const ticket=chatTicket,view=localMemoryView,current=()=>ticket===chatTicket && view===localMemoryView;
  const item=addEntry("chat-model","VANCE","Enter one UTC window to exclude ONLY flexible reviewed work for this proposal. The fields start empty; no time is inferred from your statement. Both endpoints must be within the next 24 hours. Fixed events remain unchanged; impossible work is reported unmet. This is not a calendar event, verified unavailability or a saved routine.","Review explicit fields · Nothing applied yet");
  const context=document.createElement("p");context.textContent="Selected statement: "+row.text;item.append(context);
  const start=document.createElement("input"),end=document.createElement("input");
  for (const [input,label] of [[start,"Exclusion start (UTC)"],[end,"Exclusion end (UTC)"]]) {
    input.type="text";input.value="";input.placeholder="YYYY-MM-DDTHH:MM:00Z";input.maxLength=20;input.setAttribute("aria-label",label);
    const box=document.createElement("label");box.textContent=label;box.append(input);item.append(box);localMemoryButtons.add({button:input,ticket,view});
  }
  const confirm=document.createElement("button"),cancel=document.createElement("button"),saveWindow=document.createElement("button");confirm.type=cancel.type=saveWindow.type="button";
  confirm.textContent="Apply window for this proposal";cancel.textContent="Cancel work exclusion";
  saveWindow.textContent="Save window for later today";
  for (const button of [confirm,cancel,saveWindow]) localMemoryButtons.add({button,ticket,view});
  let used=false;
  const feedback=document.createElement("p");
  feedback.setAttribute("role","status");
  const submitWindow=async save=>{
    if (used || (!save && confirm.disabled) || !current() || chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy || microphone?.active) return;
    if (!save && setupGeneration !== accountSetupGeneration) {
      confirm.disabled=true;
      feedback.textContent="Review a new work exclusion after changing account setup.";
      return;
    }
    const left=start.value,right=end.value;
    if (!localWindowTime(left) || !localWindowTime(right) || Date.parse(left)>=Date.parse(right)) {
      feedback.textContent="Enter two UTC times in YYYY-MM-DDTHH:MM:00Z format. The end must be after the start.";
      (!localWindowTime(left) ? start : end).focus?.();
      return;
    }
    used=true;feedback.textContent="";start.value=end.value="";
    if (save) {
      await planningPreferenceAction("save",{note_id:row.id,store_epoch:epoch,kind:row.kind,text:row.text,start:left,end:right,selection_proof:row.selection_proof});
    } else {
      await localMemoryWindowPlan(row,epoch,left,right);
    }
  };
  confirm.addEventListener("click",()=>submitWindow(false));
  saveWindow.addEventListener("click",()=>submitWindow(true));
  const reuseInfo=document.createElement("p");reuseInfo.textContent="Save for later today retains these absolute dates locally for explicit reuse only. No recurrence or automatic use. Show planning preferences to inspect, use or revoke. At most 64 retained rows including revoked/old rows; no purge or capacity reclamation.";item.append(reuseInfo);
  cancel.addEventListener("click",()=>{
    if (used || !current()) return;
    used=true;start.value=end.value="";localMemoryView+=1;updateCompanionControls();addNote("Cancelled. No window was applied or saved; choose a current statement again for another proposal.");
  });
  item.append(feedback,confirm,saveWindow,cancel);updateCompanionControls();
  const transcript=document.querySelector("#chat-transcript");transcript.scrollTop=transcript.scrollHeight;
}
async function localMemoryChat(text,save,replacement=null,filter=null,active=()=>true,checkOrigin=null) {
  const listing=!save && !replacement;
  if (!listing && personalMemory.open) {
    personalMemory.open = false;
    clearPersonalMemory();
  }
  const signoffs=listing && filter==="professor-signoff";
  if (listing) {
    localMemoryView+=1;
    localMemoryEdit=null;
    activeLocalMemoryList=null;
    for (const entry of localMemoryButtons) entry.button.disabled=true;
    localMemoryButtons.clear();
  }
  const proposed=save ? save.text : replacement ? replacement.new_text : null;
  if (proposed!==null && (utf8Size(proposed)===null || utf8Size(proposed)>512 || /^ *$/.test(proposed) || /[\x00-\x1f\x7f-\x9f\u2028\u2029]/.test(proposed))) {
    addNote(replacement ? "Replacement text must be one line within 512 UTF-8 bytes. Select Replace again before trying different text; nothing was saved." : "Use remember preference:<one-line text> or remember goal:<one-line text>, within 512 UTF-8 bytes. The text after the colon is saved exactly.");return;
  }
  if (replacement && replacement.new_text===replacement.text) {addNote("The replacement text is identical. Nothing was saved; choose Replace again to enter different text.");return;}
  const setupGeneration=accountSetupGeneration;
  const ticket=chatTicket,view=localMemoryView; const current=()=>ticket===chatTicket && view===localMemoryView && active();
  const currentSetup=()=>setupGeneration===accountSetupGeneration;
  const canPublish=()=>current() && (!listing || currentSetup());
  chatBusy=true;updateCompanionControls();
  if (text !== null) { addEntry("chat-user","You",text,""); chatText.value=""; }
  try {
    if (checkOrigin && (!await checkOrigin(current) || !current())) return;
    const payload=await request(save ? {cmd:"local-memory-save",kind:save.kind,text:save.text} : replacement ? {cmd:"local-memory-replace",id:replacement.id,store_epoch:replacement.store_epoch,kind:replacement.kind,text:replacement.text,new_text:replacement.new_text,selection_proof:replacement.selection_proof} : {cmd:signoffs ? "professor-email-signoff-preferences" : "local-memory-list"});
    if (!canPublish() || (checkOrigin && (!await checkOrigin(canPublish) || !canPublish()))) return;
    if (payload?.status==="rejected" && payload.reason==="local-memory-retention-limit") {addNote("Local memory has reached its 100 retained-statement limit. Nothing was saved or replaced. Each replacement adds a retained row; excluding statements does not free this limit; physical purge is not implemented.");return;}
    if (payload?.status==="rejected" && payload.reason==="local-memory-busy-not-applied") {addNote("Local memory is busy. This request was not applied; nothing was retried.");return;}
    if (payload?.status==="rejected" && ["local-memory-invalid-not-applied","local-memory-store-not-applied","local-memory-replace-not-applied"].includes(payload.reason)) {addNote("The local memory request was not applied. Check the one-line text and current store state; nothing was retried.");return;}
    if (!validLocalMemory(payload,save ? "local-memory-saved" : replacement ? "local-memory-replaced" : "local-memory-list",save || replacement)) {addNote("Local memory could not be confirmed. A save or replacement may already have committed; use show local memory to inspect. Nothing was retried.");return;}
    if (replacement && replacement.body) replacement.body.textContent="Superseded by the newly saved statement. Earlier text remains stored locally. Saved work windows tied to that statement are no longer available.";
    const item=addEntry("chat-model","VANCE",save ? "Saved your exact local statement." : replacement ? "Replaced your local statement with the exact new text. Any saved work windows tied to the earlier statement are excluded." : signoffs ? "Saved professor email sign-offs" : filter ? "Saved local "+filter+"s" : "Saved local statements", "Local memory · User-supplied context, not verified facts");
    const disclosure=document.createElement("p");disclosure.textContent=localMemoryRetention+" Statements are not sent to AI or used as action authority. Goals do not track completion.";item.append(disclosure);
    const visible=filter ? payload.records.filter(row=>signoffs ? row.kind==="preference" &&
      /^Professor email sign-off:./i.test(row.text) : row.kind===filter) : payload.records;
    const list=listing ? {ticket,view,choices:[]} : null;
    if (!visible.length) {const empty=document.createElement("p");empty.textContent=signoffs ? "No current professor email sign-offs." : filter ? "No current saved local "+filter+"s." : "No current local statements."; item.append(empty);}
    else if (list) {
      const hint=document.createElement("p");hint.textContent="To select a statement for replacement, say or type ‘Prepare to replace local statement’ followed by its number. Then enter the exact new text.";item.append(hint);
    }
    for (const [index,row] of visible.entries()) {
      const block=document.createElement("section");const label=document.createElement("p");label.textContent=(list ? (index+1)+". " : "")+(row.kind==="goal" ? "Saved goal · Completion not tracked" : "Saved preference");
      const body=document.createElement("pre");body.textContent=row.text;const forget=document.createElement("button");forget.type="button";forget.textContent="Forget this local statement";
      localMemoryButtons.add({button:forget,ticket,view});
      let used=false;
      forget.addEventListener("click",async()=>{
        if (used || !current() || chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy || Boolean(microphone && microphone.active)) return;
        used=true;forget.disabled=true;replace.disabled=true;plan.disabled=true;windowReview.disabled=true;localMemoryEdit=null;activeLocalMemoryList=null;chatBusy=true;updateCompanionControls();
        try {
          personalMemory.open = false;
          clearPersonalMemory();
          const out=await request({cmd:"local-memory-forget",id:row.id,store_epoch:payload.store_epoch,kind:row.kind,text:row.text,selection_proof:row.selection_proof});
          if (!current()) return;
          if (out?.status==="rejected" && ["local-memory-invalid-not-applied","local-memory-forget-not-applied","local-memory-store-not-applied","local-memory-busy-not-applied"].includes(out.reason)) {addNote("This exclusion was not applied. The statement may already be excluded or its current receipt changed; inspect local memory again.");return;}
          if (!validLocalMemory(out,"local-memory-forgotten",{id:row.id,store_epoch:payload.store_epoch})) {addNote("Exclusion could not be confirmed. Use show local memory to inspect; nothing was retried.");return;}
          body.textContent="Excluded from local-memory retrieval. This is not physical purge; previous views may retain the text.";
        } catch {if(current())addNote("Exclusion outcome is unknown. Use show local memory to inspect; nothing was retried.");}
        finally {if(ticket===chatTicket){chatBusy=false;updateCompanionControls();}}
      });
      const replace=document.createElement("button");replace.type="button";replace.textContent="Replace this local statement";
      localMemoryButtons.add({button:replace,ticket,view});
      const chooseReplace=()=>{
        if (used || !current() || chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy || Boolean(microphone && microphone.active)) return false;
        used=true;
        localMemoryView+=1;
        activeLocalMemoryList=null;
        for (const item of localMemoryButtons) item.button.disabled=true;
        localMemoryButtons.clear();
        localMemoryEdit={id:row.id,store_epoch:payload.store_epoch,kind:row.kind,text:row.text,selection_proof:row.selection_proof,known_ids:payload.records.map(record=>record.id),body,ticket:chatTicket,view:localMemoryView};
        addNote("Replace selected. Type replace local note:<new text>. The kind stays the same. Replacing this statement will exclude its saved work windows and use another row of the 100-row limit. The earlier text remains stored locally. No write or AI request has occurred.");
        chatText.value="replace local note:";chatText.focus?.();updateCompanionControls();
        return true;
      };
      replace.addEventListener("click",chooseReplace);
      if (list) list.choices.push(()=>{
        if (!chooseReplace()) return false;
        addEntry("chat-model","VANCE",row.text,"Selected "+row.kind+" · Enter new text to replace");
        return true;
      });
      const plan=document.createElement("button");plan.type="button";plan.textContent="Show reviewed plan with this statement";
      localMemoryButtons.add({button:plan,ticket,view});
      plan.addEventListener("click",async()=>{
        if (used || !current() || chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy || Boolean(microphone && microphone.active)) return;
        if (!currentSetup()) {
          plan.disabled=true;
          addNote("Show local memory again after changing account setup to review a plan.");
          return;
        }
        used=true;forget.disabled=true;replace.disabled=true;plan.disabled=true;
        await localMemoryPlan(row,payload.store_epoch);
      });
      const windowReview=document.createElement("button");windowReview.type="button";windowReview.textContent="Review one-time work exclusion";
      localMemoryButtons.add({button:windowReview,ticket,view});
      windowReview.addEventListener("click",()=>{
        if (used || !current() || chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy || Boolean(microphone && microphone.active)) return;
        used=true;reviewLocalWindow(row,payload.store_epoch);
      });
      block.append(label,body,forget,replace,plan,windowReview);
      if (row.kind === "preference") {
        const history = document.createElement("button");
        history.type = "button";
        history.textContent = "Show preference revision history";
        localMemoryButtons.add({button:history,ticket,view});
        const status = document.createElement("p");
        status.setAttribute("role","status");
        history.addEventListener("click", async () => {
          if (used || !current() || history.disabled || chatBusy || startBusy ||
              obligationBusy || attachmentBusy || asrBusy || microphone?.active) return;
          history.disabled = true;
          status.textContent = "";
          try {
            const result = await request({cmd:"local-memory-preference-history",
              ...row, store_epoch:payload.store_epoch});
            if (used || !current()) return;
            if (!localPlanKeys(result,["status","revision_count"]) ||
                result.status !== "local-memory-preference-history" ||
                !Number.isInteger(result.revision_count) || result.revision_count < 1 ||
                result.revision_count > 100) throw new Error("history unavailable");
            const earlier = result.revision_count - 1;
            status.textContent = earlier === 0 ? "This preference has no earlier revisions." :
              "Earlier revisions excluded from use: " + earlier + ".";
          } catch {
            if (!used && current()) status.textContent = "Preference history is unavailable. Refresh Local memory to try again.";
          } finally {
            if (!used && current()) history.disabled = false;
          }
        });
        block.append(history,status);
      }
      offerReviewedDatePicker(block,()=>!used && current() && currentSetup(),{
        label:"Show a date beside this statement",
        preview:(date,active)=>localMemoryPlanOnDate(row,payload.store_epoch,date,active,ticket)
      });
      item.append(block);
    }
    activeLocalMemoryList=list;
    const transcript=document.querySelector("#chat-transcript");transcript.scrollTop=transcript.scrollHeight;
  } catch {if(canPublish())addNote("Local memory outcome is unknown. Use show local memory to inspect; nothing was retried.");}
  finally {if(ticket===chatTicket){chatBusy=false;updateCompanionControls();}}
}


// Explicit saved absolute windows; no automatic application or model context.
const planningPreferenceRetention="At most 64 retained preferences including revoked and old-epoch rows. Revocation excludes retrieval; it does not purge bytes or reclaim capacity.";
function validPlanningPreferences(p,status,expected=null) {
  const uuid=x=>typeof x==="string" && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(x);
  if (!localPlanKeys(p,["status","profile","store_epoch","records","scope","authority","model_use","automatic_use","effects","local_change","target_id","retention"]) || p.status!==status || p.profile!=="explicit-absolute-work-preferences-launch-v2" || !uuid(p.store_epoch) || p.scope!=="absolute-UTC-window; explicit selection required for every proposal" || p.authority!=="caller-entered-preference-only" || p.model_use!==false || p.automatic_use!==false || !Array.isArray(p.effects) || p.effects.length || p.retention!==planningPreferenceRetention || !Array.isArray(p.records) || p.records.length>64) return false;
  const ids=new Set();
  for (const r of p.records) {
    if (!localPlanKeys(r,["id","note_id","store_epoch","kind","text","start","end","selection_proof"]) || !uuid(r.id) || typeof r.selection_proof!=="string" || !/^[0-9a-f]{64}$/.test(r.selection_proof) || ids.has(r.id) || !uuid(r.note_id) || r.store_epoch!==p.store_epoch || !["preference","goal"].includes(r.kind) || typeof r.text!=="string" || /^ *$/.test(r.text) || /[\x00-\x1f\x7f-\x9f\u2028\u2029]/.test(r.text) || utf8Size(r.text)===null || utf8Size(r.text)>512 || !localWindowTime(r.start) || !localWindowTime(r.end) || Date.parse(r.start)>=Date.parse(r.end)) return false;
    ids.add(r.id);
  }
  if (status==="planning-preference-revoked") return expected && p.store_epoch===expected.store_epoch && p.local_change==="retrieval-excluded" && p.target_id===expected.id && p.records.length===0;
  const changes={"planning-preference-saved":"saved","planning-preference-already-saved":"none","planning-preference-list":"none","planning-preference-selected":"none"};
  if (!Object.hasOwn(changes,status) || p.local_change!==changes[status] || p.target_id!==null) return false;
  if (status==="planning-preference-list") return true;
  return expected && p.records.length===1 && Object.keys(expected).filter(k=>k!=="selection_proof" || status==="planning-preference-selected").every(k=>p.records[0][k]===expected[k]);
}
function validSavedWindow(p,expected) {
  return localPlanKeys(p,["status","preference","proposal","effects"]) && p.status==="saved-work-exclusion-plan" && Array.isArray(p.effects) && !p.effects.length && validPlanningPreferences(p.preference,"planning-preference-selected",expected) && validLocalWindow(p.proposal,{id:expected.note_id,store_epoch:expected.store_epoch,kind:expected.kind,text:expected.text,start:expected.start,end:expected.end});
}
async function planningPreferenceAction(action,fields=null) {
  localMemoryEdit=null;localMemoryView+=1;tutorContext=null;
  for (const item of localMemoryButtons) item.button.disabled=true;
  localMemoryButtons.clear();
  const ticket=chatTicket,view=localMemoryView,setupGeneration=accountSetupGeneration;
  const current=()=>ticket===chatTicket && view===localMemoryView;
  const currentSetup=()=>setupGeneration===accountSetupGeneration;
  if (action==="save" && (!localWindowTime(fields.start) || !localWindowTime(fields.end) || Date.parse(fields.start)>=Date.parse(fields.end))) {addNote("Enter exact UTC minute instants with end after start; open a fresh review. Nothing was saved.");return;}
  const writesPreference=action==="save" || action==="revoke";
  const canPublish=()=>current() && (writesPreference || currentSetup());
  chatBusy=true;updateCompanionControls();
  try {
    const p=await request({cmd:"planning-preference-"+action,...(fields||{})});
    if (!canPublish()) return;
    if (p?.status==="rejected") {
      if (writesPreference && ["planning-preference-save-not-applied","planning-preference-revoke-not-applied"].includes(p.reason)) addNote("This preference write was not applied. Check the current note, host next-24-hour window and retained limit; nothing was retried.");
      else addNote(writesPreference ? "The preference write could not be confirmed. A write may already have committed. Use show planning preferences to inspect; nothing was retried." : "The saved preference or proposal was unavailable or changed. This request did not save or revoke a preference; nothing was retried.");
      return;
    }
    if (action==="plan") {
      if (!validSavedWindow(p,fields)) {addNote("Saved preference or proposal proof did not match. Nothing was retried; inspect planning preferences again.");return;}
      const item=addEntry("chat-model","VANCE",p.proposal.plan.reply,"Explicit saved window · One proposal only");
      const note=document.createElement("p");note.textContent="Selected caller statement (not interpreted): "+fields.text;
      const info=document.createElement("p");info.textContent="The existing preference remains stored. Its absolute UTC window was used only for this proposal, without interpreting the statement or changing fixed events, deadlines or priorities. No additional preference, proposal or calendar event was saved; nothing was sent. Every later use needs another explicit selection. This is caller preference, not verified availability.";
      item.append(note,info);appendEvidence(item,p.proposal.plan.data,"Reviewed inputs & saved explicit window");
    } else {
      const status=action==="save" && p?.status==="planning-preference-already-saved" ? p.status : {save:"planning-preference-saved",list:"planning-preference-list",revoke:"planning-preference-revoked"}[action];
      if (!validPlanningPreferences(p,status,fields)) {addNote(writesPreference ? "Preference receipt could not be confirmed. A write may already have committed; use show planning preferences to inspect. Nothing was retried." : "The preference list could not be confirmed. This request did not save or revoke a preference; nothing was retried.");return;}
      const item=addEntry("chat-model","VANCE",action==="revoke" ? "Excluded this saved window from future retrieval. Earlier bytes and references remain." : action==="save" ? p.status==="planning-preference-already-saved" ? "This exact active window is already saved." : "Saved this absolute UTC window for explicit reuse later today." : "Saved absolute UTC work-window preferences","Local preference · No automatic use");
      const info=document.createElement("p");info.textContent=planningPreferenceRetention+" Absolute dates are not recurring routines or verified availability. Expired windows may remain listed; the host rechecks its next 24 hours when used. Forgetting/replacing a note excludes its windows, while retained rows still count. No AI, automatic planning, scheduling or sending.";item.append(info);
      if (!p.records.length && action!=="revoke") {const empty=document.createElement("p");empty.textContent="No current saved planning preferences.";item.append(empty);}
      for (const row of p.records) {
        const section=document.createElement("section"),body=document.createElement("pre");body.textContent=row.text+"\nUTC "+row.start+" to "+row.end;section.append(body);
        let used=false;
        for (const [mode,label] of [["plan","Use this saved window for one proposal"],["revoke","Revoke this saved window"]]) {
          const button=document.createElement("button");button.type="button";button.textContent=label;localMemoryButtons.add({button,ticket,view});
          button.addEventListener("click",async()=>{
            if (used || !current() || chatBusy || startBusy || obligationBusy || attachmentBusy || asrBusy || Boolean(microphone && microphone.active)) return;
            if (mode==="plan" && !currentSetup()) {
              button.disabled=true;
              addNote("Open your saved planning preferences again after changing account setup.");
              return;
            }
            used=true;await planningPreferenceAction(mode,{...row});
          });section.append(button);
        }
        item.append(section);
      }
    }
    const transcript=document.querySelector("#chat-transcript");transcript.scrollTop=transcript.scrollHeight;
  } catch {if(canPublish())addNote(writesPreference ? "Preference write outcome could not be read. A write may have committed; use show planning preferences to inspect. Nothing was retried." : "The saved preference or proposal could not be read. This request did not save or revoke a preference; nothing was retried.");}
  finally {if(ticket===chatTicket){chatBusy=false;updateCompanionControls();}}
}

// Supplied Canvas resources stay on the one chat surface. No model or account
// operation is inferred from these files, a course name, or a contact claim.
function clearCourseFlow() {
  courseSerial++;courseFlow=null;rosterStaging=null;
  for(const b of courseButtons)b.disabled=true;
  courseButtons=[];
}
function canvasSource(p,selected) {
  const s=p?.source,a=p?.attachment;
  if(!s || !a || a.eligible!==true || a.id!==selected.id || a.kind!==selected.kind || a.sha256!==s.sha256 || a.source_id!==s.source_id ||
     (selected.sha256 && selected.sha256!==s.sha256) || (selected.source_id && selected.source_id!==s.source_id) ||
     !/^[a-f0-9]{64}$/.test(s.sha256||"") || s.revision!=="selected-"+selected.kind+"-v1" ||
     !contactUUID(s.source_id?.slice((selected.kind+":").length)) || !s.source_id.startsWith(selected.kind+":") ||
     !Number.isSafeInteger(s.grant_generation) || s.grant_generation<1 || !contactSize(s.store_epoch,80) || !s.store_epoch.trim() || s.store_epoch.includes("\0"))throw new Error("canvas-source");
  return s;
}
function canvasLimits(p) {
  if(!p || p.contact_verified!==false || p.send_capable!==false || p.schedule_eligible!==false || !Array.isArray(p.effects) || p.effects.length)throw new Error("canvas-authority");
}
function canvasCourseRow(r) {
  if(!r || !/^[1-9][0-9]{0,18}$/.test(r.course_id||"") || !r.fields || !r.citations || !r.citations.id)throw new Error("course-row");
  for(const [field,c] of Object.entries(r.citations)) {
    if(c.basis!=="supplied-canvas-json-field-v1" || c.resource!=="courses" || !/^\/[0-9]+\/[a-z_]+$/.test(c.pointer||"") || !c.pointer.endsWith("/"+field) || !/^[a-f0-9]{64}$/.test(c.resource_sha256||"") || !/^[a-f0-9]{64}$/.test(c.value_sha256||""))throw new Error("course-citation");
  }
  for(const f of Object.values(r.fields))if(!f || !["missing","null","value"].includes(f.state) || (f.state==="value" && !contactSize(f.value,256)))throw new Error("course-field");
  return r;
}
function courseDisplay(row) {
  return (row.fields.name?.state==="value" ? row.fields.name.value : "Unnamed supplied course")+" · ID "+row.course_id+
    (row.fields.course_code?.state==="value" ? " · "+row.fields.course_code.value : "");
}
function courseButton(item,label,fn,current) {
  const b=document.createElement("button");b.type="button";b.textContent=label;courseButtons.push(b);
  b.addEventListener("click",()=>{if(current() && !chatBusy && !attachmentBusy)return fn();});item.append(b);return b;
}
async function canvasCourseMessage(text,binding) {
  const selected=activeAttachment ? {...activeAttachment} : null;
  const normalized=text.trim().toLowerCase().replace(/[.!?]+$/,"");
  const listKind={"show saved courses":"canvas-courses","show saved rosters":"canvas-roster"}[normalized];
  if(listKind) {
    const ticket=++chatTicket,serial=courseSerial;chatBusy=true;updateCompanionControls();chatText.value="";
    try {const p=await request({cmd:listKind+"-list"});if(ticket===chatTicket && serial===courseSerial)renderSavedAttachments(p,listKind);}
    catch {if(ticket===chatTicket)addNote("Saved supplied resources could not be listed.");}
    finally {if(ticket===chatTicket){chatBusy=false;updateCompanionControls();}}
    return true;
  }
  if(!selected || !["canvas-courses","canvas-roster"].includes(selected.kind))return false;
  const choice=/^choose course ([1-9][0-9]*)$/.exec(normalized),body=/^draft email: ?([\s\S]*)$/i.exec(text);
  if(choice) {await chooseCourseRow(Number(choice[1])-1);chatText.value="";return true;}
  if(selected.kind==="canvas-roster" && body) {await canvasContactDraft(selected,body[1],binding,text);return true;}
  if(!["show courses","show instructors","show contact addresses","show email addresses"].includes(normalized)) {
    clearCourseFlow();addNote("For supplied course resources, say ‘show courses’ or ‘show instructors’. After selecting an address, use ‘draft email: ’ with your own words. Detach to ask an unrelated question. Nothing was sent to AI.");return true;
  }
  const serial=courseSerial,ticket=++chatTicket;
  const current=()=>serial===courseSerial && ticket===chatTicket && activeAttachment?.id===selected.id;
  chatBusy=true;updateCompanionControls();addEntry("chat-user","You",text,"");chatText.value="";
  try {
    if(selected.kind==="canvas-courses") {
      const p=await request({cmd:"canvas-courses-preview",id:selected.id});if(!current())return true;
      canvasLimits(p);const source=canvasSource(p,selected);
      if(p.status!=="canvas-course-claims" || p.profile!=="canvas-course-claims-v1" || p.course_selected!==false || !contactUUID(p.review_id) || !Array.isArray(p.courses) || p.courses.length>128)throw new Error("courses");
      const rows=p.courses.map(canvasCourseRow);
      if(new Set(rows.map(r=>r.course_id)).size!==rows.length || rows.some(r=>Object.values(r.citations).some(c=>c.resource_sha256!==source.sha256)))throw new Error("courses-proof");
      courseFlow={review_id:p.review_id,selected,source,rows};
      const item=addEntry("chat-model","VANCE",rows.length ? rows.map((r,i)=>(i+1)+". "+courseDisplay(r)).join("\n") : "No courses in this supplied list.","Supplied claims · Enrollment, current term, sections and freshness unverified");
      rows.forEach((r,i)=>courseButton(item,"Choose course "+(i+1)+": "+courseDisplay(r),()=>chooseCourseRow(i),current));
      appendEvidence(item,p,"Course fields & original resource citations");
    } else {
      if(!courseFlow?.choice_id)throw new Error("choose-course-first");
      const p=await request({cmd:"canvas-instructors-preview",id:selected.id,choice_id:courseFlow.choice_id});if(!current())return true;
      canvasLimits(p);canvasSource(p,selected);
      if(p.status!=="canvas-roster-claims" || p.claims?.course_id!==courseFlow.row.course_id || !sameContactKey(p.course_source,courseFlow.source) || p.choice_id!==courseFlow.choice_id)throw new Error("course-pair");
      const contacts=await request({cmd:"contact-preview",id:selected.id,kind:"canvas-roster"});if(!current())return true;
      renderCanvasContacts(contacts,selected,current);
    }
  } catch {if(current())addNote("Current supplied course evidence could not be confirmed. Select a current course list and choose a course again. Nothing was sent or inferred.");}
  finally {if(current()){chatBusy=false;updateCompanionControls();}}
  return true;
}
async function chooseCourseRow(index) {
  const saved=courseFlow;
  if(!saved?.review_id || !Number.isSafeInteger(index) || index<0 || index>=saved.rows.length){addNote("Show courses and explicitly choose a numbered course first.");return;}
  const serial=courseSerial,ticket=++chatTicket,current=()=>serial===courseSerial && ticket===chatTicket && courseFlow===saved;
  chatBusy=true;updateCompanionControls();
  try {
    const p=await request({cmd:"canvas-course-choose",id:saved.selected.id,review_id:saved.review_id,index,human_selected:true});if(!current())return;
    canvasLimits(p);const source=canvasSource(p,saved.selected),row=canvasCourseRow(p.course);
    if(p.status!=="course-chosen" || !contactUUID(p.choice_id) || !sameContactKey(source,saved.source) || JSON.stringify(row)!==JSON.stringify(saved.rows[index]))throw new Error("choice");
    courseFlow={choice_id:p.choice_id,source,selected:saved.selected,row};
    for(const b of courseButtons)b.disabled=true;
    const item=addEntry("chat-model","VANCE","Chosen: "+courseDisplay(row)+". Supply this course’s course-detail, teacher-enrollment and teacher-user JSON files. This cannot verify professor identity, your enrollment or applicability.","Explicit course choice · No school account connected");
    courseButton(item,"Select course-detail JSON",()=>startRosterFiles(),()=>serial===courseSerial && courseFlow?.choice_id===p.choice_id);
  } catch {if(current())addNote("The explicit course choice could not be confirmed. Show courses again.");}
  finally {if(serial===courseSerial && ticket===chatTicket){chatBusy=false;updateCompanionControls();}}
}
function startRosterFiles() {
  if(!courseFlow?.choice_id || attachmentBusy || chatBusy)return;
  rosterStaging={serial:courseSerial,choice_id:courseFlow.choice_id,parts:[]};canvasRosterFile.value="";canvasRosterFile.click();
}
async function readRosterPart() {
  const staging=rosterStaging,files=canvasRosterFile.files;
  if(!staging || staging.serial!==courseSerial || !files || files.length!==1)return;
  const ticket=++attachmentTicket,serial=courseSerial;
  attachmentBusy=true;updateCompanionControls();
  try {
    const file=files[0];if(!Number.isInteger(file.size) || file.size<1 || file.size>16384)throw new Error("bounds");
    const bytes=new Uint8Array(await file.arrayBuffer());if(serial!==courseSerial || ticket!==attachmentTicket)return;
    const decoded=window.ImperiumSelectedCanvas.decode(file.name,bytes);staging.parts.push(decoded.chunks.join(""));
    if(staging.parts.length<3) {
      const next=staging.parts.length===1 ? "teacher-enrollment" : "teacher-user";
      const item=addEntry("chat-note","VANCE","Selected "+file.name+" for this local preview. Next select the supplied "+next+" JSON. Files are not stored until final acknowledgement.","Raw UTF-8 resource bytes retained · Cancel or Stop discards this staging");
      courseButton(item,"Select "+next+" JSON",()=>{canvasRosterFile.value="";canvasRosterFile.click();},()=>serial===courseSerial && rosterStaging===staging);
      courseButton(item,"Cancel resource selection",()=>clearAttachmentView(false),()=>serial===courseSerial && rosterStaging===staging);
      return;
    }
    const raw=JSON.stringify({profile:"supplied-canvas-roster-v1",course_json:staging.parts[0],enrollments_json:staging.parts[1],users_json:staging.parts[2]});
    const packed=window.ImperiumSelectedCanvas.decode("Supplied-roster.json",new TextEncoder().encode(raw));
    pendingAttachment={...packed,kind:"canvas-roster"};rosterStaging=null;
    document.querySelector("#attachment-confirm").textContent="Use these three resources locally";
    document.querySelector("#attachment-disclosure").textContent="Store these three selected JSON resources as one local snapshot? Original resource strings are preserved. Supplied teacher/email claims remain unverified; no school login, AI read, account write, sending or date authority. Whole wrapper must fit 16 KiB. Forget excludes retrieval and retains stored bytes.";
    document.querySelector("#attachment-review").hidden=false;
  } catch {if(serial===courseSerial){rosterStaging=null;addNote("Resource selection refused: use three bounded UTF-8 JSON files whose combined wrapper fits 16 KiB. No partial resource was stored.");}}
  finally {if(ticket===attachmentTicket){attachmentBusy=false;updateCompanionControls();}}
}
function canvasContactEnvelope(p,selected) {
  canvasLimits(p);const s=canvasSource(p,selected);
  if(!courseFlow?.choice_id || p.course_choice_id!==courseFlow.choice_id || !sameContactKey(p.course_source,courseFlow.source) ||
     p.chosen_course?.course_id!==courseFlow.row.course_id || p.time!==null || p.account_write!==false)throw new Error("canvas-contact-pair");
  return s;
}
function canvasContactRow(row,s,index) {
  if(!row || row.candidate_index!==index || !Number.isInteger(index) || index<0 || index>9 || row.quote!==row.address_claim ||
     !contactSize(row.quote,254) || !/^[\x21-\x7e]+$/.test(row.quote) || row.contact_verified!==false || row.complete_plain_context!==null ||
     row.role!=="supplied TeacherEnrollment claim; not verified instructor or recipient" || row.provenance!=="supplied-canvas-roster-claimed" ||
     row.course_id!==courseFlow.row.course_id || !Array.isArray(row.unresolved) || !row.unresolved.includes("date-applicability") || !row.unresolved.includes("contact-deliverability"))throw new Error("canvas-contact");
  const pieces=row.quote.split("@"),local=pieces[0],domain=pieces[1],labels=domain?.split(".");
  if(pieces.length!==2 || !/^[A-Za-z0-9](?:[A-Za-z0-9._+\-]{0,62}[A-Za-z0-9])?$/.test(local) || local.includes("..") ||
     domain.length>253 || labels.length<2 || !labels.every(x=>/^[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?$/.test(x)) || !/^[A-Za-z]{2,63}$/.test(labels.at(-1)))throw new Error("canvas-address");
  const c=row.citation,e=row.enrollment_claim;
  if(!c || c.basis!=="selected-canvas-roster-field-v1" || !sameContactKey(c,s) || c.wrapper_sha256!==s.sha256 || c.wrapper_field!=="users_json" ||
     c.field?.basis!=="supplied-canvas-json-field-v1" || c.field.resource!=="users" || !/^\/[0-9]+\/email$/.test(c.field.pointer||"") ||
     !/^[a-f0-9]{64}$/.test(c.field.resource_sha256||"") || !/^[a-f0-9]{64}$/.test(c.field.value_sha256||"") ||
     e?.fields?.type?.value!=="TeacherEnrollment" || !e.fields.role || !["missing","null","value"].includes(e.fields.role.state) || (e.fields.role.state==="value" && !contactSize(e.fields.role.value,256)) || !contactSize(e.person?.name,256) || !/^[1-9][0-9]{0,18}$/.test(e.enrollment_id||"") || e.person?.email?.value!==row.quote || JSON.stringify(e.person.citations?.email)!==JSON.stringify(c.field))throw new Error("canvas-email-citation");
  return row;
}
function renderCanvasContacts(p,selected,current) {
  const source=canvasContactEnvelope(p,selected);
  if(p.status!=="source-contact-evidence" || p.profile!=="supplied-canvas-contact-evidence-v1" || p.recipient_bound!==false || !contactUUID(p.review_id) ||
     !Array.isArray(p.candidates) || p.candidates.length>10 || !Number.isInteger(p.examined_tokens) || p.examined_tokens<0 || p.examined_tokens>128 ||
     !Number.isInteger(p.omitted_tokens) || p.omitted_tokens<0 || p.candidates.length+p.omitted_tokens!==p.examined_tokens)throw new Error("canvas-preview");
  const rows=p.candidates.map((r,i)=>canvasContactRow(r,source,i));
  const item=addEntry("chat-model","VANCE",rows.length ? "Teacher-enrollment address claims for "+courseDisplay(courseFlow.row)+":" : "No supported email field for a matched teacher user in these supplied resources. Other contacts may exist.","Supplied role claims · Instructor identity, section, date applicability and deliverability unverified");
  let consumed=false;
  rows.forEach(row=>courseButton(item,row.quote+" · "+row.enrollment_claim.person.name+
    " · claimed role "+(row.enrollment_claim.fields.role.state==="value" ? row.enrollment_claim.fields.role.value : row.enrollment_claim.fields.role.state==="null" ? "explicitly null" : "unspecified")+
    " · enrollment "+row.enrollment_claim.enrollment_id+
    " · section "+(row.enrollment_claim.fields.course_section_id?.state==="value" ? row.enrollment_claim.fields.course_section_id.value : "unspecified")+
    " · Select this supplied claim for a local draft",async()=>{
    if(consumed)return;consumed=true;chatBusy=true;updateCompanionControls();
    try {
      const b=await request({cmd:"contact-bind",id:selected.id,kind:"canvas-roster",review_id:p.review_id,index:row.candidate_index,human_selected:true,acknowledged:true});if(!current())return;
      const bs=canvasContactEnvelope(b,selected),br=canvasContactRow(b.candidate,bs,row.candidate_index);
      if(b.status!=="contact-bound" || b.profile!=="local-contact-binding-v1" || !contactUUID(b.binding_id) || !sameContactKey(bs,source) || JSON.stringify(br)!==JSON.stringify(row))throw new Error("canvas-binding");
      contactBinding={id:selected.id,kind:"canvas-roster",source:{...bs},binding_id:b.binding_id,index:row.candidate_index,candidate:br,course_source:{...b.course_source},choice_id:b.course_choice_id};
      addNote("Selected "+br.quote+" as an unverified supplied teacher claim. Type ‘draft email: ’ followed by your own words. This creates a local preview only; dates are not resolved and nothing is saved to an account or sent.");
      const recipient={...contactBinding};
      const item=addEntry("chat-note","VANCE","For an explanation request, explicitly choose a complete supplied homework text. Tutoring answers are not email evidence.","Supplied homework identity and recipient remain unverified");
      courseButton(item,"Choose a saved text for this explanation request",()=>chooseDraftWording(recipient),current);
    } catch {if(current())addNote("That contact selection could not be confirmed. Say ‘show instructors’ again.");}
    finally {if(current()){chatBusy=false;updateCompanionControls();}}
  },current));
  appendEvidence(item,p,"Typed email field, enrollment claim & source limitations");
}
async function canvasContactDraft(selected,body,binding,text) {
  if(!binding || binding.kind!=="canvas-roster" || binding.id!==selected.id || binding.source.sha256!==selected.sha256 || binding.choice_id!==courseFlow?.choice_id) {addNote("Say ‘show instructors’ and explicitly select a current address claim first.");return;}
  const serial=courseSerial,ticket=++chatTicket,current=()=>serial===courseSerial && ticket===chatTicket && activeAttachment?.id===selected.id;
  chatBusy=true;updateCompanionControls();addEntry("chat-user","You",text,"");chatText.value="";
  try {
    const p=await request({cmd:"local-draft",id:selected.id,kind:"canvas-roster",binding_id:binding.binding_id,body});if(!current())return;
    const s=canvasContactEnvelope(p,selected),r=canvasContactRow(p.candidate,s,binding.index);
    if(p.status!=="local-draft" || p.profile!=="local-user-text-draft-v1" || p.binding_id!==binding.binding_id || !sameContactKey(s,binding.source) ||
       p.subject!==null || p.body!==body || p.to_claim!==r.quote || JSON.stringify(r)!==JSON.stringify(binding.candidate) || p.body_origin!=="exact user-supplied text; no model or tutor context")throw new Error("canvas-draft");
    const item=addEntry("chat-model","VANCE","To (unverified supplied claim): "+p.to_claim+"\n\n"+p.body,"LOCAL USER-WRITTEN DRAFT · Dates/applicability unresolved · Not saved to an account or sent");
    appendEvidence(item,p,"Two current selected sources & exact recipient field");contactBinding=binding;
  } catch {if(current())addNote("A current course, roster, contact or literal-body receipt could not be confirmed. Nothing was sent. Say ‘show instructors’ to reselect.");}
  finally {if(current()){chatBusy=false;updateCompanionControls();}}
}
