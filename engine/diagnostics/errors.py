"""Typed exception hierarchy for CodeTranslator."""

from __future__ import annotations


class CodeTranslatorError(Exception):
    """Base error for all CodeTranslator domain exceptions."""

    def __init__(self, message: str, *, code: str = "CT_ERROR") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class IRValidationError(CodeTranslatorError):
    """Raised when an IR document fails schema or semantic validation."""

    def __init__(self, message: str, *, issues: list[str] | None = None) -> None:
        super().__init__(message, code="IR_VALIDATION_ERROR")
        self.issues = list(issues or [])


class AdapterNotFoundError(CodeTranslatorError):
    """Raised when no language adapter is registered for a given ID."""

    def __init__(self, language_id: str) -> None:
        super().__init__(
            f"No language adapter registered for '{language_id}'",
            code="ADAPTER_NOT_FOUND",
        )
        self.language_id = language_id


class AdapterUnavailableError(CodeTranslatorError):
    """Raised when a requested language adapter capability is unavailable."""

    def __init__(self, language_id: str, capability: str) -> None:
        super().__init__(
            f"Capability '{capability}' is unavailable for language '{language_id}'",
            code="ADAPTER_UNAVAILABLE",
        )
        self.language_id = language_id
        self.capability = capability


class AIProviderError(CodeTranslatorError):
    """Raised when an AI provider fails, times out, or returns invalid data."""

    def __init__(self, message: str, *, provider_id: str = "unknown", code: str = "AI_PROVIDER_ERROR") -> None:
        super().__init__(message, code=code)
        self.provider_id = provider_id


class SandboxPolicyError(CodeTranslatorError):
    """Raised when an execution request violates sandbox security policies."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="SANDBOX_POLICY_ERROR")


class PathSecurityError(CodeTranslatorError):
    """Raised when a file path attempts directory traversal or leaves allowed roots."""

    def __init__(self, path_value: str) -> None:
        super().__init__(
            f"Unsafe or unauthorized path rejected: '{path_value}'",
            code="PATH_SECURITY_ERROR",
        )
        self.path_value = path_value


class ProjectError(CodeTranslatorError):
    """Raised when a project operation is refused, with a user-facing reason."""

    def __init__(self, message: str, *, code: str = "PROJECT_ERROR") -> None:
        super().__init__(message, code=code)
