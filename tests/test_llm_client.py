"""Tests for the real-provider LLM client (no network access)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from config.settings import LLMSettings
from services.llm_client import LLMClient


class _Reply(BaseModel):
    topic: str


class _FakeModel:
    def __init__(self, content) -> None:
        self._content = content

    async def ainvoke(self, _messages):
        return SimpleNamespace(content=self._content)


@pytest.mark.parametrize(
    "content",
    [
        '{"topic": "fractions"}',
        ['{"topic": ', '"fractions"}'],
        [
            {"type": "thinking", "thinking": "hmm"},
            {"type": "text", "text": '{"topic": "fractions"}'},
        ],
    ],
)
async def test_generate_json_accepts_string_and_multipart_content(content):
    client = LLMClient(LLMSettings(provider="gemini", gemini_api_key="test"))
    client._model = _FakeModel(content)
    reply = await client.generate_json("sys", "user", model_class=_Reply)
    assert reply.topic == "fractions"


@pytest.mark.parametrize("name", ["GEMINI_API_KEY", "LLM_GEMINI_API_KEY"])
def test_gemini_key_env_names(monkeypatch, name):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("LLM_GEMINI_API_KEY", raising=False)
    monkeypatch.setenv(name, "test-key")
    assert LLMSettings(_env_file=None).gemini_api_key == "test-key"
