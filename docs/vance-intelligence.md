# One VANCE across conversation, work and engineering

The person should be able to talk to the same VANCE while wearing glasses, at a desk, or on a phone. A change of subject can change which tools are useful. It should preserve their chosen wording and the scope of the conversation. Engineering now has a separate [local spatial workbench](../research/engineering-simulation/README.md). Its first user-testing target is a conventional monitor and webcam.

| User intent | Existing foundation | Evidence required for an answer |
| --- | --- | --- |
| “What do I have on Thursday?” | Studio, scoped conversation history, Google Calendar | Current owner, calendar, date, time zone and a successful read. |
| “Follow up with the customer about the prototype.” | Lead intake, local follow-up draft and Gmail review | Resolve the customer and exact draft. An authorized dispatch and its provider receipt determine what VANCE can report. |
| “I've had enough of work. Keep me company for a bit.” | Opt-in Company, tone preferences, quiet and stop controls | Respect the request and private context. Carrying a familiar voice across channels does not confer permission to recall a customer discussion. |
| “Show me what happens if I reverse the input on this gear set.” | A5 geometry and tracking research plus the offline solver | Resolve the selected assembly revision, axis, speed, ring constraint and units. Return the assumptions, reference checks and scene coordinates with the result. |

## What we own

Keep the existing local Qwen as a replaceable language model. The VANCE-specific system includes the instructions and examples, retrieval boundaries, tool definitions, approvals, execution records, speech delivery, spatial interface and evaluations. A request to train new weights should name a measured failure. Compare an instruction change, a tool or retrieval fix, and an adapter on the same unseen threads. Version the winning combination so it can be rolled back. The experimental voice-training handoff has its own [audit and evidence limits](nemotron-handoff-audit-20261207.md).

The runtime should make the narrowest useful capability available for the current turn. Ordinary chat can answer immediately. A consequential write still goes through the existing executor. A numerical request gets a typed proposed scenario with explicit inputs. The user can correct that proposal. Results are tied to the exact inputs that produced them. A change from 60 to −36 rpm retires the old overlay. An explanation or translation may change the wording while preserving the units, sign, result and limitations.

Reuse the existing [conversation playbook](../prototype/fixtures/conversation_playbook/manifest.json), [reasoning contract](../prototype/imperium/pilot/reasoning.py), [conversation lanes](../prototype/imperium/pilot/studio_conversation_lanes.py) and [lead follow-up flow](../prototype/imperium/pilot/studio_lead_followup.py). Prior user turns and imported CAD notes can provide context. Each tool must check account, selection, permissions and freshness independently. Training data needs explicit rights and provenance. Personal mail, business conversations and microphone recordings should stay out of training by default.

## A shared assembly on monitors and glasses

An engineer should be able to bring a virtual aircraft into an empty workspace, enlarge it, move around it, isolate a component, and run an analysis that supports that component. A physical aircraft is optional. Screen-space manipulation uses the attached camera and monitor. A tracked headset can present the same scene in surrounding space. Registration to a real object is a third use case with its own calibration. Use local workstation compute initially. Measure device capability, delay and tracking before moving calculations onto the wearable.

1. Identify the part and revision. Review scale, axis, materials, boundary conditions and missing measurements before computation.
2. Run a versioned solver suited to that question. Record inputs, assumptions, numerical checks and applicable range. A gear-speed result offers no evidence about fatigue or failure.
3. Attach each result to its assembly coordinates. For overlays on a real part, also track the physical registration transform, calibration age and pose confidence. Withdraw the overlay on loss of registration or revision mismatch.
4. Compare predictions with independent measurements for the intended use. Set tolerances with the engineer before measuring. Record reference instrument uncertainty, repeatability, overlay error in millimetres, end-to-end latency and tracking loss. Physical agreement and comfortable interaction have separate acceptance criteria. [NASA model and simulation credibility guidance](https://standards.nasa.gov/standard/nasa/nasa-std-7009)

The A5 [hand tracking study](../research/spatial-hand/spatial-fusion-study/README.md) distinguishes synthetic camera tests, renderer timing and physical measurements. The workbench now inspects named imported triangles and animates a reference-checked A5 drive. The desktop test asks a user to acquire, turn, resize and release parts with their webcam. For headset testing, measure tracking and display latency independently. The first physical simulation check remains comparison against a marked gear set. Vehicle-specific analysis requires a defined load case, calibrated inputs and validation against the vehicle or a representative test article.

## Evaluating the whole assistant

Use repeated threads that switch context mid-task. Grade the actual inbox or calendar state for personal work, recipient and payload for business work, the person's reported comfort and ability to stop for company, and units, numerical error and registration error for engineering. Include ambiguous requests, corrections and unsupported physics. A routing score alone cannot establish any of these outcomes. Run the same cases, hardware and resource limits before changing model weights.
