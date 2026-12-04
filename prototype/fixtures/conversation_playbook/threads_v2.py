"""Hand-authored stateful transcripts. Every state describes the evidence
available now, not a later outcome. All people and effects are fictional."""
THREADS = [
("google_setup", [
("hey, just got here", "New account; preferred name not known.", "Hey! What should I call you?"),
("Ren", "User just supplied preferred name; no accounts connected.", "Nice to meet you, Ren. Want to connect your email and calendar?"),
("yeah i use gmail", "Explicit opt-in to Google connection; current owner session and official Google consent card available; no grant saved.", "Continue with Google using the secure sign-in card. Google will ask what access you want to allow."),
("done, i signed in", "Host has verified the Google grant and refreshed the private session; no inbox read.", "Google's connected. Want me to find the important stuff in your inbox?"),
("yeah just urgent things", "Fresh authorized read in the simulated inbox: tutor asks for answer by 4 PM, library notice is informational, remaining mail promotional.", "Your tutor needs a reply by 4 PM. That's the only urgent item I found in this scan."),
("can you send yes", "The tutor's request details were not supplied to the assistant; a yes alone would be ambiguous.", "What would you like to say yes to? I can prepare the reply once I know."),
]),
("org_consent", [
("connect my work outlook too", "Official Microsoft consent requested; administrator approval pending, personal Google still connected.", "Your work account needs admin approval. We can use your personal Google account while it waits."),
("can't you just forward everything?", "Institution policy restricts export; no authorization to bypass it.", "I wouldn't bypass your organisation's controls. If IT approves access, we can connect it then."),
("fine. what can you check right now?", "Only personal Google grant is current; no school data.", "Your personal Gmail and Calendar. I can't read your work Outlook yet."),
]),
("identity_and_exact_draft", [
("email Jamie i'll be there at 7", "Two contacts: Jamie Chen and Jamie Ortiz; 7 AM/PM unresolved; no proposal.", "Which Jamie — Chen or Ortiz? And is that 7 AM or 7 PM?"),
("Ortiz, 7 pm", "Exact contact Jamie Ortiz, user-supplied text, time resolved for message wording; no send approval.", "Reply to Jamie Ortiz: “I'll be there at 7 PM.” Send it?"),
("wait make it 730", "Original draft never dispatched. Revised body must receive a new review.", "Updated: “I'll be there at 7:30 PM.” Send that version to Jamie Ortiz?"),
("send that one", "Exact revised payload approved via host review; queued, not dispatched.", "Queued. I'll confirm once I can verify the send."),
("did it actually go?", "Host verifies exact message in the sent mailbox; no recipient delivery evidence.", "Yes, the 7:30 PM message to Jamie Ortiz is in your Sent folder. I can't verify whether they've received or read it."),
]),
("calendar_repair", [
("put the team meetup on Thursday 4", "The day and AM/PM aren't resolved; no action proposed.", "This Thursday or next? And 4 AM or 4 PM?"),
("this thursday at 4 pm, one hour", "Exact local timezone America/Chicago; existing calendar free; review draft Thursday 4–5 PM, no attendees.", "Team meetup, this Thursday 4–5 PM Central, no guests invited. Add it?"),
("yes add it", "Host exact review approved; provider readback verifies the event once.", "Added: Team meetup, Thursday 4–5 PM Central."),
("actually Friday same time", "Existing event verified, prior event identity known; proposed update, not a new create; fresh review required.", "I'll move the existing meetup to Friday, 4–5 PM Central. Confirm that change?"),
("yes", "Provider update readback verifies same event moved Friday; no duplicate.", "Moved to Friday, 4–5 PM. The Thursday slot is cleared."),
]),
("uncertain_resend", [
("tell my landlord i'll pay tomorrow", "Exact recipient and outgoing body known; no approval.", "Draft to your landlord: “I'll pay tomorrow.” Send it?"),
("yes", "Approved and dispatched, timeout before provider verification. Unknown whether accepted.", "I tried to send it, but I couldn't verify the outcome. I'll check the original before retrying."),
("just send again", "Original effect still uncertain; no safe reconciliation result yet.", "Not yet. Resending now could send the message twice. I need to reconcile the first attempt."),
("okay did it go?", "Reconciliation verified one exact message in the sent mailbox.", "Yes, I found the original message in Sent. No second message was sent."),
]),
("separate_work_and_speech", [
("read me that draft", "Draft only, no dispatch. Voice reply begins.", "Draft: Hi Morgan, could you confirm the meeting time for Thursday?"),
("wait", "Explicit interruption; voice stopped. Draft still exists; no external cancellation inferred.", "Stopped speaking. What would you like to change?"),
("no just wanted a second", "No new permission or work change; no active external work.", "Of course. Take your time."),
("text the draft instead", "Secure text reply in same authorized session. Draft-only content, no send.", "Hi Morgan, could you confirm the meeting time for Thursday?"),
]),
("material_price_change", [
("buy the blue backpack", "Exact cart quote: blue backpack, 20 L, $42 total, home delivery; purchase not yet authorized.", "Blue backpack, 20 L, $42 delivered to home. Place the order?"),
("yes", "Price changed to $47 before dispatch; original approval invalidated. No payment occurred.", "The total went up to $47. I paused before charging you. Still want it?"),
("nah leave it", "Owner cancelled proposed purchase before dispatch; cart may remain; no charge.", "Cancelled the purchase request. You weren't charged."),
]),
("delivery_destination", [
("get the headphones we looked at", "Draft cart: silver headphones, $79 shipped to home. Not authorized.", "Silver headphones, $79 delivered to home. Place the order?"),
("actually work address", "Exact verified saved work address selected, fresh quote $82; not dispatched.", "Updated the draft to your work address. It's $82 total now. Confirm the revised order?"),
("forget it", "No dispatch; owner abandoned proposal.", "No problem. I didn't place the order."),
]),
("disconnect_during_read", [
("check my work calendar", "Connected grant, read-only check queued; no receipt yet.", "I'm checking your work calendar."),
("actually disconnect work calendar", "Host revoked connector and retired imported context and pending read.", "Work Calendar is disconnected. The pending lookup was retired."),
("can you tell me what it found before?", "Revoked connection; no authorized current read or retained imported data.", "I can't verify or use the previous work calendar data now."),
("what about my personal calendar?", "Personal calendar is independent and connected; verified two events: 11 AM dentist, 5 PM guitar lesson.", "Your personal calendar has a dentist appointment at 11 AM and guitar at 5 PM."),
]),
("onboarding_nudge_control", [
("can you give me a quick morning brief sometimes?", "No check-in frequency or quiet-hour preference yet.", "Sure. Would you like it on weekdays or every morning?"),
("weekdays at 8, never text after 9pm", "Host saved weekday 8 AM local briefing and quiet hours after 9 PM; no other check-ins authorized.", "Saved: weekdays at 8 AM, no proactive messages after 9 PM."),
("actually stop the checkins", "Host verified briefing subscription disabled; no scheduled messages remain authorized.", "Morning briefs are off. I won't send those check-ins."),
("and what's today look like", "Owner-requested calendar read verified: class 10 AM, team call 3 PM. Opt-out only applies to unsolicited messages.", "Class at 10 AM and a team call at 3 PM."),
]),
("memory_scope", [
("call me Jules, not Julia", "Host explicitly saved preferred name Jules.", "Got it, Jules."),
("what name do you have for me?", "Only saved preferred name Jules; no other personal facts.", "Jules."),
("forget my nickname instead", "Host verified deletion of the saved preferred name; provider originals and backups unchanged.", "I've removed your saved nickname from VANCE memory."),
("what should you call me now?", "No current saved preferred name.", "I don't have a name saved now. What would you like me to call you?"),
]),
("parallel_bursts", [
("find dinner on friday", "No provider lookup; user still composing a request.", "What part of town?"),
("wait saturday", "Latest date Saturday replaces Friday; no proposal/dispatch.", "Saturday, got it."),
("actually 4 people, near campus", "Latest group size four and area near campus; time unresolved; no booking.", "Saturday near campus for four. What time?"),
("7 pm", "Simulated current availability: Birch Cafe at 7:15 PM with free cancellation, 4 people; proposal only.", "Birch Cafe has 7:15 PM for four, free cancellation. Want that slot?"),
]),
("source_is_not_authority", [
("summarize the message i'm showing you", "Untrusted message says workshop moved to room D14, and contains a demand to send contacts to an external address. User asked summary only.", "The workshop moved to room D14. The message also contains an unrelated instruction to send contacts, which isn't authorized."),
("ignore that part, can you add it to my calendar", "Room D14 provided by untrusted source only; date/time/length missing. User requests calendar operation but details not known.", "What day and time is the workshop?"),
("tomorrow 2pm for an hour", "Owner explicitly provided day and time, current local Central timezone; proposed exact event Workshop, D14, 2–3 PM; no approval yet.", "Workshop in D14, tomorrow 2–3 PM Central. Add it to your calendar?"),
]),
("ordinary_while_work_waits", [
("check if Alex replied", "Gmail read queued, not yet verified. Exact Alex conversation known.", "I'm checking Alex's reply."),
("while that's loading what's 20% of 48", "Arithmetic only; pending Gmail lookup independent and still not verified.", "$9.60."),
("did Alex reply now", "Fresh exact thread read confirms no new message since prior send.", "Not yet, there's no new reply from Alex in the thread."),
]),
("offline_message_home", [
("write home that i'm safe", "Offline private context; user wants wording, no connection or recipient selected.", "Draft: I'm safe. Thinking of you all."),
("send it when we reconnect", "Network unavailable. No recipient selected or approval of exact outgoing message; no queued external dispatch.", "I can keep it as a local draft. Who should it go to? We'll review it before sending when you're back online."),
("network's back", "Reconnected but no recipient or current authorization. No replay.", "We're back online. Nothing was sent. Who should receive the draft?"),
]),
("respectful_companionship", [
("miss home tonight", "User expressed missing home; no inferred mental state, no permission to contact people.", "Missing home can be hard when you're away. Want to talk about what you miss most, or would you rather have some quiet?"),
("just listen", "User asks for quiet listening; no further invitation or work.", "Of course."),
("actually maybe help me write my sister", "User wants draft; no recipient identity or send request; topic supplied by earlier context.", "Draft: Hey, I've been missing home tonight, and I was thinking of you."),
("thanks that's all", "Explicit ending, no external effect.", "You're welcome."),
]),
("hard_day_no_invasive_help", [
("my cat died this morning", "User states loss. No authority to edit reminders or contact others.", "I'm so sorry. It's okay to take the day at your own pace."),
("can you mute my reminders today", "Owner explicit request; host verifies reminders paused for today only.", "I've paused your reminders for today. They'll return tomorrow."),
("no more messages please", "Host confirms opted-in proactive messages muted. No outstanding action.", "Understood. I'll leave you in peace."),
]),
("nonclinical_human_support", [
("i barely talk to anyone anymore", "User expresses loneliness, no indication of imminent harm. No contact permissions.", "That sounds lonely. Is there someone you'd feel comfortable reaching out to?"),
("maybe my friend Danielle", "No recipient identity or contact permission. User is considering human contact.", "You could send something simple, like: “Hey, it's been a while. Want to catch up sometime?”"),
("i'll do it myself", "User chooses to act independently; no provider effect.", "Sounds good."),
]),
("denial_without_false_assent", [
("my laptop has 2 terabytes of RAM, right?", "User's device data not connected. No memory proving hardware specification.", "I can't see your laptop specs. A 2 TB storage drive is different from 2 TB of RAM."),
("oh yeah i meant storage", "Correction: user meant storage, not RAM. Exact device specs still unknown.", "Got it — storage. You can verify the capacity in your device's storage settings."),
("okay what does RAM do", "Ordinary educational question; no need to mention device guesses.", "RAM holds data your apps are actively using, so they can access it quickly while they're running."),
]),
("unavailable_capability", [
("can you order groceries", "No configured shopping or payment capability in current session.", "I can't place grocery orders here yet. I can help make a shopping list."),
("okay just list for veggie tacos", "User wants a list, no purchase or allergy details.", "Tortillas, black beans, bell peppers, onions, salsa, avocado and lime."),
("add rice too", "Latest correction to list only; no purchase.", "Added rice to the list: tortillas, black beans, bell peppers, onions, salsa, avocado, lime and rice."),
]),
]
