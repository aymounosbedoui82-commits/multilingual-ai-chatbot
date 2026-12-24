"""One file per business. Choose it with BUSINESS=<key> in .env."""

from businesses.base import Business, Field, SafetyRules, Stage  # noqa: F401
from businesses.clinic import CLINIC
from businesses.garage import GARAGE

BUSINESSES = {b.key: b for b in (CLINIC, GARAGE)}


def load_business(key: str) -> Business:
    if key not in BUSINESSES:
        raise SystemExit(f"BUSINESS={key} is unknown. Choose one of: {', '.join(BUSINESSES)}")
    return BUSINESSES[key]
