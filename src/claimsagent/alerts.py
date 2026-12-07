"""Alerts: threshold rules with severity and persisted cooldowns.

A second identical evaluation fires 0 alerts — cooldowns are keyed by
(rule, claim) and persist across runs through the engine state.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from .models import Alert, Claim, ClaimAssessment


@dataclass
class AlertRule:
    rule: str  # "fraud_score" | "reserve_breach" | "sla_aging"
    threshold: float
    severity: str = "medium"  # low | medium | high

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AlertRule":
        return cls(**data)


def default_rules(
    *,
    fraud_high_threshold: float = 60.0,
    reserve_breach_ratio: float = 1.0,
    sla_days: int = 30,
) -> list[AlertRule]:
    return [
        AlertRule(
            rule="fraud_score",
            threshold=fraud_high_threshold,
            severity="high",
        ),
        AlertRule(
            rule="reserve_breach",
            threshold=reserve_breach_ratio,
            severity="high",
        ),
        AlertRule(rule="sla_aging", threshold=float(sla_days), severity="medium"),
    ]


class AlertEngine:
    """Evaluates rules over assessed claims, honouring persisted cooldowns."""

    def __init__(
        self,
        *,
        cooldown_minutes: int = 60,
        cooldowns: dict[str, str] | None = None,
        now: datetime | None = None,
    ) -> None:
        self.cooldown_minutes = cooldown_minutes
        self.cooldowns: dict[str, datetime] = {}
        for key, value in (cooldowns or {}).items():
            self.cooldowns[key] = datetime.fromisoformat(value)
        self.now = now or datetime.now(timezone.utc)

    @classmethod
    def cooldowns_from_dict(cls, data: dict[str, str]) -> dict[str, str]:
        return dict(data)

    def cooldowns_to_dict(self) -> dict[str, str]:
        return {k: v.isoformat() for k, v in self.cooldowns.items()}

    def _on_cooldown(self, key: str) -> bool:
        fired_at = self.cooldowns.get(key)
        if fired_at is None:
            return False
        return self.now < fired_at + timedelta(minutes=self.cooldown_minutes)

    def _fire(
        self, rule: AlertRule, message: str, claim_id: str | None
    ) -> Alert | None:
        key = f"{rule.rule}:{claim_id or 'book'}"
        if self._on_cooldown(key):
            return None
        self.cooldowns[key] = self.now
        return Alert(
            alert_id=f"AL-{len(self.cooldowns):04d}-{key}",
            rule=rule.rule,
            severity=rule.severity,
            message=message,
            claim_id=claim_id,
            fired_at=self.now.isoformat(),
        )

    def evaluate(
        self,
        rules: list[AlertRule],
        *,
        claims: list[Claim],
        assessments: dict[str, ClaimAssessment],
    ) -> list[Alert]:
        """Evaluate every rule over every assessed claim."""
        fired: list[Alert] = []
        rule_by_name = {r.rule: r for r in rules}
        for claim in claims:
            assessment = assessments.get(claim.claim_id)
            if assessment is None:
                continue
            rule = rule_by_name.get("fraud_score")
            if rule and assessment.fraud and assessment.fraud.risk_score >= rule.threshold:
                alert = self._fire(
                    rule,
                    f"claim {claim.claim_id}: fraud risk score "
                    f"{assessment.fraud.risk_score} at or above {rule.threshold:.0f}",
                    claim.claim_id,
                )
                if alert:
                    fired.append(alert)
            rule = rule_by_name.get("reserve_breach")
            if (
                rule
                and assessment.reserve
                and assessment.coverage
                and assessment.coverage.limit_applied > 0
                and assessment.reserve.point
                > rule.threshold * assessment.coverage.limit_applied
            ):
                alert = self._fire(
                    rule,
                    f"claim {claim.claim_id}: reserve point "
                    f"${assessment.reserve.point:,.2f} exceeds policy limit "
                    f"${assessment.coverage.limit_applied:,.2f}",
                    claim.claim_id,
                )
                if alert:
                    fired.append(alert)
            rule = rule_by_name.get("sla_aging")
            if rule and claim.status not in ("settled", "denied"):
                age_days = (self.now.date() - claim.reported_date.date()).days
                if age_days > rule.threshold:
                    severity = (
                        "high" if age_days > 2 * rule.threshold else rule.severity
                    )
                    aged_rule = AlertRule(
                        rule=rule.rule,
                        threshold=rule.threshold,
                        severity=severity,
                    )
                    alert = self._fire(
                        aged_rule,
                        f"claim {claim.claim_id}: open for {age_days} days, "
                        f"past the {rule.threshold:.0f}-day SLA",
                        claim.claim_id,
                    )
                    if alert:
                        fired.append(alert)
        return fired
