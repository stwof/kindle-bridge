// 用 foliate 真实算法（epubcfi.js 的 fromElements）算 spine itemref 的 CFI 位置。
//
// 只服务于 _test/p0f-verify-spine.py 的交叉验证：
// 「CFI 的 /6/N 数的是完整 spine（含 linear="no"）」这条口径，
// 由 foliate 自己的代码给出，不靠我们自己推。
//
// 用法：P0F_JSON=<spines.json> node _test/p0f-foliate-spine.mjs
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const REPO = process.env.KB_ROOT || path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const mod = await import(pathToFileURL(
  path.join(REPO, "app", "node_modules", "foliate-js", "epubcfi.js")).href);
const { fromElements, parse } = mod;

const data = JSON.parse(fs.readFileSync(process.env.P0F_JSON, "utf-8"));

// ---- 最小假 DOM：epubcfi.js 只用到 nodeType / childNodes / id / parentNode / ownerDocument ----
const mkEl = (tag, attrs, parent, doc) => ({
  nodeType: 1, tagName: tag, id: (attrs && attrs.id) || "",
  childNodes: [], parentNode: parent, ownerDocument: doc,
});
const mkText = (data, parent, doc) => ({
  nodeType: 3, data, parentNode: parent, ownerDocument: doc,
});

for (const book of data) {
  const doc = { nodeType: 9, documentElement: null };
  const opf = mkEl("package", { id: "opf" }, doc, doc);
  doc.documentElement = opf;
  const spine = mkEl("spine", { id: "spine" }, opf, doc);
  const itemrefs = [];
  for (const [kind, a, b] of book.spine_children) {
    if (kind === "el") {
      const el = mkEl(a, b, spine, doc);
      spine.childNodes.push(el);
      itemrefs.push(el);
    } else {
      spine.childNodes.push(mkText(a, spine, doc));
    }
  }
  // 还原 <package> 的子节点顺序：metadata / manifest / spine（带空白文本）
  const metadata = mkEl("metadata", {}, opf, doc);
  const manifestEl = mkEl("manifest", {}, opf, doc);
  opf.childNodes = [mkText("\n", opf, doc), metadata, mkText("\n", opf, doc),
                    manifestEl, mkText("\n", opf, doc), spine, mkText("\n", opf, doc)];

  const cfis = fromElements(itemrefs);
  console.log("=".repeat(78));
  console.log(book.path, " itemref 数:", itemrefs.length, " cfis 数:", cfis.length);
  for (let i = 0; i < itemrefs.length; i++) {
    const idref = itemrefs[i].id;
    const href = book.manifest[idref]?.href ?? "(缺 manifest)";
    const cfi = cfis[i];
    const N = parse(cfi)[0][1]?.index;   // /6/N 的 N
    console.log(`  spine[${i}] CFI=${cfi}  N=${N}  idref=${idref} href=${href}`);
  }
}
