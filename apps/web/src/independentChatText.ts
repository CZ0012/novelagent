export function independentChatText(locale:string) {
  return locale === "en-US" ? {
    newChat:"New chat", link:"Attach to a book",linkHelp:"Attach this conversation and its entire original history to the selected book. The history is preserved under the same conversation; no duplicate or automatic canon changes are created.",linkTarget:"Book",chooseProject:"Choose an existing book",linkConfirm:"Attach entire conversation",linkFailed:"Attachment was not confirmed. Retry the same book to check the saved result; do not send more messages until resolved.", independent:"Independent chat", noProject:"No project attached", inBook:"New chat in this book",
    chats:"Independent conversations", empty:"Start with anything you want to discuss.", help:"This chat has no manuscript, project references or canon attached. Opening a folder or choosing a project starts a separate book workflow; this history stays independent.",
    placeholder:"Ask a question, explore an idea, or discuss your next book…", send:"Send", retry:"Refresh conversation", failure:"This action did not finish. Refresh saved history before deciding whether to send again.",
    readonly:"Your current permission allows reading saved conversations only.", needsModel:"Set up the Main Agent connection to send messages.",settings:"Open model settings",folder:"Open works folder", saved:"Saved locally",newTitle:"New conversation",loadError:"Could not load conversations.",loading:"Loading…",noChats:"No saved conversations yet.",language:"Conversation language",running:"This conversation is still running. Refresh to check its saved result.",refresh:"Refresh",newBook:"Create a book project", search:"Find conversation",older:"Load earlier messages"
  } : {
    newChat:"新聊天", link:"关联到作品",linkHelp:"将这段聊天及全部原始历史关联到所选作品。聊天记录会完整保留，不会复制出另一份，也不会自动改写正史。",linkTarget:"目标作品",chooseProject:"选择已有作品",linkConfirm:"确认关联全部聊天历史",linkFailed:"尚未确认关联结果。可对同一本作品再次确认以核对已保存结果；请先完成核对，再继续发送消息。", independent:"独立聊天", noProject:"未关联项目", inBook:"在本书中开新聊天",
    chats:"独立聊天记录", empty:"想聊什么，都可以从这里开始。",help:"这次聊天没有附带任何书稿、项目材料或正史。打开作品文件夹或选择一本书，会进入单独的项目工作区；这段聊天不会悄悄归入那本书。",
    placeholder:"问个问题、聊聊灵感，或一起想下一本书……",send:"发送",retry:"刷新已保存的聊天",failure:"这次操作未完成。请先刷新已保存的聊天，再决定是否重新发送。",
    readonly:"当前权限仅可查看已保存的聊天。",needsModel:"配置主 Agent 连接后即可发送消息。",settings:"打开模型设置",folder:"打开作品文件夹",saved:"已保存在本机",newTitle:"新聊天",loadError:"聊天记录未能载入。",loading:"正在载入……",noChats:"还没有保存的聊天。",language:"聊天语言",running:"这次聊天仍在运行。可刷新查看已保存的结果。",refresh:"刷新",newBook:"创建一本书的项目",search:"查找聊天",older:"查看更早的消息"
  };
}
