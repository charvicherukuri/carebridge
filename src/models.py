"""Plain dataclasses shared by every stage of the pipeline."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass
class Flag:
    """A problem the pipeline refuses to hide.

    severity: "error" -> must be fixed / reviewed by a human before the plan is trusted
              "warn"  -> instruction is unclear in the source; patient is told to confirm it
    """
    severity: str
    code: str
    message: str
    ref: str = ""            # e.g. medicine name or the offending source line

    def __str__(self) -> str:
        return f"[{self.severity.upper()}] {self.code}: {self.message}" + (f"  ({self.ref})" if self.ref else "")


@dataclass
class Medication:
    name: str
    form: Optional[str] = None            # tablet / capsule / injection ...
    dose: Optional[str] = None            # exactly as written, e.g. "500 mg"
    route: Optional[str] = None           # PO / IV / ...
    freq_raw: Optional[str] = None        # exactly as written, e.g. "BD" or "1-0-1"
    freq_code: Optional[str] = None       # normalised code, e.g. "BD"
    duration_raw: Optional[str] = None    # exactly as written, e.g. "5 days"
    duration_kind: Optional[str] = None   # fixed | continue | until_review
    duration_value: Optional[int] = None
    duration_unit: Optional[str] = None   # days | weeks | months
    food: Optional[str] = None            # after_food | before_food | with_food | empty_stomach
    page: int = 1
    source_line: str = ""
    flags: list = field(default_factory=list)   # list[Flag]


@dataclass
class FollowUp:
    date: Optional[str]          # DD/MM/YYYY exactly as written (None if only relative timing given)
    note: str                    # department / reason as written
    source_line: str = ""
    page: int = 1


@dataclass
class ExtractedSummary:
    patient_name: Optional[str] = None
    admission_date: Optional[str] = None
    discharge_date: Optional[str] = None
    diagnoses: list = field(default_factory=list)
    procedures: list = field(default_factory=list)
    medications: list = field(default_factory=list)     # list[Medication]
    warning_signs: list = field(default_factory=list)
    diet: list = field(default_factory=list)
    activity: list = field(default_factory=list)
    follow_ups: list = field(default_factory=list)      # list[FollowUp]
    raw_text: str = ""
    parse_warnings: list = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("raw_text", None)
        return d


@dataclass
class VerificationReport:
    flags: list = field(default_factory=list)           # list[Flag]
    metrics: dict = field(default_factory=dict)

    @property
    def errors(self):
        return [f for f in self.flags if f.severity == "error"]

    @property
    def warnings(self):
        return [f for f in self.flags if f.severity == "warn"]

    @property
    def ok(self) -> bool:
        return not self.errors
