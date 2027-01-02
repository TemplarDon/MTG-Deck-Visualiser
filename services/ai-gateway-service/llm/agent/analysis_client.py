"""Calls to deck-analysis-service for one deck version. There is no way to ask it for another. The oracle tag list is
the same for every deck."""

from __future__ import annotations

from typing import Any

import httpx

from llm.agent.scope import Scope
from mtg_common.analysis_models import (
    AnalysisSettings,
    CardSearchRequest,
    CardSearchResult,
    DeckAnalysis,
    EngineSuggestions,
    OracleTag,
    OracleTagList,
    WhatIfRequest,
    WhatIfResult,
)

TIMEOUT_SECONDS = 9      # under the gate's limit for a tool, so a slow call ends by itself


class Refused(Exception):
    """The service understood the request and said no. The message is a plain sentence."""


class OutOfDate(Exception):
    """There is no current analysis of this deck version."""


class AnalysisClient:
    def __init__(self, base_url: str, scope: Scope, transport: httpx.BaseTransport | None = None):
        self._path = f"/analysis/{scope.deck_version_id}"
        self._intent, self._threshold = scope.intent, scope.extra_turn_threshold
        self._http = httpx.Client(base_url=base_url.rstrip("/"), timeout=TIMEOUT_SECONDS, transport=transport)

    def close(self) -> None:
        self._http.close()

    def analysis(self) -> DeckAnalysis:
        return DeckAnalysis.model_validate(self._send("GET", "", params={"extra_turn_threshold": self._threshold}))

    def suggestions(self) -> EngineSuggestions:
        params = {"extra_turn_threshold": self._threshold}
        if self._intent.target_bracket:
            params["target_bracket"] = self._intent.target_bracket
        return EngineSuggestions.model_validate(self._send("GET", "/suggestions/engine", params=params))

    def search(self, filters: dict[str, Any]) -> CardSearchResult:
        request = CardSearchRequest(**filters, target_bracket=self._intent.target_bracket,
                                    extra_turn_threshold=self._threshold)
        return CardSearchResult.model_validate(
            self._send("POST", "/search", json=request.model_dump(mode="json", exclude_none=True)))

    def oracle_tags(self, words: str, limit: int = 10) -> list[OracleTag]:
        """Not about the deck, so outside its path."""
        return OracleTagList.model_validate(
            self._send("GET", "/oracle-tags", params={"q": words, "limit": limit}, deck=False)).tags

    def what_if(self, add: list[str], cut: list[str]) -> WhatIfResult:
        request = WhatIfRequest(add=add, cut=cut, intent=self._intent,
                                settings=AnalysisSettings(extra_turn_threshold=self._threshold))
        return WhatIfResult.model_validate(self._send("POST", "/what-if", json=request.model_dump(mode="json")))

    def _send(self, method: str, path: str, deck: bool = True, **kwargs: Any) -> Any:
        response = self._http.request(method, (self._path if deck else "") + path, **kwargs)
        if response.status_code == 404:
            raise OutOfDate
        if response.status_code == 422:
            raise Refused(response.json()["error"]["message"])
        response.raise_for_status()
        return response.json()
