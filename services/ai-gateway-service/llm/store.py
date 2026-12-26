"""Database access for the llm service: card inputs, card results, reviews and the job queue.

Every method opens its own connection from `conn_factory`, runs its SQL and commits. Connections are
closed by psycopg's context manager.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from llm.types import CardInput
from llm.usage import day_start

JOB_COLUMNS = "id, kind, deck_version_id, status, payload, attempts, error, created_at"
FINAL_JOB_STATES = ("done", "failed")
STUCK_AFTER = "15 minutes"
MAX_ATTEMPTS = 3                     # tries per job before it stays failed


@dataclass
class Job:
    id: int
    kind: str
    deck_version_id: int
    status: str
    payload: dict[str, Any]
    attempts: int
    error: str | None
    created_at: datetime


def _job(row: tuple) -> Job:
    return Job(id=row[0], kind=row[1], deck_version_id=row[2], status=row[3], payload=row[4],
               attempts=row[5], error=row[6], created_at=row[7])


def text_hash(text: str) -> str:
    """Lower-case hex sha256 of the oracle text, as stored in llm.card_llm_tags."""
    return hashlib.sha256(text.encode()).hexdigest()


class DbRepo:
    """Implements types.Repo and the job queue on top of a connection factory."""

    def __init__(self, conn_factory: Callable[[], psycopg.Connection]):
        self._conn_factory = conn_factory

    # Card inputs and results

    def load_cards(self, oracle_ids: list[str]) -> list[CardInput]:
        """Cards in input order (unknown and repeated ids are left out), with their baseline tags."""
        ids = list(dict.fromkeys(oracle_ids))
        if not ids:
            return []
        with self._conn_factory() as conn:
            card_rows = conn.execute(
                "SELECT oracle_id, name, type_line, oracle_text FROM card.cards WHERE oracle_id = ANY(%s)",
                (ids,),
            ).fetchall()
            tag_rows = conn.execute(
                "SELECT oracle_id, keyword, role, source FROM analysis.card_mechanics "
                "WHERE oracle_id = ANY(%s) ORDER BY oracle_id, keyword, role, source",
                (ids,),
            ).fetchall()
        baseline: dict[str, list[dict[str, str]]] = {}
        for oracle_id, keyword, role, source in tag_rows:
            baseline.setdefault(oracle_id, []).append({"keyword": keyword, "role": role, "source": source})
        cards = {row[0]: row for row in card_rows}
        result = []
        for oracle_id in ids:
            if oracle_id not in cards:
                continue
            _, name, type_line, oracle_text = cards[oracle_id]
            text = oracle_text or ""
            result.append(CardInput(
                oracle_id=oracle_id,
                name=name,
                type_line=type_line or "",
                oracle_text=text,
                oracle_text_hash=text_hash(text),
                baseline=baseline.get(oracle_id, []),
            ))
        return result

    def current_card_results(self, oracle_ids: list[str], prompt_version: str) -> dict[str, str]:
        """oracle_id -> oracle_text_hash of the stored result for this prompt version."""
        if not oracle_ids:
            return {}
        with self._conn_factory() as conn:
            rows = conn.execute(
                "SELECT oracle_id, oracle_text_hash FROM llm.card_llm_tags "
                "WHERE prompt_version = %s AND oracle_id = ANY(%s)",
                (prompt_version, list(oracle_ids)),
            ).fetchall()
        return {oracle_id: stored_hash for oracle_id, stored_hash in rows}

    def stored_card_tags(self, oracle_ids: list[str], prompt_version: str) -> dict[str, tuple[str, dict[str, Any]]]:
        """oracle_id -> (oracle_text_hash, CardAITags dict) for this prompt version, stored results of any text."""
        if not oracle_ids:
            return {}
        with self._conn_factory() as conn:
            rows = conn.execute(
                "SELECT oracle_id, oracle_text_hash, result FROM llm.card_llm_tags "
                "WHERE prompt_version = %s AND oracle_id = ANY(%s)",
                (prompt_version, list(oracle_ids)),
            ).fetchall()
        return {oracle_id: (stored_hash, result) for oracle_id, stored_hash, result in rows}

    def save_card_result(self, result: dict[str, Any], oracle_text_hash: str, model: str) -> None:
        """Insert or replace the result for (oracle_id, prompt_version)."""
        with self._conn_factory() as conn:
            conn.execute(
                "INSERT INTO llm.card_llm_tags "
                "(oracle_id, prompt_version, oracle_text_hash, model, confidence, result) "
                "VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (oracle_id, prompt_version) DO UPDATE SET "
                "oracle_text_hash = EXCLUDED.oracle_text_hash, model = EXCLUDED.model, "
                "confidence = EXCLUDED.confidence, result = EXCLUDED.result, created_at = now()",
                (result["oracle_id"], result["prompt_version"], oracle_text_hash, model,
                 result["confidence"], Jsonb(result)),
            )

    # Reviews

    def get_review(self, decklist_hash: str, level: str, prompt_version: str) -> dict[str, Any] | None:
        with self._conn_factory() as conn:
            row = conn.execute(
                "SELECT model, sections, created_at FROM llm.deck_reviews "
                "WHERE decklist_hash = %s AND level = %s AND prompt_version = %s",
                (decklist_hash, level, prompt_version),
            ).fetchone()
        if row is None:
            return None
        return {"model": row[0], "sections": row[1], "created_at": row[2]}

    def save_review(self, decklist_hash: str, level: str, prompt_version: str, model: str,
                    sections: list[dict[str, str]]) -> None:
        with self._conn_factory() as conn:
            conn.execute(
                "INSERT INTO llm.deck_reviews (decklist_hash, level, prompt_version, model, sections) "
                "VALUES (%s, %s, %s, %s, %s) "
                "ON CONFLICT (decklist_hash, level, prompt_version) DO UPDATE SET "
                "model = EXCLUDED.model, sections = EXCLUDED.sections, created_at = now()",
                (decklist_hash, level, prompt_version, model, Jsonb(sections)),
            )

    def purge_deck_data(self, deck_version_ids: list[int], decklist_hashes: list[str]) -> tuple[int, int]:
        """Delete the jobs of these deck versions and the reviews of these decklist hashes.

        Returns (jobs deleted, reviews deleted). llm.card_llm_tags is shared across decks and is left alone.
        """
        with self._conn_factory() as conn:
            jobs = conn.execute(
                "DELETE FROM llm.jobs WHERE deck_version_id = ANY(%s)", (list(deck_version_ids),)
            ).rowcount
            reviews = conn.execute(
                "DELETE FROM llm.deck_reviews WHERE decklist_hash = ANY(%s)", (list(decklist_hashes),)
            ).rowcount
            conn.execute("DELETE FROM llm.deck_notes WHERE decklist_hash = ANY(%s)", (list(decklist_hashes),))
            conn.execute("DELETE FROM llm.suggestion_reasons WHERE decklist_hash = ANY(%s)", (list(decklist_hashes),))
        return jobs, reviews

    # Suggestion reasons

    def suggestion_reasons(self, decklist_hash: str, prompt_version: str) -> list[dict[str, str]]:
        """Every explanation asked for on one decklist: the stored ones, and the state of the others."""
        with self._conn_factory() as conn:
            stored = conn.execute(
                "SELECT oracle_id, side, reason FROM llm.suggestion_reasons "
                "WHERE decklist_hash = %s AND prompt_version = %s ORDER BY created_at, oracle_id",
                (decklist_hash, prompt_version),
            ).fetchall()
            jobs = conn.execute(
                "SELECT DISTINCT ON (payload->>'side', payload->>'oracle_id') payload->>'oracle_id', payload->>'side', status "
                "FROM llm.jobs WHERE kind = 'suggestion_reason' AND payload->>'decklist_hash' = %s "
                "ORDER BY payload->>'side', payload->>'oracle_id', id DESC",
                (decklist_hash,),
            ).fetchall()
        out = [{"oracle_id": i, "side": side, "status": "ready", "text": text} for i, side, text in stored]
        written = {(r["oracle_id"], r["side"]) for r in out}
        states = {"queued": "queued", "running": "queued", "failed": "failed"}
        return out + [{"oracle_id": i, "side": side, "status": states[status]} for i, side, status in jobs
                      if (i, side) not in written and status in states]

    def reasons_used_today(self) -> int:
        with self._conn_factory() as conn:
            return self._reasons_used_today(conn)

    @staticmethod
    def _reasons_used_today(conn) -> int:
        """AI calls made today plus the ones waiting. Counted from the usage log, which outlives a deleted deck."""
        return conn.execute(
            "SELECT (SELECT count(*) FROM llm.usage WHERE purpose = 'reason' AND at >= %s) + "
            "(SELECT count(*) FROM llm.jobs WHERE kind = 'suggestion_reason' AND status IN ('queued', 'running'))",
            (day_start(),),
        ).fetchone()[0]

    def enqueue_reason(self, deck_version_id: int, payload: dict[str, Any], prompt_version: str, limit: int) -> bool:
        """Queue one explanation unless it is stored or waiting. False when today's limit stops it."""
        key = (payload["decklist_hash"], payload["side"], payload["oracle_id"])
        with self._conn_factory() as conn, conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(hashtext('suggestion_reason'))")  # so the limit holds
            known = conn.execute(
                "SELECT EXISTS (SELECT 1 FROM llm.suggestion_reasons WHERE (decklist_hash, side, oracle_id) = (%s, %s, %s) "
                "AND prompt_version = %s) OR EXISTS (SELECT 1 FROM llm.jobs WHERE kind = 'suggestion_reason' "
                "AND status IN ('queued', 'running') AND payload->>'decklist_hash' = %s AND payload->>'side' = %s "
                "AND payload->>'oracle_id' = %s)",
                (*key, prompt_version, *key),
            ).fetchone()[0]
            if known:
                return True
            if self._reasons_used_today(conn) >= limit:
                return False
            conn.execute(
                "INSERT INTO llm.jobs (kind, deck_version_id, payload, status) VALUES ('suggestion_reason', %s, %s, 'queued')",
                (deck_version_id, Jsonb(payload)),
            )
        return True

    def save_reason(self, decklist_hash: str, side: str, oracle_id: str, prompt_version: str, model: str,
                    reason: str) -> None:
        with self._conn_factory() as conn:
            conn.execute(
                "INSERT INTO llm.suggestion_reasons (decklist_hash, side, oracle_id, prompt_version, model, reason) "
                "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (decklist_hash, side, oracle_id, prompt_version) "
                "DO UPDATE SET model = EXCLUDED.model, reason = EXCLUDED.reason, created_at = now()",
                (decklist_hash, side, oracle_id, prompt_version, model, reason),
            )

    def card_names_in(self, text: str) -> list[str]:
        """Card names of two words or more that appear in the text, as written on the card."""
        with self._conn_factory() as conn:
            rows = conn.execute(
                "SELECT DISTINCT face FROM card.cards, unnest(string_to_array(name, ' // ')) AS face "
                "WHERE face LIKE '%% %%' AND strpos(%s, face) > 0 ORDER BY face",
                (text,),
            ).fetchall()
        return [row[0] for row in rows]

    # Deck notes

    def deck_notes(self, decklist_hash: str, prompt_version: str) -> dict[str, dict[str, str]]:
        """oracle_id -> {note, model, basis} for one decklist."""
        with self._conn_factory() as conn:
            rows = conn.execute(
                "SELECT oracle_id, note, model, basis FROM llm.deck_notes "
                "WHERE decklist_hash = %s AND prompt_version = %s",
                (decklist_hash, prompt_version),
            ).fetchall()
        return {row[0]: {"note": row[1], "model": row[2], "basis": row[3]} for row in rows}

    def save_deck_note(self, decklist_hash: str, oracle_id: str, prompt_version: str, basis: str,
                       model: str, note: str) -> None:
        with self._conn_factory() as conn:
            conn.execute(
                "INSERT INTO llm.deck_notes (decklist_hash, oracle_id, prompt_version, basis, model, note) "
                "VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (decklist_hash, oracle_id, prompt_version) DO UPDATE SET "
                "basis = EXCLUDED.basis, model = EXCLUDED.model, note = EXCLUDED.note, created_at = now()",
                (decklist_hash, oracle_id, prompt_version, basis, model, note),
            )

    def notes_job(self, decklist_hash: str) -> tuple[str, dict[str, str], bool] | None:
        """The newest deck notes job of a decklist: (status, wanted oracle_id -> basis, finished in the last
        ten minutes)."""
        with self._conn_factory() as conn:
            row = conn.execute(
                "SELECT status, payload->'wanted', "
                "COALESCE(finished_at > now() - interval '10 minutes', false) FROM llm.jobs "
                "WHERE kind = 'deck_notes' AND payload->>'decklist_hash' = %s ORDER BY id DESC LIMIT 1",
                (decklist_hash,),
            ).fetchone()
        return None if row is None else (row[0], row[1] or {}, row[2])

    def enqueue_notes(self, deck_version_id: int, payload: dict[str, Any]) -> None:
        """Queue a deck notes job unless one is already queued or running for the same decklist."""
        with self._conn_factory() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtext('llm.jobs'))")
            conn.execute(
                "INSERT INTO llm.jobs (kind, deck_version_id, payload, status) "
                "SELECT 'deck_notes', %s, %s, 'queued' WHERE NOT EXISTS ("
                "SELECT 1 FROM llm.jobs WHERE kind = 'deck_notes' AND payload->>'decklist_hash' = %s "
                "AND status IN ('queued', 'running'))",
                (deck_version_id, Jsonb(payload), payload["decklist_hash"]),
            )

    # Keyword proposals

    def commander_oracle_texts(self) -> list[tuple[str, str]]:
        """(oracle_id, lower-cased oracle text) of every commander-legal card."""
        with self._conn_factory() as conn:
            rows = conn.execute(
                "SELECT oracle_id, coalesce(oracle_text, '') FROM card.cards WHERE legal_commander"
            ).fetchall()
        return [(oracle_id, text.lower()) for oracle_id, text in rows]

    def oracle_tags_for(self, oracle_ids: list[str]) -> dict[str, set[str]]:
        """oracle_id -> Scryfall Oracle Tag slugs the card carries (cards with none are left out)."""
        with self._conn_factory() as conn:
            rows = conn.execute(
                "SELECT co.oracle_id, t.slug FROM card.card_oracle_tags co "
                "JOIN card.oracle_tags t ON t.id = co.tag_id WHERE co.oracle_id = ANY(%s) AND t.slug IS NOT NULL",
                (list(oracle_ids),),
            ).fetchall()
        out: dict[str, set[str]] = {}
        for oracle_id, slug in rows:
            out.setdefault(oracle_id, set()).add(slug)
        return out

    def known_oracle_tag_slugs(self) -> set[str]:
        """Every Oracle Tag slug held by at least one card in card.card_oracle_tags."""
        with self._conn_factory() as conn:
            rows = conn.execute(
                "SELECT DISTINCT t.slug FROM card.card_oracle_tags co "
                "JOIN card.oracle_tags t ON t.id = co.tag_id WHERE t.slug IS NOT NULL"
            ).fetchall()
        return {r[0] for r in rows}

    def enabled_ai_keywords(self) -> list[dict[str, Any]]:
        """The AI keywords that are switched on, as stored (cards and relations as JSON lists)."""
        with self._conn_factory() as conn:
            rows = conn.execute(
                "SELECT id, name, definition, enabler_description, payoff_description, enabler_patterns, "
                "payoff_patterns, cards, relations, enabler_oracle_tags, payoff_oracle_tags "
                "FROM llm.ai_keywords WHERE enabled ORDER BY id"
            ).fetchall()
        return [
            {"id": r[0], "name": r[1], "definition": r[2], "enabler_description": r[3],
             "payoff_description": r[4], "enabler_patterns": list(r[5]), "payoff_patterns": list(r[6]),
             "cards": r[7] or [], "relations": r[8] or [],
             "enabler_oracle_tags": list(r[9] or []), "payoff_oracle_tags": list(r[10] or [])}
            for r in rows
        ]

    def save_keyword_proposal(self, decklist_hash: str, prompt_version: str, model: str, name: str,
                              proposal: dict[str, Any], outcome: str,
                              keyword: dict[str, Any] | None) -> str:
        """Store one proposal and its outcome. An accepted keyword is inserted into llm.ai_keywords (ON CONFLICT
        DO NOTHING); when its id is already there the outcome becomes 'merged:<id>'. Returns the final outcome."""
        with self._conn_factory() as conn:
            if keyword is not None:
                inserted = conn.execute(
                    "INSERT INTO llm.ai_keywords (id, name, definition, enabler_description, payoff_description, "
                    "enabler_patterns, payoff_patterns, enabler_oracle_tags, payoff_oracle_tags, cards, relations, "
                    "model, source_decklist) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
                    (keyword["id"], keyword["name"], keyword["definition"], keyword["enabler_description"],
                     keyword["payoff_description"], keyword["enabler_patterns"], keyword["payoff_patterns"],
                     keyword.get("enabler_oracle_tags", []), keyword.get("payoff_oracle_tags", []),
                     Jsonb(keyword["cards"]), Jsonb(keyword["relations"]), model, decklist_hash),
                ).rowcount
                if inserted == 0:
                    outcome = f"merged:{keyword['id']}"
            conn.execute(
                "INSERT INTO llm.tag_proposals (decklist_hash, prompt_version, model, name, proposal, outcome) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (decklist_hash, prompt_version, model, name, Jsonb(proposal), outcome),
            )
        return outcome

    def enqueue_keyword_proposals(self, deck_version_id: int, payload: dict[str, Any]) -> bool:
        """Queue a keywords job for this decklist and prompt version, unless one is queued, running or done, or
        one failed in the last ten minutes. Returns True when a job was queued."""
        key = (payload["decklist_hash"], payload["prompt_version"])
        with self._conn_factory() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtext('llm.jobs'))")
            active = conn.execute(
                "SELECT EXISTS(SELECT 1 FROM llm.jobs WHERE kind = 'keywords' "
                "AND payload->>'decklist_hash' = %s AND payload->>'prompt_version' = %s "
                "AND status IN ('queued', 'running', 'done'))",
                key,
            ).fetchone()[0]
            if active:
                return False
            recent_failure = conn.execute(
                "SELECT COALESCE(max(finished_at) > now() - interval '10 minutes', false) FROM llm.jobs "
                "WHERE kind = 'keywords' AND payload->>'decklist_hash' = %s "
                "AND payload->>'prompt_version' = %s AND status = 'failed'",
                key,
            ).fetchone()[0]
            if recent_failure:
                return False
            conn.execute(
                "INSERT INTO llm.jobs (kind, deck_version_id, payload, status) VALUES ('keywords', %s, %s, 'queued')",
                (deck_version_id, Jsonb(payload)),
            )
        return True

    # Job queue

    def enqueue(self, kind: str, deck_version_id: int, payload: dict[str, Any]) -> int:
        """Add a queued job and return its id. When the same job is already queued or running, that one's id."""
        with self._conn_factory() as conn:
            # One enqueue at a time, so two requests can't both find nothing and add the same job.
            conn.execute("SELECT pg_advisory_xact_lock(hashtext('llm.jobs'))")
            row = conn.execute(
                "SELECT id FROM llm.jobs WHERE kind = %s AND deck_version_id = %s AND payload = %s "
                "AND status IN ('queued', 'running') ORDER BY id LIMIT 1",
                (kind, deck_version_id, Jsonb(payload)),
            ).fetchone()
            if row is None:
                row = conn.execute(
                    "INSERT INTO llm.jobs (kind, deck_version_id, payload, status) "
                    "VALUES (%s, %s, %s, 'queued') RETURNING id",
                    (kind, deck_version_id, Jsonb(payload)),
                ).fetchone()
        return row[0]

    def claim_next(self) -> Job | None:
        """Take the oldest queued job and mark it running. Rows locked by another claim are skipped."""
        with self._conn_factory() as conn:
            row = conn.execute(
                "SELECT id FROM llm.jobs WHERE status = 'queued' AND run_after <= now() ORDER BY created_at, id "
                "LIMIT 1 FOR UPDATE SKIP LOCKED"
            ).fetchone()
            if row is None:
                return None
            claimed = conn.execute(
                f"UPDATE llm.jobs SET status = 'running', started_at = now(), attempts = attempts + 1 "
                f"WHERE id = %s RETURNING {JOB_COLUMNS}",
                (row[0],),
            ).fetchone()
        return _job(claimed)

    def finish(self, job_id: int, status: str, error: str | None = None) -> None:
        """Set a running job to done or failed."""
        if status not in FINAL_JOB_STATES:
            raise ValueError(f"not a final job state: {status}")
        with self._conn_factory() as conn:
            conn.execute(
                "UPDATE llm.jobs SET status = %s, error = %s, finished_at = now() WHERE id = %s",
                (status, error, job_id),
            )

    def retry(self, job_id: int, delay_seconds: float, error: str) -> None:
        """Put a failed job back in the queue, to run after the delay."""
        with self._conn_factory() as conn:
            conn.execute(
                "UPDATE llm.jobs SET status = 'queued', started_at = NULL, error = %s, "
                "run_after = now() + make_interval(secs => %s) WHERE id = %s",
                (error, delay_seconds, job_id),
            )

    def latest_job(self, deck_version_id: int, kind: str, level: str | None = None) -> Job | None:
        """The newest job of this kind for a deck version (and review level, if given)."""
        sql = "SELECT " + JOB_COLUMNS + " FROM llm.jobs WHERE deck_version_id = %s AND kind = %s"
        params: list[Any] = [deck_version_id, kind]
        if level is not None:
            sql += " AND payload->>'level' = %s"
            params.append(level)
        return self._latest(sql, params)

    def latest_review_job(self, decklist_hash: str, level: str) -> Job | None:
        """The newest review job for a decklist hash and level."""
        sql = ("SELECT " + JOB_COLUMNS + " FROM llm.jobs WHERE kind = 'review' "
               "AND payload->>'decklist_hash' = %s AND payload->>'level' = %s")
        return self._latest(sql, [decklist_hash, level])

    def _latest(self, sql: str, params: list[Any]) -> Job | None:
        with self._conn_factory() as conn:
            row = conn.execute(sql + " ORDER BY created_at DESC, id DESC LIMIT 1", params).fetchone()
        return None if row is None else _job(row)

    def reset_stuck(self) -> int:
        """Deal with jobs still "running" after 15 minutes: queue them again, or fail those out of attempts.

        Returns how many were queued again.
        """
        stuck = f"status = 'running' AND started_at < now() - interval '{STUCK_AFTER}'"
        with self._conn_factory() as conn:
            conn.execute(
                "UPDATE llm.jobs SET status = 'failed', finished_at = now(), "
                f"error = 'Gave up: the job never finished.' WHERE {stuck} AND attempts >= %s",
                (MAX_ATTEMPTS,),
            )
            return conn.execute(
                f"UPDATE llm.jobs SET status = 'queued', started_at = NULL WHERE {stuck}"
            ).rowcount
