import { afterEach,beforeEach,describe,expect,it,vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { activateLocale } from "./localization";
import { NarrativeEvidenceCard,NarrativeMemoryPanel } from "./NarrativeMemoryPanel";
import { createSharedGrant,createNarrativeHook,localHookPins,boundRecallInput,memoryPath,recallNarrativeMemory,splitMemoryIds,type NarrativeEvidence } from "./narrativeMemory";
import type { SourceDocumentSummary } from "./api";
const evidence: NarrativeEvidence={ id: "scene-1",title: "夜市",project_id: "book",quote: "synthetic clue",score: 2,reasons: ["same motif"],kind: "draft_evidence",source_pin: { scene_id: "scene-1",draft_id: "draft-1",version: 2,text_sha256: "a".repeat(64) },start: 2,end: 16 };
beforeEach(async () => {
  await activateLocale("zh-CN");
});
afterEach(() => vi.unstubAllGlobals());
describe("narrative memory author workbench",() => {
  it("offers chapter titles to distinguish identically titled imported scenes",() => {
    const projects=[{
      id: "book",title: "合成作品",status: "active",properties: {},chapters: [
        { id: "chapter-1",title: "第一章 夜市",properties: {},scenes: [{ id: "scene-1",title: "正文",properties: {} }] },
        { id: "chapter-2",title: "第二章 旧塔",properties: {},scenes: [{ id: "scene-2",title: "正文",properties: {} }] }
      ]
    }];
    const html=renderToStaticMarkup(<NarrativeMemoryPanel apiBase="" projectId="book" projects={projects} sceneId="scene-2" canEdit />);
    expect(html).toContain("第一章 夜市 · 正文");
    expect(html).toContain("第二章 旧塔 · 正文");
    expect(html).toContain('<option value="scene-2" selected="">');
  });
  it("renders exact source evidence",() => {
    const html=renderToStaticMarkup(<NarrativeEvidenceCard item={evidence} />);
    for(const text of ["synthetic clue","draft-1","v2","2–16","a".repeat(64)])
      expect(html).toContain(text);
  });
  it("distinguishes Source document pins from saved manuscript versions",() => {
    const item: NarrativeEvidence={ ...evidence,kind: "source_document",source_document_id: "source-1",source_stale: true,source_pin: { kind: "source_document",source_document_id: "source-1",updated_at: "2026-01-01",checksum_sha256: "b".repeat(64),text_sha256: "c".repeat(64) } };
    const html=renderToStaticMarkup(<NarrativeEvidenceCard item={item} />);
    expect(html).toContain("参考设定资料");
    expect(html).toContain("不是正文或正式设定");
    expect(html).toContain("来源已变化");
    expect(html).toContain("source-1");
    expect(html).not.toContain("draft-1");
    expect(html).not.toContain("vundefined");
    expect(localHookPins([evidence,item,{ ...evidence,project_id: "foreign" },{ ...evidence,grant_id: "shared" },{ ...evidence,source_stale: true }],"book")).toEqual([evidence.source_pin]);
  });
  it("offers only same-language ready local references, with none selected",() => {
    const source=(id: string,language: string,extraction_status: SourceDocumentSummary["extraction_status"]): SourceDocumentSummary => ({ contract_version: "source_document_v1",id,project_id: "book",title: id,relative_path: id+".txt",language,media_type: "text/plain",byte_size: 1,checksum_sha256: "a".repeat(64),extraction_status,character_count: 2,warnings: [],provenance: { imported_by: "author",imported_via: "local_file" },created_at: "2026-01-01",updated_at: "2026-01-01" });
    const html=renderToStaticMarkup(<NarrativeMemoryPanel apiBase="" projectId="book" projects={[{ id: "book",title: "测试书",language: "zh-CN",status: "active",properties: {},chapters: [] }]} sources={[source("本书设定","zh-CN","ready"),source("foreign-language","en-US","ready"),source("archived-secret","zh-CN","archived"),{ ...source("foreign-project","zh-CN","ready"),project_id: "other" }]} canEdit />);
    expect(html).toContain("本书设定");
    expect(html).toContain("默认不选用");
    for(const hidden of ["foreign-language","archived-secret","foreign-project"])
      expect(html).not.toContain(hidden);
    expect(html.slice(html.indexOf("<fieldset>"),html.indexOf("</fieldset>"))).not.toContain('checked=""');
  });
  it("keeps loaded prose bounded visibly and sends exact hook pins",async () => {
    expect(boundRecallInput("甲".repeat(4001))).toEqual({ text: "甲".repeat(4000),truncated: true });
    const request=vi.fn().mockResolvedValue(new Response("{}"));
    vi.stubGlobal("fetch",request);
    const evidence_refs=localHookPins([evidence],"book");
    await createNarrativeHook("http://local","book",{ title: "线索",description: "待回收",scene_id: "scene-1",entity_ids: [],trigger_terms: [],status: "open",evidence_refs });
    expect(JSON.parse(request.mock.calls[0][1].body).evidence_refs).toEqual([evidence.source_pin]);
  });
  it("works before a scene exists with independent local recall",() => {
    const html=renderToStaticMarkup(<NarrativeMemoryPanel apiBase="" projectId="book" canEdit={false} />);
    for(const text of ["叙事记忆","自动本地唤醒","不会授予 Writer","不发送模型请求"])
      expect(html).toContain(text);
    expect(html).toContain('type="submit" class="primary" disabled=""');
  });
  it("supports English without changing author text",async () => {
    await activateLocale("en-US");
    const html=renderToStaticMarkup(<NarrativeEvidenceCard item={evidence} />);
    expect(html).toContain("Sources and evidence");
    expect(html).toContain("夜市");
  });
  it("scopes recall to a project and selected grants only",async () => {
    const request=vi.fn().mockResolvedValue(new Response(JSON.stringify({ evidence: [] })));
    vi.stubGlobal("fetch",request);
    await recallNarrativeMemory("http://local","book/a",{ scene_id: "s",query: "key",shared_grant_ids: [] });
    expect(request.mock.calls[0][0]).toBe("http://local/projects/book%2Fa/narrative-memory/recall");
    expect(JSON.parse(request.mock.calls[0][1].body)).toEqual({ scene_id: "s",query: "key",shared_grant_ids: [],limit: 12,other_limit:3 });
  });
  it("sends exact grant consent without prose",async () => {
    const request=vi.fn().mockResolvedValue(new Response(JSON.stringify({ id: "g" })));
    vi.stubGlobal("fetch",request);
    await createSharedGrant("http://local","source",{ target_project_id: "target",scene_ids: ["s1"],rationale: "shared city",confirm: true });
    expect(JSON.parse(request.mock.calls[0][1].body)).toEqual({ target_project_id: "target",scene_ids: ["s1"],rationale: "shared city",confirm: true });
    expect(splitMemoryIds("s1，s2\ns1, ")).toEqual(["s1","s2"]);
    expect(memoryPath("a/b")).toContain("a%2Fb");
  });
});
