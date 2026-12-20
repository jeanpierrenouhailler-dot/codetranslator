"""Tests for LanguageRegistry, ExperimentalDemoAdapter, AI privacy, and Sandbox policies."""

from __future__ import annotations

import unittest

from ai.orchestration import AIOrchestrator
from ai.providers import AIConfig, AIProviderKind, CompatibleProvider
from engine.analysis import AnalysisRequest
from engine.core import TranslationEngine
from engine.diagnostics.errors import AdapterNotFoundError, AIProviderError, SandboxPolicyError
from engine.ir import IRModule
from engine.translation import TranslationRequest
from engine.validation import ValidationReport
from languages import AdapterCapabilities, AdapterStatus, LanguageAdapter, LanguageRegistry
from languages.registry import create_default_registry
from sandbox import DependencyPolicy, ExecutionPolicy, ExecutionRequest, UnimplementedSandboxRunner


class _FakeUnverifiedConformantAdapter(LanguageAdapter):
    @property
    def language_id(self) -> str:
        return "fake"

    @property
    def display_name(self) -> str:
        return "Fake"

    @property
    def version(self) -> str:
        return "0.1.0"

    @property
    def status(self) -> AdapterStatus:
        return AdapterStatus.CONFORMANT

    @property
    def file_extensions(self) -> tuple[str, ...]:
        return (".fake",)

    @property
    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(detection=True)

    @property
    def conformance_verified(self) -> bool:
        return False

    def detect(self, file_path: str, content: str) -> float:
        return 0.0

    def parse_syntax(self, file_path: str, content: str):  # type: ignore[no-untyped-def]
        raise NotImplementedError

    def analyze_semantics(self, module: IRModule):  # type: ignore[no-untyped-def]
        raise NotImplementedError

    def parse_to_ir(self, file_path: str, content: str):  # type: ignore[no-untyped-def]
        raise NotImplementedError

    def generate_from_ir(self, module: IRModule) -> str:
        raise NotImplementedError

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return ValidationReport(status="unavailable", language_id="fake", message="N/A")


class TestAdaptersEngineAISandbox(unittest.TestCase):
    def test_default_registry_and_detection(self) -> None:
        registry = create_default_registry()
        lang_id, score = registry.detect_language("sample.ctdemo", "")
        self.assertEqual(lang_id, "demo-exp")
        self.assertGreater(score, 0.5)
        with self.assertRaises(AdapterNotFoundError):
            registry.get("non-existent-lang")

    def test_cannot_register_unverified_conformant_adapter(self) -> None:
        registry = LanguageRegistry()
        with self.assertRaises(ValueError):
            registry.register(_FakeUnverifiedConformantAdapter())

    def test_engine_does_not_require_ai_and_returns_unavailable(self) -> None:
        engine = TranslationEngine(create_default_registry())
        caps = engine.get_capabilities()
        self.assertFalse(caps.ai_required)
        self.assertTrue(caps.supports_translation_preview)

        analysis = engine.analyze(AnalysisRequest(source_language="demo-exp", file_path="a.ctdemo", content=""))
        self.assertEqual(analysis.status, "unavailable")

        preview = engine.preview_translation(
            TranslationRequest(source_language="demo-exp", target_language="python", file_path="a.ctdemo", content="")
        )
        self.assertEqual(preview.status, "unavailable")
        self.assertIsNone(preview.translated_code)

    def test_ai_disabled_by_default_and_blocks_auto_remote_upload(self) -> None:
        disabled = AIOrchestrator()
        self.assertFalse(disabled.is_enabled)
        res = disabled.request_structured("hello")
        self.assertEqual(res.status, "disabled")

        remote_orch = AIOrchestrator(
            config=AIConfig(
                enabled=True,
                provider_id="compatible",
                provider_kind=AIProviderKind.REMOTE,
                allow_remote_upload=True,
            ),
            provider=CompatibleProvider("https://ai.example.test/v1", "model"),
        )
        with self.assertRaises(AIProviderError):
            remote_orch.request_structured("secret code", user_confirmed_remote=False)

    def test_sandbox_policy_denies_network_and_direct_execution(self) -> None:
        runner = UnimplementedSandboxRunner()
        self.assertFalse(runner.is_isolation_available)

        bad_policy = ExecutionPolicy(allow_network=True)
        with self.assertRaises(SandboxPolicyError):
            bad_policy.validate()

        bad_dep_policy = ExecutionPolicy(
            dependency_policy=DependencyPolicy.DENY_ALL,
            allowed_dependencies=("requests",),
        )
        with self.assertRaises(SandboxPolicyError):
            bad_dep_policy.validate()

        req = ExecutionRequest(
            language_id="python",
            workspace_dir="safe",
            entrypoint="main.py",
            policy=ExecutionPolicy(),
        )
        with self.assertRaises(SandboxPolicyError):
            runner.execute(req)


if __name__ == "__main__":
    unittest.main()
