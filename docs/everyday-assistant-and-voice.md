# What everyday VANCE is for

Everyday VANCE is the free, text-only entry to the full digital assistant. You can ask a math question, catch up on important mail, run a business project or have it use its own computer to build a website. A project can outlive the conversation that started it. You can return by text to inspect the result, correct a detail or keep working. The [launch roadmap](launch-roadmap.md) covers the shared intelligence, training, voice, calling and physical systems.

In a study of consumer ChatGPT conversations, practical guidance, seeking information and writing together accounted for three quarters of use. That supports investing in ordinary questions and good writing from day one. It leaves open which recurring jobs VANCE users will actually delegate. [How people are using ChatGPT](https://openai.com/index/how-people-are-using-chatgpt/)

## What people could hand over

| A moment in someone's day | What VANCE should contribute | How we would know it helped |
| --- | --- | --- |
| “What actually needs me before lunch?” | Read the permitted inbox and calendar. Surface the form due at eleven, the meeting that moved and which message can wait. Show what was checked and when. | The person can choose their next move in one glance. If a source is unavailable, they can see the gap. |
| “Can I fit groceries in before practice?” | Work back from practice, the store trip and travel time. Ask where practice is only if it changes the answer. | The suggested window fits the actual constraints. The person can see which duration was estimated. |
| “Ask Joe if Thursday works. Actually, Friday.” | Resolve which Joe, preserve the correction and show the exact outgoing text. Carry the approved version through and report the receipt. | The right Joe receives one message about Friday. The person can tell if delivery is still uncertain. |
| “Remind me when I get home to grab the return label.” | If authorized arrival triggers are available, use one. Otherwise offer a time reminder the user can rely on. | A real reminder exists with a trigger the device supports. Duplicates and withdrawn reminders stay quiet. |
| “Split this bill four ways with an eighteen percent tip.” | Give the amount first. Recalculate from the original figures if the party changes to three. | The total and each share reconcile, including any odd cent. |
| “Help me tell my professor I need another day.” | Draft something that sounds like the person. Keep the reason they shared privately out of the message unless requested. | The user has a draft they would send with little editing and control over the recipient and contents. |
| “I’ve had a long day. Just sit with me for a minute.” | Make room for quiet. Follow the person's lead if they want to talk, play a game or reach someone. | They can stop or switch topics without another question. Check-ins and durable recall follow their choices. |

## What makes it feel like one assistant

The practical launch test starts and finishes in messages. Ask about the day, plan a small event, correct the date, create a registration page and send an approved invitation. Return later to revise the page or ask “Did that go through?” VANCE should identify the project, check the relevant external state and give an honest answer. Personal and work contexts each retain their own permissions, people and memory.

For the first everyday release, prioritize quick answers, inbox and calendar catch-up, scheduling, drafts, reminders, opt-in text company and an isolated computer workspace with files and previews. A commuter should be able to read two sentences about a changed plan. A club organizer should be able to open a working signup page and revise it from the same thread. These are representative jobs for an open-ended assistant.

Then extend the same pattern to errands, bookings, travel changes and household purchases. A haircut appointment needs a location and a confirmed slot. A grocery order also needs the exact items, substitutions, destination and final price. A dinner suggestion can be useful even when VANCE has no booking access. Each additional capability should earn its place by finishing a recurring job well.

Test those jobs with students, working adults and caregivers using their own everyday language. Count factual errors, extra turns, corrections the person had to repeat, unrequested interruptions and independently verified task outcomes. Ask which jobs they would willingly hand over again. A useful answer can end the conversation.

## Voice casting

| Delivery | Casting direction |
| --- | --- |
| Friend | One male and one female choice. Natural, warm and easy to listen to over breakfast or a long drive. Give the male choice a little depth. Favor clarity and ease in both. |
| Butler | One mature British male and one mature British female choice. Aim for a composed, lower register, precise diction and dry warmth. The reference is the manner of someone discreet and experienced. Use original voices. |
| Robotic | One neutral identity. Clear diction, measured timing, a trace of synthetic texture. Keep numbers and names easy to understand. |
| Balanced | Optional male and female voice choices for someone who wants a straightforward, everyday delivery. Either could accompany any of the three text presets. |

The room contains 21 interpretations across seven groups. Every candidate reads a shared sentence and four fictional scenes. The calendar scene preserves the approved reference wording for the three presets. The neutral group's three candidates are cadence and texture variations on a single stock-voice blend. Casting names identify recipes. Age, perceived gender, warmth and naturalness are listening judgments.

Run `.vance/kokoro-voice-env/Scripts/python.exe ops/build_voice_casting.py --output "../VANCE Voice Casting"` in the repository, then open the resulting `index.html`. The 105 recordings use the installed Kokoro v0.19 CPU assets. The [upstream speaker list](https://github.com/k2-fsa/sherpa-onnx/blob/master/c-api-examples/kokoro-tts-en-c-api.c) identifies the stock American and British voices used in the casting recipes.

This edition also includes a blind comparison using nine previously rendered Pocket (Alba and George) and Tontaube Flash (Marcus) recordings. To recreate that optional room from the retained synthetic fixtures, use `ops/build_voice_context_audition.py` with source `.vance/flash-context-audition-20261202-a` and output `../VANCE Voice Casting/engine-comparison` under the Studio Python environment. Run the casting builder again with `--page-only` to link it.

The shortlist exports as plain text with stable voice IDs. After shortlisting, audition the finalists inside a real conversation, including a correction, silence, a number read-back and a phone-bandwidth turn. Track first-audio delay and interruptions separately from how much listeners like the voice.
