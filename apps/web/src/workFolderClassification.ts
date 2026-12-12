export type WorkFileCategory = "manuscript" | "setting" | "old_draft" | "uncertain";
type Suggestion = {
  category: WorkFileCategory;
  reason: "archive" | "setting" | "chapter" | "excerpt" | "unknown";
};

const chapterHeading = /^(?:#{1,4}\s*)?(?:第[\d〇零一二三四五六七八九十百千万两]+[章回节幕卷]|chapter\s+(?:\d+|[ivxlcdm]+\b)|prologue\b|epilogue\b|序章|楔子|尾声)/i;
const archive = /旧稿|废稿|废案|弃稿|弃用|作废|备份|存档版|拆章前|原有\s*word\s*稿|本地历史|(?:^|[\s_.()/-])(?:old(?:[\s_-]+drafts?)?|backup|archive[d]?|discarded|obsolete)(?:$|[\s_.()/-])/i;
const setting = /设定|世界观|人物小传|人物表|人物卡|角色卡|角色表|势力表|时间线|年表|地理志|大纲|(?:^|[\s_.()/-])(?:lore|worldbuilding|settings?|outline[s]?|timeline|character[\s_-]*(?:sheets?|profiles?|bios?)|story[\s_-]*bible)(?:$|[\s_.()/-])/i;
const manuscript = /(?:^|\/)(?:正文|章节|正稿|manuscript|chapters?)(?:\/|$)/i;
const embeddedVolume = /(?:^|[\s_—-])第[\d〇零一二三四五六七八九十百千万两]+卷(?:$|[\s_—-])/;

/** Suggestions stay on the device. A weak signal leaves the decision to the author. */
export function classifyWorkFile(relativePath: string, excerpt = ""): Suggestion {
  const path = relativePath.normalize("NFKC").replace(/\\/g, "/").replace(/\.[^./]+$/, "");
  if (archive.test(path)) return { category: "old_draft", reason: "archive" };
  if (setting.test(path)) return { category: "setting", reason: "setting" };
  const name = path.split("/").pop() ?? "";
  if (manuscript.test(path) || chapterHeading.test(name) || embeddedVolume.test(name)) return { category: "manuscript", reason: "chapter" };

  const lines = excerpt.slice(0, 1600).split(/\r?\n/).map(line => line.trim()).filter(Boolean);
  const heading = (lines[0] ?? "").replace(/^#{1,4}\s*/, "");
  if (heading.length <= 64) {
    if (archive.test(heading)) return { category: "old_draft", reason: "excerpt" };
    if (setting.test(heading)) return { category: "setting", reason: "excerpt" };
    if (chapterHeading.test(heading)) return { category: "manuscript", reason: "excerpt" };
  }
  const settingFields = lines.filter(line => /^(?:姓名|身份|阵营|所在地|生卒年|时代|势力|人物关系|魔法规则|name|affiliation|occupation|allegiance)\s*[:：]/i.test(line));
  if (settingFields.length >= 2) return { category: "setting", reason: "excerpt" };
  const dialogue = lines.some(line => /^[“「『"][^”」』"]+[”」』"]/.test(line));
  const narrative = lines.filter(line => line.length >= 16 && /[。！？.!?][”」』"]?$/.test(line));
  if (dialogue && narrative.length >= 2) return { category: "manuscript", reason: "excerpt" };
  return { category: "uncertain", reason: "unknown" };
}
