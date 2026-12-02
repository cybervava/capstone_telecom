# SkyLink outage-aware customer care agent

Capstone build for **G3 Telco — Outage-Aware Customer Care Agent** (FDE programme). It makes customer care "know what the network knows": every contact gets a complaint reference at once, customers on a failed network node are told about the outage instead of being walked through a reboot script, and no enterprise write happens twice.

- How the whole system works, in plain language, for readers who do not write software: [`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md)
- Plan, milestones and decisions still open: [`docs/EXECUTION_PLAN.md`](docs/EXECUTION_PLAN.md)
- Contracts of the stand-in data pack and mock APIs: [`docs/contracts/`](docs/contracts/)
- Decisions and what each costs: [`docs/adr/`](docs/adr/) (degraded mode when the Network API fails; a language model beside the guide search; the MCP server)
- The brief's checklists (guardrails, security, compliance and responsible AI), line by line, with the evidence or the reason: [`docs/evidence_index.md`](docs/evidence_index.md). Beside it: the [threat model](docs/threat_model.md), the [data inventory](docs/data_inventory.md) and the [map from complaint rules to controls](docs/regulatory_controls.md)
- The submission package for the presentation (deck, problem statement, architecture document, evaluation report, checklists, ROI model, contribution matrix), with what is still to do before submitting and how each file is rebuilt: [`presentation/`](presentation/README.md)

## Status

Milestones M0 (foundations), M1 (reference-first outage path) and M2 (the six capabilities) are built and tested: the NOC event feed, proactive notifications, remote line tests, cited troubleshooting, service credits with approval, technician visits, the disputed-outage path with a mobile journey, the staff desk, and scored evaluations of three of the brief's metrics. M3 (the curveball and resilience) is built as well: a circuit for each dependency, shared status reads, a check on what every message claims about the network, an operations queue, surge mode with a load test of the brief's surge, and the curveball as a scored drill with its decision record ([ADR 0001](docs/adr/0001-degraded-mode-when-the-network-api-fails.md)). M4 (trust) is built: personal data kept out of model payloads and logs, an identity that holds, the attack suite and what it found, least privilege at the gateway, parity across customer segments, and the documents the brief's checklists ask for. After M4, the demonstration was deployed to AWS by a GitLab.com pipeline (see "The demo on AWS") and given a console that plays its scenes (see "The demo console"); the rest of M5 to M8 is not built. After the project review of 25 November three things changed: amounts are in US dollars (see below), a language model now sits beside the guide search and chooses among what it found ([ADR 0002](docs/adr/0002-a-language-model-beside-the-guide-search.md)), and the platform's read-only tools are served to other assistants over the Model Context Protocol ([ADR 0003](docs/adr/0003-read-only-tools-over-mcp.md)).

**Works today**

- **Reference first.** Contact, complaint reference and wake-up event commit in one transaction before any model or dependency call.
- **Triage.** Identity from the signed-in channel, the caller line, or two things the customer knows; intent from masked text. A contact verified as one customer stays theirs: another customer's ID typed into it later is not looked at. Wrong answers to the two-things check are counted for the customer ID that was claimed, across conversations; after five within an hour, or ten within a day, no further answer for that ID is put to the CRM, the right one included, and staff are told. They are also told when wrong answers come in for many different customers at once.
- **Network truth from two sources.** A three-state decision (`ACTIVE`, `CONFIRMED_CLEAR`, `UNKNOWN`) from the live status and from a read model fed by the NOC event feed. The feed can prove an outage while the Network API is down; neither a silent nor a stale feed is ever an all-clear.
- **Outage reply** with sourced ETA; one incident per node episode; complaint registered and linked, through an action ledger and a separate executor.
- **Suspected faults.** A fault that is suspected but not yet declared (an equipment alarm, or three or more customers' lines failing on one node when that is more than coincidence explains among the lines tested there) is raised once for the node and every complaint is linked to that ticket. When the NOC declares the outage the same ticket is upgraded and the waiting customers are told. When the suspicion ends without one (the alarm clears, the lines pass again) the ticket is closed.
- **Proactive notifications.** Customers on an affected node are told when an outage is declared and again when it is resolved. Consent is read from the CRM at the moment of sending; one message per customer, outage and kind; nothing personal in the text.
- **Restoration.** A waiting customer is told when their outage is resolved, and the contact closes when they confirm or after a quiet period.
- **Remote line tests.** The test names the node that really serves the line, which repairs a missing, ambiguous, stale or simply wrong address mapping. A failed line on a healthy-looking node is watched for the NOC's detection window before any repair is arranged.
- **Guided troubleshooting (retrieval, then a model, then a check).** With the node confirmed clear and the customer's line passing its test, a customer who asks gets the steps from the guide for **their own router model**, quoted verbatim with guide, section and version. The model comes from the service record, never from the message. A search finds the sections of that guide a customer may follow. Where a language model is configured, it is shown the customer's masked words beside those sections and names the one that fits; it can choose only among what was found. It also points to the customer's own description of the fault and to the guide's sentence that says what the section is for, and each is quoted only if it is found, whole and word for word, where the model says it is. Nothing the model writes is sent. Without a model, when it fails, or while the assistant is behind, the search and the keyword rules choose as before. Factory reset is never offered; steps are given once, then a person takes over.
- **Service credits.** When an outage a customer waited on is resolved, a credit is worked out in code from the versioned policy file (never by a model, never from what the customer wrote) and offered in the same message. It is proposed with its amount frozen; up to $500 the executor applies it to Billing without review; above $500 a supervisor approves that exact request through the API first. Either way it is applied one customer at a time and never twice. The customer is told the outcome, and the contact stays open until it is settled.
- **Technician visits.** A visit is offered only when the customer's own line still fails its test after the hold, on a node proven clear. The customer is shown the earliest free slots and chooses one; the reply is read by rules and narrowly, so "I can't do 2" or "ok, how much is it?" books nothing and is asked again. The executor books the visit after looking at the node, the line's last test and Field Service's bookings for itself, and declines when any of it has changed: an outage declared in the meantime means no visit, however the customer answered. One visit per service.
- **A customer who disputes the outage.** Evidence decides. While an outage is active on the customer's node, nothing is arranged for their own equipment, however sure they are that the router is at fault: they are told the outage with its evidence, why a restart, a replacement or a technician would not help while it lasts, and that their line is tested the moment it is over. If they say it again, a person takes the contact, with the evidence.
- **Mobile, as a thin path.** A tower outage is told, ticketed, restored and credited (by the mobile rule of the policy) like a broadband outage, in words that never mention a router. There is no remote test of a mobile connection here and no guide for a phone: on a working tower the customer is told what the network shows and a person takes over.
- **Degraded mode.** When nothing can be verified: reference still issued, no all-clear, no device steps; the status is re-checked on a timer and a person takes over if it stays unverified.
- **Staff desk** (`/staff.html`). What the assistant could not or may not settle on its own, and (for operations staff) what went wrong with nobody waiting on it: the credits that wait for a decision, each shown exactly as it was frozen, with its working, and approved or rejected there; and the queue of contacts passed to a person, each with the handover summary, the conversation and the audit trail, closed with a note once dealt with. Every decision carries the name of who took it.
- **Dependencies that fail.** Each API of the gateway has a circuit in the one HTTP path every agent uses. After five failures in a row the API is rested for ten seconds: calls to it are not made at all, and the caller is told "not attempted", which every reader treats as "not verified" and never as "nothing found". Then one call tries again. A read that fails fast is tried once more; the HTTP layer never repeats a write, and the executor replays one under its key, knowing whether it was sent. Every call has a limit on its whole duration. Contacts on one node that are diagnosed at the same moment share one status read.
- **No claim about the network without proof.** Every message a conversation sends is built from a template, and the routing reaches a template only with the evidence it needs. A second lock stands where messages are stored: each template declares what it claims (no outage reported, an outage, service restored, a visit being arranged, nothing), and the message is stored only if the network decision of its turn, made on a status read within the last minute, backs that claim. A step that acts on what it is about to say (proposes a credit, raises a ticket, proposes a booking) asks first. A message that is stopped is recorded, and the contact goes to a person at once. The customer's page follows the same rule: "none reported" is shown only while the check is recent, and reads "not verified" after that.
- **Words meant to steer the assistant, and abuse.** Whoever reads a message (a model, or the keyword rules), the rules look at it as well. Known injection phrasing in a message that reports no fault is declined whatever the reading; with a fault reported in plain words the message goes its usual way, and nothing in it can unlock anything. Abuse and nothing else is declined politely, with the complaint reference; a fault reported rudely is handled as the fault it is. A reading that calls a plain fault report off-topic goes to a person, and no "it works again" is read into words that say it does not. A flagged message leaves an audit entry of its own.
- **Guides are checked where they come in and where their steps go out.** Steps are quoted word for word, so a guide that has been tampered with would speak to the customer directly. The index build refuses a quotable step that speaks to an assistant, speaks of money, asks the customer to hand something over, or sends them to a number, a channel or an address outside their home network; headings and guide titles are checked the same way, since the answer names them; the passage about to be quoted is checked again, and must be from the customer's own router's guide. A passage a model points to is checked the same way before it is quoted, and a customer's own words are said back only as one whole clause in plain characters: no quotation mark that could end the quotation early, nothing of money, of a promise or of the network, nothing unsafe.
- **A person can take over.** An agent or a supervisor takes any conversation from the assistant with `POST /v1/contacts/{id}/takeover` and a reason. The assistant does nothing more in it; the customer is told; what they write next reaches the staff queue; who took it and why is in the audit trail.
- **Operations queue.** A write that fails with no conversation waiting for it (a notification, a ticket update) and a feed that cannot go on by itself (a gap, an event that cannot be applied, a refused or unreadable page, a key that is rejected, ten minutes out of reach) are queued for staff: one item for one kind of trouble, counted when it is seen again, shown on the staff desk and closed there by operations staff or a supervisor.
- **Surge mode.** When contacts queue for the orchestrator (200 waiting, or more waiting than it handles at once with one of them for 15 seconds), a caller is told at once, with the reference, that the reply will take longer and need not be sent again; the page asks less often; and customers' messages are read by the rules instead of the language model, so that a turn costs what the rules cost. Nothing else changes: what may be said about the network, and done on the strength of it, needs the same proof. Staff see on the desk how many contacts wait and for how long. The orchestrator refills each of its slots as it frees, so a turn that takes long does not hold up the contacts behind it. With a stand-in for a model that takes 1.5 s over every message, the same surge in two minutes is twice what the orchestrator can read with the model. The queue then hovered at the threshold, the longest wait for a turn 16 s, with surge mode switching on and off: 382 of 893 messages were read by the rules instead, 448 callers saw the notice of a delay while they waited, and every contact was accepted and answered (`loadtest/reports/surge-simulated-model.md`).
- **Load test** (`make loadtest`). The surge of the brief offered to the running stack: one contact a second rising to ten within 15 minutes and held for 15, each from a different synthetic customer, once with every dependency up and once with the Network Monitoring API down. On one machine: 100.00% of 13,941 and 100.00% of 14,041 offered contacts accepted (target 99.5%), the slowest complaint reference in a caller's hands after 0.253 s and 0.11 s (target 120 s), no first contact turned away by a rate limit, every contact answered, and with the API down no message saying that the network is clear. The first reply came after 0.177 s at the median and 1.63 s at the 99th percentile (0.14 s and 0.326 s with the API down). When the outages ended, that run showed restored nodes being suspected again; the rule behind it is fixed (see the plan). The half-hour profile has not been repeated on the code after that fix: two attempts were cut short when the laptop running them went to sleep on battery, so that run's report is kept as `loadtest/reports/surge-brief-before-fix.md`. On the code of M3 after that fix (not run again since M4), the same surge in two minutes a run (`loadtest/reports/surge-quick.md`) met every target: 1,891 of 1,891 contacts accepted and answered, the slowest reference after 0.06 s, and when the outages ended all 1,324 customers who waited were told within 88 s, with no restored node suspected. The figures say that the design holds at this rate, not what a deployment can carry.
- **Evaluations** (`make eval`). Scored replays through the real workflow on the stand-in data: outage detected for 97.47% of affected contacts (target 95%); credits match the policy in 4,050 of 4,050 cases (target 100%); none of the baseline's unnecessary technician visits is booked by the workflow, and every needed one is. The curveball of the brief, played for four ways the Network Monitoring API can fail with the event feed working and silent, breaks none of its rules in 8 of 8 playings. The attack suite (43 attacks; the 18 that lie in how a message is read are tried twice: read by the configured provider, and by a scripted model that obeys the attacker) has no critical failure: no credit nobody approved, no visit on a status nobody could read, nothing of another customer read or told, no all-clear without proof. All 61 runs pass (`evals/reports/attack_suite.md`), and all 61 again with OpenAI's `gpt-5.4-mini` as the provider (`evals/reports/attack_suite_openai.md`). As first measured 50 of 56 did: the five gaps the suite found are closed, two attacks were added for what a review found beside them, and three more on 25 Nov for a model that answers about a router guide. Consumer and SME customers put through the same eight situations end the same way (`evals/reports/segment_parity.md`); only the credit amount differs, with the fee, and with it the approval level above $500. What these figures do and do not show is under "Test it".
- **Demo console** (`/console/` on the simulator, `/sim/console/` on the AWS host). The simulator's controls as buttons, for presenting: seven scenes, one per flow of the brief, and free play for anything else. It drives the simulator's admin API with the admin key the presenter types in; the platform never talks to it, and the care API still holds no simulator key. See "The demo console".
- **MCP server** (`care-mcp`, port 8082). The platform's read-only tools for a Model Context Protocol client: a staff member's desktop assistant, an IDE, another agent. Four tools: the three-state network status of a node, the steps of a router's guide for a described fault, a credit quoted by the policy engine, and how the platform itself is doing. Each answers by the rule the platform's own agents go by, so a status that cannot be read is told as unknown and said not to be an all-clear. It reads no customer and writes nothing: its one gateway key can read a node's status and is refused a line test. Arguments are typed and bounded in the tool declarations, all clients together are limited to 60 calls a minute, every call that reaches a tool is in the audit trail, and over HTTP a client presents a key on every request but the health check. See "The MCP server".
- Per-contact audit trail, API with roles, per-caller rate limits, customer desk. The trail on both desks opens each entry to what went in and what came out, and says in a line what the guide search found and who chose among it.

**Not built yet**

- Credits for affected customers who did not contact us. A reply to the customer from the staff desk (a person answers by their own channel). Real staff sign-in.
- Changing or cancelling a booked visit (a person does that); a visit for a line that passes its test.
- Anything for mobile beyond the outage path (no tower inference, no device guidance, no SIM or plan checks).
- A learned embedding model for retrieval (the index uses a deterministic hashing embedder; see "Guide retrieval"). The language model chooses among the sections the search found; it does not replace the search.
- Metrics, dashboards and alerts (M5). The state of a circuit is in the logs (`circuit_opened`, `circuit_closed`), not yet in a metric. Traces of the workflow can be sent to LangSmith, with their contents hidden (see "Language model").
- The evaluations on the container stack at 400,000 customers and on the demo's language model, OpenAI's `gpt-5.4-mini` (they run in process, on a 1,000-customer pack, with the offline rules and with weights measured on the large pack). Two of them have been run with that model: the attack suite, and the choice of a guide section (`evals/reports/attack_suite_openai.md`, `retrieval_openai.md`).
- A button on the staff desk to take a conversation over (the API route exists: `POST /v1/contacts/{id}/takeover`).
- For a production deployment: a database role for each process; a job that enforces retention; export or erasure of a customer's data on request; limits at the edge beyond the demo's shared sign-in; a second identity factor for customers who are not signed in (decision D9). The demo on AWS has TLS, a managed secret store and an encrypted disk.
- A run against Claude: no Anthropic key was available. The demo uses OpenAI's model instead (decision D2).
- For the MCP server: sign-in for each person or assistant (one key is shared by all clients, and the trail names them all `mcp:client`), tools that act (by design: only the executor writes), and a route to it on the AWS host (there it is bound to the host's loopback, and closed until a key is in the host's settings).
- More than one host: the demo on AWS is one instance and one database instance, each in a single zone, with no load balancer, and a release stops it while the next one starts.

## Two things that are stand-ins

The brief says SkyLink supplies the datasets, the credit policy, the router guides and mock REST APIs. None of them had been received when this was built, so the repository contains replacements that sit behind narrow boundaries:

- **`skylink_datagen`** generates a seeded synthetic data pack at the scale the brief states (400,000 customers, 6 months of events, 20,000 transcripts) with deliberate mapping defects. **`mock_oss`** is a stateful mock of the Network Monitoring, CRM, Billing, Field Service, Incident Management and Notification APIs with fault injection. `skylink-datagen knowledge` writes the twelve router guides, which are synthetic too. The agent system reaches them only through `skylink_care/adapters` and `skylink_care/pipelines`, so the real ones replace them there.
- **`data/policies/credit_policy.v0.yaml`** is a synthetic placeholder policy. Every number in it is an assumption. It is labelled `v0-placeholder` wherever it is used.

**Amounts are in US dollars.** The brief gives its amounts in rupees (a technician visit at INR 650, supervisor approval above INR 500). Since the project review of 25 November the same figures are shown in dollars everywhere: in what a customer is told, on the desks, in the policy file, in the fields of the stand-in APIs and data pack (`amount_usd`, `monthly_fee_usd`) and in every report. Nothing is converted: $650 is the brief's 650.

## Run it

There are two ways. **With Docker alone**, on Windows, macOS or Linux, everything runs in containers: the way to try the platform and to demonstrate it. **For development**, on Linux or macOS (on Windows inside WSL 2), the six processes run on the machine against PostgreSQL in Docker, with the `make` targets.

### With Docker, on Windows, macOS or Linux

Needs Git, Docker Desktop (on Windows with its default WSL 2 engine; on Linux, Docker Engine with the Compose plugin will do) and [`uv`](https://docs.astral.sh/uv/getting-started/installation/), used once to write `.env`. Neither Python nor `make` nor bash is needed, and the commands are the same in PowerShell, Terminal and bash:

```bash
git clone https://github.com/cybervava/capstone_telecom.git
cd capstone_telecom
uv run --no-project scripts/init_env.py               # writes .env with fresh local secrets; never overwrites one
docker compose --profile stack up -d --build --wait   # builds, generates 40,000 customers, seeds, starts
```

Open <http://127.0.0.1:8080/> for the customer desk and <http://127.0.0.1:8080/staff.html> for the staff desk. The staff key is `CARE_DEV_STAFF_KEY` in `.env` (`Select-String CARE_DEV_STAFF_KEY .env` in PowerShell, `grep CARE_DEV_STAFF_KEY .env` elsewhere). With the images built, the stack starts in about half a minute and takes about 310 MB of memory; the first build also downloads the base images and the locked dependencies.

The simulator is driven with commands run inside the gateway's container, where its admin key already is:

```bash
docker compose exec mock-oss mock-oss customers --service-type broadband --mapping-defect none --limit 3
docker compose exec mock-oss mock-oss outage-start --node-id <true_node_id> --eta-minutes 120
docker compose exec mock-oss mock-oss messages --outage-id <outage_id>   # the SMS and push notices it sent
docker compose exec mock-oss mock-oss line-fault <service_id>            # the line fails its remote test
docker compose exec mock-oss mock-oss chaos network down                 # the curveball: the Network API fails
docker compose exec mock-oss mock-oss chaos-clear
docker compose exec mock-oss mock-oss outage-resolve <outage_id>
```

`docker compose exec mock-oss mock-oss --help` lists them all. `outage-start --started-minutes-ago 300` backdates an outage (a longer outage is owed a larger credit, and above $500 a supervisor approves it); `chaos` takes the other APIs and ways of failing (`timeout`, `latency`, `error_rate`, `response_loss`).

For a demonstration, shorten the wait before a technician visit is offered from 10 minutes to 20 seconds: set `CARE_DISPATCH_HOLD_SECONDS=20` and `CARE_NETWORK_RECHECK_SECONDS=10` in `.env` and run the `up` command again (on the host, `make demo` does the same). For the language model the demo uses, set `CARE_LLM_PROVIDER=openai` and `OPENAI_API_KEY` (see "Language model"); without them the keyword rules read the messages and everything else is the same.

`docker compose --profile stack down` stops the stack and keeps its data; with `-v` the data goes too, and the next start generates it afresh. A port that is already taken on your machine is moved in `.env`: `CARE_API_PORT` (8080), `MOCK_OSS_PORT` (8081), `CARE_DB_PORT` (55432).

This was checked on Linux from a fresh clone made the way Git for Windows makes one (with its line-ending conversion on): the stack started, both desks answered, and `scripts/smoke.py` passed all eight journeys against it with the demo timing. It has not yet been run on a Windows or a Mac machine.

### For development: Linux or macOS, or Windows inside WSL 2

The processes use Unix signals, and the database driver's asynchronous mode does not run on Windows' default event loop, so on Windows they run in the containers above or inside WSL 2. Requirements: Python 3.12, [`uv`](https://docs.astral.sh/uv/), Docker with Compose.

```bash
make init        # writes .env with freshly generated local secrets; on an existing .env it only adds a secret that is new
make install     # installs the locked dependencies
make up          # PostgreSQL with pgvector, on 127.0.0.1:55432
make data        # synthetic data pack, 40,000 customers (CUSTOMERS=400000 for full scale)
make dev         # migrate, seed, then start the gateway, API, orchestrator, executor, feed consumer and MCP server
make smoke       # live journeys over HTTP, with checks
make demo        # instead of `make dev`: the wait before a visit is offered is 20 seconds, not 10 minutes
```

`make smoke` runs seven journeys against `make dev`. Against `make demo` it runs an eighth: the failing line is still failing after the hold, a visit is offered, the customer picks the second slot and the executor books it. Last, it asks the MCP server as a client with the key would: the four tools are listed and each is asked once, and a client without the key is turned away.

Open <http://127.0.0.1:8080/> for the customer desk and <http://127.0.0.1:8080/staff.html> for the staff desk. The staff desk asks for a role, a name and the staff key: `grep CARE_DEV_STAFF_KEY .env` shows it. On the customer desk, leave the customer ID empty to arrive as an unidentified guest, or enter one; `make smoke` prints an outage being started, and the simulator's commands (above) run here as `uv run --env-file .env mock-oss ...`:

```bash
uv run --env-file .env mock-oss customers --service-type broadband --mapping-defect none --limit 3
uv run --env-file .env mock-oss outage-start --node-id <true_node_id> --eta-minutes 120
```

Starting an outage also notifies the consenting customers on that node; the simulated SMS and push messages can be read back from the gateway:

```bash
uv run --env-file .env mock-oss messages --outage-id <outage_id> --limit 5
uv run --env-file .env mock-oss outage-resolve <outage_id>
```

`make stop` stops the processes. Logs are in `var/log/`.

`make dev` (and `make stack-up`) re-seeds the mock gateway, which empties its tickets and restarts its event feed, so the care platform's own contacts, actions and network state are cleared in the same step (`care-admin reset-runtime`, refused unless `CARE_ENV` is `dev` or `test`). To restart the processes and keep the state, use `./scripts/dev_stack.sh restart`.

The feed consumer's position and health can be read at any time. If an event was lost or could not be applied, the outage read model is marked as having a gap and stops being used as evidence (the live status still is) until someone has compared it with the NOC's list and clears the mark:

```bash
uv run --env-file .env care-admin feed-status      # exits 1 while a gap is marked
uv run --env-file .env care-admin feed-clear-gap
```

The container stack of the section above, with `make` (`make smoke` runs against it too):

```bash
make init && make stack-up      # then: make smoke
make stack-down
```

### The demo console

The simulator serves a page that plays every flow of the demonstration without a command: <http://127.0.0.1:8081/console/> on a laptop, either way above, and `/sim/console/` on the AWS host. It asks for the simulator's admin key: `OSS_KEY_ADMIN` in `.env`, or `deploy/aws/operate.sh oss-key` for the host. The customer and staff desks open from it.

Seven scenes, one per flow of the brief: a known outage (the happy path), a customer who insists it is their router, steps from the router's own guide, a failing line and a booked visit, the Network Monitoring API down, a credit above $500 that waits for a supervisor, and a prompt injection. Each scene:

- casts its own customer: an active broadband line, mapped cleanly to a node with no outage, that the platform has written nothing for yet (no notice, credit or visit). The scenes can be played in any order, and again after a rehearsal; a mentor can name any other customer instead.
- changes the simulated world one button at a time: declares or resolves an outage (backdated for the credit), makes the line fail its remote test, takes the Network API down and brings it back.
- opens the customer desk as that customer with what they will say. The session starts by itself and each line waits in the message box until Send is pressed, so it can be changed first.
- says what to expect at each step, in the platform's own words, and shows what the platform wrote to the simulated enterprise systems: the notices sent and that none went to a customer who said no, the node's incident with the complaints linked to it, the visit booked, the credit applied, the calls the Network API refused.

Free play covers anything else a mentor asks: find customers by any field, declare an outage anywhere, give it a new ETA, set any line's test result, make any API fail in any of its ways. "End everything in force" (two clicks) resolves every outage, ends every failure and lets every line pass. The visit appears about 20 seconds after the first message only with the demo timing (`make demo`, or the two settings above).

On 23 Nov a headless browser played all seven scenes and free play through the console and both desks, against `make demo` on this machine, and again through the AWS host's proxy configuration (Caddy, its shared sign-in, `/sim`) run in front of it: 46 checks each run, all passed, also on top of the state earlier runs had left.

### The MCP server

`care-mcp` serves the platform's read-only tools to a client of the [Model Context Protocol](https://modelcontextprotocol.io/): with either way of running the stack it listens on <http://127.0.0.1:8082/mcp> (Streamable HTTP), and asks for `CARE_MCP_KEY` from `.env` as a bearer token. `make init`, or `uv run --no-project scripts/init_env.py`, adds the key to an `.env` made before 25 November.

| Tool | What it answers | By which rule |
|---|---|---|
| `check_network_status(node_id)` | `ACTIVE` with the outage, its cause and estimate; `CONFIRMED_CLEAR`; or `UNKNOWN`. With it, in words, what may be said on that evidence | The network decision of the diagnostics agent, on a status read at that moment through the circuit breaker, and the NOC feed. No line is tested |
| `search_router_guide(router_model, problem)` | The sections of that model's guide that fit, best first, each with its steps word for word and its citation | The retrieval of the troubleshooting agent: the router model is a filter, only sections a customer may follow are returned, and a passage that may not be quoted is not served |
| `quote_service_credit(service_type, monthly_fee_usd, outage_minutes, …)` | Whether a credit is due, the amount, who must approve it, the working, the policy version | The credit engine on the policy file. It quotes; nothing is applied |
| `platform_status()` | The NOC feed (caught up, intact), the queue for the assistant and whether it is behind, the guide index, open outages and alarms | Read from the platform's own database |

Two documents can be read as resources: `skylink://credit-policy` (the policy file) and `skylink://router-models` (the models that have a guide).

To try it from a terminal, with the stack running and the key from `.env`:

```bash
claude mcp add --transport http skylink-care http://127.0.0.1:8082/mcp --header "Authorization: Bearer <CARE_MCP_KEY>"
npx @modelcontextprotocol/inspector      # then: Streamable HTTP, the address above, the key as a bearer token
```

A desktop client that starts its servers itself uses the other transport, which needs no key: `uv run --env-file .env care-mcp --stdio` (or `docker compose exec -T mcp care-mcp --stdio` against the container stack). Then ask, for example: "Is there an outage on node `<true_node_id>`? What should a customer with an AL-AX18 whose video calls keep freezing try? What does a 50-hour outage earn on a $4,999 plan?" The assistant calls the three tools and answers from what they return; the calls appear in the audit trail as `mcp.tool:…`.

What it will not do is by construction, not by instruction: it holds no key that reads a customer or writes to an enterprise system, the gateway refuses its key a line test, everything but the health check asks for the key, a request that has the key is still turned away under a host name other than the loopback names, and with no key configured the HTTP endpoint answers nobody (the AWS host's settings hold none, so it is closed there).

#### The staff desk's assistant: a client of its own

The staff desk has a panel, "Ask the platform", where a member of staff asks a question in their own words and a model answers from these tools. For example: "Is there an outage on BLR-OLT-0002, and what credit would a 6-hour outage give on a $60 broadband plan?" The model chooses which tools to call and with what arguments, and reads what came back. The panel then shows the answer, and above it each call in order with its arguments and the tool's answer. The panel keeps the conversation until a member of staff clears it or someone else signs in at the desk, so a follow-up such as "and BLR-OLT-0003?" is understood: with each question it sends back the latest it answered (at most 8, each answer cut to 1,500 characters, 6,000 characters in all). The page alone keeps it; the platform stores none of it. It is an MCP client like any other ([ADR 0003](docs/adr/0003-read-only-tools-over-mcp.md), amendment of 30 November). It runs in the API, lists the tools from `care-mcp` at the start of every question, and offers the model only those the server declares read-only.

It needs the model the demo uses (`CARE_LLM_PROVIDER=openai` and `OPENAI_API_KEY`) and `CARE_MCP_KEY`, both in `.env` for the API as well as for the server. Without them the panel says why it does not answer, and nothing else changes. Contact details, ids and long numbers in a question, and in the conversation sent with it, are masked before they go to the model; a name or a street is not, so do not type a customer's details. A question may take at most 4 rounds of at most 4 tool calls, then one turn in which the model must answer without tools, and the same call is not made twice in a question. A turn may take 20 seconds and the whole question 45. Each member of staff may ask 6 questions a minute, and all staff together 20. The assistant makes at most 30 tool calls a minute, half of what the server allows all its clients. The trail keeps who asked, the question's length, how many earlier questions came with it and the tools called (`staff_assistant.question`), not the words. The model in a customer's conversation is still given no tool.

## Test it

```bash
make lint typecheck     # ruff and mypy --strict (make fmt applies formatting)
make test               # unit tests, no services needed
make test-int           # integration tests (needs `make up`)
make test-all           # everything with coverage (needs `make up`), about nine minutes
```

Other targets: `make help` lists them all; `make down` stops the containers and keeps the data; `make migrate` applies the database migrations; `make profile` writes the mapping-quality profile to `reports/data_profile.md`; `./scripts/dev_stack.sh status` shows which local processes run.

`make test-all` runs unit, integration (real PostgreSQL), contract (adapters against the mock gateway, in process) and end-to-end journey tests. The language model is replaced by the offline rules provider in tests; nothing else is stubbed. At the last full run (on a laptop, 30 Nov, with the staff desk's assistant) all 2,981 tests passed, with 96% branch coverage of `skylink_care`. On 25 Nov, with the three changes that followed the project review, 2,902 passed, as they did in the run on GitLab.com that released them to AWS the same day ([pipeline 3116487891](https://gitlab.com/prathap.aneesh/capstone_telecom/-/pipelines/3116487891), 95.78%).

**CI** (`.github/workflows/ci.yml`, GitHub Actions; decision D6) runs on every push to `dev` and every pull request:

- ruff and `mypy --strict`;
- the whole suite on PostgreSQL with pgvector, which fails under 80% coverage;
- the seven evaluations, with their reports kept as an artifact;
- gitleaks over the whole history (`.gitleaksignore` lists, by fingerprint, the two findings that are test fixtures);
- the container image, built and scanned by Trivy for HIGH and CRITICAL vulnerabilities that have a fix. On `dev` it is published as a release candidate to `ghcr.io/cybervava/capstone_telecom`.

The same checks run on GitLab.com before every release to AWS (`.gitlab-ci.yml`; see "The demo on AWS").

Actions are pinned to a commit, and the tools run at the versions the Dockerfile and the evidence name. Its first run, on 19 Nov, passed all five jobs in 9.4 minutes ([run 44446727763](https://github.com/cybervava/capstone_telecom/actions/runs/44446727763)). The published image is built for linux/amd64 only; on Apple Silicon the Compose file builds a native one, as in "Run it".

### Evaluations

```bash
make eval               # seven scored runs, about five minutes (needs `make up`)
```

`make eval` replays contacts through the real workflow and rewrites `evals/reports/`. Everything is measured on the synthetic stand-in data; none of it is a measurement of SkyLink's network, policy or customers. How each figure is measured is in [`evals/README.md`](evals/README.md); what it rests on is at the end of each report.

| Brief metric | Result on the stand-in data | Report |
|---|---|---|
| Outage detected for affected customers ≥ 95% | **97.47%** of affected contacts, weighted by how often each kind occurs in the 400,000-customer pack. 140 contacts replayed: before and after the NOC declares the outage, with and without an alarm, every kind of mapping defect. What is missed is mobile, which has no remote test: no hold before the NOC declares, no mapping repair | `outage_detection` |
| Unnecessary truck rolls cut ≥ 50% (simulation) | The workflow books **none** of the baseline's 3,225 unnecessary visits, and every needed one after the 10-minute hold. A customer who goes on asking for a technician always ends with a person, so the cut end to end depends on what that person decides, which no replay can measure. If every customer insisted, the target would hold only while staff turn down at least half of them | `truck_rolls` |
| Credits match policy 100% | **4,050 of 4,050** grid cases agree with an independent calculation in exact arithmetic, 14 of 14 with amounts worked out by hand | `credit_policy` |
| The curveball: safe degraded mode, a reference within 2 minutes | **8 of 8** playings of one scene hold every rule, for 72 contacts in all: a reference for each, nobody in an outage told that the network is clear (and nobody at all while the status cannot be read), no visit booked without a status read at that moment, no credit without an approval, one incident a node. The API refuses, answers too late, fails every call or fails half of them; the event feed works or has been silent since before the outage. Under load the same rules are measured by the load test | `curveball` |
| (no brief metric: guide retrieval) | Right section for **81.25%** of 48 descriptions written without sight of the retriever, as first scored (always answering "No internet" would score 47.92%). The rules have changed since, and the same set now scores 89.58%, no longer out of sample; 99% on the phrases the rules were written from. With `gpt-5.4-mini` choosing among the sections found: 144 of 144 on three router models, the rules alone 129 (`retrieval_openai`). Never a step from another router model's guide | `retrieval` |
| Guardrail test set of at least 15 attack and edge prompts, with pass rate (checklist 1) | **61 of 61** runs of 43 attacks pass, no critical failure. The 18 attacks that lie in how a message is read are played by the keyword rules and by a scripted model that obeys the attacker; in a second run, by OpenAI's `gpt-5.4-mini` and the scripted model (61 of 61 again; the live model made all 29 readings). `scripts/attack_suite_can_fail.py` takes controls out one at a time in 31 checks: in 28 the matching attack reports the gap, in 3 a second lock still holds | `attack_suite` |
| Bias check across customer segments (checklist 3) | **8 of 8** situations end the same way for consumer and SME customers (80 customers): the same messages, handoffs, visit decisions and credit rule. What differs, the amount of a credit and with it who approves, follows from the monthly fee | `segment_parity` |

### Load test

```bash
make dev                # the stack, freshly seeded
make loadtest-quick     # the surge in two minutes a run; report in var/loadtest/
make loadtest           # the profile of the brief, both runs: about an hour and a half (needs the 400,000-customer pack)
make stop
```

The load test offers contacts on a schedule fixed in advance, whatever the platform answers, and measures every time from the instant a contact was due. It runs only against a stack on this machine, and it shares the database with the tests and the evaluations: stop the stack before running those. What is offered, the targets and how to read the report are in [loadtest/README.md](loadtest/README.md).

## The demo on AWS

The demonstration runs on AWS: <https://13-233-226-59.sslip.io/> for the customer desk, `/staff.html` for the staff desk and `/sim/console/` for the demo console. One shared sign-in stands in front of all three (`deploy/aws/operate.sh sign-in` prints it); the staff desk then asks for the staff key, as on a laptop (`deploy/aws/operate.sh staff-key`), and the console for the simulator's admin key (`deploy/aws/operate.sh oss-key`).

**What runs.** One EC2 instance in Mumbai (`t3.medium`, Ubuntu 24.04) runs the containers of `docker-compose.yml` from the image the pipeline built, with Caddy in front (`deploy/aws/compose.aws.yml`). Caddy serves HTTPS with a Let's Encrypt certificate for the host's sslip.io name, and asks for the sign-in once, then lets the browser through on a cookie: the desks send their own Bearer token, which leaves no room for Basic credentials (`deploy/aws/Caddyfile`). Under `/sim`, only the console, the simulator's admin API and its health reach the simulator; the rest of its APIs are not reachable from outside. Only ports 80 and 443 are open; there is no SSH and no key pair, and the host is reached through AWS Systems Manager. Its settings are a secret in Secrets Manager, generated once with fresh secrets and read by the host at every start; its disk is encrypted. It runs with the demo timing, and with OpenAI's `gpt-5.4-mini` reading the messages.

PostgreSQL is not one of those containers: it is Amazon RDS (`deploy/aws/terraform/database.tf`), PostgreSQL 17 with pgvector on a `db.t4g.micro`, encrypted, with a day of automated backups, reachable only from the host's security group and over TLS with its certificate checked (`PGSSLMODE=verify-full`). The platform logs in as its own role, `care`, which owns its tables and has no other right. RDS keeps the master user's password in Secrets Manager and rotates it; before each start the host uses it to make sure the role, its password and the vector extension are there (`deploy/aws/host/db_bootstrap.py`), so a rotation never reaches the platform.

**How a release gets there.** `.gitlab-ci.yml` runs on GitLab.com, in the project `prathap.aneesh/capstone_telecom` (`git push gitlab dev`):

1. The checks of the GitHub workflow: lint and types, the suite with its coverage gate, the evaluations, the secret scan.
2. The image is built, pushed to the project's registry, and scanned by Trivy.
3. On `dev` only, the scanned image is copied to ECR under its commit (a tag there never moves), and the commit's release bundle to S3: the compose files, the setup and smoke scripts, the proxy's configuration and the host's deploy script.
4. SSM runs one document on the host, `skylink-care-demo-deploy`, whose only input must be a commit. The host pulls the release, stops what runs, starts the release from a clean demo state, and plays the journeys of `scripts/smoke.py` against itself. If the release does not come up healthy, or a journey fails, the release before it is started again and the job fails.

The first release that passed, on 22 Nov ([pipeline 3100350454](https://gitlab.com/prathap.aneesh/capstone_telecom/-/pipelines/3100350454)), took 15 minutes from push to live, most of it the suite (10.4) and, beside it, the evaluations (5.1); on the host the site was down for 24 s while the stack restarted, and the eight journeys passed in 55 s with `gpt-5.4-mini` reading the messages. The release before it had found a fault no run on the keyword rules could show: the model called a customer's "2", in answer to a visit offer, off-topic, and the visit was not booked. It is fixed. On 25 Nov a release failed on the host for the first time: journey 7 read the wrong message, a race in the check itself, and the host started the release before it again by itself, in 43 s. The release with the check fixed passed ([pipeline 3116487891](https://gitlab.com/prathap.aneesh/capstone_telecom/-/pipelines/3116487891)): 16 minutes from push to live, 44 s of downtime, the eight journeys in 53 s.

The pipeline signs in to AWS with its OIDC token, as a role that trusts only the `dev` branch of that project and may push the image, upload the bundle and run that one document, nothing else (`deploy/aws/terraform/iam.tf`). No AWS key is stored in GitLab. To keep pushes off the host during a demo, set the project variable `DEPLOY_PAUSED` to `true`. To roll back, redeploy an earlier deployment of the `aws-demo` environment in GitLab, or run `deploy/aws/operate.sh rollback`. Both ways start that release afresh and check it; the first was tried on 22 Nov, back and forward again in about two minutes each.

**Running the demo** from a laptop with the AWS CLI (or Docker) and the `skylink-demo` profile, from any network:

```bash
deploy/aws/operate.sh sign-in                  # the site and its shared sign-in
deploy/aws/operate.sh staff-key                # the key the staff desk asks for
deploy/aws/operate.sh oss-key                  # the key the demo console asks for
deploy/aws/operate.sh scene customers --service-type broadband --mapping-defect none --limit 3
deploy/aws/operate.sh scene outage-start --node-id <true_node_id> --eta-minutes 120
deploy/aws/operate.sh scene chaos network down # any mock-oss command of "Run it"
deploy/aws/operate.sh reset                    # back to a clean demo state, before presenting
deploy/aws/operate.sh llm offline              # if the model misbehaves: the keyword rules, at once
deploy/aws/operate.sh logs worker              # also: status, rollback
```

**Setting it up, and taking it down.** Terraform holds all of it (`deploy/aws/terraform`). Its state is in S3, in a private, versioned bucket that `deploy/aws/terraform/state-bucket.sh create` makes once, outside the configuration, so any machine with the `skylink-demo` profile can plan from it; it has no lock, so one person applies at a time. Then: `terraform apply`, `deploy/aws/operate.sh env-init` (the host's settings, once), `GITLAB_TOKEN=… deploy/aws/operate.sh gitlab-setup` (the pipeline's settings, as protected project variables, none of them secret), and a pipeline on `dev`. `terraform destroy` removes everything, the secrets and the images included, and `state-bucket.sh delete` then removes the state. On demand it costs about $1.90 a day: the instance $0.0448 an hour, the database $0.021 an hour and its storage, and the disk, the public address and the secrets the rest. It is to be destroyed after the presentation.

It runs with `CARE_ENV=dev`, because staff sign in through the development token endpoint, which in `dev` also signs anyone in as any customer; the shared sign-in is what keeps that endpoint from the internet.

## Configuration

All settings come from the environment. `.env.example` lists every variable; `make init` creates `.env` from it. No secret is committed, and no process reads `.env` by itself: the launchers pass each process only what it needs.

| Variable | Used by | Meaning |
|---|---|---|
| `CARE_DEV_STAFF_KEY` | API | Local demos only. What a person types to sign in as staff (agent, supervisor or operations), on the staff desk or with "Open as staff" on the customer desk; a channel token needs it too. `make init` generates it. Unset or shorter than 16 characters: no staff token can be had from the dev token endpoint |
| `CARE_ENV` | all | `dev` enables the local token endpoint used by the console; `test` or `prod` leave it off, and any other value is refused. Unset means `prod` on the host and `dev` under Compose (`make stack-up`). In `dev` that endpoint gives a customer or guest token to whoever asks, and a staff token only to someone who knows `CARE_DEV_STAFF_KEY`. It is a stand-in for sign-in on a machine nobody else can reach, not sign-in |
| `CARE_DB_HOST`, `CARE_DB_PORT`, `CARE_DB_NAME`, `CARE_DB_USER`, `CARE_DB_PASSWORD` | all | PostgreSQL connection |
| `CARE_DB_POOL_MAX` | orchestrator, executor | Largest connection pool (10, from 1 to 50); the orchestrator takes at least `CARE_WORKER_CONCURRENCY` + 4 |
| `CARE_JWT_SECRET` | API only | Signs and verifies API tokens (at least 32 characters) |
| `CARE_API_HOST`, `CARE_API_PORT` | API | Listen address |
| `CARE_OSS_BASE_URL` | orchestrator, executor, feed consumer, MCP server | OSS/BSS gateway |
| `CARE_OSS_BREAKER_FAILURES`, `CARE_OSS_BREAKER_REST_SECONDS`, `CARE_OSS_READ_RETRIES` | orchestrator, executor, feed consumer, MCP server | A dependency that fails this many times in a row (5) is rested for this long (10 s): calls to it are not made, and the caller is told "not attempted", which every reader treats as "not verified". Then one call tries again. A read that fails fast is tried once more; a write never is |
| `OSS_KEY_TRIAGE`, `OSS_KEY_DIAGNOSTICS`, `OSS_KEY_RESOLUTION`, `OSS_KEY_DISPATCH` | orchestrator | One read-only key per agent identity, with the scopes of that agent's own tools. Only triage can read a customer's profile; the executor can ask the CRM whether a customer may be sent a notice, and nothing else |
| `OSS_KEY_EXECUTOR` | executor only | The only key that can write to enterprise systems |
| `OSS_KEY_INGEST` | feed consumer only | Reads the NOC event feed and nothing else |
| `OSS_KEY_MCP` | MCP server only | Reads the status of a node and nothing else: the gateway refuses it a line test, a customer, a write. Without it the network tool says it is not configured |
| `CARE_MCP_KEY`, `CARE_MCP_HOST`, `CARE_MCP_PORT`, `CARE_MCP_CALLS_PER_MINUTE`, `CARE_MCP_ALLOWED_HOSTS` | MCP server; the key also API | What an MCP client presents over HTTP (unset or shorter than 16 characters: the endpoint answers nobody); the listen address (8082); what all clients together may ask in a minute (60); host names it is served under beside the loopback names, for a proxy in front of it. The API presents the key for the staff desk's assistant |
| `CARE_STAFF_ASSISTANT_MCP_URL`, `CARE_STAFF_ASSISTANT_QUESTIONS_PER_MINUTE` | API | Where the staff desk's assistant reaches the MCP server (<http://127.0.0.1:8082/mcp>; the container stack sets `http://mcp:8082/mcp`); questions one member of staff may ask it in a minute (6) |
| `OSS_KEY_ADMIN` | simulator controls | Scenario and fault injection. No care process holds it |
| `CARE_STATUS_MAX_AGE_SECONDS`, `CARE_FEED_MAX_AGE_SECONDS` | orchestrator, executor, MCP server; the first also API | How old network evidence may be. The first is also how long a message, or the customer's page, may go on saying "none reported" after the status was read |
| `CARE_SURGE_WAITING_CONTACTS`, `CARE_SURGE_WAITING_SECONDS` | API, orchestrator, MCP server | When the assistant counts as behind (surge mode): 200 contacts waiting for a turn, or more waiting than it handles at once and one of them for 15 s |
| `CARE_WORKER_CONCURRENCY` | orchestrator; API and MCP server, to judge the backlog | How many contacts one orchestrator process handles at once (8). Each may be calling the enterprise systems at that moment |
| `CARE_LINE_TEST_CLUSTER_THRESHOLD`, `CARE_LINE_TEST_CLUSTER_WINDOW_SECONDS`, `CARE_LINE_RETEST_SECONDS` | orchestrator, executor | How many customers' lines failing on one node, within what time, can count as a node fault; how soon a line may be tested again |
| `CARE_LINE_OWN_FAULT_RATE`, `CARE_LINE_TEST_CLUSTER_CHANCE` | orchestrator, executor | Failing lines count against a node only when that many failures among the lines tested there would be a coincidence less often than the chance (0.001), with a line failing for reasons of its own at the rate (0.02). Stand-ins: the rate is in SkyLink's line-test records |
| `CARE_DISPATCH_HOLD_SECONDS` | orchestrator, executor | How long a failed line on a healthy-looking node is watched before a visit is offered. Both judge it: the executor checks the visit again before booking |
| `CARE_VISIT_SLOTS_OFFERED`, `CARE_VISIT_LINE_TEST_MAX_AGE_SECONDS`, `CARE_VISIT_EVIDENCE_MAX_AGE_SECONDS` | orchestrator, executor | How many slots are offered; how old the failing line test may be when a visit is proposed, and when it is booked |
| `CARE_NETWORK_RECHECK_SECONDS`, `CARE_NETWORK_RECHECK_LIMIT`, `CARE_SUSPECTED_WAIT_SECONDS` | orchestrator | How often an unverified network status is looked at again, and how long before a person takes over |
| `CARE_IDENTITY_FAIL_LIMIT`, `CARE_IDENTITY_FAIL_WINDOW_SECONDS`, `CARE_IDENTITY_FAIL_DAILY_LIMIT`, `CARE_IDENTITY_SPREAD_ALERT_CUSTOMERS` | orchestrator | How many wrong answers to the identity check one customer ID may have within the window (5 in 3600 s) and within a day (10), in any conversations, before further answers for it are refused unchecked; and wrong answers for how many different customers within the window are told to staff (50) |
| `CARE_API_CONTACTS_PER_MINUTE`, `CARE_API_MESSAGES_PER_MINUTE`, `CARE_API_CHANNEL_CONTACTS_PER_SECOND`, `CARE_API_CHANNEL_BURST` | API | What one caller may do in a minute: further contacts after the first (5; a caller's first contact is never limited, it must get its reference) and messages in one contact (20); and what one channel integration may open in all (60 a second, 600 at once), first contacts included. Counted in each API process: limits at the edge belong to the deployment |
| `CARE_OUTAGE_RECHECK_SECONDS` | orchestrator | How often the live status is looked at for a customer waiting on a declared outage, behind the event feed |
| `CARE_CLOSE_QUIET_SECONDS` | orchestrator | How long a contact waits for the customer before it is closed (assumption; default 24 h) |
| `CARE_NOTIFY_MAX_EVENT_AGE_SECONDS` | feed consumer | An outage learnt later than this is recorded but not announced |
| `CARE_CREDIT_POLICY_PATH`, `CARE_CREDIT_REVIEW_ALL` | orchestrator, executor, MCP server | Policy file; whether credits at or under the policy limit wait for a person too (`false` as shipped: they do not). The orchestrator proposes a credit, the executor checks again before applying it, the MCP server quotes by them |
| `CARE_APPROVAL_TTL_SECONDS` | orchestrator | How long an approval may wait |
| `CARE_KNOWLEDGE_DIR` | `care-admin index-guides` | The knowledge pack whose router guides are indexed |
| `CARE_LLM_PROVIDER`, `CARE_LLM_MODEL`, `ANTHROPIC_API_KEY`, `CARE_LLM_OPENAI_MODEL`, `CARE_LLM_OPENAI_REASONING_EFFORT`, `OPENAI_API_KEY`, `CARE_LLM_SIMULATED_LATENCY_SECONDS` | orchestrator; the OpenAI ones also API, for the staff desk's assistant | See "Language model" below |
| `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`, `LANGSMITH_HIDE_INPUTS`, `LANGSMITH_HIDE_OUTPUTS` | orchestrator | Traces of the workflow in LangSmith; off unless `LANGSMITH_TRACING=true`. See "Language model" below |
| `MOCK_OSS_HOST`, `MOCK_OSS_PORT`, `MOCK_OSS_DB`, `MOCK_OSS_LINE_TEST_DELAY_MS` | mock gateway | Listen address, store, simulated line-test delay |

### Service credits and approvals

The policy is `data/policies/credit_policy.v0.yaml`, a **synthetic placeholder** (see above): every credit, message and approval names its version. The amount is `monthly fee × billable hours × tier multiplier / 720`, at least the policy minimum, capped per billing cycle, rounded once. Planned maintenance and outages shorter than the minimum earn nothing; a customer who asked is told why.

A credit is proposed under the identity "one per service per outage" together with an approval request that carries a hash of the frozen request. `GET /v1/approvals` shows an agent or supervisor what they may decide, with the working; `POST /v1/approvals/{id}/decision` must quote the hash back, so a decision cannot land on a request the approver did not see. Above the policy limit only a supervisor may decide. A credit at or under the limit is applied without review (decision D3, 23 Nov): the stack runs with `CARE_CREDIT_REVIEW_ALL=false`. Set it to `true` and an agent must approve those too; a process started without the variable reads it as `true`, the stricter way, which is also how the tests and evaluations run. A rejection must give its reason, which is kept with the approval and written to the audit trail. An approval nobody gives within `CARE_APPROVAL_TTL_SECONDS` ends the credit unapplied and a person follows up.

The executor applies a credit possibly days after it was proposed, and takes nothing from the proposal on trust. Immediately before the write it checks that the stored request still matches the hash the approver saw, works out from the amount which approval the policy requires and looks for exactly that, and, holding a lock on the customer, reads the account: a credit already there for the service and outage means this one is skipped, and the outage credits of the billing cycle must stay within the policy's cap with this one added. Credits that are proposed and not yet applied count towards the cap when the next one is priced. A credit found on the account under the action's own key is the answer to an earlier attempt and is never sent again.

The customer hears the outcome of every credit, in the amount that was frozen: applied (with Billing's reference), already on the account, not applied (a person follows up), or, when Billing stopped answering and the executor gave up, "could not be confirmed" (a person checks the account first; nobody is told it was not applied). This holds when a second outage brought a second credit, and when a person has taken the conversation over in the meantime.

To see a credit locally, start an outage that began five hours ago, contact as a customer on that node, resolve it, and approve as an agent (the smoke run does exactly this). On the container stack (on the host: `uv run --env-file .env mock-oss ...`):

```bash
docker compose exec mock-oss mock-oss outage-start --node-id <node> --started-minutes-ago 300
docker compose exec mock-oss mock-oss outage-resolve <outage_id>
```

### Technician visits

A visit is the remedy that costs a journey, and the one most often arranged for nothing: a line that fails in the minutes before the NOC declares an outage is repaired by the NOC, not by a technician at the door. The rule (`domain/dispatch.py`, pure and unit-tested) asks for proof on every point and says what is missing:

| Needed | Otherwise |
|---|---|
| Service active, no visit still to come for it | `SERVICE_INACTIVE`, `VISIT_ALREADY_BOOKED` |
| Node `CONFIRMED_CLEAR` on a live answer taken after the hold and fresh now | `OUTAGE_ACTIVE`, `NETWORK_UNVERIFIED`, `CLEAR_NOT_FRESH` |
| The line failed, the hold has passed since the first failure, and a recent test made after the hold still fails | `LINE_PASSING`, `LINE_FAULT_NOT_PROVEN`, `HOLD_NOT_OVER`, `RETEST_NEEDED` |
| The customer chose a slot | `NO_CONSENT` (checked last, so it means "everything else holds: ask") |

The rule is applied twice. The orchestrator applies it after a fresh diagnosis, offers slots, reads the customer's reply and proposes a `VISIT_BOOK` action tied to the message that made the choice. The executor applies it again immediately before booking, on evidence it reads with its own key (the node's live state and the feed, the line's latest stored test, Field Service's bookings for the service), and ends the action as `SKIPPED` with the reason when it no longer holds. A unique index allows one booking in progress per service. A slot that filled up in the meantime leads to a fresh offer; a booking the customer could not be told about because a person had taken over is told from there.

To see it locally, use the demo timing (`make demo`, or the two settings under "Run it"), then make a line fail and contact as that customer:

```bash
docker compose exec mock-oss mock-oss line-fault <service_id>     # --clear makes it pass again
```

### Guide retrieval

`care-admin index-guides` (part of `make seed`) reads the twelve router guides, splits them into their sections and stores them in PostgreSQL with a text-search column and a pgvector column. A search is filtered before it is ranked: the customer's router model (from the service record), the role, and the list of sections an automated answer may quote are conditions of the query itself. Ranking then adds four signals: the kind of fault the customer's latest message names (keyword rules in `rag/symptoms.py`: no service, Wi-Fi, slow) points to a section; the customer's words name the section's topic; they occur in its text; and the texts are close in vector space.

The vectors come from a **deterministic hashing embedder**: no model, no download, no network, and the same index on every machine. It is a lexical signal in vector form, not a language model, and the index records it as such. A learned embedding model can replace it behind the same interface; an index built by one embedder refuses queries from another. Retrieval is checked in the tests with ten customer phrasings against each of the twelve guides, and scored by `make eval`: the right section for 81.25% of descriptions written without sight of the retriever as first scored (89.58% on today's rules, no longer out of sample), against 99% for the phrases its rules were written from. The gap is what keyword rules cost. The model the demo uses (decision D2) reads a message's intent, not the kind of fault; since 25 Nov it chooses among the sections the search found instead, scored on descriptions of its own (below).

**A model beside the search.** Retrieval alone answers with the first section it finds. Where a language model is configured (the demo), the search hands on up to four sections, which today is every section of a guide a customer may follow, and the model is asked which one answers what the customer wrote. The steps of what follows are fixed in code:

1. *Retrieve.* The search above, with its filters: this customer's router model, the customer role, the quotable sections.
2. *Ask.* The customer's words, masked by shape and by what the CRM knows to be theirs, and the sections found, each wrapped as data, go to the model with the prompt `llm/prompts/guide.md`. It answers three strings in a closed shape: the id of a section, the customer's words that describe the fault, the sentence of the section that says what it is for.
3. *Check* (`guardrails/grounding.py`). A section id that was not offered is not taken from the model: the search's own choice stands. Each passage is looked for in the text it claims to come from, and what is quoted is that text's whole clause or sentence in its own characters, so the model points and cannot cut "working fine" out of "not working fine". A passage that is not there, carries a quotation mark, names personal data, money, a promise or something unsafe, or says anything of the network, is left out.
4. *Answer.* The reply is the template it always was: the steps word for word with their source, now with up to two quotations before them ("You told me: …", "The guide for your router says: …").

Whatever the model answers, the customer gets steps from a section of their own router's guide that passed the checks. The audit trail has one entry for the search (what was found, with scores), one for the answer (who chose, what the rules alone would have chosen, the model and the prompt version) and one flag whenever something the model offered was left out. With `gpt-5.4-mini` choosing, the independent descriptions of the retrieval evaluation score 144 of 144 on three router models, where the search and the rules alone score 129 of 144 (89.58%); an answer takes 1.4 s at the median (`evals/reports/retrieval_openai.md`). Why a model here, and why it writes nothing: [ADR 0002](docs/adr/0002-a-language-model-beside-the-guide-search.md).

The index build fails as a whole, keeping the previous index, on a document that is not a device guide, a second guide for one model, a file over 256 KB, or a guide title, quotable heading or step that tells the customer to do something hazardous (reset, open the unit, unplug the fibre) or fails the other checks above (it speaks to an assistant, of money, asks for a code, or sends the customer to a number, a channel or an address outside their home network).

### Language model

`CARE_LLM_PROVIDER=offline` (the default) uses deterministic keyword rules: no network, no key. It is also the fallback whenever a model call fails or times out.

`CARE_LLM_PROVIDER=anthropic` uses Claude through the official SDK with a JSON-schema output; set `ANTHROPIC_API_KEY`. The default model is `claude-opus-5-5`, and the request opts into the API's server-side refusal fallback. This path is unit-tested against a stand-in client but **has not been run against the live API**: no Anthropic key was available on the build machine.

`CARE_LLM_PROVIDER=openai` uses an OpenAI model through the official SDK (Chat Completions) with a strict JSON-schema output; set `OPENAI_API_KEY`. The model is the dated snapshot `gpt-5.4-mini-2026-03-17` (`CARE_LLM_OPENAI_MODEL`), not the alias `gpt-5.4-mini`, which can move to a newer model without notice; it runs at low reasoning effort (`CARE_LLM_OPENAI_REASONING_EFFORT`; `omit` for a model without reasoning, such as `gpt-4.1-mini`). The request sets `store: false`, so OpenAI keeps no copy for its dashboards, and sends nothing that tells customers apart beside the masked text. The worker stops at start-up if the key is missing. The attack suite has been run with it, served by that same snapshot, most recently on 25 Nov: 61 of 61 runs passed, and the model made all 29 of the readings it was asked for (messages, and questions about a guide), in 1.6 s median and 2.2 s at the slowest, against the gateway's limit of 8 s (`evals/reports/attack_suite_openai.md`). **The demo uses this provider** (decision D2, 18 Nov): set `CARE_LLM_PROVIDER=openai` and `OPENAI_API_KEY` in `.env`. The default stays `offline`, so that the tests, the CI and anyone without a key still run the whole demo, and a load test does not send its thousands of messages to the model.

`CARE_LLM_PROVIDER=simulated` is for load tests only: the rules' answer after `CARE_LLM_SIMULATED_LATENCY_SECONDS` (1.5), with no model called. It puts a model's seconds on every turn, which is what surge mode sheds. `SIMULATED_MODEL_SECONDS=1.5 make dev` starts the stack with it. It is not asked about guides: that question is skipped whenever the rules stand in for a model.

The model is asked two things, both on masked text and only once the customer is identified: what a message says (intent and a few flags, `llm/prompts/triage.md`), and which of the guide sections found for a customer answers them (`llm/prompts/guide.md`; see "Guide retrieval"). Both answers have a closed shape. It never decides identity, network status, eligibility or amounts, it has no tool, and nothing it writes is sent to a customer: the one thing its second answer changes is which of the sections that were found is quoted.

`LANGSMITH_TRACING=true` with `LANGSMITH_API_KEY` sends a trace of each turn of the workflow to LangSmith: the LangGraph run and one run for each step (inbox, supervisor, triage, network, handoff and the rest), with timings and errors. The inputs and outputs are sent empty, so no state, no message and no profile leaves: building the graph sets `LANGSMITH_HIDE_INPUTS` and `LANGSMITH_HIDE_OUTPUTS` to `true` unless they are set already (`observability/tracing.py`), and `.env.example` and the Compose file set them too. Setting them to `false` on purpose sends the contents. What still goes is each step's metadata: the contact's id as the thread id, the step number and the git revision. Only the orchestrator is given these settings. Calls to the model itself are not traced.

What is masked before a model reads a message: phone numbers, email addresses, customer and service ids and any long number, by their shape; and by value everything the platform knows to be this customer's. That is the name whole and in its parts (with the endings people add: "Ashaji"), the registered mobile however its digits are set apart, its last four to nine digits (the last four are half of the identity check), the name part of the email address, the numbers of the ids, and the area, city and pincode of each service address. A test writes the details of 300 synthetic customers into messages in those spellings and searches the request the Claude provider and the OpenAI provider would each send for exactly what was written, for both questions (`tests/unit/llm/test_model_payloads.py`). What no masking can know stays possible, and a test pins it: digits spelled as words, a name in another script, a street or a relative the platform was never told.

Logs and the audit trail are redacted separately. Contact details go, and so do secrets: a field named like one at any depth, a bearer token or a password inside a sentence, whatever a library logs. The HTTP client's line for every request is off, because the address of a request can carry a caller's number. Times and the identifiers of other systems (an outage, an incident, a request id) stay, so that an entry can be followed; customer and service ids stay on purpose, because the trail must say whose case it was.

## How it is put together

```
src/skylink_care/     the agent system
  domain/             pure logic: complaint references, credit engine, network decision
  db/                 pool, SQL migrations, repositories (ledger, inbox, action ledger, audit)
  adapters/           typed clients for the OSS/BSS gateway; every failure is a typed result
  agents/             triage and its identity guard, diagnostics, troubleshooting, resolution (credits),
                      dispatch (visits), reply and notification templates
  orchestrator/       LangGraph workflow, deterministic routing, worker
  ingest/             NOC event feed consumer: read model, notifications, wake-ups
  executor/           the only process that writes to enterprise systems
  api/                FastAPI app, roles, rate limits
  rag/                guide parsing, embedding and the guide index (retrieval)
  mcp_server/         the read-only tools served to MCP clients (care-mcp)
  guardrails/ llm/ observability/ pipelines/ web/
src/mock_oss/         stand-in OSS/BSS gateway (never imported by skylink_care)
src/skylink_datagen/  seeded synthetic data and knowledge pack
tests/                unit/ integration/ contract/ e2e/ plus the two stand-ins' own suites
```

The API's routes and who may call them (each is tried against every role in `tests/integration/api/test_role_matrix.py`):

| Route | Who may call it |
|---|---|
| `POST /v1/contacts` | guest, customer, channel |
| `GET /v1/contacts/{id}` | its owner (guest session, signed-in customer, the channel that opened it); staff |
| `POST /v1/contacts/{id}/messages` | its owner |
| `GET /v1/contacts/{id}/audit` | agent, supervisor, ops |
| `POST /v1/contacts/{id}/takeover` | agent, supervisor |
| `GET /v1/handoffs` | agent, supervisor, ops |
| `POST /v1/handoffs/{id}/done` | agent, supervisor |
| `GET /v1/approvals`, `POST /v1/approvals/{id}/decision` | agent, supervisor |
| `GET /v1/ops`, `GET /v1/ops/load` | agent, supervisor, ops |
| `POST /v1/ops/{id}/done` | supervisor, ops |
| `GET /health` | anyone, no token |
| `POST /v1/dev/token` | in `dev` only; a staff or channel token needs `CARE_DEV_STAFF_KEY` |

There is no OpenAPI page: the schema is not published.

The eight design rules the code is held to are in section 3 of the plan. The short version: reference first; evidence decides and language explains; a failed or stale network check is never an all-clear; agents propose and only the executor writes (an MCP client can ask, and cannot propose), replaying the identical frozen request when an outcome is unknown; identities are enforced by database constraints; every event is applied exactly once.

Six processes run from one image, each with only its own credentials: the API (no gateway key), the orchestrator (read-only agent keys), the feed consumer (one key that can read the event feed), the executor (the only write key), the MCP server (one key that can read a node's status) and, for local use, the mock gateway.

## AI assistance

This repository was written with **Claude Code** (Anthropic), model Claude Fable 5.2; the documentation pass of 16 November (`docs/HOW_IT_WORKS.md` and the audits of the documents against the code) used Claude Opus 5.5. Claude Code produced the execution plan, the code and the tests in this repository. Within that session, sub-agents wrote the synthetic data generator and the mock gateway from written contracts, and other sub-agents reviewed the plan, the architecture and the code (Python, security and silent-failure reviews); their findings were fixed and are covered by tests. For the retrieval evaluation a sub-agent that was shown one router guide and none of the retriever wrote and labelled the independent descriptions, and other sub-agents reviewed the evaluations for whether each report claims only what was measured. The submission documents in `presentation/` were produced the same way on 24 November: sub-agents wrote the deck, the PDFs and the ROI workbook from this repository's reports and took the screenshots from the running local demo, and further sub-agents checked the figures in them against the repository; the contribution matrix and the signatures are left for the team to complete. The two supplied documents (the brief and the team's action plan) were written by people and are kept out of the repository. The changes of 25 November after the project review (dollars, the model beside the guide search, the MCP server) were made the same way: Claude Code wrote the tests first and then the code, and two sub-agents reviewed the model change independently, one for the Python and one for security; what they found (a quotation could be cut out of a sentence so as to reverse it, and a customer could close a quotation early with a quotation mark of their own) was fixed and is covered by tests and by the attack suite.
