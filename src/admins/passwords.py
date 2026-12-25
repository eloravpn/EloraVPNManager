import secrets
from typing import Optional

from passlib.context import CryptContext

MIN_BYTES = 12
MAX_BYTES = 72  # bcrypt ignores the rest

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Only those the length rule lets through, in lower case.
COMMON = frozenset(
    """
    000000000000 111111111111 1111111111111111 121212121212 123123123123
    1234567890ab 1234567890abc 1234567890-= 123456123456 1234567891011
    12345678910111213 123456789012 1234567890123 12345678901234 123456789012345
    1234567890123456 123456789abc 123456789qwe 123456789qwerty 1234qwer1234
    1234qwerasdf 1234qwerasdfzxcv 123qweasdzxc 147258369000 1q2w3e4r5t6y
    1q2w3e4r5t6y7u 1q2w3e4r5t6y7u8i 1qaz2wsx3edc 1qaz2wsx3edc4rfv 1qazxsw23edc
    222222222222 666666666666 777777777777 888888888888 987654321000
    999999999999 a1b2c3d4e5f6 aaaaaaaaaaaa abc123456789 abcabcabcabc
    abcd12345678 abcdefg12345 abcdefgh1234 abcdefghijkl abcdefghijklmnop
    adminadmin12 adminadmin123 adminadminadmin administrator administrator1
    administrator123 adminpassword adminpassword1 admin1234567 admin12345678
    admin123456789 asdfasdfasdf asdfghjkl123 asdfghjkl;' asdfghjklqwerty
    azertyuiop123 basketball12 changeme1234 changemenow1 changemeplease
    computer1234 correcthorse correcthorsebatterystaple dragon123456 eloravpn1234
    eloravpnelora eloravpnadmin football1234 godisgreat12 helloworld12
    helloworld123 iloveyou1234 iloveyou12345 iloveyouforever iloveyousomuch
    jesuschrist1 letmein12345 letmein123456 letmeinletmein liverpool123
    manchester12 manchesterunited mypassword12 mypassword123 p@ssw0rd1234
    pa$$w0rd1234 passw0rd1234 passwordadmin password1234 password12345
    password123456 password12345678 password123! password@123 password1234!
    passwordpassword princess1234 qazwsxedc123 qazwsxedcrfv qazwsxedcrfvtgb
    qwe123qwe123 qwer1234qwer qwer1234asdf qwerasdfzxcv qwerty123456
    qwerty1234567 qwerty123456789 qwerty12345678 qwertyqwerty qwertyuiop12
    qwertyuiop123 qwertyuiop[] qwertyuiopasdfghjkl qwertyuiopasdf startrek1234
    sunshine1234 superman1234 temppassword temporary123 trustno1trustno1
    vpnadmin1234 welcome12345 welcome123456 zaq12wsxcde3 zaq1zaq1zaq1
    zxcvbnm12345 zxcvbnm123456 zxcvbnmasdfghjkl zxcvbnm,./12
    """.split()
)


def _size(password: str) -> Optional[int]:
    """Length in bytes; None for text bcrypt cannot take."""
    if "\0" in password:
        return None
    try:
        return len(password.encode("utf-8"))
    except UnicodeEncodeError:  # half of a surrogate pair, possible in JSON
        return None


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def check_password(password: str, hashed: Optional[str]) -> bool:
    """False, in about the same time, for a wrong password and for no hash at all."""
    size = _size(password)
    if hashed is None or size is None or size > MAX_BYTES:
        pwd_context.dummy_verify()
        return False
    return pwd_context.verify(password, hashed)


def password_problem(password: str, username: str) -> Optional[str]:
    size = _size(password)
    if size is None:
        return "The password contains a character that cannot be used"
    if size < MIN_BYTES:
        return f"Use at least {MIN_BYTES} characters"
    if size > MAX_BYTES:
        return (
            f"The password is too long: at most {MAX_BYTES} English characters, "
            "or about half as many in Persian"
        )
    if password.lower() == username.lower():
        return "The password must not be the username"
    if password.lower() in COMMON:
        return "This password is too common"
    return None


def temporary_password() -> str:
    return secrets.token_urlsafe(15)
