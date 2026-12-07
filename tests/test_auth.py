from hub.auth import LoginGuard, hash_password, load_users, verify_password


def test_hash_roundtrip_and_wrong_password():
    h = hash_password("s3cret", iterations=1000)
    assert verify_password("s3cret", h)
    assert not verify_password("S3cret", h)
    assert not verify_password("x", "garbage")


def _users():
    return load_users({"Hussein": {"name": "حسين", "role": "admin", "password_hash": hash_password("pw", iterations=1000)},
                       "rec": {"role": "weird", "branch": "Orange (La Cité)", "password_hash": hash_password("pw2", iterations=1000)}})


def test_load_users_normalizes():
    u = _users()
    assert u["hussein"][0].is_admin
    assert u["rec"][0].role == "staff" and u["rec"][0].branch == "La Cite"
    assert u["rec"][0].sees("La Cite") and not u["rec"][0].sees("Diamond")


def test_lockout_after_five_failures():
    t = [1000.0]
    g = LoginGuard({}, now=lambda: t[0])
    users = _users()
    for _ in range(5):
        assert g.attempt(users, "hussein", "bad") is None
    assert g.locked_for() > 0
    assert g.attempt(users, "hussein", "pw") is None  # locked even with the right password
    t[0] += 61
    assert g.attempt(users, " HUSSEIN ", "pw").username == "hussein"


def test_plain_password_in_secrets():
    users = load_users({"Hussein": {"role": "admin", "password": "Orange 2026!"},
                        "both": {"password": "plain", "password_hash": hash_password("hashed", iterations=1000)},
                        "none": {"role": "staff"}})
    g = LoginGuard({})
    assert g.attempt(users, "hussein", "Orange 2026!").is_admin
    assert g.attempt(users, "hussein", "orange 2026!") is None
    assert g.attempt(users, "both", "plain") is None and g.attempt(users, "both", "hashed")  # hash wins
    assert g.attempt(users, "none", "") is None
    assert not verify_password("", "plain:")
