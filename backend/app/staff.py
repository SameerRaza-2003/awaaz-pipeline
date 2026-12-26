"""Staff logins that come from the server's settings: authority offices and higher authorities."""

import hmac
import json

from pydantic import BaseModel, Field


class StaffAccount(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)
    office: str = Field(default="", max_length=120)


def build_accounts(user: str, password: str, office: str, extra_json: str) -> dict[str, StaffAccount]:
    """The main account plus any in a JSON list. An empty username or password disables the main account."""
    accounts = [StaffAccount(username=user, password=password, office=office)] if user and password else []
    if extra_json.strip():
        accounts += [StaffAccount.model_validate(a) for a in json.loads(extra_json)]
    if len({a.username.casefold() for a in accounts}) != len(accounts):
        raise ValueError("staff usernames must be unique")
    return {a.username: a for a in accounts}


def check_password(accounts: dict[str, StaffAccount], username: str, password: str) -> bool:
    account = accounts.get(username)
    ok = hmac.compare_digest(password.encode(), (account.password if account else "").encode())
    return account is not None and ok
