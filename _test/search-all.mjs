// 搜索功能（F-01）统一测试入口：把四套浏览器实测串成一次回归项。
//
// 为什么要统一入口：每套脚本各自起一次 Edge + 构建一次 harness，冷启动要几十秒。
// 串成一项后，回归里只多一个条目，但覆盖面是四套之和。
//
// 覆盖：
//   f01-search-integration.mjs   31 断言 —— 产出结构、CFI 跳转、500 上限、大小写
//   f01-search-integration2.mjs  19 断言 —— 耗时、UI 不冻结、同段多次命中、MOBI 直读
//   f01-reader-integration.mjs  11 断言 —— 真实 Reader 组件、侧栏三段式、正文宽度恒定
//   v01/verify-search.mjs        72 断言 —— 独立验证：去抖时序、取消、CBZ 边界、可访问性
//
// 用法：
//   node _test/search-all.mjs            # 跑全部四套
//   node _test/search-all.mjs --quick    # 只跑快的那套（跳过浏览器端到端）
//
// 输出格式与其它回归脚本一致：「通过 N / 失败 M」，run-regression.py 可直接解析。
import { spawn } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));

const SUITES = [
  { label: "搜索(前端集成)", file: "f01-search-integration.mjs", browser: true },
  { label: "搜索(前端集成2)", file: "f01-search-integration2.mjs", browser: true },
  { label: "搜索(阅读器UI)", file: "f01-reader-integration.mjs", browser: true },
  { label: "搜索(独立验证)", file: "v01/verify-search.mjs", browser: true },
];

/** 跑一套，解析它的「通过 N / 失败 M」 */
function runSuite(suite) {
  return new Promise((resolve) => {
    const t0 = Date.now();
    const proc = spawn("node", [path.join(HERE, suite.file)], {
      stdio: ["ignore", "pipe", "pipe"],
      shell: false,
    });
    let out = "";
    proc.stdout.on("data", (d) => {
      out += d.toString();
      process.stdout.write(d);
    });
    proc.stderr.on("data", (d) => {
      out += d.toString();
      process.stderr.write(d);
    });
    const timer = setTimeout(() => {
      console.error(`  （${suite.label} 超时，终止）`);
      try { proc.kill(); } catch { /* ignore */ }
    }, 420000);
    proc.on("close", (code) => {
      clearTimeout(timer);
      const dt = ((Date.now() - t0) / 1000).toFixed(1);
      // 解析该套自己的计数（同一套里可能有多个「通过 N / 失败 M」，取最后一个）
      const all = [...out.matchAll(/通过\s*(\d+)\s*\/\s*失败\s*(\d+)/g)];
      const last = all[all.length - 1];
      resolve({
        label: suite.label,
        code,
        passed: last ? Number(last[1]) : null,
        failed: last ? Number(last[2]) : null,
        seconds: Number(dt),
      });
    });
  });
}

const quick = process.argv.includes("--quick");
const suites = quick ? [] : SUITES;

if (quick) {
  console.log("--quick：跳过搜索的浏览器端到端（需要真实 Edge + CDP）");
  console.log("\n合计：通过 0 / 失败 0");
  process.exit(0);
}

console.log(`搜索功能统一测试入口 · 共 ${suites.length} 套\n`);
let totalPass = 0;
let totalFail = 0;
let broken = 0;
const rows = [];

for (const suite of suites) {
  console.log(`\n${"=".repeat(60)}\n▶ ${suite.label}（${suite.file}）\n${"=".repeat(60)}`);
  const r = await runSuite(suite);
  rows.push(r);
  if (r.passed === null) {
    // 没解析出计数：按布尔处理（跑完但输出格式变了）
    broken += r.code === 0 ? 0 : 1;
    if (r.code !== 0) totalFail += 1;
  } else {
    totalPass += r.passed;
    totalFail += r.failed;
  }
  // 套间留白：上一套的 Edge 进程退出后端口与 profile 目录还在释放中，
  // 紧接着起下一套会偶发页面异常（表现为「全程无未捕获异常」失败）。
  await new Promise((r2) => setTimeout(r2, 1500));
}

console.log(`\n${"=".repeat(60)}\n汇总\n${"=".repeat(60)}`);
for (const r of rows) {
  const cnt = r.passed === null ? `退出码 ${r.code}` : `${r.passed} 通过 / ${r.failed} 失败`;
  console.log(`  ${r.label.padEnd(18, " ")} ${String(cnt).padEnd(22)} ${r.seconds}s`);
}
console.log(`\n合计：通过 ${totalPass} / 失败 ${totalFail}`);
if (totalFail || broken) {
  process.exitCode = 1;
}
