/** UI folders retain their storage keys; the work-folder binding is not a user folder. */
export function sourceLibraryFolders(path: string): { name: string; path: string }[] {
  const parts = path.split("/").filter(Boolean);
  const start = sourceLibraryNamespaceLength(parts);
  return parts.slice(start, -1).map((name, index) => ({
    name,
    path: `library/${parts.slice(0, start + index + 1).join("/")}`
  }));
}

function sourceLibraryNamespaceLength(parts: string[]): number {
  return parts[0] === "work-folder" && parts.length >= 3 &&
    /^(?:[a-f0-9]{64}|browser-[a-f0-9]{24})$/i.test(parts[1]) ? 2 : 0;
}

export function sourceLibraryDisplayPath(path: string): string {
  const parts = path.split("/").filter(Boolean);
  return parts.slice(sourceLibraryNamespaceLength(parts)).join("/");
}
