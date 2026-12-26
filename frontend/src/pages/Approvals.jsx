import React, { useEffect, useState } from "react";
import { control, errorText } from "../api.js";
import { Panel, Notice, Badge, Empty } from "../components/UI.jsx";

export default function Approvals({ token, actor }) {
  const [items, setItems] = useState([]);
  const [error, setError] = useState("");
  useEffect(() => {
    control.approvals(token).then((r) => (r.ok ? setItems(r.data) : setError(errorText(r))));
  }, [token]);
  return (
    <div className="stack">
      <h1>Approval queue</h1>
      <Notice kind="error">{error}</Notice>
      <Panel title="Waiting for a decision" sub={`Separation of duties for ${actor.user_id}. Items you cannot decide say why.`}>
        <div className="evidence-list">
          {items.map((it, i) => (
            <div key={`${it.kind}-${it.item_id}`} className="evidence-row fade-in" style={{ animationDelay: `${i * 40}ms` }}>
              <div>
                <Badge tone="neutral">{it.kind.replace("_", " ")}</Badge> <strong className="small">{it.item_id}</strong>
                <div className="small">{it.summary}</div>
                <div className="small muted">requested by {it.requested_by} · {it.product_id}{it.material ? " · material" : ""}</div>
              </div>
              <div className="sod">
                <Badge tone={it.actor_can_decide ? "good" : "bad"}>{it.actor_can_decide ? "you can decide" : "not eligible"}</Badge>
                <div className="small muted">{it.reason}</div>
              </div>
            </div>
          ))}
          {items.length === 0 && <Empty>Nothing waiting for you.</Empty>}
        </div>
      </Panel>
    </div>
  );
}
