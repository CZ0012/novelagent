import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { AssistantReply } from "./AssistantReply";

function render(text: string, streaming = false) {
  return renderToStaticMarkup(<p><AssistantReply text={text} streaming={streaming}/></p>);
}

describe("displaying bold in assistant replies", () => {
  it.each([
    ["前**重点：**后，**再问一句**。", "前<strong>重点：</strong>后，<strong>再问一句</strong>。"],
    ["**甲****乙**", "<strong>甲</strong><strong>乙</strong>"],
    ["**一段\n两行🙂**", "<strong>一段\n两行🙂</strong>"],
    ["漏了 **结尾", "漏了 **结尾"],
    ["**** 和 2 ** 3，以及 x**2 + y**2", "**** 和 2 ** 3，以及 x**2 + y**2"],
    ["**开头\n\n另一段**", "**开头\n\n另一段**"],
    ["`**语法**`，**正文**", "`**语法**`，<strong>正文</strong>"],
    ["``含 ` 和 **样例**``，**正文**", "``含 ` 和 **样例**``，<strong>正文</strong>"],
    ["```md\n**示例**\n```\n**正文**", "```md\n**示例**\n```\n<strong>正文</strong>"],
    ["~~~html\n**示例**", "~~~html\n**示例**"],
    ["$x**n + y**m$，**正文**", "$x**n + y**m$，<strong>正文</strong>"],
    ["$$a**b + c**d$$，**正文**", "$$a**b + c**d$$，<strong>正文</strong>"],
    ["\\(a**b + c**d\\) **正文**", "\\(a**b + c**d\\) <strong>正文</strong>"],
    ["$5 **一本**，两本 $10", "$5 <strong>一本</strong>，两本 $10"],
    ["\\*\\*星号\\*\\* 和 **粗体**", "\\*\\*星号\\*\\* 和 <strong>粗体</strong>"],
  ])("renders %s", (input, expected) => { expect(render(input)).toBe("<p>"+expected+"</p>"); });

  it("previews a split closing pair then rechecks the final text", () => {
    expect(render("可见*", true)).toBe("<p>可见</p>");
    expect(render("可见**", true)).toBe("<p>可见</p>");
    expect(render("可见**重", true)).toBe("<p>可见<strong>重</strong></p>");
    expect(render("可见**重点*", true)).toBe("<p>可见<strong>重点</strong></p>");
    expect(render("可见**重点**", true)).toBe(render("可见**重点**"));
    expect(render("可见**重点")).toBe("<p>可见**重点</p>");
  });

  it("keeps potential HTML as escaped text and never produces links or images", () => {
    expect(render("**<img src=x>** [打开](demo)")).toBe("<p><strong>&lt;img src=x&gt;</strong> [打开](demo)</p>");
  });
});
