// Thin client for both services. Paths go through the nginx prefixes /api/control and /api/data.
const CONTROL = "/api/control";
const DATA = "/api/data";

async function call(base, path, { method = "GET", token, body } = {}) {
  const headers = { Accept: "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  try {
    const response = await fetch(`${base}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const text = await response.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = text; }
    return { ok: response.ok, status: response.status, data };
  } catch (error) {
    return { ok: false, status: 0, data: { detail: `network error: ${error.message}` } };
  }
}

export const errorText = (res) => {
  const d = res?.data;
  if (!d) return `HTTP ${res?.status}`;
  if (typeof d === "string") return d;
  const code = d.reason_code ? ` [${d.reason_code}]` : "";
  return `${d.detail || "request failed"}${code}`;
};

export const control = {
  login: (user_id) => call(CONTROL, "/v1/auth/login", { method: "POST", body: { user_id } }),
  products: (t) => call(CONTROL, "/v1/products", { token: t }),
  product: (t, id) => call(CONTROL, `/v1/products/${id}`, { token: t }),
  registerProduct: (t, body) => call(CONTROL, "/v1/products", { method: "POST", token: t, body }),
  classify: (t, id, criticality) => call(CONTROL, `/v1/products/${id}/criticality`, { method: "POST", token: t, body: { criticality } }),
  lifecycle: (t, id, target_state) => call(CONTROL, `/v1/products/${id}/lifecycle`, { method: "POST", token: t, body: { target_state } }),
  matrix: (t, id) => call(CONTROL, `/v1/products/${id}/controls`, { token: t }),
  catalogue: (t) => call(CONTROL, "/v1/controls", { token: t }),
  submitEvidence: (t, body) => call(CONTROL, "/v1/evidence", { method: "POST", token: t, body }),
  evidence: (t, productId) => call(CONTROL, `/v1/evidence${productId ? `?product_id=${productId}` : ""}`, { token: t }),
  resolveEvidence: (t, id) => call(CONTROL, `/v1/evidence/${id}/artifact`, { token: t }),
  reviewEvidence: (t, id, result, note) => call(CONTROL, `/v1/evidence/${id}/review`, { method: "POST", token: t, body: { result, note } }),
  risks: (t, productId) => call(CONTROL, `/v1/risks${productId ? `?product_id=${productId}` : ""}`, { token: t }),
  createRisk: (t, body) => call(CONTROL, "/v1/risks", { method: "POST", token: t, body }),
  acceptRisk: (t, id, body = {}) => call(CONTROL, `/v1/risks/${id}/accept`, { method: "POST", token: t, body }),
  exceptions: (t, productId) => call(CONTROL, `/v1/exceptions${productId ? `?product_id=${productId}` : ""}`, { token: t }),
  requestException: (t, body) => call(CONTROL, "/v1/exceptions", { method: "POST", token: t, body }),
  decideException: (t, id, decision) => call(CONTROL, `/v1/exceptions/${id}/decision`, { method: "POST", token: t, body: { decision } }),
  changes: (t, productId) => call(CONTROL, `/v1/changes${productId ? `?product_id=${productId}` : ""}`, { token: t }),
  submitChange: (t, body) => call(CONTROL, "/v1/changes", { method: "POST", token: t, body }),
  decideChange: (t, id, decision) => call(CONTROL, `/v1/changes/${id}/decision`, { method: "POST", token: t, body: { decision } }),
  deployChange: (t, id) => call(CONTROL, `/v1/changes/${id}/deploy`, { method: "POST", token: t }),
  incidents: (t, productId) => call(CONTROL, `/v1/incidents${productId ? `?product_id=${productId}` : ""}`, { token: t }),
  reportIncident: (t, body) => call(CONTROL, "/v1/incidents", { method: "POST", token: t, body }),
  resolveIncident: (t, id, body) => call(CONTROL, `/v1/incidents/${id}/resolve`, { method: "POST", token: t, body }),
  findings: (t, productId) => call(CONTROL, `/v1/findings${productId ? `?product_id=${productId}` : ""}`, { token: t }),
  approvals: (t) => call(CONTROL, "/v1/approvals", { token: t }),
  posture: (t) => call(CONTROL, "/v1/posture", { token: t }),
  auditEvents: (t, limit = 60) => call(CONTROL, `/v1/audit/events?limit=${limit}`, { token: t }),
  verifyAudit: (t) => call(CONTROL, "/v1/audit/verify", { token: t }),
  packs: (t) => call(CONTROL, "/v1/audit/packs", { token: t }),
  createPack: (t, body = {}) => call(CONTROL, "/v1/audit/packs", { method: "POST", token: t, body }),
  verifyPack: (t, id) => call(CONTROL, `/v1/audit/packs/${id}/verify`, { token: t }),
  openapi: () => call(CONTROL, "/openapi.json"),
  health: () => call(CONTROL, "/health"),
};

export const data = {
  ask: (t, product_id, question, top_k = 4) => call(DATA, "/v1/ask", { method: "POST", token: t, body: { product_id, question, top_k } }),
  products: (t) => call(DATA, "/v1/products", { token: t }),
  sources: (t) => call(DATA, "/v1/sources", { token: t }),
  ingestStatus: () => call(DATA, "/v1/ingest/status"),
  ingest: (t) => call(DATA, "/v1/ingest", { method: "POST", token: t }),
  openapi: () => call(DATA, "/openapi.json"),
  health: () => call(DATA, "/health"),
};
