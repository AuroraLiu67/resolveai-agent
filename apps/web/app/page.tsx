"use client";

import { FormEvent, useState } from "react";

const API = process.env.NEXT_PUBLIC_API_URL ??
  (typeof window !== "undefined" && window.location.hostname === "localhost"
    ? "http://localhost:8000" : "");
type Run = {
  run_id: string; status: string; final_response: string;
  evidence: Array<{type: string; value: unknown}>;
  tool_results: Array<{tool: string; result: unknown}>;
};

export default function Home() {
  const [conversationId, setConversationId] = useState("");
  const [message, setMessage] = useState("ORD-2027-00192 退款多少钱");
  const [run, setRun] = useState<Run | null>(null);
  const [busy, setBusy] = useState(false);

  async function ensureConversation() {
    if (conversationId) return conversationId;
    const response = await fetch(`${API}/api/conversations`, {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({user_id: "demo-user"}),
    });
    const data = await response.json();
    setConversationId(data.id);
    return data.id as string;
  }

  async function submit(event: FormEvent) {
    event.preventDefault(); setBusy(true);
    try {
      const id = await ensureConversation();
      const response = await fetch(`${API}/api/conversations/${id}/messages`, {
        method: "POST", headers: {"Content-Type": "application/json", "X-User-ID": "demo-user"},
        body: JSON.stringify({message, idempotency_key: crypto.randomUUID()}),
      });
      setRun(await response.json());
    } finally { setBusy(false); }
  }

  async function decide(kind: "confirm" | "approve", approved: boolean) {
    if (!run) return;
    const path = kind === "confirm" ? `/api/runs/${run.run_id}/confirm`
      : `/api/approvals/${run.run_id}/approve`;
    const response = await fetch(`${API}${path}`, {
      method: "POST", headers: {"Content-Type": "application/json",
        ...(kind === "confirm" ? {"X-User-ID": "demo-user"} : {"X-Approver-ID": "demo-supervisor"})},
      body: JSON.stringify({approved}),
    });
    setRun(await response.json());
  }

  return <main>
    <header><span className="eyebrow">CUSTOMER OPERATIONS</span><h1>ResolveAI</h1>
      <p>Policy-aware resolutions with evidence, confirmation, and human control.</p></header>
    <section className="grid">
      <form className="panel composer" onSubmit={submit}>
        <div className="label">Customer request</div>
        <textarea value={message} onChange={e => setMessage(e.target.value)} />
        <div className="quick">
          {["ORD-LATE-00001 物流为什么还没到", "ORD-2027-00192 可以退货吗",
            "ORD-2027-00192 退款多少钱", "ORD-2027-00192 客服承诺例外退货"]
            .map(x => <button type="button" key={x} onClick={() => setMessage(x)}>{x}</button>)}
        </div>
        <button className="primary" disabled={busy}>{busy ? "Resolving…" : "Resolve request"}</button>
      </form>
      <section className="panel result">
        <div className="status"><span>RUN STATUS</span><b>{run?.status ?? "ready"}</b></div>
        <h2>{run?.final_response ?? "Submit a request to see an evidence-backed resolution."}</h2>
        {run && <><div className="actions">
          {run.status === "awaiting_confirmation" && <>
            <button className="primary" onClick={() => decide("confirm", true)}>Confirm proposal</button>
            <button onClick={() => decide("confirm", false)}>Cancel</button></>}
          {run.status === "awaiting_approval" && <>
            <button className="primary" onClick={() => decide("approve", true)}>Approve ticket</button>
            <button onClick={() => decide("approve", false)}>Reject</button></>}
        </div><div className="audit"><h3>Tool trace</h3>
          {run.tool_results.map((item, i) => <details key={`${item.tool}-${i}`}>
            <summary>{i + 1}. {item.tool}</summary><pre>{JSON.stringify(item.result, null, 2)}</pre>
          </details>)}</div></>}
      </section>
    </section>
  </main>;
}
