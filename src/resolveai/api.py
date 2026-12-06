from __future__ import annotations

from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

from .agent import ResolveAgent
from .domain import Store
from .persistence import Persistence
from .schemas import ConversationCreate, DecisionRequest, MessageRequest

persistence = Persistence()
persistence.create_schema()
store = Store.demo()
store.persistence = persistence
agent = ResolveAgent(store)
app = FastAPI(title="ResolveAI", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)
FastAPIInstrumentor.instrument_app(app)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/conversations", status_code=201)
def create_conversation(body: ConversationCreate) -> dict[str, str]:
    cid = str(uuid4())
    conversation = persistence.create_conversation(cid, body.user_id)
    store.conversations[cid] = conversation
    return {"id": cid, "user_id": body.user_id}


@app.post("/api/conversations/{conversation_id}/messages")
def send_message(conversation_id: str, body: MessageRequest,
                 x_user_id: str = Header(..., alias="X-User-ID")) -> dict:
    conversation = store.conversations.get(conversation_id) or persistence.get_conversation(conversation_id)
    if not conversation:
        raise HTTPException(404, "Conversation not found")
    if conversation["user_id"] != x_user_id:
        raise HTTPException(403, "Conversation does not belong to user")
    state = agent.start(conversation_id, x_user_id, body.message, body.idempotency_key)
    conversation["run_ids"].append(state.run_id)
    persistence.append_run(conversation_id, state.run_id)
    return state.model_dump(mode="json")


@app.get("/api/conversations/{conversation_id}")
def get_conversation(conversation_id: str,
                     x_user_id: str = Header(..., alias="X-User-ID")) -> dict:
    conversation = store.conversations.get(conversation_id) or persistence.get_conversation(conversation_id)
    if not conversation:
        raise HTTPException(404, "Conversation not found")
    if conversation["user_id"] != x_user_id:
        raise HTTPException(403, "Conversation does not belong to user")
    return conversation


@app.get("/api/runs/{run_id}")
def get_run(run_id: str, x_user_id: str = Header(..., alias="X-User-ID")) -> dict:
    try:
        state = agent.get(run_id)
        if state.user_id != x_user_id:
            raise HTTPException(403, "Run does not belong to user")
        return state.model_dump(mode="json")
    except KeyError:
        raise HTTPException(404, "Run not found") from None


@app.post("/api/runs/{run_id}/confirm")
def confirm(run_id: str, body: DecisionRequest,
            x_user_id: str = Header(..., alias="X-User-ID")) -> dict:
    try:
        if agent.get(run_id).user_id != x_user_id:
            raise HTTPException(403, "Run does not belong to user")
        return agent.confirm(run_id, body.approved).model_dump(mode="json")
    except (KeyError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/approvals/{run_id}/approve")
def approve(run_id: str, body: DecisionRequest,
            x_approver_id: str = Header(..., alias="X-Approver-ID")) -> dict:
    if x_approver_id != "demo-supervisor":
        raise HTTPException(403, "Supervisor role required")
    try:
        return agent.approve(run_id, body.approved).model_dump(mode="json")
    except (KeyError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/approvals/{run_id}/reject")
def reject(run_id: str, x_approver_id: str = Header(..., alias="X-Approver-ID")) -> dict:
    if x_approver_id != "demo-supervisor":
        raise HTTPException(403, "Supervisor role required")
    try:
        return agent.approve(run_id, False).model_dump(mode="json")
    except (KeyError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/api/tickets/{ticket_id}")
def get_ticket(ticket_id: str,
               x_approver_id: str = Header(..., alias="X-Approver-ID")) -> dict:
    if x_approver_id != "demo-supervisor":
        raise HTTPException(403, "Supervisor role required")
    ticket = store.tickets.get(ticket_id) or persistence.get_write("ticket", ticket_id)
    if not ticket:
        raise HTTPException(404, "Ticket not found")
    return ticket
