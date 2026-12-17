"""Atomic persistent storage for multiple iLink bot accounts."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict
from pathlib import Path

from .ilink import Account


class AccountStore:
    def __init__(self, path: str | Path = "data/im_accounts.json"):
        self.path = Path(path)

    def load(self) -> list[Account]:
        if not self.path.exists():
            return []
        data = json.loads(self.path.read_text(encoding="utf-8"))
        return [Account(**row) for row in data.get("accounts", [])]

    def save(self, accounts: list[Account]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "accounts": [asdict(account) for account in accounts]}
        fd, temp_name = tempfile.mkstemp(prefix=f".{self.path.name}.", suffix=".tmp", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.chmod(temp_name, 0o600)
            except OSError:
                pass
            os.replace(temp_name, self.path)
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)

    def upsert(self, account: Account) -> None:
        accounts = self.load()
        for index, existing in enumerate(accounts):
            if existing.bot_id == account.bot_id:
                accounts[index] = account
                break
        else:
            accounts.append(account)
        self.save(accounts)

    def remove(self, bot_id: str) -> bool:
        accounts = self.load()
        kept = [account for account in accounts if account.bot_id != bot_id]
        if len(kept) == len(accounts):
            return False
        self.save(kept)
        return True

    def tokens(self) -> list[str]:
        return [account.token for account in self.load() if account.token][:10]

    def set_note(self, bot_id: str, note: str) -> bool:
        """更新指定账号的备注，返回是否命中该账号。"""
        accounts = self.load()
        for account in accounts:
            if account.bot_id == bot_id:
                account.note = note
                self.save(accounts)
                return True
        return False
