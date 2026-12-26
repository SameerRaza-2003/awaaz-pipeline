import json

import pytest

from app.config import Settings
from app.staff import check_password

NORTH = json.dumps([{"username": "north", "password": "pw-north", "office": "North Office"}])


def test_offices_come_from_the_settings():
    s = Settings(police_extra_accounts=NORTH)
    assert {u: a.office for u, a in s.police_accounts.items()} == {"officer": "Central Office", "north": "North Office"}
    assert check_password(s.police_accounts, "north", "pw-north")
    for u, p in (("north", "nope"), ("nobody", ""), ("", ""), ("nörth", "pw")):
        assert not check_password(s.police_accounts, u, p)


def test_an_empty_username_disables_the_main_account():
    assert Settings(oversight_user="").oversight_accounts == {}


@pytest.mark.parametrize("bad", [
    {"oversight_user": "Officer"},  # shared with an authority
    {"police_extra_accounts": NORTH, "oversight_user": "north"},
    {"police_extra_accounts": '[{"username": "officer", "password": "secret-pw", "office": "x"}]'},  # used twice
    {"police_extra_accounts": '[{"username": "north", "password": "secret-pw"}]'},  # no office
])
def test_bad_account_settings_are_refused_without_printing_passwords(bad):
    with pytest.raises(ValueError) as e:
        Settings(**bad)
    assert "secret-pw" not in str(e.value) and "awaaz-demo" not in str(e.value)


def test_recipients_are_not_allowlisted_automatically():
    s = Settings(higher_authority_emails="A@x.example, b@x.example,a@x.example")
    assert s.higher_authority_recipients == ["a@x.example", "b@x.example"]
    assert not s.allowlist & set(s.higher_authority_recipients)
