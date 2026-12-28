// F-21：前端定位串格式判别（唯一一处；与 desktop/epubdoc.py::locator_format 对齐）。
export type LocatorKind = "kb" | "cfi" | "none";

export function locatorKind(loc?: string | null): LocatorKind {
  const s = (loc || "").trim();
  if (s.startsWith("kb:")) return "kb";
  if (s.startsWith("epubcfi(")) return "cfi";
  return "none";
}
