"""Shared bounded NDJSON lifecycle for project and standalone Main turns."""
import asyncio
import json
import queue
import threading
from fastapi import HTTPException
from fastapi.responses import StreamingResponse


def authoring_stream_response(*, svc, operation, stream_slots):
    if not stream_slots.acquire(blocking=False):
        raise HTTPException(429, detail={"category": "authoring_stream_capacity"})
    from storygraph.services.authoring_stream import PublicEventBuffer
    events = PublicEventBuffer(max_events=64, max_text=120000)
    disconnected = threading.Event()
    terminal = []
    finished = threading.Event()
    muted = False

    def emit(event):
        nonlocal muted
        if disconnected.is_set() or muted:
            return
        try:
            events.put_nowait(event)
        except queue.Full:
            # A slow client must never hold a paid call or accumulate an
            # unbounded delta backlog. Canonical terminal replaces previews.
            while True:
                try:
                    events.get_nowait()
                except queue.Empty:
                    break
            events.put_nowait({"type": "text_reset"})
            muted = True

    svc.stream_emit = emit

    def run():
        try:
            result = operation()
            terminal.append({"type": "result", "result": result})
        except HTTPException as exc:
            detail = exc.detail if isinstance(exc.detail, dict) else {}
            terminal.append({"type": "error", "category": detail.get("category", "authoring_turn_failed"),
                "detail": detail.get("message", "本回合已停止；请刷新查看已保存状态。")})
        except Exception:
            terminal.append({"type": "error", "category": "authoring_turn_failed",
                "detail": "本回合已停止；请刷新查看已保存状态。"})
        finally:
            finished.set()
            stream_slots.release()

    try:
        # Start under the request's acquired slot, so cancellation before
        # iterator entry cannot leak capacity. The worker owns its cleanup.
        threading.Thread(target=run, daemon=True, name="authoring-turn-stream").start()
    except Exception:
        stream_slots.release()
        raise HTTPException(503, detail={"category": "authoring_stream_unavailable"}) from None

    async def body():
        try:
            while not finished.is_set() or not events.empty():
                try:
                    event = events.get_nowait()
                except queue.Empty:
                    await asyncio.sleep(0.03)
                    continue
                yield json.dumps(event, ensure_ascii=False) + "\n"
            yield json.dumps(terminal[0], ensure_ascii=False) + "\n"
        finally:
            disconnected.set()

    return StreamingResponse(body(), media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
