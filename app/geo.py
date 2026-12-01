"""Pilot geography: 5 Madhya Pradesh districts and their blocks/tehsils.

Coordinates are approximate block centroids, used only for aggregate
(block-level) mapping; no complainant location is ever stored.
"""

from __future__ import annotations

DISTRICTS: dict[str, dict[str, tuple[float, float]]] = {
    "Bhopal": {"Huzur": (23.26, 77.41), "Berasia": (23.63, 77.43), "Phanda": (23.21, 77.28)},
    "Sehore": {
        "Sehore": (23.20, 77.08),
        "Ashta": (23.02, 76.72),
        "Ichhawar": (23.03, 77.02),
        "Budhni": (22.78, 77.68),
    },
    "Vidisha": {
        "Vidisha": (23.52, 77.81),
        "Ganjbasoda": (23.85, 77.93),
        "Sironj": (24.10, 77.70),
        "Lateri": (24.05, 77.40),
    },
    "Raisen": {
        "Raisen": (23.33, 77.78),
        "Begumganj": (23.60, 78.35),
        "Silwani": (23.30, 78.45),
        "Udaipura": (23.07, 78.50),
    },
    "Indore": {
        "Indore": (22.72, 75.86),
        "Mhow": (22.55, 75.76),
        "Depalpur": (22.85, 75.55),
        "Sanwer": (22.97, 75.83),
    },
}


def is_valid_location(district: str, block: str) -> bool:
    """True when the block belongs to the given pilot district."""
    return block in DISTRICTS.get(district, {})


def coordinates(district: str, block: str) -> tuple[float, float] | None:
    """Approximate (lat, lon) of a block centroid, if known."""
    return DISTRICTS.get(district, {}).get(block)
