"""Structural composition facts; domain owners retain their error presentation."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Diagnostic:
    code: str
    path: str
    subject: str
    detail: str
