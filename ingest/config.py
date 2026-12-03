"""Loads sources.yaml and environment settings."""
from __future__ import annotations

import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

SITE_NAMES = {
    "www.migrationsverket.se": "Migrationsverket",
    "www.skatteverket.se": "Skatteverket",
    "studyinsweden.se": "Study in Sweden",
    "si.se": "Swedish Institute",
    "www.universityadmissions.se": "University Admissions",
    "arbetsformedlingen.se": "Arbetsförmedlingen",
    "www.forsakringskassan.se": "Försäkringskassan",
    "polisen.se": "Polisen",
}


def load_sources(path: Path | None = None) -> dict:
    with open(path or ROOT / "ingest" / "sources.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing {name} in .env")
    return value
