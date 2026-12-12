import { describe, expect, it } from "vitest";
import { classifyWorkFile } from "./workFolderClassification";

describe("local work folder classification", () => {
  it("treats archived chapters and superseded lore as old drafts", () => {
    expect(classifyWorkFile("备份/第一章.docx").category).toBe("old_draft");
    expect(classifyWorkFile("worldbuilding/archive/cities.md").category).toBe("old_draft");
  });
  it("uses nested path and explicit chapter markers", () => {
    expect(classifyWorkFile("设定集/白塔.docx").category).toBe("setting");
    expect(classifyWorkFile("第一百二十章 雪.docx").category).toBe("manuscript");
    expect(classifyWorkFile("Chapters/First Light.md").category).toBe("manuscript");
  });
  it("recognizes a book title followed by a volume marker while excluding historical directories first", () => {
    expect(classifyWorkFile("虚构故事-第一卷 云谷.txt").category).toBe("manuscript");
    expect(classifyWorkFile("拆章前的原有 Word 稿/第一章.docx").category).toBe("old_draft");
    expect(classifyWorkFile("作家助手大纲（本地历史）/虚构故事-第一卷 云谷.txt").category).toBe("old_draft");
    expect(classifyWorkFile("作家助手大纲/人物.md").category).toBe("setting");
  });
  it("uses a bounded local excerpt and leaves ambiguous names for review", () => {
    expect(classifyWorkFile("白塔.docx", "# 第九章 雪夜\n风停了。")).toEqual({category:"manuscript",reason:"excerpt"});
    expect(classifyWorkFile("白塔.docx", "无名者\n姓名：陆\n身份：医师").category).toBe("setting");
    expect(classifyWorkFile("旧城.docx", "她捡起旧报纸。").category).toBe("uncertain");
    expect(classifyWorkFile("影.txt", "x".repeat(1800) + "\n姓名：李\n身份：甲").category).toBe("uncertain");
  });
});
