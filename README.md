# VANCE

[Product lines and project map](docs/VANCE_PRODUCT_LINES.md) defines Everyday, Comfort, Business and Awoken and links each to its code, evidence and open release criteria.

In regular owner Studio chat, try **“Make a page for our Saturday car meet.”** Give it a date, local start time and venue, then open the private site from the reply. **“Move it to Sunday and put parking directions above the schedule”** updates that same preview. **“Undo that last change”** restores the preceding version. On a later visit, **“Open the car meet page”** brings it back. Free-form briefs use the installed local model. [Project sharing and verification](docs/site-chat.md)

Site Studio can use a designer's palette on a new brief or an existing site. Paste a public [21st.dev theme](https://21st.dev/community/themes) link into the brief and specify light or dark mode. Try “Use https://21st.dev/@serafimcloud/themes/vintage-paper in dark mode” on the recording example. **Design…** also lets you choose Editorial, Sleeve or Index and preview the change before saving. The editor reads the selected public theme page and embeds its colors locally. Exported pages work offline and credit the theme author through a source link.

Open [Site Studio](Open%20VANCE%20Site%20Studio.cmd) on the pilot Windows machine to turn a brief into an interactive field guide using the installed local Qwen model. Choose **Open example** for an editable recording-session rental planner. Try “Change only the budget to 80 dollars,” preview the changes, then save the draft or discard it. The version picker supports preview, export and restore. The exported HTML runs offline. A new project accepts an optional JPEG cover and a [catalog in CSV format](prototype/imperium/pilot/site_studio_assets/room-tone.csv) with illustrative prices in US dollars.

On Windows with Python 3.11 installed, open the [Everyday signup workspace](Open%20VANCE%20Signup%20Workspace.cmd). Send “Make a signup page for Saturday Car Meet”, then “Cap it at 60”. Open the private page to try its registration form. Projects and signups stay on this computer. Reopen the desktop workspace to continue editing.

For the same-machine Bandwidth pilot, **Connect owner workspace** lets the desktop request a ten-minute pairing text for an already linked owner phone. Select the existing pilot database and account. After the authenticated callback and desktop confirmation, both clients can edit the same project. Try “For Saturday Car Meet, move it to 2027-06-13, set the venue to Spring Hall and cap it at 60”. **Recent changes** shows the previous and new values. Undo preserves registrations. **Disconnect phone** pauses text access and closes the paired preview. The preview link is local to the desktop. The cross-channel flow has been tested with a simulated carrier.

Open the [spatial workbench](research/engineering-simulation/README.md) to inspect a local Blender-exported assembly on a monitor, move it with a webcam, or play the A5 gear simulation.

The [spatial hand hardware and tracking experiments](research/spatial-hand/README.md) include the wearable CAD and electronics, paired grab and rotation results, failure cases, and the next physical test.

## Start using the local assistant

The concise [owner quick-start and live readiness guide](docs/owner-current-quickstart.md)
shows the installed launch options, current usable features and exact pilot gates.

On a configured Windows owner machine, open **VANCE Studio - Quick start
Offline** from the Start Menu to speak or type without loading connected
provider credentials. **VANCE Studio - Quick start** uses the separately
configured owner authorization for reviewed work. Both are optional entries;
the existing launch paths remain unchanged. See [installation and launch](docs/studio-model-preference.md).

If the stock voice pauses or stutters, try the explicitly optional
**VANCE Studio - Quantized voice trial (Offline)**. It used the same stock
voices in local software comparisons and reduced measured underflow, but
still has timing variability. Close it and return to the regular Offline
shortcut to compare; your voice preferences are not changed. See the
[voice measurements and limitations](docs/pocket-speech-smoothness-study.md).

- Check the microphone and preview the selected expressive voice in Audio setup. Choose a different stock voice from the workspace preferences. Text input
  remains available if microphone preparation is still underway or unavailable.
  If audio activation or the microphone fails, retry from the workspace; VANCE
  only reports listening once capture is actually active.
- In Voice → Language & regional voice, preview an installed local voice and
  apply or reset its playback locale independently of wording and stock voice.
  A requested region is used only when an installed local voice matches it;
  unavailable speech falls back to text, not another accent. See
  [voice locale preferences](docs/studio-voice-locale.md).
- Use Shift+Enter for additional lines on desktop (Enter sends), or Return
  and the explicit Send control on mobile. Unsent text is preserved when a
  submission is blocked.
- Use the persistent Chat, Connections, Activity, Voice and Privacy rail to
  jump to existing workspace controls, including on a narrow phone display.
  [Navigation details](docs/studio-workspace-navigation.md).
- For a completed normal answer or composed draft, **Copy reply** is an
  explicit local clipboard option. It never sends the text or authorizes work.
- Try an ordinary question, correct a detail, ask for a local reminder, or say
  “repeat that” after a fully completed conversational reply. The model drives
  ordinary dialogue; repeats and exact reviewed work retain separate authority.
- For an admitted read-only connection, **Choose saved target** can prepare an
  exact request in the editable message field. It does not send or grant
  permission. Send it when ready and use the ordinary review if required.
  See [the saved-target chooser](docs/studio-admitted-targets.md).
- Activity shows the actual saved work evidence. A local review or connection
  card is not a provider-completion or delivery receipt. Use Company only when
  you want a separate private conversation; human-channel priority mute and
  offline mode remain available.

The [current evidence](PROJECT_STATE.md) distinguishes working local features
from outstanding live verification. The dedicated carrier outbound path is
still blocked, and native iMessage/RCS, a heard owner call, live Hume evaluation,
and separate participant tests have not passed. No paid service is required
for the local path.

[Optional check-ins and recall](docs/company-preferences.md) now let an owner
choose a daily/weekly invitation and control context retrieval. Check-ins default
off, respect contact rules, and skip stale slots after outages.

[Scoped local erasure and Google disconnect](docs/privacy-lifecycle.md) now fence
stale replies, remove selected content copies and preserve duplicate prevention.
Uncertain external outcomes block full erasure until reconciled.

The [opt-in company and offline analog slice](docs/company-offline-analogs.md)
now shares SMS/voice identity with separate conversation contexts and local home
drafts. Reconnection cannot send drafts; exact fresh approval is required.
Component/model evidence exists; full Batch C acceptance remains open.

Shared [action correction contracts](docs/action-corrections.md) now fence old
approvals, reconcile uncertain writes and require new review for replacements.
Local evidence includes real connector code against simulated Google HTTP state;
the complete owner/handset workflow remains unaccepted.

The [local browser voice lab](docs/local-voice-lab.md) now streams offline
transcription into the shared assistant and installed local speech, with
interruption and acknowledged playback history. Local synthetic/Chrome evidence
exists; an actual owner microphone session, full call and Batch B acceptance remain open.

VANCE is one personal assistant under development for useful work, conversation and nonclinical companionship across text and voice. The goal includes native rich messaging on iPhone, persistent context, independent wording/voice preferences, authorized connected work, and later offline habitat and dry-crew analogs. The portable Python pilot currently uses SMS; iMessage/RCS support remains unverified.

Start with the [full updated goal](docs/VANCE_UPDATED_GOAL.md), [current evidence/next action](PROJECT_STATE.md) and [Batch A evidence](docs/batch-a-evidence.md). Real Google connector checks and authenticated owner SMS intake passed; outbound SMS replies are blocked by a provider HTTP 403. The full pilot is not accepted. Existing desktop workflows remain available for reuse, including the historical iMessage boundary; see [messaging direction](docs/messaging-channels.md).

See the [prototype guide](prototype/README.md) and [completion checklist](MASTER_CHECKLIST.md). This repository contains source, synthetic fixtures, tests and selected build metadata. Some local integration tests require separately provisioned assets and historical fixtures.
