import { streamAuthoringTurn } from "./authoringStream";
import { beforeEach, expect, it, vi } from "vitest";
import { apiPost } from "./api";
import { postAuthoringSession } from "./authoring";
import { startMainAgentProject } from "./mainAgentStart";
vi.mock("./authoringStream", () => ({ streamAuthoringTurn: vi.fn() }));
vi.mock("./api", () => ({ apiPost: vi.fn() }));
vi.mock("./authoring", () => ({ postAuthoringSession: vi.fn() }));
beforeEach(() => { vi.resetAllMocks(); vi.mocked(apiPost).mockResolvedValue({ project_id: "project_local" }); vi.mocked(postAuthoringSession).mockResolvedValue({ id: "session_local", version: 1 } as never); });
const input = () => ({ apiBase: "http://local", idea: "A locked door", language: "en-US" as const, modelReady: true, onProjectCreated: vi.fn(async () => {}) });
it("saves an explicitly empty-reference project session before exactly one configured turn", async () => {
  const args = input(); await startMainAgentProject(args);
  expect(apiPost).toHaveBeenCalledTimes(1);
  expect(postAuthoringSession).toHaveBeenNthCalledWith(1, args.apiBase, "project_local", undefined, "", expect.objectContaining({ idea: args.idea, source_document_ids: [], outline_proposal_ids: [], draft_ids: [] }));
  expect(streamAuthoringTurn).toHaveBeenCalledWith(args.apiBase, "project_local", "session_local", { expected_version: 1, message: args.idea, max_steps: 6 }, expect.any(Function));
  expect(args.onProjectCreated).toHaveBeenCalledWith("project_local");
});
it("persists the idea without making a turn when no model is configured", async () => {
  await startMainAgentProject({ ...input(), modelReady: false });
  expect(postAuthoringSession).toHaveBeenCalledTimes(1);
});
it("opens the existing project after a failed or unknown paid result and never retries", async () => {
  vi.mocked(streamAuthoringTurn).mockRejectedValueOnce(new Error("unknown result"));
  const args = input(); await expect(startMainAgentProject(args)).rejects.toThrow("unknown result");
  expect(args.onProjectCreated).toHaveBeenCalledWith("project_local");
  expect(postAuthoringSession).toHaveBeenCalledTimes(1);
  expect(streamAuthoringTurn).toHaveBeenCalledTimes(1);
  expect(apiPost).toHaveBeenCalledTimes(1);
});
it("exposes the existing project when session creation fails so the original idea can be restored there", async () => {
  vi.mocked(postAuthoringSession).mockRejectedValueOnce(new Error("session save failed"));
  const args = input(); await expect(startMainAgentProject(args)).rejects.toThrow("session save failed");
  expect(args.onProjectCreated).toHaveBeenCalledWith("project_local");
  expect(postAuthoringSession).toHaveBeenCalledTimes(1);
});

it("delivers first-project network events before opening saved project and pins an explicit effort", async () => {
  const events: unknown[] = []; const args = input();
  vi.mocked(streamAuthoringTurn).mockImplementationOnce(async (_base, _project, _session, body, onEvent) => {
    expect(body).toMatchObject({reasoning_effort:"high",expected_profile_id:"connection",expected_model:"model"});
    onEvent({type:"text_delta",text:"opening reply"});
    expect(args.onProjectCreated).not.toHaveBeenCalled();
    return { id:"session_local", project_id:"project_local" } as never;
  });
  await startMainAgentProject({...args, effortRequest:{reasoning_effort:"high",expected_profile_id:"connection",expected_model:"model"}, onEvent:event=>events.push(event)});
  expect(events).toEqual([{type:"text_delta",text:"opening reply"}]);
  expect(args.onProjectCreated).toHaveBeenCalledTimes(1);
});
