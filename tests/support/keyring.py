"""An in-memory keyring, typed as what ``ucli.application`` uses of one."""

from ucli.application.credentials import Keyring


class MemoryKeyring(Keyring):
    """Secrets kept in a dict, by service and user name; ``failing`` makes
    every call raise, as a locked or broken backend does."""

    def __init__(self, *, failing: bool = False) -> None:
        self.secrets: dict[tuple[str, str], str] = {}
        self.failing = failing

    def get_password(self, service: str, username: str) -> str | None:
        self._check()
        return self.secrets.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self._check()
        self.secrets[service, username] = password

    def delete_password(self, service: str, username: str) -> None:
        self._check()
        if (service, username) not in self.secrets:
            raise KeyError(username)
        del self.secrets[service, username]

    def _check(self) -> None:
        if self.failing:
            raise RuntimeError("backend failed for test-api-key")
