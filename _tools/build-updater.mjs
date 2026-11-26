#!/usr/bin/env node
/**
 * Tauri updater 预埋：生成密钥对、签名更新包、产出 latest.json 清单。
 *
 * 默认形态（不设任何环境变量）：只做普通构建，不注入 updater 配置，
 * 不生成清单、不联网、不弹窗——等同「未启用」，守住暂不发布现状。
 *
 * 启用方式：
 *   1) 生成密钥对（只需一次，私钥绝不进仓库）：
 *        node _tools/build-updater.mjs --gen-key
 *      输出 _tools/updater-keys/<date>/ 下的 .pub / .key；
 *      .key 已加入 .gitignore，公钥需硬编码进 tauri.conf.json（或走 --config patch）。
 *
 *   2) 构建并产出更新清单：
 *        KB_UPDATER_ENDPOINTS="https://your.domain/latest.json" \
 *        KB_UPDATER_PUBKEY="$(cat _tools/updater-keys/<date>/*.pub)" \
 *        KB_UPDATER_PRIVATE_KEY="$(cat _tools/updater-keys/<date>/*.key)" \
 *        KB_UPDATER_NOTES="v0.2.0 修复阅读器" \
 *        node _tools/build-updater.mjs
 *
 *      脚本会：注入 updater 配置 → 调 tauri build → 对安装包签名 →
 *              生成 dist-update/latest.json（含 signature / url / version）。
 *
 * 清单格式遵循 Tauri v2 updater：
 *   { version, notes, pub_date, platforms: { "windows-x86_64": { url, signature } } }
 *
 * 环境变量：
 *   KB_UPDATER_ENDPOINTS   更新清单 URL（逗号分隔多个），设置即视为启用
 *   KB_UPDATER_PUBKEY      Tauri 公钥（base64，tauri signer generate 产出）
 *   KB_UPDATER_PRIVATE_KEY 私钥（仅本地签名用，绝不进仓库/日志）
 *   KB_UPDATER_NOTES       本次更新说明，默认空字符串
 *   KB_UPDATER_BASE_URL    清单里 URL 的基址；默认取 endpoints 第一项的目录
 *   KB_SIGN_COMMAND        可复用 build-signed 的 Authenticode 签名命令
 *   KB_CERT_THUMBPRINT     可复用 build-signed 的证书指纹
 */
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const appDir = path.join(root, "app");
const args = process.argv.slice(2);
const buildArgs = args.filter((a) => a !== "--gen-key");
const dryRun = buildArgs.includes("--dry-run");
const genKey = args.includes("--gen-key");

const keyDir = path.join(root, "_tools", "updater-keys", new Date().toISOString().slice(0, 10));

function die(msg) {
  console.error(`[build-updater] ERROR: ${msg}`);
  process.exit(1);
}

function run(cmd, cmdArgs, opts = {}) {
  const r = spawnSync(cmd, cmdArgs, {
    cwd: opts.cwd || root,
    stdio: opts.capture ? "pipe" : "inherit",
    shell: process.platform === "win32",
  });
  if (r.error) die(`${cmd} failed: ${r.error.message}`);
  if (r.status !== 0) die(`${cmd} exited with ${r.status}`);
  return r.stdout ? r.stdout.toString("utf8") : "";
}

/* ---------- 1. 生成密钥对 ---------- */
if (genKey) {
  fs.mkdirSync(keyDir, { recursive: true });
  console.log(`[build-updater] generating keypair in ${keyDir}`);
  // tauri signer generate 会写入 <dir>/<name>.key 和 <dir>/<name>.pub
  run("npm", ["run", "tauri", "--", "signer", "generate", "-w", keyDir], { cwd: appDir });
  const files = fs.readdirSync(keyDir);
  const pub = files.find((f) => f.endsWith(".pub"));
  const key = files.find((f) => f.endsWith(".key"));
  if (!pub || !key) die("tauri signer generate did not produce .pub/.key");
  console.log("[build-updater] keypair ready:");
  console.log(`  public : ${path.join(keyDir, pub)}  <- 可提交到仓库`);
  console.log(`  private: ${path.join(keyDir, key)}  <- 绝不提交，本地保管`);
  console.log("\n下一步：把 .pub 内容设为 KB_UPDATER_PUBKEY，私钥设为 KB_UPDATER_PRIVATE_KEY。");
  process.exit(0);
}

/* ---------- 2. 检查是否启用 ---------- */
const endpoints = (process.env.KB_UPDATER_ENDPOINTS || "").trim();
const pubkey = (process.env.KB_UPDATER_PUBKEY || "").trim();
const privateKey = (process.env.KB_UPDATER_PRIVATE_KEY || "").trim();
const notes = (process.env.KB_UPDATER_NOTES || "").trim();
const baseUrl = (process.env.KB_UPDATER_BASE_URL || "").trim();

if (!endpoints) {
  console.log("[build-updater] KB_UPDATER_ENDPOINTS not set - updater DISABLED, plain build.");
  if (dryRun) process.exit(0);
  const r = spawnSync("npm", ["run", "tauri", "build", ...buildArgs], {
    cwd: appDir,
    stdio: "inherit",
    shell: process.platform === "win32",
  });
  process.exit(r.status ?? 1);
}
if (!pubkey || !privateKey) {
  die("启用 updater 必须同时设置 KB_UPDATER_PUBKEY 和 KB_UPDATER_PRIVATE_KEY");
}

const endpointList = endpoints.split(",").map((s) => s.trim()).filter(Boolean);
// Tauri v2 的插件配置在 plugins.<name> 下；写成顶层 updater 会被静默忽略。
// 基础 tauri.conf.json 已预置 plugins.updater = { pubkey:"", endpoints:[] }，
// 这里按 JSON Merge Patch 覆盖为空配置之外的值。
const configPatch = {
  plugins: {
    updater: {
      pubkey,
      endpoints: endpointList,
    },
  },
};

/* ---------- 3. 注入 updater 配置 ---------- */
console.log("[build-updater] updater config patch:");
console.log(JSON.stringify(configPatch, null, 2));
const patchFile = path.join(root, "_test", "_updater-config.json");
fs.mkdirSync(path.dirname(patchFile), { recursive: true });
fs.writeFileSync(patchFile, JSON.stringify(configPatch, null, 2), "utf8");
if (dryRun) process.exit(0);

/* ---------- 4. 构建 ---------- */
const buildCmd = ["run", "tauri", "build", "--", "--config", patchFile, ...buildArgs];
console.log(`[build-updater] npm ${buildCmd.join(" ")}`);
run("npm", buildCmd, { cwd: appDir });

/* ---------- 5. 定位安装包 ---------- */
const targetDir = path.join(appDir, "src-tauri", "target", "release", "bundle", "nsis");
if (!fs.existsSync(targetDir)) die(`NSIS output not found: ${targetDir}`);
const installers = fs.readdirSync(targetDir).filter((f) => f.toLowerCase().endsWith("-setup.exe"));
if (!installers.length) die("no *-setup.exe in NSIS output");
const installer = path.join(targetDir, installers[0]);
console.log(`[build-updater] installer: ${installer}`);

/* ---------- 6. 签名（Tauri Ed25519） ---------- */
const sigFile = `${installer}.sig`;
const version = JSON.parse(fs.readFileSync(path.join(appDir, "package.json"), "utf8")).version;
// 用环境变量传私钥：不落地临时文件，日志里也不会出现私钥内容。
const signEnv = {
  ...process.env,
  TAURI_SIGNING_PRIVATE_KEY: privateKey,
};
const signR = spawnSync(
  "npm",
  ["run", "tauri", "--", "signer", "sign", installer, "--app-version", version],
  {
    cwd: appDir,
    stdio: "inherit",
    shell: process.platform === "win32",
    env: signEnv,
  },
);
if (signR.status !== 0) die(`tauri signer sign exited with ${signR.status}`);
if (!fs.existsSync(sigFile)) die("signature file not produced");
const signature = fs.readFileSync(sigFile, "utf8").trim();

/* ---------- 7. 产出 latest.json ---------- */
const urlBase = baseUrl || endpointList[0].replace(/\/latest\.json\/?$/, "");
const installerName = path.basename(installer);
const manifest = {
  version,
  notes,
  pub_date: new Date().toISOString(),
  platforms: {
    "windows-x86_64": {
      url: `${urlBase.replace(/\/$/, "")}/${installerName}`,
      signature,
    },
  },
};
const outDir = path.join(root, "dist-update");
fs.mkdirSync(outDir, { recursive: true });
const manifestPath = path.join(outDir, "latest.json");
fs.writeFileSync(manifestPath, JSON.stringify(manifest, null, 2), "utf8");
console.log(`[build-updater] manifest written: ${manifestPath}`);
console.log("[build-updater] DONE. 把安装包与 latest.json 部署到 endpoints 指定的地址即完成发布。");
