import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, expect, it, vi, afterEach } from "vitest";
import { IndependentChat, IndependentConversations } from "./IndependentChat";
import { activateLocale } from "./localization";
import { streamIndependentTurn } from "./authoringStream";
import { readWorkbenchView, writeWorkbenchView } from "./workbenchView";

beforeEach(async () => { await activateLocale("zh-CN"); });
afterEach(() => vi.unstubAllGlobals());

it("opens an independent composer with no manuscript or file-reference controls, in both locales", async () => {
  for (const locale of ["zh-CN", "en-US"] as const) {
    await activateLocale(locale);
    const html = renderToStaticMarkup(<IndependentChat apiBase="http://local" locale={locale}
      canGenerate modelReady modelLabel="Main" modelKey="model" projects={[]}
      onSession={() => {}} onOpenSettings={() => {}} onOpenFolder={() => {}} onLinked={() => {}} />);
    expect(html).toContain(locale === "zh-CN" ? "未关联项目" : "No project attached");
    expect(html).toContain('class="independent-chat-composer"');
    expect(html).not.toContain("main-agent-manuscript");
    expect(html).not.toContain('type="checkbox"');
    expect(html).toContain(locale === "zh-CN" ? "打开作品文件夹" : "Open works folder");
  }
});

it("keeps standalone history navigation separate from a book's conversations", () => {
  const html = renderToStaticMarkup(<IndependentConversations apiBase="http://local" locale="zh-CN"
    selectedId={null} revision={0} onOpen={() => {}} onTitle={() => {}} />);
  expect(html).toContain("独立聊天记录");
  expect(html).toContain("查找聊天");
});

it("remembers deliberate no-project navigation without losing book positions or the standalone ID", () => {
  const entries = new Map<string,string>();
  const storage = { getItem:(key:string)=>entries.get(key)??null, setItem:(key:string,value:string)=>{entries.set(key,value);} };
  writeWorkbenchView(storage,"local",{projectId:"book",sceneId:"scene",area:"write",sessions:{book:"book-chat"}});
  writeWorkbenchView(storage,"local",{projectId:"",sceneId:"",area:"write",sessions:{"":"independent-chat"}});
  expect(readWorkbenchView(storage,"local")?.projectId).toBe("");
  expect(readWorkbenchView(storage,"local")?.sessions[""]).toBe("independent-chat");
  expect(readWorkbenchView(storage,"local","book")?.sceneId).toBe("scene");
  expect(readWorkbenchView(storage,"local","book")?.sessions.book).toBe("book-chat");
});

it("streams independent turns to their dedicated route and rejects a project-scoped terminal without replay", async () => {
  const fetcher = vi.fn(async (_url: string) => new Response(JSON.stringify({type:"result",result:{session:{id:"chat",project_id:"book",turn_status:"idle"}}})));
  vi.stubGlobal("fetch",fetcher);
  await expect(streamIndependentTurn("http://local","chat",{},()=>{})).rejects.toThrow();
  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(fetcher.mock.calls[0][0]).toBe("http://local/conversations/chat/turn/stream");
});
