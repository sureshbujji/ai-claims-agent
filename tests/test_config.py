"""Tests for config: explicit kwargs > AI_CLAIMS_AGENT_* env vars."""

import os
import unittest
from unittest import mock

from claimsagent.config import Config


class TestConfig(unittest.TestCase):
    def test_defaults(self):
        cfg = Config.from_env(data_dir="/tmp/ca")
        self.assertEqual(cfg.data_dir, "/tmp/ca")
        self.assertEqual(cfg.fraud_high_threshold, 60.0)
        self.assertEqual(cfg.fraud_siu_threshold, 85.0)
        self.assertEqual(cfg.sla_days, 30)
        self.assertEqual(cfg.alert_cooldown_minutes, 60)
        self.assertEqual(cfg.api_host, "127.0.0.1")
        self.assertEqual(cfg.api_port, 8080)
        self.assertEqual(cfg.llm_provider, "fake")

    def test_missing_data_dir_raises(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                Config.from_env()

    def test_env_vars_applied(self):
        env = {
            "AI_CLAIMS_AGENT_FRAUD_HIGH_THRESHOLD": "50",
            "AI_CLAIMS_AGENT_SLA_DAYS": "14",
            "AI_CLAIMS_AGENT_API_PORT": "9090",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = Config.from_env(data_dir="/tmp/ca")
        self.assertEqual(cfg.fraud_high_threshold, 50.0)
        self.assertEqual(cfg.sla_days, 14)
        self.assertEqual(cfg.api_port, 9090)

    def test_explicit_kwargs_beat_env(self):
        env = {"AI_CLAIMS_AGENT_SLA_DAYS": "14"}
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = Config.from_env(data_dir="/tmp/ca", sla_days=7)
        self.assertEqual(cfg.sla_days, 7)

    def test_data_dir_from_env(self):
        env = {"AI_CLAIMS_AGENT_DATA_DIR": "/tmp/ca-env"}
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = Config.from_env()
        self.assertEqual(cfg.data_dir, "/tmp/ca-env")

    def test_invalid_float_env_raises(self):
        env = {"AI_CLAIMS_AGENT_FRAUD_HIGH_THRESHOLD": "not-a-number"}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(ValueError):
                Config.from_env(data_dir="/tmp/ca")

    def test_invalid_int_env_raises(self):
        env = {"AI_CLAIMS_AGENT_SLA_DAYS": "soon"}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(ValueError):
                Config.from_env(data_dir="/tmp/ca")

    def test_llm_env(self):
        env = {
            "AI_CLAIMS_AGENT_LLM_PROVIDER": "openai-compatible",
            "AI_CLAIMS_AGENT_LLM_BASE_URL": "https://example.invalid/v1",
            "AI_CLAIMS_AGENT_LLM_MODEL": "test-model",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = Config.from_env(data_dir="/tmp/ca")
        self.assertEqual(cfg.llm_provider, "openai-compatible")
        self.assertEqual(cfg.llm_base_url, "https://example.invalid/v1")
        self.assertEqual(cfg.llm_model, "test-model")


if __name__ == "__main__":
    unittest.main()
