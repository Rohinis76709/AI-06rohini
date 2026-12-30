"""EduAgent — Streamlit dashboard.

Sections
--------
* **Chat** — talk to the AI tutor (optionally produce a follow-up practice quiz).
* **Documents** — upload PDF/TXT/MD notes that lessons can draw on (RAG).
* **Quiz** — answer the latest generated quiz and get a graded evaluation.
* **Progress** — score history, weak concepts, memory and recommendations.

Run with ``python -m streamlit run frontend/app.py`` from the project root.
On Streamlit Community Cloud, use ``frontend/app.py`` as the main file and set
``FRONTEND_API_BASE_URL`` in the app's secrets to a backend it can reach.
"""

from __future__ import annotations

import logging
import re
import sys
import time
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
import plotly.express as px
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

# A bare ``streamlit run`` (as on Streamlit Cloud) puts only this file's folder
# on the import path, so add the project root, or its EduAgent subfolder when
# the project is nested inside the repository.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
for _path in (PROJECT_ROOT / "EduAgent", PROJECT_ROOT):
    # Streamlit re-runs this file on every interaction; add each folder once.
    if _path.is_dir() and str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from config.settings import get_settings  # noqa: E402
from frontend.api_client import EduAgentClient, EduAgentClientError  # noqa: E402
from frontend.styles import CSS  # noqa: E402

logger = logging.getLogger(__name__)

GRAPHITE = "#18181B"
HEALTH_TIMEOUT_SECONDS = 4.0
# Hosted backends on free plans sleep when idle and take a while to wake.
REMOTE_HEALTH_TIMEOUT_SECONDS = 20.0
REMOTE_WAKE_SECONDS = 120.0
# Streamlit Community Cloud checks repositories out under this folder.
ON_STREAMLIT_CLOUD = PROJECT_ROOT.as_posix().startswith("/mount/src")
SECTIONS = {
    "Chat": "Ask questions, get lessons",
    "Documents": "Add notes for the tutor to use",
    "Quiz": "Practise and get graded",
    "Progress": "Scores and next steps",
}
EXAMPLE_PROMPTS = (
    "Teach me about fractions",
    "Explain photosynthesis with an analogy",
    "How do I solve a linear equation?",
)

# --------------------------------------------------------------------------- #
# Session state + client
# --------------------------------------------------------------------------- #


def _api_url_from_secrets() -> str:
    """Find ``FRONTEND_API_BASE_URL`` in Streamlit's secrets, if there are any.

    Streamlit only turns top-level secrets into environment variables, so one
    saved under a ``[section]`` would otherwise be ignored without a word.
    """
    try:
        secrets = st.secrets.to_dict()
    except StreamlitSecretNotFoundError:
        return ""
    sections = [secrets, *(value for value in secrets.values() if isinstance(value, dict))]
    for section in sections:
        if url := str(section.get("FRONTEND_API_BASE_URL") or "").strip():
            return url
    return ""


def _api_base_url() -> str:
    # On Windows "localhost" tries IPv6 first, which adds about two seconds to
    # every new connection because the API listens on IPv4 only.
    url = _api_url_from_secrets() or get_settings().frontend.api_base_url
    return url.replace("//localhost", "//127.0.0.1")


def _is_local_api() -> bool:
    return "//127.0.0.1" in _api_base_url()


def get_client() -> EduAgentClient:
    if "client" not in st.session_state:
        st.session_state.client = EduAgentClient(base_url=_api_base_url())
    return st.session_state.client


def student_id() -> str:
    return st.session_state.get("student_id", "").strip() or "student-1"


def set_quiz_in_state(quiz: dict | None) -> None:
    if quiz:
        st.session_state["active_quiz"] = quiz
        st.session_state["active_quiz_id"] = quiz.get("id")


def init_state() -> None:
    st.session_state.setdefault("student_id", "student-1")
    st.session_state.setdefault("section", "Chat")
    st.session_state.setdefault("chat_history", [])
    st.session_state.setdefault("pending", None)
    st.session_state.setdefault("active_quiz", None)
    st.session_state.setdefault("active_quiz_id", None)
    st.session_state.setdefault("last_evaluation", None)
    st.session_state.setdefault("upload_results", [])
    # Streamlit drops a widget's value while it is off screen; re-assigning it
    # keeps the quiz toggle set when the user visits another section.
    st.session_state["with_quiz"] = st.session_state.get("with_quiz", False)


def close_quiz() -> None:
    st.session_state["active_quiz"] = None
    st.session_state["active_quiz_id"] = None
    st.session_state["last_evaluation"] = None


def reset_session() -> None:
    """Clear this browser session. Progress saved by the API is untouched."""
    st.session_state["chat_history"] = []
    st.session_state["pending"] = None
    st.session_state["upload_results"] = []
    close_quiz()


def new_chat() -> None:
    reset_session()
    st.session_state["section"] = "Chat"


def open_quiz(quiz: dict) -> None:
    if st.session_state.get("active_quiz_id") != quiz.get("id"):
        st.session_state["last_evaluation"] = None
    set_quiz_in_state(quiz)
    st.session_state["section"] = "Quiz"


def queue_message(message: str, with_quiz: bool) -> None:
    """Show the user's message now; the reply is fetched on the next run."""
    st.session_state["chat_history"].append(
        {"role": "user", "content": message, "time": _now()}
    )
    st.session_state["pending"] = {"message": message, "with_quiz": with_quiz}


def retry_message(entry: dict) -> None:
    st.session_state["chat_history"].remove(entry)
    st.session_state["pending"] = {
        "message": entry["message"],
        "with_quiz": entry["with_quiz"],
    }


def _now() -> str:
    return datetime.now().strftime("%H:%M")


# --------------------------------------------------------------------------- #
# Backend status + friendly errors
# --------------------------------------------------------------------------- #


def check_backend() -> dict | None:
    """Return the health payload, or ``None`` when the API is offline."""
    if "health_client" not in st.session_state:
        timeout = HEALTH_TIMEOUT_SECONDS if _is_local_api() else REMOTE_HEALTH_TIMEOUT_SECONDS
        st.session_state.health_client = EduAgentClient(base_url=_api_base_url(), timeout=timeout)

    health = _probe_backend()
    if health is not None or _is_local_api() or st.session_state.get("wake_tried"):
        return health
    # First contact with a hosted backend: give it time to wake, once.
    st.session_state["wake_tried"] = True
    deadline = time.monotonic() + REMOTE_WAKE_SECONDS
    with st.spinner("Waking up the tutor. This can take a minute or two."):
        while health is None and time.monotonic() < deadline:
            time.sleep(3)
            health = _probe_backend()
    return health


def _probe_backend() -> dict | None:
    try:
        health = st.session_state.health_client.health()
    except EduAgentClientError:
        return None
    # A host may answer with its own loading page while the backend starts.
    return health if health.get("status") == "ok" else None


def mode_label(health: dict | None) -> str:
    if health and health.get("demo_mode"):
        return "Demo mode"
    provider = get_settings().llm.provider.strip().lower()
    return {"gemini": "Gemini", "openai": "OpenAI", "demo": "Demo mode"}.get(
        provider, provider or "Unknown"
    )


def model_name(health: dict | None) -> str:
    if mode_label(health) == "Demo mode":
        return "Offline demo tutor"
    llm = get_settings().llm
    return llm.openai_model if mode_label(health) == "OpenAI" else llm.gemini_model


def offline_guidance() -> str:
    if not _is_local_api():
        return "It may still be waking up, which can take a minute or two."
    if ON_STREAMLIT_CLOUD:
        return (
            "`FRONTEND_API_BASE_URL` isn't set in this app's secrets. Add it with the "
            "backend's public address, save, and reboot the app."
        )
    return (
        "Start it with `python main.py` from the project folder. The first start can "
        "take a few minutes."
    )


def friendly_error(exc: Exception, *, with_quiz: bool = False) -> tuple[str, str]:
    """Translate a client error into a ``(title, guidance)`` pair."""
    text = str(exc)
    lowered = text.lower()
    if isinstance(exc.__cause__, httpx.TimeoutException) or "timed out" in lowered:
        guidance = "The model or your connection is slow right now. Try again in a moment."
        if with_quiz:
            guidance = (
                "Lessons with a practice quiz take longer to write. Try again, or "
                "turn off the practice quiz and ask for one afterwards."
            )
        return "The tutor took too long to reply", guidance
    if isinstance(exc.__cause__, httpx.HTTPError):
        return (
            "Can't reach the backend",
            f"{offline_guidance()} Then try again.",
        )
    status = re.match(r"API error (\d+)", text)
    if status and status.group(1) == "401":
        return "Your access has expired", "Reload the page and enter the password again."
    if "api_key" in lowered or "api key" in lowered:
        return (
            "The AI provider rejected the API key",
            "Check `GEMINI_API_KEY` in your `.env` file, then restart the backend.",
        )
    if "429" in text or "quota" in lowered or "resource_exhausted" in lowered:
        return (
            "The AI provider's usage limit was reached",
            "Wait a minute and try again, or check the quota on your API key.",
        )
    if status and status.group(1) == "404":
        return "Not found", "Check the ID and try again."
    if status and status.group(1) == "422":
        return "That request wasn't accepted", "Shorten or rephrase it and try again."
    return "The tutor couldn't finish that request", "Try again in a moment."


def show_error(exc: Exception, *, with_quiz: bool = False) -> None:
    title, guidance = friendly_error(exc, with_quiz=with_quiz)
    _error_banner(title, guidance, str(exc))


def _error_banner(title: str, guidance: str, detail: str) -> None:
    st.error(f"**{title}**  \n{guidance}")
    with st.expander("Technical details"):
        st.code(detail, language=None, wrap_lines=True)


# --------------------------------------------------------------------------- #
# Section: Chat
# --------------------------------------------------------------------------- #


def render_chat(online: bool) -> None:
    title, toggle = st.columns([3, 2], vertical_alignment="center")
    title.header("Chat", anchor=False)
    with_quiz = toggle.toggle(
        "Practice quiz (+quiz)",
        key="with_quiz",
        help="Adds an 8-question quiz to the lesson. Replies can take a minute or more.",
    )

    history = st.session_state["chat_history"]
    # A fixed slot, so the welcome card is removed as soon as a message is sent.
    welcome = st.empty()
    if not history:
        with welcome:
            _render_empty_chat(online, with_quiz)
    for index, entry in enumerate(history):
        if entry["role"] == "user":
            _render_user_card(index, entry)
        elif entry["role"] == "error":
            _error_banner(entry["title"], entry["guidance"], entry["detail"])
            if index == len(history) - 1:
                st.button(
                    "Try again",
                    key=f"retry_{index}",
                    on_click=retry_message,
                    args=(entry,),
                    disabled=not online,
                )
        else:
            _render_tutor_card(index, entry)

    if pending := st.session_state["pending"]:
        st.session_state["pending"] = None
        _send_chat_message(pending["message"], pending["with_quiz"])
        st.rerun()


def render_chat_input(online: bool) -> None:
    """Message box below the conversation.

    Called inside the workspace column on purpose: a page-level ``chat_input``
    makes Streamlit jump to the bottom, past the start of a long lesson.
    """
    message = st.chat_input(
        "Ask the tutor anything" if online else "The backend is offline",
        disabled=not online,
        max_chars=8000,
    )
    if message and message.strip():
        queue_message(message.strip(), st.session_state.get("with_quiz", False))
        st.rerun()


def _render_empty_chat(online: bool, with_quiz: bool) -> None:
    with st.container(key="card_welcome"):
        st.subheader("What would you like to learn?", anchor=False)
        st.caption(
            "Ask for a lesson on any topic. To use notes you've added under "
            "Documents, start with “According to my notes”."
        )
        for prompt in EXAMPLE_PROMPTS:
            st.button(
                prompt,
                key=f"example_{prompt}",
                on_click=queue_message,
                args=(prompt, with_quiz),
                disabled=not online,
            )


def _render_user_card(index: int, entry: dict) -> None:
    with st.container(key=f"turn_user_{index}"):
        st.html(
            f'<div class="ea-meta"><b>You</b><span>{entry["time"]}</span></div>'
            f'<div class="ea-usertext">{escape(entry["content"])}</div>'
        )


def _render_tutor_card(index: int, entry: dict) -> None:
    raw = entry["raw"]
    with st.container(key=f"turn_tutor_{index}"):
        st.html(
            '<div class="ea-meta"><b>EduAgent</b>'
            f'<span>{entry["time"]} · {entry["elapsed"]:.0f}s</span></div>'
        )
        st.markdown(entry["content"])

        if recommendation := raw.get("recommendations"):
            st.html(
                '<div class="ea-next"><b>Up next: '
                f'{escape(str(recommendation.get("next_topic", "")))}</b>'
                f'<p>{escape(str(recommendation.get("rationale", "")))}</p></div>'
            )

        if sources := raw.get("rag_sources"):
            chips = "".join(f'<span class="ea-chip">{escape(str(s))}</span>' for s in sources)
            st.html(f'<div class="ea-chips">Sources {chips}</div>')
        else:
            st.html('<div class="ea-chips">No uploaded notes were used for this reply</div>')

        if quiz := raw.get("quiz"):
            st.button(
                f"Open practice quiz ({len(quiz.get('questions') or [])} questions)",
                key=f"open_quiz_{index}",
                type="primary",
                on_click=open_quiz,
                args=(quiz,),
            )

        with st.expander("Debug / Raw response"):
            st.caption("Full API response. Includes quiz answers.")
            st.json(raw, expanded=1)


def _send_chat_message(message: str, with_quiz: bool) -> None:
    label = (
        "Writing your lesson and quiz. This can take a minute or more."
        if with_quiz
        else "Writing your lesson. This usually takes under a minute."
    )
    started = time.monotonic()
    history = st.session_state["chat_history"]
    try:
        with st.spinner(label, show_time=True):
            result = get_client().chat(student_id(), message, with_quiz=with_quiz)
    except EduAgentClientError as exc:
        logger.warning("Chat request failed: %s", exc)
        title, guidance = friendly_error(exc, with_quiz=with_quiz)
        history.append(
            {
                "role": "error",
                "title": title,
                "guidance": guidance,
                "detail": str(exc),
                "message": message,
                "with_quiz": with_quiz,
            }
        )
        return

    history.append(
        {
            "role": "assistant",
            "content": _reply_text(result),
            "time": _now(),
            "elapsed": time.monotonic() - started,
            "raw": result,
        }
    )
    if quiz := result.get("quiz"):
        st.session_state["last_evaluation"] = None
        set_quiz_in_state(quiz)


def _reply_text(result: dict) -> str:
    """Join the graph's replies, minus parts the card shows in its own way."""
    shown_elsewhere = {
        node
        for node, field in (("quiz", "quiz"), ("recommendation", "recommendations"))
        if result.get(field)
    }
    parts = [
        msg["content"]
        for msg in result.get("messages") or []
        if msg.get("role") == "assistant"
        and msg.get("content")
        and msg.get("node") not in shown_elsewhere
    ]
    if parts:
        return "\n\n".join(parts)
    if result.get("quiz"):
        return "Your practice quiz is ready."
    return "The tutor had nothing to add. Try rephrasing your question."


# --------------------------------------------------------------------------- #
# Section: Quiz
# --------------------------------------------------------------------------- #


def render_quiz() -> None:
    quiz = st.session_state.get("active_quiz")
    if quiz is None:
        _render_quiz_loader()
        return

    title, action = st.columns([4, 1], vertical_alignment="center")
    title.header(f"Quiz: {quiz.get('topic')}", anchor=False)
    action.button("Close quiz", on_click=close_quiz)

    questions: list[dict] = quiz.get("questions") or []
    st.caption(f"{len(questions)} questions, {quiz.get('difficulty')} level")

    if result := st.session_state.get("last_evaluation"):
        _render_evaluation(result)

    answers: dict[str, Any] = {}
    with st.form("quiz_answers"):
        for idx, question in enumerate(questions, start=1):
            answers[question["id"]] = _render_question(idx, question)
        submitted = st.form_submit_button("Submit answers", type="primary")

    if submitted:
        _submit_quiz(quiz, answers)


def _render_quiz_loader() -> None:
    st.header("Quiz", anchor=False)
    st.info(
        "No quiz open. In Chat, turn on **Practice quiz** and ask about "
        "a topic, or open an earlier quiz by its ID."
    )
    with st.form("load_quiz"):
        quiz_id = st.text_input("Quiz ID", placeholder="quiz_...")
        submitted = st.form_submit_button("Open quiz")
    if submitted and quiz_id.strip():
        try:
            quiz = get_client().get_quiz(quiz_id.strip())
        except EduAgentClientError as exc:
            show_error(exc)
            return
        set_quiz_in_state(quiz)
        st.rerun()


def _render_question(idx: int, question: dict) -> str:
    st.markdown(f"**{idx}.** {question.get('question')}")
    key = f"quiz_q_{question['id']}"
    qtype = question.get("type")
    if qtype == "mcq":
        answer = st.radio(
            f"Answer to question {idx}",
            question.get("options") or [],
            index=None,
            key=key,
            label_visibility="collapsed",
        )
    elif qtype == "numerical":
        answer = st.text_input("Enter a number", key=key)
    else:
        answer = st.text_area("Answer in your own words", key=key, height=100)
    return answer or ""


def _submit_quiz(quiz: dict, answers: dict[str, Any]) -> None:
    unanswered = [str(i) for i, a in enumerate(answers.values(), start=1) if not a.strip()]
    if unanswered:
        st.warning(f"Answer every question before submitting. Missing: {', '.join(unanswered)}.")
        return
    payload = [{"question_id": qid, "answer": ans} for qid, ans in answers.items()]
    try:
        with st.spinner("Grading your answers", show_time=True):
            result = get_client().submit_quiz(student_id(), quiz.get("id"), payload)
    except EduAgentClientError as exc:
        show_error(exc)
        return
    st.session_state["last_evaluation"] = result
    st.session_state["scroll_to_top"] = True
    st.rerun()


def _render_evaluation(result: dict) -> None:
    evaluation = result.get("evaluation") or {}
    if not evaluation:
        st.warning("The quiz couldn't be graded. Submit your answers again.")
        return
    percent = evaluation.get("percent", 0)
    with st.container(key="card_result"):
        st.subheader(f"Result: {percent:.0f}%", anchor=False)
        st.progress(min(percent / 100.0, 1.0))
        st.caption(
            f"{evaluation.get('score')} of {evaluation.get('max_score')} points. "
            "Saved to Progress."
        )
        st.write(evaluation.get("feedback", ""))
        if weak := evaluation.get("weak_concepts"):
            st.markdown("**Worth reviewing:** " + ", ".join(weak))
        if evaluation.get("next_lesson"):
            st.markdown(f"**Next lesson:** {evaluation.get('next_lesson')}")
        if rec := result.get("recommendations"):
            st.markdown(f"**Up next:** {rec.get('next_topic')}")
            st.write(rec.get("rationale", ""))
            for item in rec.get("daily_plan") or []:
                st.markdown(f"- {item}")


# --------------------------------------------------------------------------- #
# Section: Progress
# --------------------------------------------------------------------------- #


def render_dashboard() -> None:
    st.header("Progress", anchor=False)
    try:
        data = get_client().get_dashboard(student_id())
    except EduAgentClientError as exc:
        show_error(exc)
        return

    cols = st.columns(4)
    cols[0].metric("Name", data.get("name", "Learner"))
    cols[1].metric("Level", str(data.get("level", "—")).capitalize())
    cols[2].metric("Quizzes taken", data.get("total_attempts", 0))
    cols[3].metric("Documents", data.get("total_documents", 0))

    with st.container(key="card_history"):
        st.subheader("Score history", anchor=False)
        if history := data.get("attempt_history"):
            fig = px.line(
                pd.DataFrame(history),
                x="created_at",
                y="percent",
                markers=True,
                labels={"created_at": "", "percent": "Score (%)"},
                color_discrete_sequence=[GRAPHITE],
            )
            fig.update_yaxes(range=[0, 105])
            fig.update_layout(
                height=280,
                margin={"l": 0, "r": 0, "t": 10, "b": 0},
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
            )
            st.plotly_chart(fig)
        else:
            st.caption("Take a quiz to start the chart.")

    left, right = st.columns(2)
    with left, st.container(key="card_review"):
        st.subheader("Worth reviewing", anchor=False)
        _bullets(data.get("weak_concepts"), "Nothing flagged yet.")
    with right, st.container(key="card_topics"):
        st.subheader("Topics covered", anchor=False)
        _bullets(data.get("topics_learned"), "No topics yet.")

    if rec := data.get("latest_recommendation"):
        with st.container(key="card_next"):
            st.subheader("Up next", anchor=False)
            st.markdown(f"**{rec.get('next_topic')}**  \n{rec.get('rationale', '')}")

    if memory := data.get("recent_memory_facts"):
        with st.expander("What the tutor remembers"):
            _bullets([fact.get("content") for fact in memory[-5:]], "")


def _bullets(items: list | None, empty: str) -> None:
    if items:
        st.markdown("\n".join(f"- {item}" for item in items))
    else:
        st.caption(empty)


# --------------------------------------------------------------------------- #
# Section: Documents
# --------------------------------------------------------------------------- #


def render_documents() -> None:
    st.header("Documents", anchor=False)
    st.caption("Add lecture notes, then ask about them in Chat, starting with "
        "“According to my notes”. The reply names its sources.")

    # A form uploads once per click; a bare uploader would re-send its files on
    # every rerun of the page.
    with st.form("upload_form", clear_on_submit=True):
        uploaded = st.file_uploader(
            "PDF, TXT or Markdown files", type=["pdf", "txt", "md"], accept_multiple_files=True
        )
        submitted = st.form_submit_button("Add to notes", type="primary")
    if submitted and uploaded:
        st.session_state["upload_results"] = [_upload(file) for file in uploaded]
        st.rerun()
    if submitted:
        st.warning("Choose at least one file first.")

    for ok, message in st.session_state["upload_results"]:
        (st.success if ok else st.error)(message)

    try:
        documents = get_client().list_documents(student_id())
    except EduAgentClientError as exc:
        show_error(exc)
        return

    st.subheader("Your notes", anchor=False)
    if not documents:
        st.caption("No documents yet.")
    for doc in documents:
        with st.container(key=f"card_doc_{doc.get('doc_id')}"):
            name, status, action = st.columns([4, 2, 1], vertical_alignment="center")
            name.text(doc.get("filename"))
            status.caption(
                f"{str(doc.get('status')).capitalize()}, {_passages(doc.get('chunk_count'))}"
            )
            if action.button("Delete", key=f"del_{doc.get('doc_id')}"):
                _delete_document(doc)


def _passages(count: int | None) -> str:
    return f"{count or 0} passage" + ("" if count == 1 else "s")


def _upload(file: Any) -> tuple[bool, str]:
    try:
        with st.spinner(f"Reading {file.name}"):
            result = get_client().upload_document(student_id(), file.name, file.getvalue())
    except EduAgentClientError as exc:
        logger.warning("Upload failed: %s", exc)
        title, guidance = friendly_error(exc)
        return False, f"{file.name}: {title}. {guidance}"
    if result.get("status") == "ingested":
        return True, f"{file.name} added ({_passages(result.get('chunk_count'))})."
    return False, f"{file.name} couldn't be read: {result.get('error', 'unknown error')}"


def _delete_document(doc: dict) -> None:
    try:
        get_client().delete_document(doc.get("doc_id"))
    except EduAgentClientError as exc:
        show_error(exc)
        return
    st.session_state["upload_results"] = []
    st.rerun()


# --------------------------------------------------------------------------- #
# Page frame
# --------------------------------------------------------------------------- #


def _status_text(health: dict | None) -> tuple[str, str]:
    return ("Offline", "ea-offline") if health is None else ("Online", "ea-online")


def render_header(health: dict | None) -> None:
    with st.container(key="topbar"):
        brand, action = st.columns([5, 1], vertical_alignment="center")
        port = st.get_option("server.port")
        state, css = _status_text(health)
        with brand:
            st.html(
                '<div class="ea-brand"><h1>EduAgent</h1>'
                f'<span class="ea-pill ea-status {css}">{state}</span>'
                f'<span class="ea-pill ea-mode">{escape(mode_label(health))} · port {port}</span>'
                "</div>"
            )
        action.button(
            "New chat",
            key="new_chat",
            on_click=new_chat,
            help="Clears this conversation and any open quiz. Saved progress is kept.",
        )


def render_sidebar() -> str:
    with st.sidebar:
        section = st.radio(
            "Go to", list(SECTIONS), captions=list(SECTIONS.values()), key="section"
        )
        st.divider()
        st.text_input(
            "Student ID",
            key="student_id",
            on_change=reset_session,
            help="Each ID has its own progress. Changing it starts a new chat.",
        )
    return section


def render_panel(health: dict | None) -> None:
    history = st.session_state["chat_history"]
    replies = [e["raw"] for e in history if e["role"] == "assistant"]
    last = replies[-1] if replies else {}
    quiz = st.session_state.get("active_quiz") or {}

    state, css = _status_text(health)
    status_rows = [
        ("Backend", f'<span class="ea-status {css}">{state}</span>'),
        ("Model", escape(model_name(health))),
    ]
    session_rows = [
        ("Student", escape(student_id())),
        ("Questions asked", str(sum(e["role"] == "user" for e in history))),
    ]
    context_rows = [
        ("Topic", escape(str(last.get("topic") or "None yet"))),
        ("Sources used", escape(", ".join(last.get("rag_sources") or []) or "None")),
        ("Open quiz", escape(str(quiz.get("topic") or "None"))),
    ]
    with st.container(key="panel"):
        for title, rows in (
            ("Status", status_rows),
            ("Session", session_rows),
            ("Context", context_rows),
        ):
            body = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in rows)
            st.html(f'<div class="ea-panel"><h4>{title}</h4><dl>{body}</dl></div>')
        st.button("Refresh status", help="Checks the backend again.")


def scroll_to_top_if_needed(section: str) -> None:
    """Start at the top after changing section or grading a quiz.

    Streamlit otherwise keeps the old scroll position, part-way down the page.
    """
    changed = st.session_state.get("shown_section", section) != section
    st.session_state["shown_section"] = section
    if st.session_state.pop("scroll_to_top", False) or changed:
        # The timestamp makes each script unique, so the browser runs it again.
        st.html(
            "<script>document.querySelector('[data-testid=\"stMain\"]')"
            f"?.scrollTo(0, 0); /* {time.time()} */</script>",
            unsafe_allow_javascript=True,
        )


def render_sign_in() -> None:
    """Ask for the backend's shared password and keep it for this session only."""
    with st.container(key="signin"), st.form("sign_in"):
        st.header("EduAgent", anchor=False)
        st.caption("Enter the access password to continue.")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Continue", type="primary")
        if not (submitted and password.strip()):
            return
        client = get_client()
        client.set_access_password(password)
        try:
            client.check_access()
        except EduAgentClientError as exc:
            if str(exc).startswith("API error 401"):
                st.error("That password isn't right. Try again.")
            else:
                show_error(exc)
            return
    st.session_state["signed_in"] = True
    st.rerun()


def render_offline_notice() -> None:
    st.error(
        f"**The backend is offline**  \n{offline_guidance()} "
        "Then select **Refresh status**."
    )


def render_page() -> None:
    init_state()
    st.html(CSS)
    health = check_backend()
    online = health is not None
    if online and health.get("auth_required") and not st.session_state.get("signed_in"):
        render_sign_in()
        return

    section = render_sidebar()
    render_header(health)
    with st.container(key="layout"):
        workspace, side = st.columns([7, 3], gap="large")
    # The panel goes first so it stays visible while a reply is being written.
    with side:
        render_panel(health)
    with workspace:
        if not online:
            render_offline_notice()
        if section == "Chat":
            render_chat(online)
            render_chat_input(online)
        elif online and section == "Documents":
            render_documents()
        elif online and section == "Quiz":
            render_quiz()
        elif online:
            render_dashboard()
    scroll_to_top_if_needed(section)


def main() -> None:
    st.set_page_config(
        page_title="EduAgent", layout="wide", initial_sidebar_state="expanded"
    )
    try:
        render_page()
    except Exception:
        logger.exception("Unhandled error while rendering the dashboard")
        st.error(
            "**Something went wrong on this page**  \n"
            "Reload to continue. Details are in the frontend's terminal window."
        )


if __name__ == "__main__":
    main()
