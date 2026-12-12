import { describe, expect, it } from "vitest";
import { recoveryMatchesDraft, type Recovery } from "./EditorRecovery";
import type { Draft } from "./api";

describe("editor recovery baseline", () => {
  const recovery: Recovery = { base_draft_id: "draft-1", base_version: 2, text: "unsaved", summary: "summary" };
  const draft = { id: "draft-1", version: 2 } as Draft;
  it("requires exact saved Draft identity and version", () => {
    expect(recoveryMatchesDraft(recovery, draft)).toBe(true);
    expect(recoveryMatchesDraft(recovery, { ...draft, id: "other" })).toBe(false);
    expect(recoveryMatchesDraft(recovery, { ...draft, version: 3 })).toBe(false);
    expect(recoveryMatchesDraft(recovery, null)).toBe(false);
  });
  it("recovers a scene that did not yet have a formal Draft only against an empty baseline", () => {
    const empty = { ...recovery, base_draft_id: null, base_version: null };
    expect(recoveryMatchesDraft(empty, null)).toBe(true);
    expect(recoveryMatchesDraft(empty, draft)).toBe(false);
  });
});
