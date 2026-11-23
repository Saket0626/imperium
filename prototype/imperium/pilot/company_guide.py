"""Bundled procedures for the local habitat and dry-crew rehearsals."""

VERSION = "vance-crew-guide-v3"
TOOL = "company.guide"
TOPICS = {
    "link": (
        "Use Company status to check the simulated link. After a restart, check the link before confirming "
        "Company online. Reconnecting never sends a saved draft.",
        "docs/home-link-recovery.md#worker-restart-with-a-saved-online-link",
    ),
    "messages home": (
        "Save a draft in Home drafts, or check an existing draft with HOME STATUS followed by its ID. "
        "In a sending-enabled profile, use HOME REVIEW with that ID and approve the exact message before sending. "
        "If a send is unconfirmed, confirm the simulated link, then use HOME RECHECK with the draft ID to check Gmail. "
        "In browser voice, after hearing the unconfirmed status, you can say Check Gmail again.",
        "docs/company-offline-analogs.md#text-commands",
    ),
    "privacy": (
        "End the private session before handing over the device. Each crew member should open their own profile "
        "from their own Windows sign-in. Use Company clear to request cleanup of the current context.",
        "docs/drycrew-contact-loss.md#run-a-participant-rehearsal",
    ),
    "human channel": (
        "Use your crew's independent human channel first. Say Human channel or use priority mute where available "
        "to pause VANCE. Follow your crew's procedures.",
        "docs/drycrew-contact-loss.md#run-a-participant-rehearsal",
    ),
}
CAPABILITY = {
    "description": (
        "Read a bundled rehearsal procedure. Choose link for confirming the network after a restart, "
        "messages home for where or how to save and review a note home, privacy for handing over a shared "
        "terminal or separating crew sessions, and human channel for crew communications or VANCE mute. "
        "The content is local and static. It cannot check a current condition or change anything."
    ),
    "mutation": False,
    "parameters": {
        "type": "object",
        "properties": {"topic": {"type": "string", "enum": list(TOPICS)}},
        "required": ["topic"],
        "additionalProperties": False,
    },
}


def index():
    return {"version": VERSION, "sources": {topic: source for topic, (_, source) in TOPICS.items()}}
