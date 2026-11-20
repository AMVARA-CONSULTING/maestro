""" /doc_and_thread_end: document Redmine tickets then /thread_end clean:Yes. """

from __future__ import annotations

DOC_THREAD_END_PREFIX = "__MAESTRO_DOC_THREAD_END__:"

_BASE_PROMPT = (
    "Before closing this thread, make sure you have finished documenting "
    "correctly on the Redmine ticket or tickets for this task, and have set "
    "their status to closed/solved where that is appropriate. "
    "Follow the redmine-notes skill (English ASD-STE100, Textile collapse). "
    "If everything is already OK, you do not need to do anything."
)


def encode_doc_thread_end_job(note: str = "") -> str:
    return DOC_THREAD_END_PREFIX + (note or "").strip()


def parse_doc_thread_end_job(text: str) -> str | None:
    """Return optional operator note if ``text`` is a doc-end job; else None."""
    if not (text or "").startswith(DOC_THREAD_END_PREFIX):
        return None
    return text[len(DOC_THREAD_END_PREFIX) :].strip()


def build_doc_thread_end_prompt(note: str = "") -> str:
    """English prompt for the persist resume before clean thread_end."""
    extra = (note or "").strip()
    if not extra:
        return _BASE_PROMPT
    return (
        f"{_BASE_PROMPT}\n\n"
        f"### Operator note\n\n{extra}"
    )
