"""
Chat with the shopping assistant (the LangGraph agent in app/agent/graph.py).

Each turn: load this conversation's history from Postgres -> run the graph ->
save the user message and the final answer.
"""
import json
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from langchain_core.messages import (
    AIMessage, BaseMessage, HumanMessage, ToolMessage, messages_from_dict, messages_to_dict,
)
from langgraph.errors import GraphRecursionError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import guard
from app.agent.graph import build_graph
from app.core import metrics
from app.core.config import settings
from app.core.database import async_session, get_db
from app.core.dependencies import get_current_user
from app.core.redis_service import RedisService
from app.core.security import TokenData
from app.models.conversation import Conversation, Message
from app.schemas.chat import ChatRequest, ChatResponse, ConversationOut, MessageOut, ToolCall

router = APIRouter(prefix="/chat", tags=["Assistant"])
logger = logging.getLogger("app.chat")

FALLBACK_ANSWER = "Sorry, I couldn't work that out. Could you rephrase or be more specific?"


@lru_cache
def get_agent():
    """Dependency: the compiled graph (built once). Tests override this with a fake LLM."""
    return build_graph()


async def _own_conversation(db: AsyncSession, conversation_id: uuid.UUID, user_id: str) -> Conversation:
    conv = await db.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == uuid.UUID(user_id))
    )
    if not conv:  # 404 (not 403) so ids of other users' chats aren't confirmed to exist
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conv


TOOL_RESULT_MAX_CHARS = 3000  # cap what we store/replay per tool result so history can't flood the context window


def _history_messages(m: Message) -> list[BaseMessage]:
    """One stored message -> the LangChain messages to replay. Assistant turns that used tools
    are replayed in full (tool calls + results + answer) so follow-ups can refer to them."""
    if m.role == "user":
        return [HumanMessage(m.content)]
    if m.tool_trace:
        try:
            return messages_from_dict(m.tool_trace)
        except Exception:  # corrupt/old format: fall back to the plain answer
            logger.warning("bad tool_trace message=%s, using plain answer", m.id)
    return [AIMessage(m.content)]


async def _history(db: AsyncSession, conversation_id: uuid.UUID) -> list[BaseMessage]:
    rows = (await db.scalars(
        select(Message).where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc(), Message.id.desc()).limit(settings.CHAT_HISTORY_LIMIT)
    )).all()
    return [msg for m in reversed(rows) for msg in _history_messages(m)]


def _serialize_trace(new_messages: list[BaseMessage]) -> list[dict] | None:
    """Agent turn -> JSON for the tool_trace column (None when no tools were used)."""
    if not any(isinstance(m, ToolMessage) for m in new_messages):
        return None
    trimmed = []
    for m in new_messages:
        if isinstance(m, ToolMessage) and isinstance(m.content, str) and len(m.content) > TOOL_RESULT_MAX_CHARS:
            m = m.model_copy(update={"content": m.content[:TOOL_RESULT_MAX_CHARS] + " …[truncated]"})
        trimmed.append(m)
    return json.loads(json.dumps(messages_to_dict(trimmed), default=str))


async def _begin_turn(body: ChatRequest, db: AsyncSession, user: TokenData) -> tuple[Conversation, list[BaseMessage]]:
    """Rate-limit, load (or create) the conversation and its history. Raises HTTP errors, so it must
    run before any streaming starts."""
    # Each chat costs LLM time, so cap requests per user (checked before any DB/LLM work).
    if not await RedisService.check_rate_limit(
        f"chat:{user.user_id}", settings.CHAT_RATE_LIMIT, settings.CHAT_RATE_WINDOW_SECONDS
    ):
        logger.warning("chat blocked reason=rate_limited user=%s", user.user_id)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many messages. Please wait a moment and try again.",
            headers={"Retry-After": str(settings.CHAT_RATE_WINDOW_SECONDS)},
        )
    if guard.looks_like_injection(body.message):
        # Not blocked (false positives would annoy real shoppers): the tools' own safeguards are the defence.
        logger.warning("chat suspicious_input user=%s conversation=%s", user.user_id, body.conversation_id or "-")
        metrics.SUSPICIOUS_MESSAGES.inc()
    if body.conversation_id:
        conv = await _own_conversation(db, body.conversation_id, user.user_id)
        history = await _history(db, conv.id)
    else:
        conv = Conversation(user_id=uuid.UUID(user.user_id), title=body.message[:60])
        db.add(conv)
        history = []
    # Commit now: the LLM call can take many seconds and must not hold a pooled DB connection.
    await db.commit()
    return conv, history


def _agent_config(user_id: str, conversation_id: uuid.UUID) -> dict:
    return {
        # user_id: whose data the tools may touch (from the JWT, never from the LLM).
        # turn_id: unique per chat request, so place/cancel can tell "same turn" from "customer replied".
        "configurable": {"user_id": user_id, "turn_id": uuid.uuid4().hex},
        "recursion_limit": settings.AGENT_MAX_STEPS,
        "run_name": "shop_assistant",
        "metadata": {"conversation_id": str(conversation_id)},  # shows up on LangSmith traces
    }


async def _save_turn(
    db: AsyncSession, conv: Conversation, question: str, asked_at: datetime,
    new_messages: list[BaseMessage], answer: str,
) -> tuple[str, list[ToolCall]]:
    """Persist the user message and the assistant answer. Returns (clean answer, tools used)."""
    tools_used = [
        ToolCall(name=c["name"], args=c["args"])
        for m in new_messages if isinstance(m, AIMessage) for c in m.tool_calls
    ]
    answer = (answer if isinstance(answer, str) else str(answer)).strip() or FALLBACK_ANSWER
    # Explicit timestamps: the DB default now() is per-transaction, so both rows would tie
    answered_at = max(datetime.now(timezone.utc), asked_at + timedelta(microseconds=1))
    db.add(Message(conversation_id=conv.id, role="user", content=question, created_at=asked_at))
    db.add(Message(
        conversation_id=conv.id, role="assistant", content=answer, created_at=answered_at,
        tool_calls=[t.model_dump() for t in tools_used] or None,
        tool_trace=_serialize_trace(new_messages),
    ))
    await db.commit()
    for t in tools_used:
        metrics.TOOL_CALLS.labels(t.name).inc()
    logger.info("chat answered conversation=%s tools=%s", conv.id, ",".join(t.name for t in tools_used) or "-")
    return answer, tools_used


@router.post("", response_model=ChatResponse)
async def chat(
    body: ChatRequest,
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(get_current_user),
    agent=Depends(get_agent),
):
    conv, history = await _begin_turn(body, db, current_user)
    asked_at = datetime.now(timezone.utc)
    config = _agent_config(current_user.user_id, conv.id)
    started = time.perf_counter()
    try:
        result = await agent.ainvoke({"messages": [*history, HumanMessage(body.message)]}, config)
        new_messages = result["messages"][len(history) + 1:]
        answer = new_messages[-1].content if new_messages else ""
        metrics.CHAT_REQUESTS.labels("answered").inc()
    except GraphRecursionError:
        logger.warning("agent hit step limit conversation=%s", conv.id)
        new_messages, answer = [], FALLBACK_ANSWER
        metrics.CHAT_REQUESTS.labels("step_limit").inc()
    except Exception:
        logger.exception("agent failed conversation=%s", conv.id)
        metrics.CHAT_REQUESTS.labels("llm_unavailable").inc()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The assistant is unavailable right now. Please try again shortly.",
        )
    metrics.CHAT_DURATION.observe(time.perf_counter() - started)
    answer, tools_used = await _save_turn(db, conv, body.message, asked_at, new_messages, answer)
    return ChatResponse(conversation_id=conv.id, answer=answer, tools_used=tools_used)


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.post("/stream")
async def chat_stream(
    body: ChatRequest,
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(get_current_user),
    agent=Depends(get_agent),
):
    """Same as POST /chat, but answers as Server-Sent Events so the UI can show text as it is written.

    Events: `meta` {conversation_id} -> `token` {text} (many) -> `done` {conversation_id, answer, tools_used}
    or `error` {detail}. Errors before the stream starts (401, 404, 429) are normal HTTP errors.
    """
    conv, history = await _begin_turn(body, db, current_user)
    asked_at = datetime.now(timezone.utc)
    config = _agent_config(current_user.user_id, conv.id)
    user_id = current_user.user_id

    async def events():
        yield _sse("meta", {"conversation_id": str(conv.id)})
        started = time.perf_counter()
        final_state = None
        try:
            async for mode, data in agent.astream(
                {"messages": [*history, HumanMessage(body.message)]}, config, stream_mode=["messages", "values"]
            ):
                if mode == "values":
                    final_state = data
                    continue
                chunk, meta = data
                # Only the agent node's plain text: skip tool-call fragments and tool output
                if (meta.get("langgraph_node") == "agent" and isinstance(chunk.content, str)
                        and chunk.content and not getattr(chunk, "tool_call_chunks", None)):
                    yield _sse("token", {"text": chunk.content})
            new_messages = final_state["messages"][len(history) + 1:] if final_state else []
            answer = new_messages[-1].content if new_messages else ""
            metrics.CHAT_REQUESTS.labels("answered").inc()
            metrics.CHAT_DURATION.observe(time.perf_counter() - started)
        except GraphRecursionError:
            logger.warning("agent hit step limit conversation=%s", conv.id)
            new_messages, answer = [], FALLBACK_ANSWER
            metrics.CHAT_REQUESTS.labels("step_limit").inc()
        except Exception:
            logger.exception("agent failed conversation=%s user=%s", conv.id, user_id)
            metrics.CHAT_REQUESTS.labels("llm_unavailable").inc()
            yield _sse("error", {"detail": "The assistant is unavailable right now. Please try again shortly."})
            return
        # Own session: the request-scoped one may already be closed once the response is streaming
        async with async_session() as save_db:
            answer, tools_used = await _save_turn(save_db, conv, body.message, asked_at, new_messages, answer)
        yield _sse("done", {
            "conversation_id": str(conv.id), "answer": answer,
            "tools_used": [t.model_dump() for t in tools_used],
        })

    return StreamingResponse(
        events(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},  # no proxy buffering (nginx/ingress)
    )


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(get_current_user),
):
    rows = await db.scalars(
        select(Conversation).where(Conversation.user_id == uuid.UUID(current_user.user_id))
        .order_by(Conversation.created_at.desc()).limit(50)
    )
    return rows.all()


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
async def conversation_messages(
    conversation_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: TokenData = Depends(get_current_user),
):
    await _own_conversation(db, conversation_id, current_user.user_id)
    rows = await db.scalars(
        select(Message).where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at, Message.id)
    )
    return rows.all()
