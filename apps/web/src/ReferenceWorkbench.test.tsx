import { ApiRequestError } from "./api";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { activateLocale } from "./localization";
import { RelationshipExcerpt, RhythmComparison, RoleOptions } from "./ReferenceWorkbench";
import { reviewReferenceProposal } from "./ReferenceApi";
import { ReferenceWorkbench, UsageCard, ReferenceTrialHost, ReferenceReceipts, ReferenceRunProgress, ReferenceResumeConsent, referenceExecutionName } from "./ReferenceWorkbench";
import { correctReferenceUsage, generateReferenceWriting, groupReferenceUsages, loadReferenceUsages, loadReferenceCharacters, loadReferenceHosts, referenceTrialSelected, referenceFailureMessage, loadReferenceRunStatus, referenceRunAction, referenceResumeAuthorization, type ReferenceRunStatus, visibleReferenceCharacters, updateStyleChapterRange, referenceWritingAvailability, previewReferenceWriting, referenceAtCaret, saveReferenceAliases, type ReferenceCharacter, type ReferenceUsage, type ReferenceWritingInput } from "./ReferenceApi";
const character: ReferenceCharacter = { id: "c1", name: "合成人物", aliases: ["小合"], origin: "manuscript", usage_count: 2, version: 3 };
const usage: ReferenceUsage = { id: "u1", character_id: "c1", name: "合成人物", addressee_id: null, kind: "speech", start: 2, end: 8, quote: "合成测试原文", confidence: "explicit", candidate_ids: [], signals: ["literal"], scene_id: "s1", scene_title: "场景", chapter_id: "ch1", chapter_title: "第一章", draft_id: "d1", version: 2, text_sha256: "a".repeat(64), correction_version: 4, canon: false };
afterEach(() => vi.unstubAllGlobals());
describe("character reference author experience", () => {
  it("keeps rhythm and character suggestions inspectable without grading the prose", async () => {
    await activateLocale("zh-CN");
    const stats = { paragraphs: 25, single_quoted_line_pct: 4, quotes_with_other_text_pct: 12, median_paragraph_characters: 19, at_most_fifteen_characters_pct: 8 };
    const html = renderToStaticMarkup(<>
      <RhythmComparison samples={stats} output={{ ...stats, paragraphs: 37 }} />
      <RoleOptions names={["合成人物"]} options={[{ intention: "问路", withheld: "", gesture: "递出纸条", response: "等了等", line: "<script>剧情</script>" }]} />
    </>);
    for (const label of ["参照范围", "本次提案", "37", "没说出口", "递出纸条", "&lt;script&gt;", "合成人物"])
      expect(html).toContain(label);
    expect(html).not.toContain("<script>");
  });
  it("offers a visible accessible entry without invoking a model", async () => {
    await activateLocale("zh-CN");
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    const html = renderToStaticMarkup(<ReferenceWorkbench apiBase="" projectId="p" sceneId="s" draft={null} draftDirty={false} canGenerate canEdit modelReady sources={[]} onOpenProposal={() => {
    }} />);
    expect(html).toContain("人物与文风");
    expect(html).toContain("查找人物用例");
    expect(html).toContain('aria-expanded="false"');
    expect(fetch).not.toHaveBeenCalled();
  });
  it("finds names and aliases at UTF-16 carets without inventing identity", () => {
    expect(referenceAtCaret("😀小合说", 3, [character])?.id).toBe("c1");
    expect(referenceAtCaret("无此人物", 1, [character])).toBeUndefined();
    expect(referenceAtCaret("小合女王号抵达", 1, [character])).toBeUndefined();
    expect(referenceAtCaret("小合来了", 1, [character, { ...character, id: "c2" }])).toBeUndefined();
    expect(referenceAtCaret("Annette greeted Ann", 2, [{ ...character, name: "Ann" }])).toBeUndefined();
  });
  it("checks only the saved Proposal version and renders the earlier quotation as plain text", async () => {
    await activateLocale("zh-CN");
    const fetch = vi.fn().mockResolvedValue(new Response("{}"));
    vi.stubGlobal("fetch", fetch);
    await reviewReferenceProposal("http://local", "p", "s", "prop 1", 1);
    expect(fetch.mock.calls[0][0]).toContain("/reference-writing/review?proposal_id=prop+1&expected_version=1");
    const html = renderToStaticMarkup(<RelationshipExcerpt lead={{ title: "旧闻", quote: "<哥哥>", scene_id: "s", purpose: "relationship", confidence: "possible", source_term: "哥哥", target: { start: 10, end: 12, term: "弟弟", quote: "弟弟" }, reason: "请核对" }} />);
    expect(html).toContain("&lt;哥哥&gt;");
    expect(html).toContain("弟弟");
    expect(html).toContain("10–12");
  });
  it("separates chapter, attribution uncertainty and usage kind", () => {
    const groups = groupReferenceUsages([usage, { ...usage, id: "u2", kind: "action" }, { ...usage, id: "u3", confidence: "ambiguous", candidate_ids: ["c1", "c2"] }, { ...usage, id: "u4", chapter_id: "ch2", chapter_title: "第二章" }]);
    expect(groups).toHaveLength(4);
    expect(groups[2].uncertain).toBe(true);
    expect(groups[3].chapter).toBe("第二章");
  });
  it("renders exact immutable evidence and attribution correction, in both locales", async () => {
    for (const locale of ["zh-CN", "en-US"] as const) {
      await activateLocale(locale);
      const html = renderToStaticMarkup(<UsageCard usage={usage} characters={[character]} canEdit onCorrect={() => {
      }} />);
      for (const text of [usage.quote, usage.draft_id, usage.text_sha256, "2–8", "v2"])
        expect(html).toContain(text);
      expect(html).toContain(locale === "zh-CN" ? "归属修正与精确来源" : "Attribution and exact source");
    }
  });
  it("sends exact optimistic correction and author alias versions", async () => {
    const request = vi.fn().mockImplementation(() => Promise.resolve(new Response("{}")));
    vi.stubGlobal("fetch", request);
    await saveReferenceAliases("http://local", "p /", character, ["小合"]);
    expect(request.mock.calls[0][0]).toContain("p%20%2F");
    expect(JSON.parse(request.mock.calls[0][1].body)).toEqual({ expected_version: 3, name: "合成人物", character_id: "c1", aliases: ["小合"] });
    await correctReferenceUsage("http://local", "p", usage, null, "c2");
    expect(JSON.parse(request.mock.calls[1][1].body)).toEqual({ expected_version: 4, character_id: null, addressee_id: "c2" });
  });
  it("previews locally and authorizes only the exact preview fingerprint", async () => {
    const request = vi.fn().mockImplementation(() => Promise.resolve(new Response("{}")));
    vi.stubGlobal("fetch", request);
    const input: ReferenceWritingInput = { instruction: "synthetic instruction", style_scene_ids: ["s0"], character_ids: [], expected_current_draft_id: "d1", mode: "rewrite", separate_actors: true };
    await previewReferenceWriting("http://local", "p", "s", input);
    expect(request.mock.calls[0][0]).toContain("/reference-writing/preview");
    expect(JSON.parse(request.mock.calls[0][1].body)).toEqual(input);
    await generateReferenceWriting("http://local", "p", "s", input, "exact-fingerprint");
    expect(JSON.parse(request.mock.calls[1][1].body)).toEqual({ ...input, expected_fingerprint: "exact-fingerprint", confirm: true });
    await loadReferenceUsages("http://local", "p", { character_id: "c1", kind: "recipient", offset: 40 });
    expect(request.mock.calls[2][0]).toContain("character_id=c1&kind=recipient&offset=40");
  });
});
describe("scoped writing and bounded controls", () => {
  const available = {
    canGenerate: true, dirty: false, protectedScope: false, sceneId: "target", indexReady: true,
    mode: "rewrite" as const, hasPov: false, hasLocation: false,
    discussionReady: true, writingReady: false, revisionReady: true
  };
  it("uses revision readiness for rewrite and writing readiness for new prose", () => {
    expect(referenceWritingAvailability(available).generationBlocked).toBe(false);
    expect(referenceWritingAvailability({ ...available, revisionReady: false, writingReady: true }).generationBlocked).toBe(true);
    expect(referenceWritingAvailability({ ...available, mode: "create", hasPov: true, hasLocation: true }).generationBlocked).toBe(true);
    expect(referenceWritingAvailability({ ...available, mode: "create", hasPov: true, hasLocation: true, writingReady: true, revisionReady: false }).generationBlocked).toBe(false);
  });
  it("permits local preview without a ready model while retaining protected, dirty and index gates", () => {
    const noModels = { ...available, discussionReady: false, revisionReady: false, writingReady: false };
    expect(referenceWritingAvailability(noModels)).toMatchObject({ previewBlocked: false, generationBlocked: true });
    for (const guard of [{ dirty: true }, { protectedScope: true }, { indexReady: false }, { canGenerate: false }])
      expect(referenceWritingAvailability({ ...noModels, ...guard }).previewBlocked).toBe(true);
    expect(referenceWritingAvailability({ ...available, mode: "create" }).missingCreationContext).toBe(true);
    expect(referenceWritingAvailability(available).missingCreationContext).toBe(false);
  });
  it("separates whole-book exploration from before-target character loading", async () => {
    const request = vi.fn().mockImplementation(() => Promise.resolve(new Response("{}")));
    vi.stubGlobal("fetch", request);
    await loadReferenceCharacters("http://local", "book");
    await loadReferenceCharacters("http://local", "book", "target / scene");
    expect(request.mock.calls[0][0]).toBe("http://local/projects/book/references/characters");
    expect(request.mock.calls[1][0]).toContain("before_scene_id=target+%2F+scene");
  });
  it("hides questionable names and caps even a large roster, with searchable explicit opt-in", () => {
    const roster = Array.from({ length: 2100 }, (_, i) => ({ ...character, id: `c${i}`, name: `合成人物${i}`, trusted_candidate: i < 100 }));
    expect(visibleReferenceCharacters(roster).characters).toHaveLength(80);
    expect(visibleReferenceCharacters(roster).total).toBe(100);
    expect(visibleReferenceCharacters(roster, "合成人物2099").characters).toEqual([]);
    expect(visibleReferenceCharacters(roster, "合成人物2099", true).characters[0].id).toBe("c2099");
    expect(visibleReferenceCharacters(roster, "", false, ["c2099"]).characters.some(c => c.id === "c2099")).toBe(true);
  });
  it("adds disjoint inclusive chapter ranges, removes ranges and preserves selection on overflow", () => {
    const project = { id: "p", title: "Synthetic", status: "active", properties: {}, chapters: Array.from({ length: 93 }, (_, i) => ({ id: `ch${i + 1}`, title: `Chapter ${i + 1}`, properties: {}, scenes: [{ id: `s${i + 1}`, title: "Scene", properties: {} }] })) };
    let ids = updateStyleChapterRange(project, "s93", [], 1, 20, "add").ids;
    ids = updateStyleChapterRange(project, "s93", ids, 43, 53, "add").ids;
    expect(ids).toHaveLength(31);
    expect(ids).toContain("s1");
    expect(ids).toContain("s53");
    expect(ids).not.toContain("s21");
    expect(updateStyleChapterRange(project, "s93", ids, 1, 20, "add").ids).toHaveLength(31);
    const overflow = updateStyleChapterRange(project, "s93", ids, 60, 80, "add");
    expect(overflow.error).toBe("limit");
    expect(overflow.ids).toEqual(ids);
    ids = updateStyleChapterRange(project, "s93", ids, 1, 20, "remove").ids;
    expect(ids).toHaveLength(11);
    expect(updateStyleChapterRange(project, "s50", [], 43, 53, "add").ids).toEqual(["s43", "s44", "s45", "s46", "s47", "s48", "s49"]);
    expect(updateStyleChapterRange(project, "s93", [], 20, 1, "add").error).toBe("invalid");
  });
});
describe("explicit optional local trial host", () => {
  it("checks availability without selecting a host or dispatching generation", async () => {
    const request = vi.fn().mockImplementation(() => Promise.resolve(new Response(JSON.stringify({ codex_trial: true, model: "gpt-6.3-astra", global_instructions: true }))));
    vi.stubGlobal("fetch", request);
    const hosts = await loadReferenceHosts("http://local");
    expect(request).toHaveBeenCalledTimes(1);
    expect(request.mock.calls[0][0]).toBe("http://local/reference-writing/hosts");
    expect(referenceTrialSelected(false, hosts)).toBe(false);
    expect(referenceTrialSelected(true, hosts)).toBe(true);
    expect(referenceTrialSelected(true, { ...hosts, codex_trial: false })).toBe(false);
    await activateLocale("zh-CN");
    const html = renderToStaticMarkup(<ReferenceTrialHost hosts={hosts} optedIn={false} disabled={false} onChange={() => {
    }} />);
    expect(html).toContain("本轮使用本机 Codex 登录的 GPT-6.3 Astra（试验）");
    expect(html).not.toContain('checked=""');
    expect(html).toContain("全局指令");
    expect(html).toContain("套餐额度");
    expect(html).toContain("独立临时线程");
    expect(renderToStaticMarkup(<ReferenceTrialHost hosts={{ ...hosts, codex_trial: false }} optedIn={false} disabled={false} onChange={() => {
    }} />)).toBe("");
  });
  it("includes trial host only in explicit preview and generation payloads", async () => {
    const request = vi.fn().mockImplementation(() => Promise.resolve(new Response("{}")));
    vi.stubGlobal("fetch", request);
    const input: ReferenceWritingInput = { instruction: "synthetic", style_scene_ids: [], character_ids: [], expected_current_draft_id: null, mode: "create", separate_actors: true };
    await previewReferenceWriting("http://local", "p", "s", input);
    expect(JSON.parse(request.mock.calls[0][1].body)).not.toHaveProperty("host");
    await previewReferenceWriting("http://local", "p", "s", { ...input, host: "codex_trial" });
    await generateReferenceWriting("http://local", "p", "s", { ...input, host: "codex_trial" }, "fingerprint");
    expect(JSON.parse(request.mock.calls[1][1].body).host).toBe("codex_trial");
    expect(JSON.parse(request.mock.calls[2][1].body)).toMatchObject({ host: "codex_trial", confirm: true, expected_fingerprint: "fingerprint" });
    const bypass = { canGenerate: true, dirty: false, protectedScope: false, sceneId: "s", indexReady: true, mode: "rewrite" as const, hasPov: false, hasLocation: false, discussionReady: true, writingReady: true, revisionReady: true };
    expect(referenceWritingAvailability(bypass).generationBlocked).toBe(false);
    for (const gate of [{ dirty: true }, { protectedScope: true }, { indexReady: false }, { canGenerate: false }])
      expect(referenceWritingAvailability({ ...bypass, ...gate }).generationBlocked).toBe(true);
  });
  it("names trial executions and exposes successful receipts and cost boundaries", async () => {
    await activateLocale("en-US");
    expect(referenceExecutionName({ host: "codex_app_server_trial", model: "gpt-6.3-astra" })).toContain("GPT-6.3 Astra");
    const html = renderToStaticMarkup(<ReferenceReceipts calls={6} receipts={[{ stage: "main", model: "gpt-6.3-astra", status: "completed" }, { stage: "writer", model: "gpt-6.3-astra", status: "completed" }]} />);
    expect(html).toContain("Calls");
    expect(html).toContain("6");
    expect(html).toContain("writer");
    expect(html).toContain("completed");
    expect(html).toContain("plan allowance");
  });
  it("mounts no attribution select options on collapsed rows in large books", () => {
    const roster = Array.from({ length: 1600 }, (_, i) => ({ ...character, id: `c${i}`, name: `Synthetic person ${i}` }));
    const html = renderToStaticMarkup(<UsageCard usage={usage} characters={roster} canEdit onCorrect={() => {
    }} />);
    expect(html).not.toContain("<select");
    expect(html).not.toContain("Synthetic person 1599");
    expect(html).toContain(usage.quote);
  });
});
it("explains stale, permission, validation and uncertain host failures without exposing backend details", () => {
  for (const [status, match] of [[409, "preview again"], [403, "permission"], [422, "invalid"], [502, "may have started"]] as const) {
    const message = referenceFailureMessage(new ApiRequestError(status, "synthetic hidden host detail"), true);
    expect(message).toContain(match);
    expect(message).not.toContain("synthetic hidden");
  }
});
describe("reference run progress and explicit continuation", () => {
  const status: ReferenceRunStatus = { state: "running", run_id: "run-exact", proposal_id: null, planned_calls: 6, completed_stages: ["main", "actor:one"], active_stage: "writer", remaining_calls: 1, partial_characters: 123 };
  it("reads status by exact encoded fingerprint without dispatching a model", async () => {
    const request = vi.fn().mockImplementation(() => Promise.resolve(new Response(JSON.stringify(status))));
    vi.stubGlobal("fetch", request);
    expect(await loadReferenceRunStatus("http://local", "p /", "s", "fp /+?")).toEqual(status);
    expect(request.mock.calls[0][0]).toContain("/projects/p%20%2F/scenes/s/reference-writing/status?fingerprint=fp+%2F%2B%3F");
    expect(request.mock.calls[0][1]).toBeUndefined();
    expect(request).toHaveBeenCalledTimes(1);
  });
  it("blocks running/reserved and unknown status, and reopens completed output without generation", () => {
    expect(referenceRunAction(null)).toBe("loading");
    expect(referenceRunAction(status)).toBe("wait");
    expect(referenceRunAction({ ...status, state: "reserved" })).toBe("wait");
    expect(referenceRunAction({ ...status, state: "completed", proposal_id: "proposal" })).toBe("open");
    expect(referenceRunAction({ ...status, state: "failed" })).toBe("resume");
    expect(referenceRunAction({ ...status, state: "unknown" })).toBe("resume");
    expect(referenceRunAction({ ...status, state: "new" })).toBe("generate");
    expect(referenceResumeAuthorization(status, true)).toBeUndefined();
    expect(referenceResumeAuthorization({ ...status, state: "failed" }, false)).toBeUndefined();
    expect(referenceResumeAuthorization({ ...status, state: "unknown", run_id: null }, true)).toBeUndefined();
  });
  it("adds retry authorization only for an explicit failed/unknown continuation", async () => {
    const request = vi.fn().mockImplementation(() => Promise.resolve(new Response("{}")));
    vi.stubGlobal("fetch", request);
    const input: ReferenceWritingInput = { instruction: "synthetic", style_scene_ids: [], character_ids: [], expected_current_draft_id: "draft", mode: "rewrite", separate_actors: true };
    await generateReferenceWriting("http://local", "p", "s", input, "fp");
    expect(JSON.parse(request.mock.calls[0][1].body)).not.toHaveProperty("resume_run_id");
    const authorization = referenceResumeAuthorization({ ...status, state: "unknown" }, true);
    await generateReferenceWriting("http://local", "p", "s", input, "fp", authorization);
    expect(JSON.parse(request.mock.calls[1][1].body)).toMatchObject({ expected_fingerprint: "fp", resume_run_id: "run-exact", authorize_retry: true, confirm: true });
  });
  it("shows completed phases, long Writer progress and explicit duplicate-billing consent in both locales", async () => {
    for (const locale of ["zh-CN", "en-US"] as const) {
      await activateLocale(locale);
      const html = renderToStaticMarkup(<ReferenceRunProgress status={status} />);
      expect(html).toContain("123");
      expect(html).toContain("actor:one");
      expect(html).toContain(locale === "zh-CN" ? "当前阶段" : "Current phase");
      const consent = renderToStaticMarkup(<ReferenceResumeConsent status={{ ...status, state: "unknown" }} checked={false} disabled={false} onChange={() => {
      }} />);
      expect(consent).toContain(locale === "zh-CN" ? "重复计费" : "billed again");
      expect(consent).not.toContain('checked=""');
    }
  });
});
