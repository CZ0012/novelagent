import { describe, it, expect } from "vitest";
import { currentMemory, type StagedMemory } from "./MemoryAttachment";

describe("Main attachment is local to one focused conversation", () => {
  it("does not follow navigation, session changes or a new book", () => {
    const stage: StagedMemory = { apiBase:"local", projectId:"p", sessionId:"turn", selection:{
      evidence:[],shared_grant_ids:[],scene_id:"scene",confirm:true
    }};
    expect(currentMemory(stage,"local","p","scene","turn")).toBe(stage.selection);
    expect(currentMemory(stage,"local","p","scene",null)).toBeUndefined();
    expect(currentMemory(stage,"other","p","scene","turn")).toBeUndefined();
    expect(currentMemory(stage,"local","q","scene","turn")).toBeUndefined();
    expect(currentMemory(stage,"local","p","later","turn")).toBeUndefined();
    expect(currentMemory(null,"local","p","scene","turn")).toBeUndefined();
  });
});
