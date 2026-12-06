"""Post-collection enrichment: pull structured fields out of free-form
descriptions when the upstream source didn't give them to us."""

from jobtrawl.enrich.metadata import (
    backfill_metadata,
    extract_employment,
    extract_seniority,
    extract_visa_friendly,
)
from jobtrawl.enrich.salary import SalaryRange, backfill_salary, extract_salary

__all__ = [
    "SalaryRange",
    "backfill_metadata",
    "backfill_salary",
    "extract_employment",
    "extract_salary",
    "extract_seniority",
    "extract_visa_friendly",
]
