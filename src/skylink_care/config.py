"""Runtime settings, read from the environment (and from ``.env`` in development).

Secrets are ``SecretStr`` so they cannot leak through ``repr`` or logs. Each process validates at
start-up that the secrets *it* needs are present, and reads no others.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from psycopg.conninfo import make_conninfo
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AgentIdentity = Literal[
    "triage", "diagnostics", "resolution", "dispatch", "ingest", "executor", "mcp"
]


class MissingSecretError(RuntimeError):
    """A secret this process needs is absent. Raised at start-up, never mid-request."""


MIN_STAFF_KEY_CHARS = 16
# The same floor for the key an MCP client presents: a shorter one is treated as none.
MIN_MCP_KEY_CHARS = 16


class Settings(BaseSettings):
    # Environment only. Locally, `uv run --env-file …` supplies it; nothing is read implicitly
    # from disk, so a process holds exactly the settings it was started with.
    model_config = SettingsConfigDict(env_prefix="CARE_", extra="ignore", frozen=True)

    # Fails closed: development conveniences exist only when this is set to "dev" on purpose.
    env: Literal["dev", "test", "prod"] = "prod"

    db_host: str = "127.0.0.1"
    db_port: int = 55432
    db_name: str = "care"
    db_user: str = "care"
    db_password: SecretStr
    db_pool_max: int = Field(default=10, ge=1, le=50)

    # Only the API process signs and checks tokens; workers run without it.
    jwt_secret: SecretStr | None = None
    # Local demos only (CARE_ENV=dev): what a person must know to sign in as staff through the
    # token endpoint. Unset means no staff token can be had there at all.
    dev_staff_key: SecretStr | None = None
    api_host: str = "127.0.0.1"
    api_port: int = 8080

    # The MCP server (care-mcp): the platform's read-only tools for a Model Context Protocol
    # client. Over HTTP a client presents the key as a bearer token; with none set, or one that
    # is too short, the endpoint answers nobody. Over stdio there is no key: whoever started
    # the process is the client.
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8082
    mcp_key: SecretStr | None = None
    # Host names a client may reach the HTTP endpoint by, beside the loopback names
    # (comma-separated, "name" or "name:port" or "name:*"): the name of a proxy in front of it.
    mcp_allowed_hosts: str = ""
    # What all clients together may ask in a minute. Counted in the one MCP process.
    mcp_calls_per_minute: int = Field(default=60, ge=1, le=6000)
    # The staff desk's assistant (in the API process) is one such client: it reaches the server
    # here with CARE_MCP_KEY, and its model is the configured one (CARE_LLM_PROVIDER).
    staff_assistant_mcp_url: str = "http://127.0.0.1:8082/mcp"
    # Questions one member of staff may ask it in a minute. Each may take several model calls.
    staff_assistant_questions_per_minute: int = Field(default=6, ge=1, le=600)

    oss_base_url: str = "http://127.0.0.1:8081"
    # A dependency that fails this many times in a row is rested for this long (seconds) before
    # one call tries it again. A read that fails fast is tried again this many times.
    oss_breaker_failures: int = Field(default=5, ge=1, le=100)
    oss_breaker_rest_seconds: float = Field(default=10.0, gt=0, le=600)
    oss_read_retries: int = Field(default=1, ge=0, le=3)

    credit_policy_path: Path = Path("data/policies/credit_policy.v0.yaml")
    # The knowledge pack; its router guides are indexed with `care-admin index-guides`.
    knowledge_dir: Path = Path("data/knowledge")
    credit_review_all: bool = True
    # A credit nobody approves or rejects within this time ends unapplied and goes to a person.
    approval_ttl_seconds: int = Field(default=72 * 3600, gt=0)

    status_max_age_seconds: int = Field(default=60, gt=0)
    feed_max_age_seconds: int = Field(default=90, gt=0)
    # Lines failing their test on one node are treated as a node fault when this many
    # customers have one, counting each line's latest test within this window ...
    line_test_cluster_threshold: int = Field(default=3, ge=2)
    line_test_cluster_window_seconds: int = Field(default=900, gt=0)
    # ... and that many failures among the lines tested there would be a coincidence less
    # often than the chance given, when a line fails for reasons of its own (the customer's
    # equipment, the drop cable) at the rate given. After an outage every waiting line on the
    # node is tested, and a few failing among a hundred are those customers' own faults. Both
    # values are stand-ins: the rate is in SkyLink's own line-test records.
    line_own_fault_rate: float = Field(default=0.02, gt=0, lt=1)
    line_test_cluster_chance: float = Field(default=0.001, gt=0, lt=1)
    # A line is not tested again sooner than this: a test exercises real equipment.
    line_retest_seconds: int = Field(default=120, ge=0)
    # Dispatch waits this long after the first failed line test: the NOC detection window.
    dispatch_hold_seconds: int = Field(default=600, ge=0)
    # A technician visit is offered with this many of the earliest free slots.
    visit_slots_offered: int = Field(default=3, ge=1, le=6)
    # A visit rests on a failing line test no older than this when it is proposed (seconds),
    # and no older than the second value when the executor books it. Past that nothing is
    # booked: a visit is never arranged on evidence that has gone stale.
    visit_line_test_max_age_seconds: int = Field(default=300, gt=0)
    visit_evidence_max_age_seconds: int = Field(default=1800, gt=0)

    # A customer who is not signed in is verified by customer ID and the last four digits of
    # the registered mobile. This many wrong answers for one customer ID within the window,
    # in any conversations, and further tries for it are refused unchecked until they age out.
    # What one caller may do at the API: further contacts after the first (a first contact
    # is never limited, it must get its reference) and messages in one contact, in a minute;
    # and what one channel integration may open in all. They are counted in each API process:
    # limits at the edge belong to the deployment.
    api_contacts_per_minute: int = Field(default=5, ge=1)
    api_messages_per_minute: int = Field(default=20, ge=1)
    api_channel_contacts_per_second: float = Field(default=60.0, gt=0)
    api_channel_burst: int = Field(default=600, ge=1)
    identity_fail_limit: int = Field(default=5, ge=1)
    identity_fail_window_seconds: int = Field(default=3600, gt=0, le=86_400)
    # And this many within a day: guessing that keeps just under the first limit is stopped
    # by the second.
    identity_fail_daily_limit: int = Field(default=10, ge=1)
    # Wrong answers for this many different customers within the window are told to staff:
    # the same digits tried once on each of many customer IDs stay under both limits.
    identity_spread_alert_customers: int = Field(default=50, ge=2)
    # A contact whose network status could not be verified is looked at again this often, and
    # handed to a person after this many looks without an answer.
    network_recheck_seconds: int = Field(default=60, gt=0)
    network_recheck_limit: int = Field(default=5, ge=1)
    # A customer told about a declared outage normally hears of its end through the event feed.
    # The live status is looked at this often as well, so a lost feed event cannot strand them.
    outage_recheck_seconds: int = Field(default=900, gt=0)
    # A suspected node fault gets this long to be declared or to clear before a person takes the
    # contact. It is longer than the NOC normally needs to declare an outage.
    suspected_wait_seconds: int = Field(default=900, gt=0)
    # After "service restored", a contact the customer does not answer is closed after this long.
    close_quiet_seconds: int = Field(default=86_400, gt=0)
    # "An outage has started" is not sent for a feed event older than this (the consumer was
    # down or is catching up): the news would arrive stale, possibly after the outage ended.
    notify_max_event_age_seconds: int = Field(default=900, gt=0)
    # Surge mode (skylink_care.surge): the orchestrator is behind when this many contacts wait
    # for a turn, or when more wait than it runs at once and one has waited this long (seconds).
    surge_waiting_contacts: int = Field(default=200, ge=1)
    # How many contacts one orchestrator process runs at once. Each holds a database
    # connection for its lock, and its calls to the enterprise systems run alongside the rest.
    worker_concurrency: int = Field(default=8, ge=1, le=64)
    surge_waiting_seconds: float = Field(default=15.0, gt=0)

    # "simulated" is for load tests: the rules' answer after the time a model call takes
    # (skylink_care.llm.simulated). No model is called.
    llm_provider: Literal["offline", "anthropic", "openai", "simulated"] = "offline"
    # The Claude model, for the anthropic provider.
    llm_model: str = "claude-opus-5-5"
    # The OpenAI model, for the openai provider, and the reasoning effort it is asked for.
    # The model is a dated snapshot, not an alias such as gpt-5.4-mini that can move to a newer
    # model without notice: every reading and its audit record then name the model that was
    # evaluated (decision D2). "omit" leaves the effort out, for a model without reasoning
    # (gpt-4.1, gpt-4o).
    llm_openai_model: str = "gpt-5.4-mini-2026-03-17"
    llm_openai_reasoning_effort: Literal["none", "minimal", "low", "medium", "high", "omit"] = "low"
    llm_simulated_latency_seconds: float = Field(default=1.5, ge=0, le=60)

    @model_validator(mode="after")
    def _windows_fit_together(self) -> Self:
        # A line held for the whole hold must still be inside the window in which failing lines
        # on its node are counted, or a real cluster could go unseen.
        if self.line_test_cluster_window_seconds < self.dispatch_hold_seconds:
            raise ValueError(
                "CARE_LINE_TEST_CLUSTER_WINDOW_SECONDS must not be shorter than"
                " CARE_DISPATCH_HOLD_SECONDS"
            )
        # Every tested line failing, at the threshold, must always count against the node.
        alone = self.line_own_fault_rate**self.line_test_cluster_threshold
        if alone >= self.line_test_cluster_chance:
            raise ValueError(
                "CARE_LINE_OWN_FAULT_RATE is so high, or CARE_LINE_TEST_CLUSTER_CHANCE so low,"
                f" that {self.line_test_cluster_threshold} failing lines of"
                f" {self.line_test_cluster_threshold} tested would not make a node suspect"
            )
        if self.identity_fail_daily_limit < self.identity_fail_limit:
            raise ValueError(
                "CARE_IDENTITY_FAIL_DAILY_LIMIT must not be lower than CARE_IDENTITY_FAIL_LIMIT"
            )
        if self.visit_evidence_max_age_seconds < self.visit_line_test_max_age_seconds:
            raise ValueError(
                "CARE_VISIT_EVIDENCE_MAX_AGE_SECONDS must not be shorter than"
                " CARE_VISIT_LINE_TEST_MAX_AGE_SECONDS"
            )
        return self

    def staff_key_for_dev(self) -> str | None:
        """The staff key, or None when it is not set or too short to be one."""
        if self.dev_staff_key is None:
            return None
        key = self.dev_staff_key.get_secret_value()
        return key if len(key) >= MIN_STAFF_KEY_CHARS else None

    def mcp_key_for_http(self) -> str | None:
        """The key an MCP client must present over HTTP, or None when it is not set or too
        short to be one: the endpoint is then closed to everyone."""
        if self.mcp_key is None:
            return None
        key = self.mcp_key.get_secret_value()
        return key if len(key) >= MIN_MCP_KEY_CHARS else None

    def require_jwt_secret(self) -> str:
        if self.jwt_secret is None or not self.jwt_secret.get_secret_value():
            raise MissingSecretError("CARE_JWT_SECRET is not set")
        return self.jwt_secret.get_secret_value()

    def database_conninfo(self, *, dbname: str | None = None) -> str:
        """libpq connection string; values are quoted, so any password character is safe."""
        return make_conninfo(
            host=self.db_host,
            port=self.db_port,
            dbname=dbname or self.db_name,
            user=self.db_user,
            password=self.db_password.get_secret_value(),
            application_name="skylink-care",
        )


class OssKeys(BaseSettings):
    """API keys for the OSS/BSS gateway, one per agent identity.

    Every field is optional so that a process only needs the keys of the identities it runs.
    """

    # Read from the process environment only, never from a file: which keys a process holds is
    # decided by whoever starts it, and that is what keeps the write key out of the orchestrator.
    model_config = SettingsConfigDict(env_prefix="OSS_KEY_", extra="ignore", frozen=True)

    triage: SecretStr | None = None
    diagnostics: SecretStr | None = None
    resolution: SecretStr | None = None
    dispatch: SecretStr | None = None
    ingest: SecretStr | None = None
    executor: SecretStr | None = None
    # The MCP server's own identity: it may read a node's status and nothing else.
    mcp: SecretStr | None = None

    def require(self, identity: AgentIdentity) -> str:
        """Return the key for an identity, or fail fast with the variable name to set."""
        secret: SecretStr | None = getattr(self, identity)
        if secret is None or not secret.get_secret_value():
            raise MissingSecretError(f"OSS_KEY_{identity.upper()} is not set")
        return secret.get_secret_value()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


@lru_cache(maxsize=1)
def get_oss_keys() -> OssKeys:
    return OssKeys()
