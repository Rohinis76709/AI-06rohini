"""UI tests for the Streamlit dashboard, using a fake API client."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from streamlit.testing.v1 import AppTest

import frontend.api_client as api
from config.settings import get_settings
from frontend.api_client import EduAgentClientError

QUIZ = {
    "id": "quiz_1",
    "topic": "fractions",
    "difficulty": "beginner",
    "questions": [
        {"id": "q1", "type": "mcq", "question": "Half?", "options": ["1/2", "1/3"]},
        {"id": "q2", "type": "numerical", "question": "2 + 2?"},
        {"id": "q3", "type": "subjective", "question": "Why?"},
    ],
}


class FakeClient:
    online = True
    chat_error: Exception | None = None
    calls: list[tuple] = []  # noqa: RUF012 - reset by the fixture

    def __init__(self, base_url=None, timeout=120.0) -> None:
        pass

    def health(self):
        if not self.online:
            raise EduAgentClientError("Cannot reach the EduAgent API")
        return {"status": "ok", "demo_mode": False}

    def chat(self, student_id, message, topic=None, with_quiz=False):
        self.calls.append(("chat", student_id, message, with_quiz))
        if self.chat_error:
            raise self.chat_error
        return {
            "topic": "fractions",
            "quiz": QUIZ if with_quiz else None,
            "rag_sources": ["notes <1>.pdf"],
            "recommendations": {"next_topic": "Decimals", "rationale": "Builds on this."},
            "messages": [
                {"role": "assistant", "content": "A lesson", "node": "teacher"},
                {"role": "assistant", "content": "QUIZ TEXT", "node": "quiz"},
            ],
        }

    def submit_quiz(self, student_id, quiz_id, answers):
        self.calls.append(("submit", quiz_id, answers))
        return {"evaluation": {"percent": 80.0, "score": 4, "max_score": 5, "feedback": "Good"}}

    def get_dashboard(self, student_id):
        return {
            "name": "Learner",
            "level": "beginner",
            "attempt_history": [{"created_at": "2026-01-01T00:00:00", "percent": 80.0}],
        }

    def list_documents(self, student_id):
        return [{"doc_id": "d1", "filename": "a.pdf", "status": "ready", "chunk_count": 3}]

    def delete_document(self, doc_id):
        self.calls.append(("delete", doc_id))
        return {}


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(FakeClient, "online", True)
    monkeypatch.setattr(FakeClient, "chat_error", None)
    monkeypatch.setattr(FakeClient, "calls", [])
    monkeypatch.setattr(api, "EduAgentClient", FakeClient)
    return AppTest.from_file("../frontend/app.py", default_timeout=30)


def _html(app) -> str:
    return " ".join(e.proto.body for e in app.get("html"))


def _button(app, label):
    return next(b for b in app.button if b.label.startswith(label))


def _assert_healthy(app) -> None:
    assert not app.exception
    assert not [e.value for e in app.error]


@pytest.mark.parametrize("section", ["Chat", "Documents", "Quiz", "Progress"])
def test_sections_render(app, section):
    app.run()
    app.sidebar.radio[0].set_value(section).run()
    _assert_healthy(app)
    assert "Online" in _html(app)


def test_chat_then_quiz_then_new_chat(app):
    app.run()
    app.toggle[0].set_value(True).run()
    app.chat_input[0].set_value("Teach <b>me</b>").run()
    _assert_healthy(app)
    assert FakeClient.calls == [("chat", "student-1", "Teach <b>me</b>", True)]
    html = _html(app)
    assert "Teach &lt;b&gt;me&lt;/b&gt;" in html
    assert "notes &lt;1&gt;.pdf" in html
    assert "QUIZ TEXT" not in " ".join(m.value for m in app.markdown)

    _button(app, "Open practice quiz").click().run()
    assert app.session_state["section"] == "Quiz"
    _button(app, "Submit answers").click().run()
    assert "Missing: 1, 2, 3" in app.warning[0].value

    app.main.radio[0].set_value("1/2")
    app.main.text_input[0].set_value("4")
    app.text_area[0].set_value("Because")
    _button(app, "Submit answers").click().run()
    _assert_healthy(app)
    assert FakeClient.calls[-1] == (
        "submit",
        "quiz_1",
        [
            {"question_id": "q1", "answer": "1/2"},
            {"question_id": "q2", "answer": "4"},
            {"question_id": "q3", "answer": "Because"},
        ],
    )
    assert any("80%" in s.value for s in app.subheader)

    _button(app, "New chat").click().run()
    assert app.session_state["chat_history"] == []
    assert app.session_state["active_quiz"] is None
    assert app.session_state["section"] == "Chat"


def test_timeout_shows_guidance_and_retry_resends_once(app, monkeypatch):
    error = EduAgentClientError("Cannot reach the EduAgent API: timed out")
    error.__cause__ = httpx.ReadTimeout("timed out")
    monkeypatch.setattr(FakeClient, "chat_error", error)
    app.run()
    app.toggle[0].set_value(True).run()
    app.chat_input[0].set_value("Hi").run()
    assert not app.exception
    assert "took too long" in app.error[0].value
    assert "quiz" in app.error[0].value

    monkeypatch.setattr(FakeClient, "chat_error", None)
    _button(app, "Try again").click().run()
    _assert_healthy(app)
    assert len(FakeClient.calls) == 2
    assert [e["role"] for e in app.session_state["chat_history"]] == ["user", "assistant"]


def test_offline_backend(app, monkeypatch):
    monkeypatch.setattr(FakeClient, "online", False)
    app.run()
    assert not app.exception
    assert "offline" in app.error[0].value
    assert "Offline" in _html(app)
    assert app.chat_input[0].disabled


def test_unexpected_error_shows_banner_not_traceback(app, monkeypatch):
    monkeypatch.setattr(FakeClient, "health", lambda self: 1 / 0)
    app.run()
    assert not app.exception
    assert "Something went wrong" in app.error[0].value


def test_delete_document(app):
    app.run()
    app.sidebar.radio[0].set_value("Documents").run()
    _button(app, "Delete").click().run()
    assert ("delete", "d1") in FakeClient.calls


def test_imports_without_project_root_on_path(tmp_path):
    """Streamlit Cloud runs the script from a path that lacks the project root."""
    app_file = Path(__file__).parents[1] / "frontend" / "app.py"
    code = "import runpy, sys; runpy.run_path(sys.argv[1], run_name='imported')"
    result = subprocess.run(
        [sys.executable, "-I", "-c", code, str(app_file)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_offline_guidance_on_streamlit_cloud(app, monkeypatch):
    monkeypatch.setattr(FakeClient, "online", False)
    real_as_posix = Path.as_posix
    monkeypatch.setattr(Path, "as_posix", lambda self: "/mount/src" + real_as_posix(self))
    app.run()
    assert not app.exception
    assert "FRONTEND_API_BASE_URL" in app.error[0].value
    assert "python main.py" not in app.error[0].value


def test_password_page_blocks_until_accepted(app, monkeypatch):
    monkeypatch.setattr(
        FakeClient, "health", lambda self: {"status": "ok", "auth_required": True}
    )
    monkeypatch.setattr(
        FakeClient,
        "set_access_password",
        lambda self, password: setattr(FakeClient, "password", password),
        raising=False,
    )

    def check_access(self):
        if FakeClient.password != "right":
            raise EduAgentClientError("API error 401 on GET /api/v1/auth/check")

    monkeypatch.setattr(FakeClient, "check_access", check_access, raising=False)
    monkeypatch.setattr(FakeClient, "password", "", raising=False)

    app.run()
    assert not app.chat_input
    assert not app.sidebar.radio

    app.text_input[0].set_value("wrong")
    _button(app, "Continue").click().run()
    assert "isn't right" in app.error[0].value
    assert not app.chat_input

    app.text_input[0].set_value("right")
    _button(app, "Continue").click().run()
    _assert_healthy(app)
    assert app.chat_input


def test_remote_backend_loading_page_is_not_online(app, monkeypatch):
    """A host's HTML loading page must not count as a healthy API."""
    answers = [{}, {}, {"status": "ok"}]
    monkeypatch.setenv("FRONTEND_API_BASE_URL", "https://api.example.test")
    monkeypatch.setattr(FakeClient, "health", lambda self: answers.pop(0))
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    get_settings.cache_clear()
    try:
        app.run()
    finally:
        get_settings.cache_clear()
    _assert_healthy(app)
    assert not answers
    assert "Online" in _html(app)


@pytest.mark.parametrize("section", [None, "general"])
def test_backend_address_from_streamlit_secrets(app, monkeypatch, section):
    seen = []
    monkeypatch.setattr(
        FakeClient, "__init__", lambda self, base_url=None, timeout=0: seen.append(base_url)
    )
    secret = {"FRONTEND_API_BASE_URL": "https://api.example.test"}
    for key, value in ({section: secret} if section else secret).items():
        app.secrets[key] = value
    app.run()
    _assert_healthy(app)
    assert set(seen) == {"https://api.example.test"}


def test_unreachable_hosted_backend_does_not_blame_the_setting(app, monkeypatch):
    monkeypatch.setattr(FakeClient, "online", False)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    ticks = iter(range(0, 100_000, 60))
    monkeypatch.setattr("time.monotonic", lambda: next(ticks))
    app.secrets["FRONTEND_API_BASE_URL"] = "https://api.example.test"
    app.run()
    assert "waking up" in app.error[0].value
    assert "FRONTEND_API_BASE_URL" not in app.error[0].value
