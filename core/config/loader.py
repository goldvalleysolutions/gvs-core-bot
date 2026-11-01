"""Load runtime settings and validate ``bot.yaml`` against ``schema/bot.schema.json``.

Settings come from environment variables (set in the Dockerfile) with safe
defaults for local runs. Everything the bot-admin configures and everything the
core saves lives in **one SQLite DB** (``/data/bot.db``) with secrets encrypted
by ``/data/bot.key``. The default LLM spend cap is $25/month.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "schema" / "bot.schema.json"
MAX_CUSTOM_TOOLS = 3
DEFAULT_MONTHLY_CAP_USD = 25.0
DEFAULT_DB_NAME = "bot.db"
DEFAULT_KEY_NAME = "bot.key"


class ManifestError(ValueError):
    """A bot manifest is missing, unreadable or invalid. The message lists every problem."""

    def __init__(self, manifest_path: Path, problems: list[str]) -> None:
        self.manifest_path = manifest_path
        self.problems = problems
        lines = [f"{manifest_path}: invalid bot manifest ({len(problems)} problem(s))"]
        lines += [f"  - {p}" for p in problems]
        super().__init__("\n".join(lines))


@dataclass(frozen=True)
class Settings:
    """Runtime settings for one container."""

    version: str
    image_tag: str
    bot_dir: Path
    data_dir: Path
    spend_cap_usd: float = DEFAULT_MONTHLY_CAP_USD

    @property
    def bot_manifest(self) -> Path:
        return self.bot_dir / "bot.yaml"

    @property
    def db_file(self) -> Path:
        """The one SQLite DB: settings, encrypted secrets, role/skill edits, memory, chat, logs."""
        return self.data_dir / DEFAULT_DB_NAME

    @property
    def key_file(self) -> Path:
        """Master key for AES-GCM secrets (mode 0600)."""
        return self.data_dir / DEFAULT_KEY_NAME


def read_version(path: Path | None = None) -> str:
    """Read the semver string from the ``VERSION`` file."""
    path = path or Path(os.environ.get("GVS_VERSION_FILE", REPO_ROOT / "VERSION"))
    return path.read_text(encoding="utf-8").strip()


def llm_max_tokens_env(env: dict[str, str] | None = None) -> str | None:
    """Raw ``GVS_LLM_MAX_TOKENS`` (validated in ``core.llm.limits``); None when unset."""
    env = os.environ if env is None else env
    return env.get("GVS_LLM_MAX_TOKENS")


PROVIDER_KEY_ENV: dict[str, str] = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "xai": "XAI_API_KEY",
}


def provider_keys_in_env(env: dict[str, str] | None = None) -> set[str]:
    """Peers whose API key env var is set (non-blank). Presence only; never the value."""
    env = os.environ if env is None else env
    return {peer for peer, var in PROVIDER_KEY_ENV.items() if (env.get(var) or "").strip()}


def load_settings(env: dict[str, str] | None = None) -> Settings:
    """Build ``Settings`` from environment variables."""
    env = dict(os.environ) if env is None else env
    return Settings(
        version=read_version(Path(env["GVS_VERSION_FILE"]) if "GVS_VERSION_FILE" in env else None),
        image_tag=env.get("GVS_IMAGE_TAG", "dev"),
        bot_dir=Path(env.get("GVS_BOT_DIR", "/bot")),
        data_dir=Path(env.get("GVS_DATA_DIR", "/data")),
    )


@cache
def _validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _where(error: Any) -> str:
    return ".".join(str(p) for p in error.absolute_path) or "(top level)"


def _file_problems(bot_dir: Path, data: dict[str, Any]) -> list[str]:
    """Check that the files and folders the manifest points to exist."""
    problems: list[str] = []
    for key in ("role", "theme", "demo"):
        if not (bot_dir / data[key]).is_file():
            problems.append(f"{key}: file '{data[key]}' not found in {bot_dir}")
    skills = bot_dir / data["skills"]
    if not skills.is_dir():
        problems.append(f"skills: folder '{data['skills']}' not found in {bot_dir}")
    elif not any(skills.glob("*/SKILL.md")):
        problems.append(f"skills: folder '{data['skills']}' has no */SKILL.md")
    tools = bot_dir / data["tools"]
    if not tools.is_dir():
        problems.append(f"tools: folder '{data['tools']}' not found in {bot_dir}")
    elif (count := len(list(tools.glob("*.py")))) > MAX_CUSTOM_TOOLS:
        problems.append(f"tools: {count} tool files found, the limit is {MAX_CUSTOM_TOOLS}")
    return problems


def core_satisfies(pin: str, core_version: str) -> bool:
    """Does core ``X.Y.Z`` satisfy a bot's ``core: "X.Y"`` pin?

    Before 1.0 a minor bump may break extension points, so 0.x needs the same minor.
    From 1.0 on, minors only add points, so any minor >= the pin of the same major works.
    """
    pin_major, pin_minor = (int(p) for p in pin.split("."))
    major, minor = (int(p) for p in core_version.split(".")[:2])
    if major != pin_major:
        return False
    return minor == pin_minor if major == 0 else minor >= pin_minor


def validate_manifest(data: Any, bot_dir: Path, core_version: str | None = None) -> list[str]:
    """Return a list of human-readable problems; empty means the manifest is valid.

    With ``core_version`` set, the manifest's ``core`` pin must be satisfied by it.
    """
    errors = sorted(_validator().iter_errors(data), key=lambda e: list(e.absolute_path))
    problems = [f"{_where(e)}: {e.message}" for e in errors]
    if not problems:
        problems = _file_problems(bot_dir, data)
        if core_version and not core_satisfies(data["core"], core_version):
            problems.append(
                f"core: bot pins core {data['core']!r} but this core is {core_version}; "
                "rebuild the bot FROM a matching core-bot"
            )
        problems.extend(_mcp_expose_problems(data))
    return problems


_CORE_MCP_NAMES = frozenset({"ask", "search", "list_items", "get_request"})


def _mcp_expose_problems(data: dict[str, Any]) -> list[str]:
    """Names in ``mcp.expose`` must be core MCP tools or in ``tools_allowed``."""
    expose = (data.get("mcp") or {}).get("expose") or []
    allowed = set(data.get("tools_allowed") or [])
    problems = []
    for name in expose:
        if name not in _CORE_MCP_NAMES and name not in allowed:
            problems.append(f"mcp.expose: {name!r} is not a core MCP tool or in tools_allowed")
    return problems


def load_manifest(bot_dir: Path, core_version: str | None = None) -> dict[str, Any]:
    """Load and validate ``<bot_dir>/bot.yaml``. Raises ``ManifestError`` on any problem."""
    path = bot_dir / "bot.yaml"
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ManifestError(path, ["file not found"]) from None
    except yaml.YAMLError as exc:
        raise ManifestError(path, [f"not valid YAML: {exc}"]) from None
    problems = validate_manifest(data, bot_dir, core_version)
    if problems:
        raise ManifestError(path, problems)
    return data
