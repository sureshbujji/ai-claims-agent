"""LLM providers for claim narrative summaries.

``LLMProvider`` is the protocol. ``FakeProvider`` is a deterministic offline
implementation used by tests, the demo and the default configuration — it
never calls the network and only restates numbers the rules already
computed. ``OpenAICompatibleProvider`` talks to an OpenAI-compatible
chat-completions endpoint using only the stdlib, configured via env vars;
it is never used by tests or the demo.

A provider may *suggest* (e.g. a coverage reading); rules always decide.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Protocol


class LLMProvider(Protocol):
    def summarize(self, report: dict) -> str: ...

    def suggest_coverage(self, claim: dict, policy: dict | None) -> str: ...


class FakeProvider:
    """Deterministic offline provider: renders the numbers as prose."""

    def summarize(self, report: dict) -> str:
        stats = report.get("stats", {})
        lines = [
            f"Processed {stats.get('claims', 0)} claims across "
            f"{stats.get('policies', 0)} policies."
        ]
        routes = stats.get("routes", {})
        if routes:
            lines.append(
                "Triage: "
                + ", ".join(f"{route} {count}" for route, count in sorted(routes.items()))
                + "."
            )
        lines.append(
            f"Total staged settlement value "
            f"${stats.get('staged_settlement_total', 0):,.2f} across "
            f"{stats.get('settlements_staged', 0)} staged settlement(s); "
            f"{stats.get('alerts_fired', 0)} alert(s) fired."
        )
        return " ".join(lines)

    def suggest_coverage(self, claim: dict, policy: dict | None) -> str:
        if policy is None:
            return "No matching policy in the book; coverage cannot be determined."
        exclusions = ", ".join(policy.get("exclusions", []) or ["none"])
        return (
            f"Policy {policy.get('policy_id')} (limit "
            f"${policy.get('coverage_limit'):,.2f}) lists exclusions: {exclusions}. "
            "Rule-based determination applies; this is a suggestion only."
        )


class OpenAICompatibleProvider:
    """Minimal OpenAI-compatible chat-completions client (stdlib only).

    Configured via env: AI_CLAIMS_AGENT_LLM_BASE_URL,
    AI_CLAIMS_AGENT_LLM_API_KEY, AI_CLAIMS_AGENT_LLM_MODEL.
    Never used by tests or the demo.
    """

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None,
        model: str,
        timeout: float = 30.0,
    ) -> None:
        if not base_url:
            raise ValueError("OpenAICompatibleProvider requires a base_url")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def _chat(self, system: str, user: str) -> str:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.2,
        }
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        if self.api_key:
            request.add_header("Authorization", f"Bearer {self.api_key}")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                body = json.loads(resp.read().decode())
        except urllib.error.URLError as exc:
            raise RuntimeError(f"LLM provider request failed: {exc}") from exc
        try:
            return body["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(f"Unexpected LLM provider response: {body!r}") from exc

    def summarize(self, report: dict) -> str:
        return self._chat(
            "You summarise insurance-claims pipeline reports in 3-5 plain "
            "sentences for a claims manager. No invented numbers.",
            json.dumps(report)[:8000],
        )

    def suggest_coverage(self, claim: dict, policy: dict | None) -> str:
        return self._chat(
            "You suggest a coverage reading for an insurance claim. State "
            "your reasoning briefly and note that rules decide, not you.",
            json.dumps({"claim": claim, "policy": policy})[:4000],
        )


def get_provider(
    name: str,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    model: str = "fake-claims-summariser",
) -> LLMProvider:
    if name == "fake":
        return FakeProvider()
    if name == "openai-compatible":
        if not base_url:
            raise ValueError(
                "openai-compatible provider requires AI_CLAIMS_AGENT_LLM_BASE_URL"
            )
        return OpenAICompatibleProvider(
            base_url=base_url, api_key=api_key, model=model
        )
    raise ValueError(f"Unknown LLM provider: {name!r}")
