"""Data model for one provision (article, recital or annex) of a regulation."""

from enum import StrEnum

from pydantic import BaseModel


class Kind(StrEnum):
    """Type of provision. The value is used in provision ids."""

    ARTICLE = "art"
    RECITAL = "rct"
    ANNEX = "anx"


class Provision(BaseModel):
    """A citable unit of a regulation in one language.

    `id` is identical across languages (e.g. ``ai_act:art:5``), so the German and
    English versions of the same article can be matched exactly.
    """

    id: str
    regulation: str
    lang: str
    kind: Kind
    number: str
    title: str | None = None
    chapter: str | None = None
    section: str | None = None
    text: str
