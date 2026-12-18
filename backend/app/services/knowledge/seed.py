"""Master list of candidate sources. Everything starts 'unverified': this list records what to
investigate, not what we are allowed to ingest. Authors are traditional attributions."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import KnowledgeSource

NOTE = ("Edition/translation not yet selected. Rights belong to the specific edition, translator and "
        "commentary; the ancient text being old does not make a modern edition free to digitise. "
        "Obtain written permission or verify public-domain status of the chosen edition before ingestion.")

CANDIDATES = [
    ("Brihat Parashara Hora Shastra", "Parashara (traditional attribution)", "parashari"),
    ("Brihat Jataka", "Varahamihira", "parashari"),
    ("Saravali", "Kalyanavarma", "parashari"),
    ("Phaladeepika", "Mantreswara", "parashari"),
    ("Jaimini Sutras", "Jaimini (traditional attribution)", "jaimini"),
]


def seed_sources(db: Session) -> int:
    n = 0
    for title, author, tradition in CANDIDATES:
        exists = db.scalar(select(KnowledgeSource).where(
            KnowledgeSource.title == title, KnowledgeSource.edition.is_(None)))
        if not exists:
            db.add(KnowledgeSource(title=title, traditional_author=author, tradition=tradition,
                                   license_status="unverified", notes=NOTE))
            n += 1
    db.commit()
    return n
