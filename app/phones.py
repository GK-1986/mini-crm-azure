"""Normalisation des numéros de téléphone au format E.164."""
import phonenumbers

from app.config import get_settings


class NumeroInvalide(ValueError):
    pass


def to_e164(raw: str, region: str | None = None) -> str:
    """'01 23 45 67 89' -> '+33123456789'. Lève NumeroInvalide si le numéro est inexploitable."""
    region = region or get_settings().default_phone_region
    try:
        parsed = phonenumbers.parse(raw.strip(), region)
    except phonenumbers.NumberParseException as exc:
        raise NumeroInvalide(f"Numéro illisible : {raw}") from exc
    if not phonenumbers.is_possible_number(parsed):
        raise NumeroInvalide(f"Numéro impossible : {raw}")
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
