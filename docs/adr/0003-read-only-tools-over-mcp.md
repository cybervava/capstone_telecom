# ADR 0003: The platform's read-only tools over the Model Context Protocol

Status: accepted, 25 November 2026, after the project review; amended 30 November 2026, when the staff desk was given an assistant that is a client of the server (see the amendment at the end). The gateway behind it is the stand-in of assumption A1.

## Context

The review asked for MCP in the project. The Model Context Protocol is how an assistant is given tools by a server it did not write: the server declares each tool with a name, a description and a typed input, and any client that speaks the protocol can list them and call them.

The platform has such tools already, in its own code. The diagnostics agent decides what is known about a node, the troubleshooting agent finds the steps of a router's guide, the credit engine prices an outage. They are reached through typed adapters with one read-only key for each agent, and what matters most about them is what they refuse: a status that cannot be read is never an all-clear, steps are quoted and not invented, an amount is computed and not guessed. Two things follow for where MCP belongs.

- The language model in the customer's path has no tool, and that is a control. What it reads cannot make anything happen (threat model, LLM06). Putting MCP between that model and the enterprise systems would give it the one thing the design withholds.
- Other people's assistants have no such discipline. A contact-centre supervisor asking a desktop assistant "is there an outage on that node, and what would the credit be?" gets an answer made up from nothing unless the assistant can ask the systems that know. That is the case MCP exists for.

## Decision

The platform serves its read-only tools to MCP clients from a sixth process, `care-mcp`. The customer's path is unchanged and does not go through it.

1. **Four tools, each the platform's own rule.** `check_network_status` is the three-state decision of the diagnostics agent for one node, on a status read at that moment and the NOC feed. `search_router_guide` is the retrieval of the troubleshooting agent. `quote_service_credit` is the credit engine on the policy file. `platform_status` reads the feed's health, the queue and the guide index. No rule is written a second time for the protocol.
2. **What an answer may be used for travels with it.** `UNKNOWN` comes with the sentence that it is not an all-clear; a quotation says that nothing is applied; the server's instructions say that steps are to be given word for word with their source.
3. **Nothing of a customer, and nothing that acts.** No tool takes or returns a customer's id, name or line. The process holds no key that reads a customer or writes to an enterprise system: its one gateway key (`OSS_KEY_MCP`) has the scope `network:read`, and the gateway refuses it a line test. The executor remains the only writer.
4. **Limits are in the declarations and in code.** Every argument is typed and bounded where the tool is declared, so one that is out of bounds is refused before the tool runs. All clients together may make 60 calls a minute, readings of the two documents included. Every call that reaches a tool is in the audit trail with what was asked and how it ended, also one that failed or that the client abandoned; the words of a problem description are not kept, only their length. Of the calls refused for the limit, the first of a minute is in the trail and the rest are in the log, so that a client that keeps asking cannot make each refusal cost a write. An answer whose record cannot be written is not given.
5. **Closed unless a key is configured.** Over HTTP a client presents `CARE_MCP_KEY` as a bearer token, compared in constant time; with no key set the endpoint answers nobody. The guard names what is open (the health check) and asks the key of everything else, so a path it was never told about is closed too. A request that has the key is still turned away under a host name other than the loopback names. Over stdio there is no key: whoever starts the process is the client.
6. **It cannot stop the stack.** Both of its keys are optional where the stack is started. The AWS host's configuration binds it to the host's loopback, and its settings hold no key for it: there it is closed.

## What was decided against

| Alternative | Why not |
|---|---|
| Put the agents' calls to the enterprise systems through an MCP server | A hop and a second place to fail in the path that must answer during a surge, to give deterministic code a protocol made for models choosing tools. The adapters are already typed, scoped by key and rested by one circuit breaker |
| Give the language model in the customer's path its tools over MCP | It turns a reader into an actor. Every guarantee about what an injected message can achieve rests on that model having nothing to call |
| Expose write tools (apply a credit, book a visit) with a confirmation | A second writer beside the executor, outside the action ledger, the approval and the checks made again before a write. An assistant that wants something done can tell a person |
| Expose customer look-ups to staff assistants | Personal data would leave for whatever model the assistant runs on. The staff desk shows a case to a person who signed in; an assistant's provider is not that person |
| OAuth for the HTTP endpoint | The right answer for a deployment with real staff sign-in, which this demonstration does not have (staff sign in with one shared key; real sign-in is listed as not built). The SDK supports it; the server's own guard is a few lines that a token verifier replaces |

## What it costs

- A sixth process to run and a second key to keep. One key is shared by every client, so the trail names them all `mcp:client`.
- The tools answer for a node, a router model and figures the caller gives. An assistant that is asked about "my customer" has to be told the node and the router by a person who looked them up.
- `quote_service_credit` assumes an active service on an affected node and no earlier credit for the outage. The platform's own credit is worked out from Billing's record, which may say otherwise.
- The limit of 60 calls a minute is counted in the one process, like the API's limits.
- Like every process of the platform it connects to the database as the one role that owns the schema (threat model, "Out of scope"). It holds no key that reads a customer at the gateway; at the database nothing but its own code keeps it to the tables it reads.
- The status read behind `check_network_status` is recorded by the diagnostics agent's code under that agent's name (`agent:diagnostics`, `tool:network.node_status`), beside the client's own entry and joined to it by a correlation id that begins `mcp-`.

## Not built

- Sign-in for each person or assistant, and scopes for each tool.
- A route to it from outside the AWS host: the proxy does not serve it. A key is now set there, for the staff desk's assistant, which reaches the server over the stack's own network.
- Prompts and subscriptions of the protocol; two resources are served (the policy file and the router models that have a guide).
- The customer-facing workflow does not call it, by decision. Since 30 November the staff desk's assistant does (see the amendment).

## How it is shown

| Claim | Evidence |
|---|---|
| Each tool answers by the platform's rule: clear, outage, and unknown said not to be an all-clear | `tests/integration/test_mcp_server.py`, asked through the protocol by the SDK's own client |
| Arguments out of bounds never reach a tool; calls beyond the limit are refused, and a client that keeps asking cannot fill the trail; a call that reaches a tool is in the trail, without the words that were asked, also when it fails or is abandoned | the same tests |
| Its gateway key reads a node's status and is refused a line test | `tests/contract/test_adapters_against_mock.py`; every client against every route in `tests/mock_oss/test_auth.py` |
| Without the key nobody is answered, on any path but the health check and under any prefix; with it, only under a loopback name | `tests/unit/test_mcp_http.py` |
| It answers over HTTP on the running stack | `scripts/smoke.py`, journey 9 |

## Amendment, 30 November 2026: the staff desk's assistant is a client

The supervisor of the Context section ("is there an outage on that node, and what would the credit be?") had no assistant of the platform's own to ask: the server waited for one from outside. The staff desk now has one. Under "Ask the platform" a member of staff asks in their own words, and a model answers from the server's tools. It decides which tools to call and with what, the calls are made, it reads what came back, and the desk shows every call with its arguments and what it returned, above the answer. The customer's path is unchanged: the model in it is given no tool.

1. **A client like any other.** The assistant runs in the API process and reaches `care-mcp` over HTTP with `CARE_MCP_KEY`, as an outside client would. Nothing is written for it on the server's side. It lists the tools at the start of every question and offers the model the ones the server declares read-only (`read_only_hint`), with the server's own descriptions, schemas and instructions. A tool that writes, if one were ever added, would not be offered.
2. **The calls are made by code, not by the model.** A call is made only if it names a tool that was offered and its arguments are a JSON object. The server then checks them against the tool's declared bounds. A call the same as one made earlier in the question is not made again. Every call is answered, with a refusal when it is not made, so the model always knows what it got.
3. **Bounded.** At most 4 rounds of at most 4 calls, then one more turn with the tools withheld, in which the model must answer from what it has. Each turn may take 20 s (the gateway's 8 s until 1 December: see the amendment of that day), and the whole question has 45 s. A member of staff may ask 6 questions a minute, and all staff together 20. All the assistant's questions together make at most 30 tool calls a minute, half of the server's limit of 60 for all its clients, so that the assistant cannot use up the share of another client.
4. **Masked and kept short.** The question is masked by shape before it leaves: contact details, customer and service ids, and long numbers, which a member of staff may paste into it. A name or a street typed into it is not caught, since the platform has no record to mask it by. The panel asks staff not to type a customer's details. The trail keeps who asked, the question's length, how many earlier questions came with it, the tools called and how it ended (`staff_assistant.question`). It keeps neither the question's words nor the answer's. Each call is also in the trail under the server's client name (`mcp.tool:…`).
5. **A reader, for staff.** The answer goes to the member of staff who asked and to no customer. Nothing it says is acted on by the platform.

What it costs:

- The API process now calls a model, and holds the model's key and the MCP client key. It still holds no gateway key, and the intake calls neither.
- One more model whose words can be wrong. Nothing in code checks its answer against what the tools returned, so every call and what it returned is shown beside the answer: a person reads the evidence, not only the summary.
- A fault partway through a question, such as the connection to the server lost, ends it with no answer. The desk is told so, and the question is on record as `FAILED`.
- Only the OpenAI provider is given tools (decision D2). With the keyword rules, or without the MCP key, the desk is told that the assistant is off, and the rest of the API is unchanged. On the AWS host a key has since been set for both processes, so the assistant answers there too. The server is still not served to anyone outside that host.
- The trail joins the question to its calls by time and actor, not by one correlation id: the server issues its own ids (`mcp-…`).

| Claim | Evidence |
|---|---|
| Only tools the server declares read-only are offered; a tool not offered, arguments that are not a JSON object, a call made earlier in the question, and a call beyond the assistant's 30 a minute are never sent; every call is answered; the rounds, the calls of a turn, a turn's time and the question's time are bounded; a model that fails, or a deadline, ends the question with the calls made so far, one still out included | `tests/unit/staff_assistant/test_loop.py`, `test_mcp_client.py` |
| Personal data typed into a question does not reach the model | `tests/unit/staff_assistant/test_loop.py` |
| Over HTTP the key is presented and the server's four tools are listed; with another key nothing is; in the container stack the server is reached by its service name | `tests/unit/staff_assistant/test_mcp_client.py` |
| With the platform's server behind it, a node is checked by the platform's rule, a credit is quoted and nothing is applied, an argument out of bounds is refused by the server, and the call is in the trail | `tests/integration/test_staff_assistant_mcp.py` |
| Staff only, 6 questions a minute each and 20 for all staff; on record without the question's words; said plainly, and kept on record, when the tools, the model or the connection to the tools fail | `tests/integration/api/test_staff_assistant_api.py`, `test_role_matrix.py` |

## Amendment, 1 December 2026: a conversation, and a longer turn

On the AWS demo a member of staff asked "customer router AL-AX18 is ot having wifi". The assistant gave the router model as the node to check, the server refused it, and the next turn ran out of its 8 s. Nor could the member of staff then add "it's on BLR-OLT-0010": every question started from nothing.

1. **A conversation, kept by the desk.** The page keeps the questions answered and their answers until a member of staff clears them or someone else signs in. With each question it sends back the latest that fit: at most 8, each answer cut to 1,500 characters, 6,000 characters in all. The API checks those bounds, masks every question and answer in it as it masks the question, and gives it to the model as data, before the question, on every turn. The model is told that it is not evidence: it tells what a follow-up is about (which node, which router), and the tools are called again for anything stated now. The platform keeps none of it. The trail counts the earlier questions and keeps none of their words.
2. **A turn may take 20 s.** The gateway's 8 s is for reading a customer's message. A staff turn that chooses among tools and reads what they returned took longer on the demo. The question's 45 s is unchanged and still bounds the whole.
3. **A router model is not a node.** The server's description of `node_id` says so, and a router model given as a node is refused as one, with what to ask for instead. The assistant's instructions say that when a customer's service or router is not working, their node is checked first, and a guide's steps are given only once it is clear; without the node, the assistant asks for it.

What it costs:

- More text to the model: the conversation goes again with every turn of a question, up to about 6,500 characters of what staff sent.
- What masking misses in a question, such as a name or a street, goes to the provider again with each later question of the conversation, until it is cleared.
- A member of staff writes what the desk sends back, and could forge an earlier answer. That moves only the answer given to the same person; the tools still only read.

| Claim | Evidence |
|---|---|
| The conversation sent with a question is bounded, masked before it reaches the model, given to every turn as data that cannot close its wrapper, and on record by its length alone | `tests/integration/api/test_staff_assistant_api.py`, `tests/unit/staff_assistant/test_loop.py`, `tests/unit/llm/test_openai_tool_turns.py` |
| The desk sends back no more than the API takes, and keeps the conversation in the page alone | `tests/unit/staff_assistant/test_desk_conversation.py` |
| A staff turn has 20 s, within the question's 45 s | `tests/unit/staff_assistant/test_loop.py`, `tests/unit/llm/test_openai_tool_turns.py` |
| A router model given as a node is refused as a router model | `tests/integration/test_mcp_server.py` |
