import { describe, it, expect } from "vitest";
import { priorChoice } from "./PreviousExcerpt";
import { planIntake, type ChapterSpan } from "./ManuscriptIntake";

const sample = (n: number): ChapterSpan[] => Array.from({ length: n }, (_, i) => ({
  title: `第${i + 1}章`, start: i * 500, end: (i + 1) * 500,
  characters: 500, empty: false, marked: i + 3 >= n
}));

describe("assembled manuscript handoff", () => {
  it("reserves trailing chapters with text and opens the first unwritten chapter", () => {
    const rows = sample(96);
    expect(planIntake(rows, 93)).toEqual({ count: 93, held: 1500, target: 93, tooLong: false });
    expect(planIntake(rows, 96)).toEqual({ count: 96, held: 0, target: 95, tooLong: false });
    expect(planIntake(rows, 0).target).toBe(0);
  });
  it("never counts empty original bodies or clips a long chapter", () => {
    const rows = sample(2);
    rows[0].empty = true;
    rows[1].characters = 210000;
    expect(planIntake(rows, 2)).toMatchObject({ count: 1, tooLong: true });
    expect(planIntake(rows, 1)).toMatchObject({ count: 0, tooLong: false });
  });
  it("keeps preview text separate from the exact four-field send pin", () => {
    const pin = { scene_id: "s", draft_id: "d", version: 1, text_sha256: "a".repeat(64) };
    const preview = { previous_scene_evidence: { ...pin, included: false }, excerpt: "合成前文", max_chars: 1500 };
    expect(priorChoice(preview, "here")).toEqual({ pin, excerpt: "合成前文", scope: "here" });
    expect(priorChoice({ ...preview, previous_scene_evidence: null }, "here")).toBeNull();
  });
});
