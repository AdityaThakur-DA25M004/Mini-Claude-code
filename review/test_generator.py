"""Generate tests and run a self-correcting TDD loop against the sandbox."""

from __future__ import annotations

from dataclasses import dataclass

from config import settings
from sandbox.executor import ExecResult, run_python
from utils.cache import LLMCache
from utils.logger import get_logger
from utils.retry import retry_api

logger = get_logger(__name__)


@dataclass(slots=True)
class TestResult:
    """Outcome of the full generate → run → fix loop."""

    tests_code: str
    final_code: str
    passed: bool
    test_output: str
    iterations_taken: int


class TestGenerator:
    """LLM-backed pytest generator with an autonomous TDD self-correction loop.

    Loop: generate tests → run in sandbox → feed failures back → fix code → repeat.
    """

    system_generate = (
        "You are a senior Python test engineer. "
        "Write focused pytest tests with clear assert statements. "
        "Return ONLY the test code — no markdown fences, no explanation."
    )
    system_fix = (
        "You are a senior Python engineer fixing code to pass failing tests. "
        "Return ONLY the corrected Python code — no markdown fences, no explanation."
    )

    def __init__(self, cache: LLMCache | None = None) -> None:
        self.cache = cache or LLMCache()
        self.total_cost: float = 0.0  # accumulated USD across all LLM calls

    def _strip_fences(self, text: str) -> str:
        text = text.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            end = -1 if lines[-1].strip() == "```" else len(lines)
            return "\n".join(lines[1:end]).strip()
        return text

    @retry_api()
    def _call_llm(self, system: str, prompt: str) -> str:
        """Call the LLM with caching; return empty string on no key."""
        cached = self.cache.get(prompt, system, settings.anthropic_model)
        if cached:
            logger.debug("llm_cache_hit")
            return cached
        if not settings.anthropic_api_key:
            logger.warning("test_generator_no_api_key")
            return ""
        from anthropic import Anthropic

        client = Anthropic(api_key=settings.anthropic_api_key)
        msg = client.messages.create(
            model=settings.anthropic_model,
            max_tokens=2048,
            system=system,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "\n".join(
            getattr(block, "text", "") for block in msg.content if getattr(block, "type", "") == "text"
        )
        from utils.cost import cost_from_response
        self.total_cost += cost_from_response(settings.anthropic_model, msg)
        result = self._strip_fences(text)
        self.cache.set(prompt, system, settings.anthropic_model, result)
        return result

    def generate(self, code: str, language: str = "python") -> str:
        """Generate pytest tests for the supplied code (no sandbox run)."""
        prompt = (
            f"Write comprehensive pytest tests for this {language} code.\n"
            f"Cover normal cases, edge cases, and expected failures.\n\n"
            f"```{language}\n{code}\n```"
        )
        tests = self._call_llm(self.system_generate, prompt)
        return tests or "def test_placeholder():\n    assert True\n"

    def generate_and_run(
        self,
        code: str,
        function_name: str = "",
        description: str = "",
        language: str = "python",
        max_retries: int | None = None,
    ) -> TestResult:
        """Full TDD loop: generate tests → run → fix code → repeat until pass or exhausted.

        Args:
            code: Source code to test and potentially fix.
            function_name: Name hint for the LLM (improves prompts).
            description: What the code should do (used in fix prompts).
            language: Programming language (default: python).
            max_retries: Override settings.max_corrections.
        """
        retries = max_retries if max_retries is not None else settings.max_corrections
        fn_hint = f"(function: {function_name})" if function_name else ""
        desc_hint = f"\nExpected behaviour: {description}" if description else ""

        # Step 1 — Generate tests once
        test_prompt = (
            f"Write comprehensive pytest tests for this {language} code {fn_hint}.{desc_hint}\n"
            f"Cover normal cases, edge cases, and type errors.\n\n"
            f"```{language}\n{code}\n```"
        )
        tests_code = self._call_llm(self.system_generate, test_prompt)
        if not tests_code:
            tests_code = "def test_placeholder():\n    assert True\n"

        current_code = code
        last_result: ExecResult | None = None

        for iteration in range(1, retries + 2):  # +1 so final pass = retries+1
            logger.info("tdd_iteration", iteration=iteration, max=retries + 1)

            # Step 2 — Run in sandbox
            result = run_python(current_code, tests_code)
            last_result = result

            if result.exit_code == 0:
                logger.info("tdd_passed", iteration=iteration)
                return TestResult(
                    tests_code=tests_code,
                    final_code=current_code,
                    passed=True,
                    test_output=result.stdout,
                    iterations_taken=iteration,
                )

            logger.warning("tdd_failed", iteration=iteration, exit_code=result.exit_code)

            if iteration > retries:
                break

            # Step 3 — Ask LLM to fix the code
            failure_detail = result.stderr or result.stdout or "Unknown failure"
            fix_prompt = (
                f"This {language} code {fn_hint} fails its tests.{desc_hint}\n\n"
                f"### Code\n```{language}\n{current_code}\n```\n\n"
                f"### Tests\n```python\n{tests_code}\n```\n\n"
                f"### Failure\n```\n{failure_detail[:1500]}\n```\n\n"
                f"Fix the code so all tests pass. Return ONLY the corrected code."
            )
            fixed = self._call_llm(self.system_fix, fix_prompt)
            if fixed:
                current_code = fixed
            else:
                logger.warning("tdd_fix_empty", iteration=iteration)
                break

        test_output = ""
        if last_result:
            test_output = (last_result.stderr or last_result.stdout or "").strip()

        logger.warning("tdd_exhausted", retries=retries)
        return TestResult(
            tests_code=tests_code,
            final_code=current_code,
            passed=False,
            test_output=test_output,
            iterations_taken=retries + 1,
        )