"""Single authorized scene trial using the local official Codex app-server.

Usage requires an existing reviewed project/scene in a local workspace. This host
is selected explicitly. It never changes a configured connection or reads
ChatGPT tokens. Normal API/desktop generation never falls back to this host.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time


def _write(path, value):
    # All files in this directory are private author artifacts.
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")
    os.replace(tmp, path)


def run(args):
    from apps.api.main import create_app
    from apps.cli.codex_writing_provider import CodexWritingProvider
    from storygraph.core.config import StoryGraphSettings
    from storygraph.core.agent_config import AgentPermissionLevel, has_permission
    from storygraph.core.errors import ContractError
    from storygraph.services.reference_context import ReferenceWritingInput
    from storygraph.services.reference_writing import plan_writing

    root = args.workspace.resolve(strict=True)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    settings = StoryGraphSettings(root)
    if not settings.graph_path.is_file():
        raise ContractError("trial_workspace_missing")
    settings.graph_backend, settings.graph_backend_explicit = "json", True
    app = create_app(settings)
    store = app.state.reference_store
    store.start()
    try:
        started = time.monotonic()
        while True:
            state = store.status(args.project)
            if state["state"] == "ready":
                break
            if state["state"] == "error" or time.monotonic() - started > 180:
                raise ContractError("trial_index_unavailable")
            time.sleep(0.2)
        request = ReferenceWritingInput.model_validate_json(args.request.read_bytes()).model_copy(
            update={"host": "codex_trial"}
        )
        execution = {
            key: {"host": "codex_app_server_trial", "model": args.model}
            for key in ("main", "writer")
        }

        def build():
            pack = app.state.prepare_reference_writing(args.project, args.scene, request)
            return plan_writing(
                pack,
                request,
                execution,
                runtime_binding=args.approved_global_instructions_sha256 or "",
            )

        stage = build()
        if not args.authorize:
            _write(output / "preview.json", stage.preview())
            print(
                "Preview only",
                stage.fingerprint,
                "model",
                args.model,
                "calls",
                stage.calls,
                flush=True,
            )
            return 0
        if not args.expected_fingerprint or stage.fingerprint != args.expected_fingerprint:
            raise ContractError("reference_preview_stale")
        current = app.state.reference_writer.runs.status(
            args.project, args.scene, stage.fingerprint
        )
        if args.resume_run_id and (
            current["run_id"] != args.resume_run_id
            or current["state"] not in ("failed", "unknown")
            or current["planned_calls"] != stage.calls
        ):
            raise ContractError("reference_resume_conflict")
        remaining = current["remaining_calls"] if args.resume_run_id else stage.calls
        if remaining > args.max_calls:
            raise ContractError("trial_call_budget")
        if (output / "receipt.json").exists():
            raise ContractError("trial_output_in_use")
        provider = CodexWritingProvider(
            model=args.model,
            timeout_seconds=args.timeout,
            approved_global_instructions_sha256=args.approved_global_instructions_sha256,
        )

        def validate():
            if not has_permission(
                settings.agent_runtime_config.permission_level, AgentPermissionLevel.READ_GENERATE
            ):
                raise ContractError("trial_permission")
            if build().fingerprint != args.expected_fingerprint:
                raise ContractError("reference_preview_stale")

        def progress(run_id, status, records):
            _write(
                output / "receipt.json",
                {
                    "id": run_id,
                    "status": status,
                    "fingerprint": stage.fingerprint,
                    "planned_calls": stage.calls,
                    "dispatched": provider.call_count,
                    "receipts": records,
                    "transport": provider.last_call,
                },
            )
            print(
                status,
                len(records),
                records[-1]["stage"] if records else "preflight",
                "dispatched",
                provider.call_count,
                flush=True,
            )

        def capture_partial(text):
            _write(output / "partial.json", {"status": "incomplete", "text": text})

        result = app.state.reference_writer.generate(
            stage,
            providers={"main": provider, "writer": provider},
            validate=validate,
            host="codex_app_server_trial",
            progress=progress,
            partial_progress=capture_partial,
            resume_run_id=args.resume_run_id,
            authorize_retry=args.authorize_retry,
        )
        _write(output / "proposal.json", result)
        (output / "manuscript.txt").write_bytes(result["proposal"]["body"].encode("utf8"))
        print(
            "Pending proposal",
            result["proposal"]["id"],
            "characters",
            len(result["proposal"]["body"]),
            flush=True,
        )
        try:
            local_review = app.state.review_reference_proposal(
                args.project, args.scene, result["proposal"]["id"], result["proposal"]["version"]
            )
            _write(output / "review.json", local_review)
        except (ContractError, KeyError, OSError):
            print("Local review unavailable. Proposal saved. Do not regenerate.", file=sys.stderr)
    finally:
        store.close()
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("workspace", "request", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--scene", required=True)
    parser.add_argument("--model", choices=["gpt-6.3-astra"], required=True)
    parser.add_argument("--approved-global-instructions-sha256")
    parser.add_argument("--authorize", action="store_true")
    parser.add_argument("--expected-fingerprint")
    parser.add_argument("--resume-run-id")
    parser.add_argument("--authorize-retry", action="store_true")
    parser.add_argument("--max-calls", type=int, default=6, choices=range(1, 7))
    parser.add_argument("--timeout", type=int, default=3600)
    args = parser.parse_args()
    try:
        return run(args)
    except Exception as e:
        import re

        category = getattr(e, "category", None)
        if not category and re.fullmatch(r"(?:reference|trial)_[a-z_]{1,70}", str(e)):
            category = str(e)
        print("Trial stopped", type(e).__name__, category or "unavailable", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
