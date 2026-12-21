"""Short conversation labels derived locally from the first user message."""

import re


def is_placeholder(title: str) -> bool:
    return title == "New conversation" or bool(re.fullmatch(r"New chat - .+ v\d+", title))


def question_title(question: str) -> str:
    text = " ".join(question.split()).strip(" ?!.,:;")
    subject = re.sub(
        r"^(?:(?:hi|hey|hello)[,!]?\s+)?(?:please\s+)?"
        r"(?:(?:can|could|would) you (?:please )?)?"
        r"(?:explain(?: to me)?|tell me about|describe|define|what (?:is|are)|what's|"
        r"give me (?:a |an )?(?:brief |short )?(?:summary|overview) of)\s+",
        "", text, flags=re.I,
    )
    subject = re.sub(r"\s+in (?:simple|easy) (?:words|terms|language)$", "", subject, flags=re.I)
    subject = subject.strip() or text or "New conversation"
    if subject[0].islower() and not subject[1:2].isupper():
        subject = subject[0].upper() + subject[1:]
    if len(subject) <= 44:
        return subject
    return (subject[:44].rsplit(" ", 1)[0] or subject[:43])[:43].rstrip() + "…"
