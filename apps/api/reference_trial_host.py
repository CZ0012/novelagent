"""Local packaged trial opt-in. No command, path or credential is accepted over HTTP."""

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import sys

from apps.cli.codex_writing_provider import CodexWritingProvider


@dataclass(frozen=True)
class LocalTrial:
    executable: Path
    executable_digest: str
    instructions_digest: str | None

    def provider(self):
        return CodexWritingProvider(
            model="gpt-6.3-astra",
            timeout_seconds=3600,
            approved_global_instructions_sha256=self.instructions_digest,
            executable=str(self.executable),
        )

    def fingerprint(self):
        return "cli:" + self.executable_digest + ":" + (self.instructions_digest or "none")


def local_trial():
    # Only a separately prepared, local Windows development build can offer
    # this host. No PATH search, free-form commands, config or browser paths.
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return None
    directory = Path(sys.executable).resolve().parent
    file = directory / "local-reference-trial.json"
    if not file.is_file():
        return None
    try:
        if file.stat().st_size > 4096:
            return None
        config = json.loads(file.read_text(encoding="utf-8-sig"))
        exe = Path(config["executable"]).resolve(strict=True)
        root = Path(os.environ["ProgramFiles"]).resolve() / "WindowsApps"
        relative = exe.relative_to(root)
        if (
            len(relative.parts) != 4
            or not re.fullmatch(
                r"OpenAI\.Codex_[\d.]+_(?:x64|arm64)__2p2nqsd0c76g0", relative.parts[0]
            )
            or relative.parts[1:] != ("app", "resources", "codex.exe")
        ):
            return None
        with exe.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        if config["sha256"] != digest:
            return None
        policy = Path.home() / ".codex" / "AGENTS.md"
        approved = config.get("global_instructions_sha256")
        if policy.is_file():
            if not approved or hashlib.sha256(policy.read_bytes()).hexdigest() != approved:
                return None
        elif approved:
            return None
        return LocalTrial(exe, digest, approved)
    except (OSError, KeyError, ValueError, TypeError):
        return None
