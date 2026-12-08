"""VANCE casting directions. Weights address the eleven stock Kokoro v0.19 voices."""

SCENES = {
    "match": "Same sentence",
    "calendar": "Two times and a name",
    "correction": "A change of plan",
    "company": "Keeping company",
    "brief": "Morning rundown",
}

MATCH = "I left the window open for a minute. Can you hear the rain?"
LINES = {
    "Friend": [
        "Looks like you'll be free on Thursday at 12 and 2:30. Do you want me to offer Joe both?",
        "Oh, Friday. Got it. What time Friday works for you?",
        "Yeah, I can stay a while. We can just listen to the rain.",
        "You've got a little breathing room this morning. Practice moved to four, and Maya sent the photos. The one thing due before lunch is your lab form.",
    ],
    "Butler": [
        "You're free on Thursday at 12 and 2:30. Would you like for me to offer Joe both?",
        "Friday, of course. What time would suit you?",
        "Of course. I'll leave you a little quiet. I'm here if you'd like to talk.",
        "Your morning is clear until eleven. Practice has moved to four, and Maya has sent the photographs. The lab form is due before lunch.",
    ],
    "Robotic": [
        "You're free Thursday at 12 and 2:30. Should I offer Joe both?",
        "Friday. What time?",
        "Understood. I'll stay quiet.",
        "Your first appointment is at eleven. Practice moved to four. Maya sent the photos. The lab form is due before lunch.",
    ],
    "Balanced": [
        "You have two openings on Thursday. Noon or two thirty. Would you like me to offer Joe both?",
        "Let's move the draft to Friday. What time works?",
        "I can stay with you for a bit. We can talk whenever you're ready.",
        "Your first appointment is at eleven. Practice moved to four, and Maya sent the photos. The lab form is the only thing due before lunch.",
    ],
}

# Each candidate has one speaker embedding for all scenes. The three robotic
# variants deliberately share one embedding and vary only cadence and texture.
NEUTRAL = {6: .49, 3: .31, 0: .20}
GROUPS = [
    ("fm", "Friend", "Male", [
        ("Miles", "Relaxed, lower register", {5: .88, 6: .12}, .99),
        ("Jesse", "Brighter, quicker pickup", {6: .86, 5: .14}, 1.04),
        ("Rowan", "Soft, unhurried phrasing", {6: .45, 5: .55}, .95),
    ]),
    ("ff", "Friend", "Female", [
        ("June", "Clear and easygoing", {3: .80, 0: .20}, 1.01),
        ("Wren", "Warm, soft edges", {0: .65, 1: .35}, .97),
        ("Tess", "Bright, conversational lift", {4: .82, 3: .18}, 1.04),
    ]),
    ("bm", "Butler", "Male", [
        ("Edmund", "Low, measured British delivery", {9: 1}, .94),
        ("Laurence", "Crisper British articulation", {10: 1}, .98),
        ("Hugh", "Quiet, deliberate British phrasing", {9: .52, 10: .48}, .90),
    ]),
    ("bf", "Butler", "Female", [
        ("Eleanor", "Composed, rounded British vowels", {7: 1}, .93),
        ("Beatrice", "Poised, clear British diction", {8: 1}, .97),
        ("Marian", "Gentle, measured British delivery", {7: .46, 8: .54}, .90),
    ]),
    ("rn", "Robotic", "Neutral", [
        ("Plain", "Even pacing, clean signal", NEUTRAL, 1.00),
        ("Pulse", "Tighter pacing, faint texture", NEUTRAL, 1.05),
        ("Relay", "Slower, slightly more textured", NEUTRAL, .94),
    ]),
    ("xm", "Balanced", "Male", [
        ("Ellis", "Conversational, steady", {6: .65, 5: .35}, 1.00),
        ("Dean", "Fuller low register", {5: 1}, 1.02),
        ("Kit", "Light, clear British delivery", {10: .80, 9: .20}, 1.04),
    ]),
    ("xf", "Balanced", "Female", [
        ("Mae", "Clear, lightly paced", {0: .44, 3: .56}, 1.02),
        ("Nora", "Soft, close delivery", {2: .52, 3: .48}, .99),
        ("Clare", "Measured, lightly British", {8: .30, 7: .70}, 1.03),
    ]),
]
