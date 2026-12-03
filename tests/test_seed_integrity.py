"""Automated seed data integrity check."""
from data.seed import verify_seed_integrity


def test_seed_integrity():
    assert verify_seed_integrity() is True
