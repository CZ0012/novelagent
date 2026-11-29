import { describe, expect, it } from "vitest";
import { sourceLibraryDisplayPath, sourceLibraryFolders } from "./sourceLibraryPaths";

const binding = "a".repeat(64);
const otherBinding = "b".repeat(64);
describe("source library display folders", () => {
  it("hides native binding wrappers while retaining distinct storage keys", () => {
    expect(sourceLibraryFolders(`work-folder/${binding}/chapters/one.txt`)).toEqual([
      { name: "chapters", path: `library/work-folder/${binding}/chapters` }
    ]);
    expect(sourceLibraryFolders(`work-folder/${otherBinding}/chapters/one.txt`)[0].path)
      .not.toBe(sourceLibraryFolders(`work-folder/${binding}/chapters/one.txt`)[0].path);
    expect(sourceLibraryFolders(`work-folder/${binding}/one.txt`)).toEqual([]);
    expect(sourceLibraryDisplayPath(`work-folder/${binding}/one.txt`)).toBe("one.txt");
  });
  it("hides browser binding wrappers only with their exact digest format", () => {
    expect(sourceLibraryDisplayPath(`work-folder/browser-${"c".repeat(24)}/book/one.txt`)).toBe("book/one.txt");
    expect(sourceLibraryDisplayPath("work-folder/browser-hello/book/one.txt")).toBe("work-folder/browser-hello/book/one.txt");
  });
  it("keeps ordinary imported folders including folders named work-folder", () => {
    expect(sourceLibraryFolders("book/chapters/one.txt")).toEqual([
      { name: "book", path: "library/book" },
      { name: "chapters", path: "library/book/chapters" }
    ]);
    expect(sourceLibraryFolders("work-folder/foo/one.txt")).toEqual([
      { name: "work-folder", path: "library/work-folder" },
      { name: "foo", path: "library/work-folder/foo" }
    ]);
  });
});
