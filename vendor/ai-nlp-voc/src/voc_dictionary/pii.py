"""Small, dependency-free PII primitives shared by both VOC APIs."""

from __future__ import annotations


def is_luhn_valid(value: str) -> bool:
    """Return whether a 13-19 digit candidate passes the Luhn checksum."""

    digits = [int(character) for character in value if character.isdigit()]
    if not 13 <= len(digits) <= 19 or len(set(digits)) == 1:
        return False
    checksum = 0
    parity = len(digits) % 2
    for index, digit in enumerate(digits):
        if index % 2 == parity:
            digit *= 2
            if digit > 9:
                digit -= 9
        checksum += digit
    return checksum % 10 == 0
