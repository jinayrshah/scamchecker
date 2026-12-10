"""Write side used by the bot: checks, feedback, reports and data deletion."""

from __future__ import annotations

import hashlib
import hmac
import uuid

from sqlalchemy import Engine, delete
from sqlmodel import Session, col, select

from scamchecker.core.extract import url_host
from scamchecker.core.models import EntityKind, Verdict
from scamchecker.storage.db import Check, Feedback, Report

_REPORTABLE = {EntityKind.UPI, EntityKind.PHONE, EntityKind.URL}


class Repo:
    def __init__(self, engine: Engine, salt: str) -> None:
        self.engine = engine
        self.salt = salt.encode()

    def user_hash(self, user_id: int) -> str:
        return hmac.new(self.salt, str(user_id).encode(), hashlib.sha256).hexdigest()[:32]

    @staticmethod
    def text_hash(text: str) -> str:
        return hashlib.sha256(" ".join(text.split()).lower().encode()).hexdigest()

    def record_check(self, user_id: int, text: str, verdict: Verdict, latency_ms: int) -> str:
        cid = uuid.uuid4().hex[:16]
        row = Check(
            id=cid,
            user_hash=self.user_hash(user_id),
            text_hash=self.text_hash(text),
            level=verdict.level.value,
            family=verdict.family.value if verdict.family else "",
            score=verdict.score,
            signal_ids=",".join(s.id for s in verdict.signals),
            llm_used=verdict.llm_used,
            latency_ms=latency_ms,
        )
        with Session(self.engine) as s:
            s.add(row)
            s.commit()
        return cid

    def _keep_text(self, s: Session, check_id: str, user_hash: str, text: str | None) -> None:
        row = s.get(Check, check_id)
        if row is not None and row.user_hash == user_hash and text:
            row.text = text
            s.add(row)

    def record_feedback(self, user_id: int, check_id: str, helpful: bool, text: str | None) -> bool:
        uh = self.user_hash(user_id)
        with Session(self.engine) as s:
            row = s.get(Check, check_id)
            if row is None or row.user_hash != uh:
                return False
            s.add(Feedback(check_id=check_id, user_hash=uh, helpful=helpful))
            self._keep_text(s, check_id, uh, text)
            s.commit()
        return True

    def record_report(
        self, user_id: int, text: str, verdict: Verdict, check_id: str | None = None
    ) -> int:
        """Store the reported message and its UPI IDs, phone numbers and links."""
        uh = self.user_hash(user_id)
        n = 0
        with Session(self.engine) as s:
            if check_id and (row := s.get(Check, check_id)) is not None and row.user_hash == uh:
                row.reported = True
                row.text = text
                s.add(row)
            else:
                s.add(
                    Check(
                        id=uuid.uuid4().hex[:16],
                        user_hash=uh,
                        text_hash=self.text_hash(text),
                        text=text,
                        reported=True,
                    )
                )
            for e in verdict.entities:
                if e.kind not in _REPORTABLE:
                    continue
                s.add(Report(kind=e.kind.value, value=e.value, reporter_hash=uh))
                n += 1
                if e.kind == EntityKind.URL:
                    s.add(Report(kind="host", value=url_host(e.value), reporter_hash=uh))
            s.commit()
        return n

    def delete_user(self, user_id: int) -> int:
        uh = self.user_hash(user_id)
        with Session(self.engine) as s:
            fb = s.exec(select(Feedback).where(col(Feedback.user_hash) == uh)).all()
            rp = s.exec(select(Report).where(col(Report.reporter_hash) == uh)).all()
            ck = s.exec(select(Check).where(col(Check.user_hash) == uh)).all()
            s.exec(delete(Feedback).where(col(Feedback.user_hash) == uh))
            s.exec(delete(Report).where(col(Report.reporter_hash) == uh))
            s.exec(delete(Check).where(col(Check.user_hash) == uh))
            s.commit()
        return len(fb) + len(rp) + len(ck)
