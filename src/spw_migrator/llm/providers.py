from __future__ import annotations

import logging
import queue
import random
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable, Iterator, TypeVar

import httpx
from rich.console import Console

from ..config import Settings

log = logging.getLogger("spw.llm")
console = Console()
T = TypeVar("T")


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    used_llm: bool
    error: str | None = None
    attempts: int = 0


class LLMHardTimeoutError(TimeoutError):
    pass


class LLMClient:
    """Small, defensive wrapper around OpenAI-compatible chat APIs.

    The wrapper deliberately keeps SDK retries at zero and controls retries itself so the
    VS Code terminal always shows what is happening. A daemon-thread hard timeout protects
    the migration command from SDK/socket states such as ReadTimeout, RemoteProtocolError,
    or peers closing the response body mid-stream.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.provider = settings.llm_provider
        self.model = "offline"
        self.client = None
        timeout = httpx.Timeout(
            settings.llm_timeout_seconds,
            connect=settings.llm_connect_timeout_seconds,
            read=settings.llm_timeout_seconds,
            write=settings.llm_timeout_seconds,
            pool=settings.llm_connect_timeout_seconds,
        )
        try:
            if self.provider == "deepseek" and settings.deepseek_api_key:
                from openai import OpenAI

                self.client = OpenAI(
                    api_key=settings.deepseek_api_key,
                    base_url=settings.deepseek_base_url,
                    timeout=timeout,
                    max_retries=0,  # app-controlled retries show visible progress in terminal
                )
                self.model = settings.deepseek_model
            elif self.provider == "openai" and settings.openai_api_key:
                from openai import OpenAI

                self.client = OpenAI(
                    api_key=settings.openai_api_key,
                    base_url=settings.openai_base_url,
                    timeout=timeout,
                    max_retries=0,
                )
                self.model = settings.openai_model
            else:
                self.provider = "offline"
                self.model = "deterministic-fallback"
        except ImportError as exc:
            log.warning("OpenAI SDK is not installed; using deterministic fallback. Error: %s", exc)
            console.print("[yellow]OpenAI SDK is not installed. LLM disabled; deterministic migration will continue.[/yellow]")
            self.provider = "offline"
            self.model = "deterministic-fallback"
            self.client = None

    def generate(self, system: str, user: str) -> LLMResult:
        if self.provider == "offline" or self.client is None:
            return LLMResult(text="", provider="offline", model=self.model, used_llm=False, attempts=0)

        kwargs = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.settings.llm_temperature,
            "stream": self.settings.stream_llm,
            "max_tokens": self.settings.llm_max_tokens,
        }

        total_attempts = max(1, self.settings.llm_max_retries + 1)
        last_error: str | None = None
        for attempt in range(1, total_attempts + 1):
            try:
                console.print(
                    f"[cyan]LLM request[/cyan] provider={self.provider} model={self.model} "
                    f"attempt={attempt}/{total_attempts} sdk_timeout={int(self.settings.llm_timeout_seconds)}s "
                    f"hard_timeout={int(self.settings.llm_hard_timeout_seconds)}s "
                    f"max_tokens={self.settings.llm_max_tokens} prompt_chars={len(system) + len(user)}"
                )
                started = time.perf_counter()
                with _heartbeat(
                    f"LLM waiting provider={self.provider} model={self.model}",
                    self.settings.llm_heartbeat_seconds,
                ):
                    content = _run_with_hard_timeout(
                        lambda: self._call_chat_completion(kwargs),
                        timeout_seconds=self.settings.llm_hard_timeout_seconds,
                    )
                elapsed = time.perf_counter() - started
                console.print(f"[green]LLM response received[/green] elapsed={elapsed:.1f}s chars={len(content)}")
                return LLMResult(text=content, provider=self.provider, model=self.model, used_llm=True, attempts=attempt)
            except Exception as exc:  # SDK raises APITimeoutError/APIConnectionError/APIStatusError, etc.
                last_error = f"{exc.__class__.__name__}: {exc}"
                log.warning(
                    "LLM call attempt %s/%s failed for %s:%s. Error: %s",
                    attempt,
                    total_attempts,
                    self.provider,
                    self.model,
                    last_error,
                )
                console.print(f"[yellow]LLM attempt {attempt}/{total_attempts} failed:[/yellow] {last_error}")
                if self.settings.llm_abort_on_protocol_error and _is_protocol_or_timeout_error(last_error):
                    console.print(
                        "[yellow]Skipping remaining retries for this file because the provider connection is unstable.[/yellow]"
                    )
                    break
                if attempt < total_attempts:
                    sleep_for = self.settings.llm_retry_backoff_seconds * (2 ** (attempt - 1)) + random.uniform(0, 0.5)
                    console.print(f"[dim]Retrying LLM request after {sleep_for:.1f}s...[/dim]")
                    time.sleep(sleep_for)

        log.error("LLM failed. Falling back to deterministic content migration. Last error: %s", last_error)
        console.print("[red]LLM failed. Using deterministic fallback for this file.[/red]")
        return LLMResult(
            text="", provider=self.provider, model=self.model, used_llm=False, error=last_error, attempts=attempt
        )

    def _call_chat_completion(self, kwargs: dict) -> str:
        if self.settings.stream_llm:
            chunks: list[str] = []
            stream = self.client.chat.completions.create(**kwargs)
            token_counter = 0
            for event in stream:
                delta = event.choices[0].delta.content if event.choices and event.choices[0].delta else None
                if delta:
                    chunks.append(delta)
                    token_counter += len(delta)
                    if token_counter >= 2000:
                        console.print("[dim]...receiving migration tokens[/dim]")
                        token_counter = 0
            return "".join(chunks)

        response = self.client.chat.completions.create(**kwargs)
        return response.choices[0].message.content or ""


@contextmanager
def _heartbeat(label: str, interval_seconds: float) -> Iterator[None]:
    stop = threading.Event()
    started = time.perf_counter()

    def beat() -> None:
        while not stop.wait(interval_seconds):
            elapsed = time.perf_counter() - started
            console.print(f"[dim]{label}; elapsed={elapsed:.0f}s. Hard timeout will stop this request safely.[/dim]")

    thread = threading.Thread(target=beat, name="llm-heartbeat", daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()


def _run_with_hard_timeout(fn: Callable[[], T], timeout_seconds: float) -> T:
    if timeout_seconds <= 0:
        return fn()
    result_queue: queue.Queue[tuple[str, T | BaseException]] = queue.Queue(maxsize=1)

    def runner() -> None:
        try:
            result_queue.put(("ok", fn()))
        except BaseException as exc:  # preserve exact SDK/httpx error class text
            result_queue.put(("err", exc))

    thread = threading.Thread(target=runner, name="llm-hard-timeout-worker", daemon=True)
    thread.start()
    thread.join(timeout_seconds)
    if thread.is_alive():
        raise LLMHardTimeoutError(
            f"LLM request exceeded hard timeout of {timeout_seconds:.0f}s. "
            "The request was abandoned and migration will continue with deterministic fallback."
        )
    status, value = result_queue.get_nowait()
    if status == "err":
        raise value  # type: ignore[misc]
    return value  # type: ignore[return-value]


def _is_protocol_or_timeout_error(error_text: str) -> bool:
    lowered = error_text.lower()
    markers = (
        "read operation timeout",
        "readtimeout",
        "timeout",
        "remoteprotocolerror",
        "peer closed connection",
        "incomplete message body",
        "api connection",
        "connection reset",
        "server disconnected",
        "llmhardtimeouterror",
    )
    return any(marker in lowered for marker in markers)
