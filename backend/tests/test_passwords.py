import pytest

from app.security import passwords
from app.security.passwords import PasswordPolicyError, check_policy


@pytest.mark.parametrize("pw", ["", "short", "elevenchars"])
def test_rejects_passwords_shorter_than_12(pw):
    with pytest.raises(PasswordPolicyError, match="al menos 12"):
        check_policy(pw)


@pytest.mark.parametrize("pw", ["qwerty123456", "QWERTY123456", "1q2w3e4r5t6y", "contraseña123"])
def test_rejects_common_passwords_case_insensitively(pw):
    with pytest.raises(PasswordPolicyError, match="común"):
        check_policy(pw)


def test_rejects_password_equal_to_username():
    with pytest.raises(PasswordPolicyError, match="nombre de usuario"):
        check_policy("synthetic.user", "Synthetic.User")
    with pytest.raises(PasswordPolicyError) as own:
        check_policy("synthetic.user", "Synthetic.User", own=True)
    # frontend/src/components/password.tsx (SAME_AS_USERNAME) recognizes this exact text
    assert str(own.value) == "La contraseña no puede ser igual a tu nombre de usuario."


def test_rejects_absurdly_long_passwords():
    with pytest.raises(PasswordPolicyError, match="superar"):
        check_policy("x" * (passwords.MAX_LENGTH + 1))


def test_no_composition_rules():
    check_policy("solo letras minusculas largas")  # 12+ chars, no digits/symbols: accepted


def test_common_list_only_holds_12_plus_lowercase():
    common = passwords.common_passwords()
    assert len(common) > 1000
    assert all(len(p) >= 12 and p == p.lower() for p in common)


def test_hash_is_argon2id_and_verifies():
    h = passwords.hash_password("synthetic-passphrase")
    assert h.startswith("$argon2id$")
    assert passwords.verify_password(h, "synthetic-passphrase")
    assert not passwords.verify_password(h, "wrong-passphrase")
    assert not passwords.verify_password(None, "synthetic-passphrase")
