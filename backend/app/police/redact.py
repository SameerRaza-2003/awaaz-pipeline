"""What may leave the police module about a case: notes with every identifying detail taken out."""

from app.crypto import decrypt, decrypt_json
from app.police.db import Complaint
from app.tools.pii import Entity, entities_from_record, scan

REMOVED = "[removed]"
WITHHELD = "[Note withheld: it may identify the complainant]"


def _known(c: Complaint) -> list[Entity] | None:
    """The people in the complaint, or None if they cannot be read."""
    fields = {
        "complainant_name": c.complainant_name_enc,
        "complainant_contact": c.complainant_contact_enc,
        "complainant_address": c.complainant_address_enc,
        "accused_name": c.accused_enc,  # often a husband, relative or boss: naming them names her
    }
    record = {k: decrypt(v) for k, v in fields.items()}
    if any(v is not None and record[k] is None for k, v in fields.items()):
        return None
    shared = decrypt_json(c.oversight_contact_enc, {})
    if c.oversight_contact_enc is not None and not shared:
        return None
    record["complainant_name"] = [record["complainant_name"], shared.get("name")]
    record["complainant_contact"] = [record["complainant_contact"], shared.get("contact")]
    return entities_from_record(record)


def redact_note(note: str | None, c: Complaint) -> str | None:
    if not note or not note.strip():
        return None
    known = _known(c)
    if known is None:
        return WITHHELD
    spans: list[list[int]] = []
    for start, end in sorted((f["start"], f["end"]) for f in scan(note, known).findings if "start" in f):
        if spans and start <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], end)
        else:
            spans.append([start, end])
    text = note
    for start, end in reversed(spans):
        text = text[:start] + REMOVED + text[end:]
    # Some findings have no position (for example digits spread across the note): then nothing of it is shared.
    return text if scan(text.replace(REMOVED, " "), known).clean else WITHHELD
