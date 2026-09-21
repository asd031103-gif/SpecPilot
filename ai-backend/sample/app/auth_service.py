"""인증 서비스 샘플 (SpecPilot MVP용).

기획서(sample/spec.md)와 비교하면 일부러 어긋나게 만든 부분이 있다.
어디가 어긋났는지는 sample/ground_truth.json 참고.
"""
from dataclasses import dataclass
from typing import Optional

MAX_LOGIN_FAILURES = 10

INVALID_CREDENTIALS_MSG = "아이디 또는 비밀번호가 올바르지 않습니다"
ACCOUNT_LOCKED_MSG = "계정이 잠겨 있습니다"
PASSWORD_TOO_SHORT_MSG = "비밀번호는 8자 이상이어야 합니다"


class AuthError(Exception):
    """인증 실패 시 발생하는 예외."""


@dataclass
class Account:
    user_id: str
    password: str
    fail_count: int = 0
    locked: bool = False


@dataclass
class LoginResult:
    success: bool
    user_id: str
    message: str = ""


class AccountRepository:
    """메모리 기반 계정 저장소 (DB 대체)."""

    def __init__(self) -> None:
        self._accounts: dict[str, Account] = {}

    def save(self, account: Account) -> None:
        self._accounts[account.user_id] = account

    def find(self, user_id: str) -> Optional[Account]:
        return self._accounts.get(user_id)


class AuthService:
    def __init__(self, repo: AccountRepository) -> None:
        self.repo = repo

    def login(self, user_id: str, password: str) -> LoginResult:
        account = self.repo.find(user_id)
        if account is None:
            raise AuthError(INVALID_CREDENTIALS_MSG)

        if account.locked:
            raise AuthError(ACCOUNT_LOCKED_MSG)

        if account.password != password:
            account.fail_count += 1
            if account.fail_count >= MAX_LOGIN_FAILURES:
                account.locked = True
            self.repo.save(account)
            raise AuthError(INVALID_CREDENTIALS_MSG)

        account.fail_count = 0
        self.repo.save(account)
        return LoginResult(success=True, user_id=user_id, message="로그인 성공")

    def change_password(self, user_id: str, new_password: str) -> None:
        account = self.repo.find(user_id)
        if account is None:
            raise AuthError("존재하지 않는 계정입니다")
        if len(new_password) < 8:
            raise AuthError(PASSWORD_TOO_SHORT_MSG)
        account.password = new_password
        self.repo.save(account)
