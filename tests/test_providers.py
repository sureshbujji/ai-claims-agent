"""Tests for providers: deterministic fake + OpenAI-compatible adapter."""

import unittest

from claimsagent.providers import (
    FakeProvider,
    OpenAICompatibleProvider,
    get_provider,
)


class TestFakeProvider(unittest.TestCase):
    def test_summarize_renders_numbers(self):
        report = {
            "stats": {
                "claims": 40, "policies": 20,
                "routes": {"fast_track": 10, "standard": 20},
                "settlements_staged": 25,
                "staged_settlement_total": 123456.78,
                "alerts_fired": 3,
            }
        }
        summary = FakeProvider().summarize(report)
        self.assertIn("40 claims", summary)
        self.assertIn("fast_track 10", summary)
        self.assertIn("123,456.78", summary)

    def test_suggest_coverage_no_policy(self):
        note = FakeProvider().suggest_coverage({"claim_id": "CLM-1"}, None)
        self.assertIn("cannot be determined", note)

    def test_suggest_coverage_with_policy(self):
        policy = {
            "policy_id": "POL-AUTO-001", "coverage_limit": 25000.0,
            "exclusions": ["flood"],
        }
        note = FakeProvider().suggest_coverage({"claim_id": "CLM-1"}, policy)
        self.assertIn("POL-AUTO-001", note)
        self.assertIn("flood", note)
        self.assertIn("suggestion only", note)

    def test_summarize_empty_report(self):
        summary = FakeProvider().summarize({"stats": {}})
        self.assertIn("0 claims", summary)


class TestGetProvider(unittest.TestCase):
    def test_fake(self):
        self.assertIsInstance(get_provider("fake"), FakeProvider)

    def test_unknown_raises(self):
        with self.assertRaises(ValueError):
            get_provider("anthropic")

    def test_openai_compatible_needs_base_url(self):
        with self.assertRaises(ValueError):
            get_provider("openai-compatible")

    def test_openai_compatible_builds(self):
        provider = get_provider(
            "openai-compatible",
            base_url="https://example.invalid/v1",
            api_key="test-key",
            model="test-model",
        )
        self.assertIsInstance(provider, OpenAICompatibleProvider)

    def test_openai_provider_requires_base_url_directly(self):
        with self.assertRaises(ValueError):
            OpenAICompatibleProvider(base_url="", api_key=None, model="m")


if __name__ == "__main__":
    unittest.main()
