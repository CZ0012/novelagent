import { useEffect, useRef, useState } from "react";
import { BookOpen, ChevronDown, ChevronUp } from "lucide-react";
import { apiGet, apiPost, ApiRequestError, type SourceDocument } from "./api";
import "./manuscript-intake.css";

export type ChapterSpan = {
  title: string; start: number; end: number; characters: number; empty: boolean; marked: boolean;
};
type Index = {
  fingerprint: string; checksum: string; updated_at: string; character_count: number;
  chapters: ChapterSpan[]; preamble_chars: number; suggested_written: number;
  applied_version: number | null; written_chapters: number | null; scene_ids: string[];
};

export function planIntake(chapters: ChapterSpan[], written: number) {
  const prose = chapters.slice(0, written).filter(ch => !ch.empty);
  return {
    count: prose.length,
    held: chapters.slice(written).reduce((sum, ch) => sum + ch.characters, 0),
    tooLong: prose.some(ch => ch.characters > 200000),
    target: Math.min(written, chapters.length - 1),
  };
}

export function ManuscriptIntake({ apiBase, locale, doc, canReview, disabled, execute, onOpen, onStructured }: {
  apiBase: string; locale: string; doc: SourceDocument; canReview: boolean; disabled: boolean;
  execute: (name: string, fn: () => Promise<unknown>) => Promise<void>;
  onOpen: (sceneId: string, title: string) => Promise<void>;
  onStructured: () => Promise<void>;
}) {
  const zh = locale !== "en-US";
  const [index, setIndex] = useState<Index | null>(null);
  const [written, setWritten] = useState(0);
  const [selected, setSelected] = useState(0);
  const [error, setError] = useState("");
  const mounted = useRef(false);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const route = `/projects/${encodeURIComponent(doc.project_id)}/sources/${encodeURIComponent(doc.id)}/manuscript`;
  const act = (step: "scan" | "structure" | "drafts" | "open") => execute("intake-" + step, async () => {
    setError("");
    try {
      if (step === "open" && index) {
        await onOpen(index.scene_ids[selected], index.chapters[selected].title);
        return;
      }
      const result = step === "scan" ? await apiGet<Index>(apiBase, route)
        : await apiPost<Index>(apiBase, route + "/" + step, step === "structure"
          ? { fingerprint: index?.fingerprint, reviewer: "author", confirm_structure: true }
          : { fingerprint: index?.fingerprint, expected_version: index?.applied_version,
              written_chapters: written, confirm_verbatim: true });
      if (!mounted.current) return;
      if (doc.updated_at !== result.updated_at || doc.checksum_sha256 !== result.checksum) {
        setError(zh ? "资料版本已变化，请重新打开。" : "Reopen the changed source.");
        setIndex(null);
        return;
      }
      const cutoff = result.written_chapters ?? (step === "scan" ? result.suggested_written : written);
      const target = planIntake(result.chapters, cutoff).target;
      setIndex(result);
      setWritten(cutoff);
      setSelected(target);
      if (step === "structure") await onStructured();
      if (step === "drafts") await onOpen(result.scene_ids[target], result.chapters[target].title);
    } catch (cause) {
      if (!mounted.current) return;
      const code = cause instanceof ApiRequestError ? cause.category : null;
      setError(code === "manuscript_existing_outline"
        ? (zh ? "这部作品已有其他目录。请在空目录的作品里导入合订稿，已有章节不会被覆盖。" : "Another outline exists. Use a project without chapters.")
        : code === "manuscript_too_many_chapters"
          ? (zh ? "单份文件最多支持 500 章，请按卷拆分。" : "Split the source into volumes of 500 chapters or fewer.")
          : (zh ? "请重新核对资料版本、作品语言和已有目录。已完成的步骤会保留，重新扫描可查看进度。" : "Check the source revision, project language and outline. Scan again to resume."));
    }
  });
  const rows = index?.chapters ?? [];
  const plan = planIntake(rows, written);
  const row = rows[selected];
  const preview = row ? doc.extracted_text?.slice(row.start, Math.min(row.end, row.start + 190)) : "";
  const completed = index?.written_chapters != null;
  return <section className="book-intake">
    <div className="book-intake-line">
      <button type="button" disabled={disabled} onClick={() => {
        if (index) { setIndex(null); setError(""); }
        else void act("scan");
      }}>
        <BookOpen size={15} /> {index ? (zh ? "收起目录" : "Close contents") : (zh ? "分章并接着写" : "Continue a manuscript")}
      </button>
      <small>{zh ? "本地扫描全文，只用当前文件，不调用模型" : "Local scan of this file only. No model call."}</small>
    </div>
    {error && <p role="alert">{error}</p>}
    {index && row && <>
      <p><strong>{zh ? `全文 ${index.character_count.toLocaleString()} 字符 · ${rows.length} 章` : `${index.character_count.toLocaleString()} characters · ${rows.length} chapters`}</strong>
        {" · "}{zh ? `${plan.count} 章正文，${rows.length - written} 章待写` : `${plan.count} with prose, ${rows.length - written} planned`}</p>
      <div className="book-intake-line">
        <label>{zh ? "正文写到" : "Written through"}
          <select value={written} disabled={disabled || completed} onChange={e => {
            const value = Number(e.target.value);
            setWritten(value); setSelected(planIntake(rows, value).target);
          }}>
            <option value={0}>{zh ? "仅标题" : "Titles only"}</option>
            {rows.map((c, i) => <option value={i + 1} key={i}>{c.title}</option>)}
          </select>
        </label>
        <label>{zh ? "核对章节" : "Inspect"}
          <select value={selected} disabled={disabled} onChange={e => setSelected(Number(e.target.value))}>
            {rows.map((c, i) => <option value={i} key={i}>{c.title} · {c.characters}</option>)}
          </select>
        </label>
      </div>
      <details className="book-intake-preview">
        <summary>{zh ? "查看原文片段" : "Check original text"} · {row.title} · {row.characters} {zh ? "字符" : "characters"}
          {(selected >= written || row.empty) && <b>{zh ? " · 仅标题" : " · Title only"}</b>}
        </summary>
        <button type="button" aria-label={zh ? "上一章" : "Previous"} disabled={disabled || !selected} onClick={() => setSelected(selected - 1)}><ChevronUp size={15}/></button>
        <button type="button" aria-label={zh ? "下一章" : "Next"} disabled={disabled || selected === rows.length - 1} onClick={() => setSelected(selected + 1)}><ChevronDown size={15}/></button>
        <p>{row.empty ? (zh ? "本章暂无正文" : "Empty chapter") : preview}{row.end - row.start > 190 ? "…" : ""}</p>
      </details>
      {(plan.held > 0 || index.preamble_chars > 0) && <p className="book-intake-warning">
        {zh ? `${plan.held ? "待写章下的文字（" + plan.held.toLocaleString() + " 字符）" : ""}${index.preamble_chars ? "卷首、卷间文字（" + index.preamble_chars.toLocaleString() + " 字符）" : ""}仅留在资料中，不存为正文。`
          : `Planned chapter text (${plan.held}) and front matter (${index.preamble_chars}) stay in the source only.`}</p>}
      {plan.tooLong && <p role="alert">{zh ? "存在超过 20 万字符的章节，请先检查标题或分章。" : "Check headings. A chapter exceeds 200,000 characters."}</p>}
      {!canReview && <p>{zh ? "建立目录和存入正文需要完整权限。" : "Full permission required to create chapters and drafts."}</p>}
      {!index.applied_version ? <>
        <p>{zh ? "先确认整份目录。每章创建一个正文场景，只写入标题和排列顺序，原文另行确认。" : "Review the full outline. One scene per chapter, titles and order only. Prose is a separate step."}</p>
        <button className="primary" type="button" disabled={!canReview || disabled || plan.tooLong} onClick={() => void act("structure")}>
          {zh ? `确认目录并创建 ${rows.length} 章` : `Approve and create ${rows.length} chapters`}
        </button>
      </> : completed ?
        <button type="button" className="primary" disabled={disabled} onClick={() => void act("open")}>
          {zh ? "打开所选章节" : "Open selected chapter"}
        </button> : <>
          <p>{zh ? `目录已建立。按原文存入前 ${written} 章的非空正文，不覆盖已有草稿。接下来打开「${rows[plan.target].title}」。`
            : `Outline saved. Copy nonempty prose through chapter ${written} without overwriting drafts. Open “${rows[plan.target].title}”.`}</p>
          <button type="button" className="primary" disabled={!canReview || disabled || !plan.count || plan.tooLong} onClick={() => void act("drafts")}>
            {zh ? `确认存入 ${plan.count} 章正文并打开续写` : `Save ${plan.count} drafts and continue`}
          </button>
        </>}
    </>}
  </section>;
}
