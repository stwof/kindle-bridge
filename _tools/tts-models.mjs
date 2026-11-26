#!/usr/bin/env node
/**
 * TTS 模型预置 / 镜像工具。
 *
 * 背景：Coqui TTS 首次使用某个声音时，会从 HuggingFace 下载模型到
 * ~/.local/share/tts（约 40~120 MB）。国内网络常失败，且离线机器无法下载。
 *
 * 本工具提供三条路径（都不改动业务代码，只操作模型缓存目录）：
 *
 *   1) 镜像下载：设置 HF_ENDPOINT 指向可达镜像后，触发一次合成即可走镜像。
 *      node _tools/tts-models.mjs --mirror https://hf-mirror.com
 *      输出建议在 PowerShell 里设置的环境变量，由用户自己执行。
 *
 *   2) 导出缓存：把已下载的模型打包成 tar.gz，可拷到离线机器。
 *      node _tools/tts-models.mjs --export <输出.tar.gz> [声音id ...]
 *      不带声音 id 时导出全部。
 *
 *   3) 导入缓存：把 tar.gz 解包到模型缓存目录，离线机器即可直接用。
 *      node _tools/tts-models.mjs --import <输入.tar.gz>
 *
 * 缓存目录默认 ~/.local/share/tts，可用 KB_TTS_CACHE 环境变量覆盖
 * （对应 Python 侧 kindle/tts.py::_model_cache_dir 读取的同名变量）。
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";

const cacheDir = process.env.KB_TTS_CACHE
  || path.join(os.homedir(), ".local", "share", "tts");
const args = process.argv.slice(2);

function die(msg) {
  console.error(`[tts-models] ERROR: ${msg}`);
  process.exit(1);
}

function run(cmd, cmdArgs, opts = {}) {
  const r = spawnSync(cmd, cmdArgs, {
    stdio: opts.capture ? "pipe" : "inherit",
    shell: process.platform === "win32",
  });
  if (r.error) die(`${cmd} failed: ${r.error.message}`);
  if (r.status !== 0) die(`${cmd} exited with ${r.status}`);
  return r.stdout ? r.stdout.toString("utf8") : "";
}

/* ---------- 镜像设置指引 ---------- */
if (args[0] === "--mirror") {
  const endpoint = args[1];
  if (!endpoint) die("用法：node _tools/tts-models.mjs --mirror <镜像URL>");
  console.log("[tts-models] Coqui 模型通过 HuggingFace Hub 下载，可用 HF_ENDPOINT 换源。");
  console.log("[tts-models] 在当前 PowerShell 会话执行（或写进用户环境变量）：");
  console.log("");
  console.log(`  $env:HF_ENDPOINT = "${endpoint}"`);
  console.log(`  $env:KB_TTS_CACHE = "${cacheDir}"   # 可选：自定义缓存目录`);
  console.log("");
  console.log("[tts-models] 之后在 App 里首次合成任一声音，即会从镜像下载并缓存。");
  console.log("[tts-models] 常用镜像：https://hf-mirror.com");
  process.exit(0);
}

/* ---------- 导出 ---------- */
if (args[0] === "--export") {
  const out = args[1];
  if (!out) die("用法：node _tools/tts-models.mjs --export <输出.tar.gz> [声音id...]");
  if (!fs.existsSync(cacheDir)) die(`缓存目录不存在：${cacheDir}`);
  const wanted = args.slice(2);
  const entries = fs.readdirSync(cacheDir, { withFileTypes: true })
    .filter((e) => e.isDirectory())
    .filter((e) => !wanted.length || wanted.some((w) => e.name.includes(w.replace(/\//g, "--"))))
    .map((e) => e.name);
  if (!entries.length) die("缓存里没有匹配的声音目录");
  fs.mkdirSync(path.dirname(path.resolve(out)), { recursive: true });
  console.log(`[tts-models] exporting ${entries.length} model(s) to ${out}`);
  // Windows 路径含冒号，tar 会误判为远程主机；--force-local 强制本地路径。
  run("tar", ["--force-local", "-czf", out, "-C", cacheDir, ...entries]);
  console.log("[tts-models] DONE. 把该 tar.gz 拷到目标机器后，用 --import 导入。");
  process.exit(0);
}

/* ---------- 导入 ---------- */
if (args[0] === "--import") {
  const input = args[1];
  if (!input || !fs.existsSync(input)) die(`找不到输入文件：${input}`);
  fs.mkdirSync(cacheDir, { recursive: true });
  console.log(`[tts-models] importing into ${cacheDir}`);
  run("tar", ["--force-local", "-xzf", input, "-C", cacheDir]);
  const got = fs.readdirSync(cacheDir, { withFileTypes: true })
    .filter((e) => e.isDirectory()).map((e) => e.name);
  console.log(`[tts-models] DONE. 缓存现有 ${got.length} 个模型目录：`);
  got.forEach((g) => console.log(`  - ${g}`));
  process.exit(0);
}

/* ---------- 帮助 ---------- */
console.log(`TTS 模型预置工具
  缓存目录：${cacheDir}

用法：
  node _tools/tts-models.mjs --mirror <镜像URL>              查看镜像设置指引
  node _tools/tts-models.mjs --export <out.tar.gz> [声音id]  导出已下载模型
  node _tools/tts-models.mjs --import <in.tar.gz>            导入模型到缓存
`);
