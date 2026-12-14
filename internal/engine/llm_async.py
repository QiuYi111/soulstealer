"""Async OpenAI & Anthropic compatible LLM client with local persistence and SmartMockLLM fallback."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import AsyncGenerator, Dict, Literal, Optional

import httpx
import yaml
from dotenv import load_dotenv

from internal.engine.mock_llm import SmartMockLLM


def get_resource_root() -> Path:
    """Resolve bundled read-only resource root (supports PyInstaller _MEIPASS and dev checkout)."""
    env_dir = os.getenv("SOULSTEALER_RESOURCE_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parents[2]


def get_user_data_dir() -> Path:
    """Resolve writable user data directory for saves and LLM credentials."""
    env_dir = os.getenv("SOULSTEALER_DATA_DIR", "").strip()
    target = Path(env_dir) if env_dir else (Path(__file__).resolve().parents[2] / "saves" / "web")
    target.mkdir(parents=True, exist_ok=True)
    return target


def get_llm_config_path() -> Path:
    return get_user_data_dir() / "llm_config.json"


def _normalize_provider(provider: Optional[str]) -> Literal["openai", "anthropic"]:
    val = (provider or "").strip().lower()
    if val == "anthropic":
        return "anthropic"
    return "openai"


def _mask_key(key: str) -> str:
    k = key.strip()
    if not k:
        return ""
    if len(k) <= 8:
        return "*" * len(k)
    return f"{k[:4]}...{k[-4:]}"


def load_llm_settings(config_path: Optional[Path] = None) -> dict:
    """Resolve LLM credentials: user llm_config.json first, then env/.env, then conf/config.yaml."""
    load_dotenv(override=False)

    provider = ""
    api_key = ""
    base_url = ""
    model = ""

    cfg_file = config_path or get_llm_config_path()
    if cfg_file.exists():
        try:
            saved = json.loads(cfg_file.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                provider = str(saved.get("provider", "")).strip()
                api_key = str(saved.get("api_key", "")).strip()
                base_url = str(saved.get("base_url", "")).strip()
                model = str(saved.get("model", "")).strip()
        except Exception:
            pass

    provider = provider or os.getenv("LLM_PROVIDER", "").strip()
    api_key = api_key or os.getenv("LLM_API_KEY", "").strip()
    base_url = base_url or os.getenv("LLM_BASE_URL", "").strip()
    model = model or os.getenv("LLM_MODEL", "").strip()

    yaml_path = get_resource_root() / "conf" / "config.yaml"
    if yaml_path.exists():
        try:
            with yaml_path.open("r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            llm_cfg = data.get("llm", {})
            provider = provider or str(llm_cfg.get("provider", "")).strip()
            api_key = api_key or str(llm_cfg.get("api_key", "")).strip()
            base_url = base_url or str(llm_cfg.get("base_url", "")).strip()
            model = model or str(llm_cfg.get("model", "")).strip()
        except Exception:
            pass

    norm_provider = _normalize_provider(provider)
    default_base = (
        "https://api.anthropic.com/v1" if norm_provider == "anthropic" else "https://openrouter.ai/api/v1"
    )
    default_model = "claude-3-5-sonnet-latest" if norm_provider == "anthropic" else "deepseek/deepseek-chat"

    return {
        "provider": norm_provider,
        "api_key": api_key,
        "base_url": (base_url or default_base).rstrip("/"),
        "model": model or default_model,
        "reasoning_effort": os.getenv("LLM_REASONING_EFFORT", "none").strip().lower() or "none",
    }


def save_llm_settings(
    provider: str,
    base_url: str,
    api_key: str,
    model: str,
    config_path: Optional[Path] = None,
) -> dict:
    """Persist user LLM settings atomically to llm_config.json."""
    cfg_file = config_path or get_llm_config_path()
    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "provider": _normalize_provider(provider),
        "base_url": base_url.strip().rstrip("/"),
        "api_key": api_key.strip(),
        "model": model.strip(),
    }
    tmp = cfg_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(cfg_file)
    return payload


class AsyncLLMClient:
    """High-concurrency async router supporting OpenAI-compatible, Anthropic-compatible, and SmartMockLLM."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        provider: Optional[str] = None,
        timeout: float = 90.0,
        mode: Literal["auto", "live", "mock"] = "auto",
        config_path: Optional[Path] = None,
    ):
        self.config_path = config_path
        defaults = load_llm_settings(config_path=config_path)
        self.provider: Literal["openai", "anthropic"] = _normalize_provider(provider or defaults["provider"])
        self.api_key: str = api_key if api_key is not None else defaults["api_key"]
        self.base_url: str = (base_url or defaults["base_url"]).rstrip("/")
        self.model: str = model or defaults["model"]
        self.reasoning_effort: str = defaults["reasoning_effort"]
        self.timeout = timeout
        self.mode: Literal["auto", "live", "mock"] = mode
        self.last_source: str = "ready"
        self._mock = SmartMockLLM()
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=12.0))

    def configure(
        self,
        provider: Optional[str] = None,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        clear_api_key: bool = False,
        persist: bool = True,
    ) -> dict:
        if provider is not None:
            self.provider = _normalize_provider(provider)
        if base_url is not None and base_url.strip():
            self.base_url = base_url.strip().rstrip("/")
        if clear_api_key:
            self.api_key = ""
        elif api_key is not None and api_key.strip():
            self.api_key = api_key.strip()
        if model is not None and model.strip():
            self.model = model.strip()

        if persist:
            save_llm_settings(
                self.provider,
                self.base_url,
                self.api_key,
                self.model,
                config_path=self.config_path,
            )
        return self.get_public_config()

    def get_public_config(self) -> dict:
        return {
            "provider": self.provider,
            "base_url": self.base_url,
            "model": self.model,
            "has_api_key": bool(self.api_key),
            "api_key_masked": _mask_key(self.api_key),
            "mode": self.mode,
        }

    def _endpoint(self) -> str:
        base = self.base_url.rstrip("/")
        if self.provider == "anthropic":
            if base.endswith("/messages"):
                return base
            if base.endswith("/v1"):
                return f"{base}/messages"
            return f"{base}/v1/messages"
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    def _headers(self) -> Dict[str, str]:
        if self.provider == "anthropic":
            return {
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        if "opencode.ai" in self.base_url:
            headers["x-opencode-session"] = "soulstealer-session-1"
        return headers

    def _build_payload(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        model: Optional[str],
        stream: bool = False,
    ) -> dict:
        if self.provider == "anthropic":
            return {
                "model": model or self.model,
                "max_tokens": 2048,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
                "temperature": temperature,
                "stream": stream,
            }

        payload: dict = {
            "model": model or self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
        }
        if stream:
            payload["stream"] = True
        if "opencode.ai" in self.base_url:
            if self.reasoning_effort in ("none", "off", "disabled"):
                payload["reasoning_effort"] = "none"
                payload["thinking"] = {"type": "disabled"}
            else:
                payload["reasoning_effort"] = self.reasoning_effort
        return payload

    def _parse_complete_response(self, data: dict) -> str:
        if self.provider == "anthropic":
            blocks = data.get("content", [])
            if isinstance(blocks, list):
                return "".join(
                    str(b.get("text", ""))
                    for b in blocks
                    if isinstance(b, dict) and b.get("type") == "text"
                )
            return ""
        return str(data.get("choices", [{}])[0].get("message", {}).get("content", ""))

    @staticmethod
    def _format_http_error(resp: httpx.Response) -> str:
        """Format HTTP error responses with Chinese hints and provider details."""
        status = resp.status_code
        hints = {
            401: "密钥无效或未授权",
            402: "账户余额不足或需付费开通",
            403: "无权访问该模型或接口",
            404: "接口地址或模型名称不存在",
            429: "请求过于频繁或额度超限",
        }
        hint = hints.get(status, f"接口返回错误 ({status})")
        detail = ""
        try:
            data = resp.json()
            if isinstance(data, dict):
                err = data.get("error")
                if isinstance(err, dict):
                    detail = str(err.get("message") or err.get("code") or "")
                elif err:
                    detail = str(err)
                if not detail:
                    detail = str(data.get("message") or data.get("detail") or "")
        except Exception:
            detail = ""
        if not detail:
            try:
                detail = resp.text.strip()[:240]
            except Exception:
                detail = ""
        if detail:
            return f"HTTP {status}（{hint}）：{detail}"
        return f"HTTP {status}（{hint}）"

    async def _complete_live(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        model: Optional[str],
    ) -> str:
        if not self.api_key:
            raise RuntimeError("LLM API Key 未配置")

        payload = self._build_payload(system_prompt, user_prompt, temperature, model, stream=False)
        resp = await self._client.post(self._endpoint(), headers=self._headers(), json=payload)
        if resp.is_error:
            raise RuntimeError(self._format_http_error(resp))
        return self._parse_complete_response(resp.json())

    async def test_connection(
        self,
        provider: Optional[str] = None,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
    ) -> dict:
        probe = AsyncLLMClient(
            api_key=(api_key.strip() if api_key and api_key.strip() else self.api_key),
            base_url=(base_url.strip() if base_url and base_url.strip() else self.base_url),
            model=(model.strip() if model and model.strip() else self.model),
            provider=provider or self.provider,
            timeout=20.0,
            mode="live",
        )
        t0 = time.perf_counter()
        try:
            reply = await probe._complete_live(
                "你是一个连通性测试助手。",
                "请只回复：连通正常",
                temperature=0.0,
                model=None,
            )
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            return {
                "ok": True,
                "elapsed_ms": elapsed_ms,
                "reply": reply.strip()[:80],
                "provider": probe.provider,
                "model": probe.model,
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        finally:
            await probe._client.aclose()

    async def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.75,
        model: Optional[str] = None,
    ) -> str:
        if self.mode == "mock":
            self.last_source = "mock_explicit"
            return await self._mock.complete(system_prompt, user_prompt, temperature, model)

        try:
            res = await self._complete_live(system_prompt, user_prompt, temperature, model)
            self.last_source = "live"
            return res
        except Exception:
            if self.mode == "live":
                raise
            self.last_source = "mock_fallback"
            return await self._mock.complete(system_prompt, user_prompt, temperature, model)

    async def stream(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.8,
        model: Optional[str] = None,
    ) -> AsyncGenerator[str, None]:
        if self.mode == "mock":
            self.last_source = "mock_explicit"
            async for chunk in self._mock.stream(system_prompt, user_prompt, temperature, model):
                yield chunk
            return

        emitted = False
        try:
            if not self.api_key:
                raise RuntimeError("LLM API Key 未配置")

            payload = self._build_payload(system_prompt, user_prompt, temperature, model, stream=True)
            async with self._client.stream(
                "POST", self._endpoint(), headers=self._headers(), json=payload
            ) as resp:
                if resp.is_error:
                    await resp.aread()
                    raise RuntimeError(self._format_http_error(resp))
                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    chunk_str = line[5:].strip()
                    if chunk_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(chunk_str)
                        if self.provider == "anthropic":
                            if chunk.get("type") == "content_block_delta":
                                delta_obj = chunk.get("delta", {})
                                if delta_obj.get("type") == "text_delta":
                                    delta = delta_obj.get("text")
                                else:
                                    delta = None
                            else:
                                delta = None
                        else:
                            delta = chunk.get("choices", [{}])[0].get("delta", {}).get("content")
                        if delta:
                            emitted = True
                            yield delta
                    except json.JSONDecodeError:
                        continue
            self.last_source = "live"
        except Exception:
            if self.mode == "live" or emitted:
                raise
            self.last_source = "mock_fallback"
            async for chunk in self._mock.stream(system_prompt, user_prompt, temperature, model):
                yield chunk
