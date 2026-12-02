// SkyLink Staff Desk — the queue of what the assistant passed to a person, and the credits that
// wait for a person's decision. All text from the server is written with textContent.

import { api, messageItem, node, trailItem } from "./shared.js";

const el = (id) => document.getElementById(id);
// conversation: the last questions to the platform that were answered, oldest first, as many as
// are sent back with the next; chat: which conversation this is, counted up each time one is
// cleared.
const state = { token: null, role: null, who: null, timer: null, open: null, conversation: [], chat: 0 };
const REFRESH_MS = 3000;

const call = (path, options = {}) => api(path, { ...options, token: state.token });
const money = (amount) => `$${amount}`;
const clock = (iso) => new Date(iso).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });

function ago(iso) {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min ago`;
}

function fact(term, value) {
  return node("div", {}, node("dt", { text: term }), node("dd", { text: value ?? "—" }));
}

// --- credits awaiting a decision ---------------------------------------------------------------

function workingOf(request) {
  const working = request.working ?? {};
  const rows = [
    ["Monthly fee", working.monthly_fee_usd && money(working.monthly_fee_usd)],
    ["Outage", working.outage_minutes !== undefined && `${working.outage_minutes} min`],
    ["Billable hours", working.billable_hours],
    ["Multiplier", working.multiplier && `× ${working.multiplier}`],
    ["By the formula", working.computed_usd && money(working.computed_usd)],
    ["Raised to the minimum", working.floor_applied ? "yes" : "no"],
    ["Cut to the cycle cap", working.cap_applied ? "yes" : "no"],
  ];
  const list = node("dl", { className: "docket__facts" }, ...rows.filter(([, value]) => value !== undefined && value !== false && value !== null).map(([term, value]) => fact(term, String(value))));
  return node("details", { className: "working" }, node("summary", { text: "How it was worked out" }), list);
}

function slip(approval) {
  const request = approval.request ?? {};
  const note = node("input", { className: "slip__note" });
  note.maxLength = 500;
  note.placeholder = "Note (a reason is needed to reject)";
  note.setAttribute("aria-label", `Note for the decision on ${money(request.amount_usd)}`);
  const status = node("p", { className: "status" });
  status.setAttribute("role", "status");
  const decide = async (decision) => {
    if (decision === "reject" && (note.value.match(/\p{L}/gu) ?? []).length < 5) {
      status.textContent = "A rejection needs its reason: write it in the note.";
      note.focus();
      return;
    }
    buttons.forEach((button) => { button.disabled = true; });
    try {
      await call(`/v1/approvals/${approval.approval_id}/decision`, {
        method: "POST",
        body: { decision, request_hash: approval.request_hash, ...(note.value.trim() ? { note: note.value.trim() } : {}) },
      });
      await refresh();
    } catch (error) {
      status.textContent = `Not recorded: ${error.message}`;
      buttons.forEach((button) => { button.disabled = false; });
    }
  };
  const approve = node("button", { text: "Approve" });
  const reject = node("button", { className: "quiet", text: "Reject" });
  const buttons = [approve, reject];
  approve.type = reject.type = "button";
  approve.addEventListener("click", () => decide("approve"));
  reject.addEventListener("click", () => decide("reject"));
  return node(
    "li",
    { className: "slip", dataset: { level: approval.required_role } },
    node("p", { className: "slip__amount", text: money(request.amount_usd) }),
    node("span", { className: "chip", dataset: { state: approval.required_role }, text: `needs ${approval.required_role === "supervisor" ? "a supervisor" : "an agent"}` }),
    node(
      "dl",
      { className: "docket__facts" },
      fact("Complaint", request.complaint_ref),
      fact("Outage", request.outage_id),
      fact("Service", request.service_id),
      fact("Policy", request.policy_version),
      fact("Lapses", clock(approval.expires_at)),
    ),
    workingOf(request),
    node("div", { className: "slip__decide" }, note, approve, reject),
    status,
  );
}

// --- with a person -------------------------------------------------------------------------------

function queueRow(item) {
  const open = node(
    "button",
    { className: "queue__row" },
    node("span", { className: "queue__priority", text: `P${item.priority}` }),
    node("span", { className: "queue__reason", text: item.reason.replaceAll("_", " ").toLowerCase() }),
    node("span", { className: "queue__ref", text: item.complaint_ref ?? "" }),
    node("span", { className: "queue__age", text: ago(item.created_at) }),
  );
  open.type = "button";
  open.setAttribute("aria-pressed", String(state.open?.handoff_id === item.handoff_id));
  open.addEventListener("click", () => openCase(item));
  return node("li", { dataset: { priority: item.priority } }, open);
}

async function openCase(item) {
  state.open = item;
  el("case").hidden = false;
  el("case-ref").textContent = item.complaint_ref ?? "—";
  el("case-summary").textContent = item.summary;
  el("case-status").textContent = "";
  el("done-note").value = "";
  el("done").disabled = false;
  el("case-heading").textContent = `Case · ${item.reason.replaceAll("_", " ").toLowerCase()}`;
  try {
    const [contact, trail] = await Promise.all([
      call(`/v1/contacts/${item.contact_id}`),
      call(`/v1/contacts/${item.contact_id}/audit`),
    ]);
    el("case-thread").replaceChildren(...contact.messages.map((message) => messageItem(message, "Customer")));
    el("case-trail").replaceChildren(...trail.map(trailItem));
  } catch (error) {
    el("case-status").textContent = `Could not load the case: ${error.message}`;
  }
  el("case").scrollIntoView({ block: "nearest", behavior: "smooth" });
  await refresh();
}

function closeCase() {
  state.open = null;
  el("case").hidden = true;
}

// --- operations ----------------------------------------------------------------------------------

const MAY_CLOSE_OPS = new Set(["ops", "supervisor"]);

function opsSlip(item) {
  const status = node("p", { className: "status" });
  status.setAttribute("role", "status");
  const parts = [
    node("p", { className: "slip__kind", text: item.kind.replaceAll("_", " ").toLowerCase() }),
    node("p", { className: "summary", text: item.summary }),
    node(
      "dl",
      { className: "docket__facts" },
      fact("About", item.subject),
      fact("Seen", `${item.occurrences} time${item.occurrences === 1 ? "" : "s"}`),
      fact("First", ago(item.created_at)),
      fact("Last", ago(item.last_seen_at)),
    ),
  ];
  if (MAY_CLOSE_OPS.has(state.role)) {
    const note = node("input", { className: "slip__note" });
    note.maxLength = 500;
    note.placeholder = "What was done (optional, kept in the audit log)";
    note.setAttribute("aria-label", `What was done about ${item.subject}`);
    const done = node("button", { text: "Mark done" });
    done.type = "button";
    done.addEventListener("click", async () => {
      done.disabled = true;
      try {
        const text = note.value.trim();
        await call(`/v1/ops/${item.item_id}/done`, { method: "POST", body: text ? { note: text } : {} });
        await refresh();
      } catch (error) {
        status.textContent = `Not recorded: ${error.message}`;
        done.disabled = false;
      }
    });
    parts.push(node("div", { className: "slip__decide" }, note, done));
  }
  const made = node("li", { className: "slip", dataset: { level: item.priority <= 1 ? "supervisor" : "agent" } }, ...parts, status);
  made.dataset.id = item.item_id;
  return made;
}

function showOps({ items, total }) {
  // The list is the most urgent hundred. The tally is all of them.
  el("ops-count").textContent = total > items.length ? `${items.length} of ${total}` : total;
  // An item someone is typing a note on is not redrawn under their hands.
  const busy = el("ops").contains(document.activeElement);
  const shown = [...el("ops").children].map((child) => child.dataset.id).join();
  if (!busy || shown !== items.map((item) => item.item_id).join()) {
    el("ops").replaceChildren(...items.map(opsSlip));
  }
}

function loadUnknown() {
  // A figure that could not be read is not left standing as if it were current.
  el("ops-load").dataset.state = "unknown";
  el("ops-load").textContent = "The assistant's backlog could not be read.";
}

function showLoad({ waiting_contacts: waiting, oldest_seconds: oldest, behind }) {
  const line = el("ops-load");
  const longest = oldest >= 90 ? `${Math.round(oldest / 60)} min` : `${oldest} s`;
  const contacts = `${waiting} ${waiting === 1 ? "contact is" : "contacts are"}`;
  line.dataset.state = behind ? "behind" : "keeping-up";
  if (behind) {
    line.textContent = `The assistant is behind: ${contacts} waiting for it, the longest for ${longest}. Customers are told that replies will take longer.`;
  } else if (waiting) {
    line.textContent = `The assistant is keeping up: ${contacts} in hand, the longest for ${longest}.`;
  } else {
    line.textContent = "The assistant is keeping up: no contact is waiting for it.";
  }
}

// --- loading -------------------------------------------------------------------------------------

function showApprovals(approvals) {
  el("approvals-count").textContent = approvals.length;
  // A slip someone is typing a note on, or has opened, is not redrawn under their hands.
  const busy = el("approvals").contains(document.activeElement) || el("approvals").querySelector("details[open]");
  const shown = [...el("approvals").children].map((child) => child.dataset.id).join();
  if (!busy || shown !== approvals.map((a) => a.approval_id).join()) {
    el("approvals").replaceChildren(...approvals.map((approval) => {
      const made = slip(approval);
      made.dataset.id = approval.approval_id;
      return made;
    }));
  }
}

function showQueue(queue) {
  el("queue-count").textContent = queue.length;
  el("queue").replaceChildren(...queue.map(queueRow));
}

async function refresh() {
  if (!state.token) return;
  // Credits are decided by agents and supervisors; operations staff are not shown them.
  const credits = state.role === "ops" ? Promise.resolve([]) : call("/v1/approvals");
  // Each list is loaded and shown for itself: one that fails does not blank the others.
  const lists = [
    ["credits", credits, showApprovals],
    ["queue", call("/v1/handoffs"), showQueue],
    ["operations", call("/v1/ops"), showOps],
    ["load", call("/v1/ops/load"), showLoad, loadUnknown],
  ];
  const settled = await Promise.allSettled(lists.map(([, loading]) => loading));
  const failed = [];
  settled.forEach((result, index) => {
    const [name, , show, onFailure] = lists[index];
    if (result.status === "fulfilled") {
      show(result.value);
    } else {
      failed.push(`${name} (${result.reason.message})`);
      onFailure?.();
    }
  });
  const updated = `Signed in as ${state.who}. Updated ${new Date().toLocaleTimeString("en-IN")}.`;
  el("sign-status").textContent = failed.length ? `${updated} Could not load: ${failed.join(", ")}.` : updated;
}

el("sign-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const role = el("role").value;
  const name = el("name").value.trim().toLowerCase();
  const who = `${role}:${name}`;
  try {
    const signed = await api("/v1/dev/token", { method: "POST", body: { role, name, staff_key: el("staff-key").value } });
    // What someone else asked, or was about to ask, is not left on the desk for the next person.
    // The same person signing in again keeps their conversation.
    if (who !== state.who) {
      clearConversation();
      el("ask-question").value = "";
    }
    Object.assign(state, { token: signed.token, role, who });
    el("staff-key").value = "";
    closeCase();
    clearInterval(state.timer);
    state.timer = setInterval(refresh, REFRESH_MS);
    await refresh();
  } catch (error) {
    state.token = null;
    clearInterval(state.timer);
    el("sign-status").textContent = `Not signed in: ${error.message}`;
  }
});

el("case-close").addEventListener("click", closeCase);

el("done-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.open) return;
  const note = el("done-note").value.trim();
  el("done").disabled = true;
  try {
    await call(`/v1/handoffs/${state.open.handoff_id}/done`, { method: "POST", body: note ? { note } : {} });
    closeCase();
    await refresh();
  } catch (error) {
    el("case-status").textContent = `Not recorded: ${error.message}`;
    el("done").disabled = false;
  }
});

// --- ask the platform ----------------------------------------------------------------------------
// A model answers from the platform's read-only tools (its MCP server). Every call it made is
// shown in order, with what came back, above its answer. The conversation is kept on this page
// until it is cleared or someone else signs in, and the last questions answered are sent back
// with each new one, so that a follow-up ("and BLR-OLT-0003?") is understood. The platform keeps
// none of it.

const NETWORK_STATES = new Set(["ACTIVE", "CONFIRMED_CLEAR", "UNKNOWN"]);
const ENDED = {
  ROUND_LIMIT: "The model kept asking for tools after its last round.",
  MODEL_FAILED: "The model did not answer.",
  DEADLINE: "The question ran out of time.",
};
// What is sent back with a question: the API's own limits (api/schemas.py).
const EARLIER_QUESTIONS = 8;
const EARLIER_ANSWER_CHARS = 1500;
const EARLIER_CHARS = 6000;
const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;
const motion = () => (matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");

function argumentsOf(made) {
  if (!made.arguments) return "arguments the model wrote were not readable";
  const pairs = Object.entries(made.arguments).map(([name, value]) => `${name}: ${typeof value === "string" ? value : JSON.stringify(value)}`);
  return pairs.length ? pairs.join(" · ") : "no arguments";
}

// What came back, in a word or two: the state of a node, the amount of a quote.
function verdictOf(made) {
  const chip = (stateName, text) => node("span", { className: "chip", dataset: { state: stateName }, text });
  if (!made.ok) return chip("refused", "not answered");
  const result = made.result ?? {};
  if (made.tool === "check_network_status" && NETWORK_STATES.has(result.state)) {
    return chip(result.state, result.state.replace("_", " ").toLowerCase());
  }
  if (made.tool === "quote_service_credit") {
    return chip("quote", result.eligible ? `${money(result.amount_usd)} quoted` : "no credit due");
  }
  if (made.tool === "search_router_guide") return chip("quote", plural((result.sections ?? []).length, "section"));
  return chip("quote", "answered");
}

function callItem(made, index) {
  const body = node("pre", { className: "call__body", text: made.ok ? JSON.stringify(made.result, null, 2) : made.error });
  return node(
    "li",
    { className: "call", dataset: { ok: String(made.ok) } },
    node("span", { className: "call__n", text: String(index + 1) }),
    node("code", { className: "call__tool", text: made.tool }),
    verdictOf(made),
    node("code", { className: "call__args", text: argumentsOf(made) }),
    node("details", { className: "working" }, node("summary", { text: made.ok ? "What came back" : "Why not" }), body),
  );
}

// The questions answered so far, as they are sent back: the latest that fit in what the API
// takes, oldest first, each answer cut to its length. Lengths are counted in characters, as the
// API counts them, so that no character is cut in two.
function earlierOf(conversation) {
  const sent = [];
  let room = EARLIER_CHARS;
  for (const { question, answer } of conversation.slice(-EARLIER_QUESTIONS).reverse()) {
    const cut = Array.from(answer).slice(0, EARLIER_ANSWER_CHARS);
    const size = Array.from(question).length + cut.length;
    if (size > room) break;
    room -= size;
    sent.unshift({ question, answer: cut.join("") });
  }
  return sent;
}

// One question and, once it comes, the calls and the answer: drawn at once, filled in later.
function exchangeItem(question) {
  const calls = node("ol", { className: "calls" });
  calls.setAttribute("aria-label", "Tools the model called, in order");
  const text = node("p", { className: "answer__text", text: "Asking. The model may call several tools before it answers." });
  const meta = node("p", { className: "hint" });
  const reply = node("div", { className: "answer", dataset: { outcome: "PENDING" } }, text, meta);
  const item = node("li", { className: "exchange" }, node("p", { className: "exchange__question", text: question }), calls, reply);
  return { item, calls, reply, text, meta };
}

function showAnswer(view, result, shownEarlier) {
  view.calls.replaceChildren(...result.calls.map(callItem));
  view.reply.dataset.outcome = result.outcome;
  view.text.textContent = result.answer
    ?? `No answer. ${ENDED[result.outcome] ?? ""}${result.error ? ` (${result.error})` : ""}`;
  const context = shownEarlier ? ` · ${plural(shownEarlier, "earlier question")} shown` : "";
  view.meta.textContent = `${result.model ?? "no model"} · ${plural(result.turns, "turn")} · ${plural(result.calls.length, "tool call")}${context}`;
}

function showRefusal(view, error) {
  view.reply.dataset.outcome = "NOT_ASKED";
  view.text.textContent = `Not answered: ${error.message}`;
}

function toNewest() {
  const thread = el("ask-thread");
  thread.scrollTo({ top: thread.scrollHeight, behavior: motion() });
}

function clearConversation() {
  // An answer still on its way belongs to the conversation that was cleared: it is dropped, and
  // the next question need not wait for it.
  state.chat += 1;
  state.conversation = [];
  el("ask-thread").replaceChildren();
  el("ask-status").textContent = "";
  el("ask-clear").disabled = true;
  el("ask").disabled = false;
}

el("ask-clear").addEventListener("click", () => {
  clearConversation();
  el("ask-status").textContent = "Cleared. The next question starts a new conversation.";
  el("ask-question").focus();
});

el("ask-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  // One question at a time: Ctrl+Enter submits the form even while the button is disabled.
  if (el("ask").disabled) return;
  if (!state.token) {
    el("ask-status").textContent = "Sign in first.";
    return;
  }
  const question = el("ask-question").value.trim();
  if (question.length < 3) {
    el("ask-status").textContent = "Write the question first.";
    return;
  }
  const chat = state.chat;
  const earlier = earlierOf(state.conversation);
  const view = exchangeItem(question);
  el("ask-thread").append(view.item);
  el("ask-clear").disabled = false;
  el("ask-question").value = "";
  el("ask-status").textContent = "";
  el("ask").disabled = true;
  toNewest();
  try {
    const result = await call("/v1/staff-assistant/questions", { method: "POST", body: { question, earlier } });
    if (chat !== state.chat) return;
    showAnswer(view, result, earlier.length);
    // Only what was answered is sent back with the next question, and no more than is sent.
    if (result.answer?.trim()) {
      state.conversation = [...state.conversation, { question, answer: result.answer }].slice(-EARLIER_QUESTIONS);
    }
  } catch (error) {
    if (chat !== state.chat) return;
    showRefusal(view, error);
    // The words are given back, to ask again.
    if (!el("ask-question").value) el("ask-question").value = question;
  } finally {
    // A cleared conversation's answer leaves the button to the question asked since.
    if (chat === state.chat) el("ask").disabled = false;
  }
  toNewest();
});

// Ctrl+Enter (or ⌘+Enter) asks; Enter alone starts a new line.
el("ask-question").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    el("ask-form").requestSubmit();
  }
});
