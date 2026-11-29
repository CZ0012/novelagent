import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, expect, it } from "vitest";
import { activateLocale } from "./localization";
import { WorkFolderPanel, folderRows, folderDecisionPending, boundedBrowserFiles, type FolderScan } from "./WorkFolderPanel";
import { authoringToolNavigation } from "./authoring";
const scan:FolderScan={binding_id:"binding-test",folder_name:"A book",folder_path:"local",files:[{relative_path:"正文/第一章.txt",name:"第一章.txt",size:10,sha256:"a",change:"added"},{relative_path:"旧稿/第一章.txt",name:"第一章.txt",size:10,sha256:"b",change:"added"},{relative_path:"notes.txt",name:"notes.txt",size:10,sha256:"c",change:"modified"},{relative_path:"x.pdf",name:"x.pdf",size:10,sha256:"d",change:"added"}],missing:["deleted.txt"],skipped:0,limited:false};
beforeEach(async()=>{await activateLocale("zh-CN");});
it("suggests manuscript inclusion and keeps archives, uncertain and unsupported inputs excluded",()=>{
 const rows=folderRows(scan,{version:0,entries:[]});
 expect(rows.map(row=>[row.category,row.included])).toEqual([["manuscript",true],["old_draft",false],["uncertain",false],["uncertain",false]]);
});
it("retains author exclusions and inclusions across changed hashes while requiring new review",()=>{
 const rows=folderRows(scan,{version:2,entries:[{relative_path:scan.files[0].relative_path,sha256:"a",category:"manuscript",included:false},{relative_path:"notes.txt",sha256:"old",category:"uncertain",included:true}]});
 expect(rows[0].included).toBe(false);expect(rows[0].reason).toBe("reviewed");expect(rows[2].included).toBe(true);
});
it("opens folder workflow only from a validated author-action navigation trace",()=>{
 const value={tool:"open_workflow",args:{target:"work_folder"},result:{executed:false,status:"requires_author_action",navigation:{target:"work_folder"}}};
 expect(authoringToolNavigation(JSON.stringify(value))).toEqual({target:"work_folder"});
 expect(authoringToolNavigation(JSON.stringify({...value,result:{...value.result,executed:true}}))).toBeNull();
});
it("renders projectless folder selection and graceful browser guidance in both locales",async()=>{
 for(const locale of ["zh-CN","en-US"] as const){await activateLocale(locale);const html=renderToStaticMarkup(<WorkFolderPanel apiBase="http://local" projectId="" canWrite prepareImport={async()=>{throw new Error();}} onImported={async()=>{}} onCreate={async()=>"new-project"} onClose={()=>{}}/>);expect(html).toContain(locale==="zh-CN"?"选择其他作品文件夹":"Choose another works folder");expect(html).toContain('webkitdirectory=""');expect(html).toContain(locale==="zh-CN"?"浏览器":"Browser");}
});

it("skips exact acknowledged decisions and retries changed category, hash or selection", () => {
  const rows = folderRows(scan, {version:0, entries:[]});
  const entry = {relative_path:rows[0].relative_path,sha256:rows[0].sha256,category:rows[0].category,included:rows[0].included};
  const manifest = {version:1,entries:[entry]};
  expect(folderDecisionPending(rows[0],manifest)).toBe(false);
  expect(folderDecisionPending({...rows[0],sha256:"changed"},manifest)).toBe(true);
  expect(folderDecisionPending({...rows[0],included:false},manifest)).toBe(true);
  expect(folderDecisionPending({...rows[0],category:"setting"},manifest)).toBe(true);
});
it("bounds browser selection before reading unsupported, temporary or oversized file bytes", () => {
  const file = (name:string,size:number) => ({name,size,arrayBuffer:()=>{throw new Error("must not read");}} as unknown as File);
  const accepted = file("chapter.docx",100);
  const result = boundedBrowserFiles([file("~$chapter.docx",100),file("test.pdf",100),file("large.txt",17*1024*1024),accepted]);
  expect(result.files).toEqual([accepted]);expect(result.skipped).toBe(3);
  const limited = boundedBrowserFiles(Array.from({length:501},()=>accepted));
  expect(limited.files).toHaveLength(500);expect(limited.limited).toBe(true);
});
