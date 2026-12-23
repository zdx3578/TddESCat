"""Pre-registration for a fresh, prefix-disjoint replication of both generator edits."""
from hashlib import sha256

from tests.bench.v21_cross_family_invention import MANIFEST, SEAL, checksum, load

FRESH = MANIFEST.with_name("v21_fresh_sources.json")
FRESH_SEAL = "3b4f5f70ec7d8810593b8fefe566a364f4a058915797bca095b6ab379828f043"


def phase_id(frame):
    h, w = len(frame), len(frame[0])
    if not h or not w or any(len(row) != w for row in frame):
        raise ValueError("Invalid observation extent")
    return sha256(f"{h}x{w}/".encode() + bytes(i for row in frame for i in row)).hexdigest()


def preregistration():
    if checksum(FRESH) != FRESH_SEAL or checksum(MANIFEST) != SEAL:
        raise ValueError("Changed source split")
    return load(FRESH)
