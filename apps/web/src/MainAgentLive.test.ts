import { expect, it } from "vitest";
import { readEffortChoice, saveEffortChoice } from "./MainAgentLive";
import { followsLiveOutput, reduceLiveTurn } from "./authoringStream";
it("stores only scoped level and refuses removed or foreign choices", () => {
  let value: string | null = null;
  const storage = { getItem: () => value, setItem: (_key: string, data: string) => { value = data; } };
  saveEffortChoice(storage, "profile/model", "high");
  expect(JSON.parse(value!)).toEqual({ scope: "profile/model", level: "high" });
  expect(readEffortChoice(storage, "profile/model", ["low", "high"])).toBe("high");
  expect(readEffortChoice(storage, "profile/model", ["low"])).toBe("default");
  expect(readEffortChoice(storage, "different/model", ["high"])).toBe("default");
  saveEffortChoice(storage, "profile/model", "provider_default");
  expect(readEffortChoice(storage, "profile/model", ["high"])).toBe("provider_default");
  expect(readEffortChoice({getItem:()=>{throw Error();}}, "profile/model", ["high"])).toBe("default");
});
it("only provider thinking events enter thinking, public text enters writing", () => {
  const initial = {text:"",phase:"working"};
  const thinking = reduceLiveTurn(initial,{type:"status",status:"thinking"});
  expect(thinking.phase).toBe("thinking");
  expect(reduceLiveTurn(thinking,{type:"text_delta",text:"reply"})).toEqual({text:"reply",phase:"writing",tool:undefined});
});
it("follows output near the bottom while preserving an author's history reading position", () => {
  expect(followsLiveOutput(800,1000,200)).toBe(true);
  expect(followsLiveOutput(300,1000,200)).toBe(false);
});

it("remembers different model selections across a new app window", () => {
  const values = new Map<string,string>();
  const storage = {getItem:(k:string)=>values.get(k) ?? null,setItem:(k:string,v:string)=>{values.set(k,v);}};
  saveEffortChoice(storage,"first-model","medium");
  saveEffortChoice(storage,"second-model","high");
  expect(readEffortChoice(storage,"first-model",["low","medium"])).toBe("medium");
  expect(readEffortChoice(storage,"second-model",["high"])).toBe("high");
});
