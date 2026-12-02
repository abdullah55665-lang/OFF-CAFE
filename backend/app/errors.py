from fastapi import HTTPException


def fail(status: int, code: str, ar: str, en: str, **extra) -> HTTPException:
    """Bilingual error. The UI shows `ar` or `en` by the user's language."""
    return HTTPException(status_code=status, detail={"code": code, "ar": ar, "en": en, **extra})
