import { afterEach, expect, it, vi } from "vitest";
import { reduceLiveTurn, streamAuthoringTurn } from "./authoringStream";
const encoder = new TextEncoder();
const result = { type: "result", result: { session: { id: "s", project_id: "p", turn_status: "idle", messages: [{ content: "完整回复" }] } } };
afterEach(() => vi.unstubAllGlobals());
it("renders network deltas before completion, including split UTF8 and split JSON lines", async () => {
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  vi.stubGlobal("fetch", vi.fn(async () => new Response(new ReadableStream({ start(value) { controller = value; } }))));
  const events: unknown[] = [];
  const pending = streamAuthoringTurn("http://local", "p", "s", {}, event => events.push(event));
  const bytes = encoder.encode(JSON.stringify({ type: "text_delta", text: "真实中文" }) + "\n");
  for (const byte of bytes) controller.enqueue(new Uint8Array([byte]));
  await vi.waitFor(() => expect(events).toEqual([{ type: "text_delta", text: "真实中文" }]));
  controller.enqueue(encoder.encode(JSON.stringify(result) + "\n")); controller.close();
  expect((await pending).messages[0].content).toBe("完整回复");
});
it.each([undefined, { ...result, result: { session: { id: "foreign", project_id: "p" } } }, { type: "error", category: "provider_unavailable", detail: "private raw error" }])("fails closed without retry for missing, wrong scope or error terminal", async terminal => {
  const fetcher = vi.fn(async () => new Response(JSON.stringify({ type: "status", status: "thinking" }) + "\n" + (terminal ? JSON.stringify(terminal) : "")));
  vi.stubGlobal("fetch", fetcher);
  await expect(streamAuthoringTurn("", "p", "s", {}, () => {})).rejects.toThrow();
  expect(fetcher).toHaveBeenCalledTimes(1);
});
it("resets partial public text and handles tool phase independently of text", () => {
  let live = reduceLiveTurn({ text: "", phase: "thinking" }, { type: "text_delta", text: "partial" });
  live = reduceLiveTurn(live, { type: "tool_activity", tool: "read_source", status: "started" });
  expect(live.text).toBe("partial"); expect(live.tool).toBe("read_source");
  expect(reduceLiveTurn(live, { type: "text_reset" }).text).toBe("");
});
it("ignores unrecognized private reasoning events", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ type: "reasoning_delta", text: "hidden" }) + "\n" + JSON.stringify(result))));
  const event = vi.fn(); await streamAuthoringTurn("", "p", "s", {}, event); expect(event).not.toHaveBeenCalled();
});
