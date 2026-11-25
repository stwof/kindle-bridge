#!/usr/bin/env node
/**
 * 带签名的 Tauri 构建：把 Authenticode 签名配置以 --config patch（RFC 7396 合并）
 * 的方式注入 `npm run tauri build`，不改动 tauri.conf.json —— 没有证书的机器照常构建。
 *
 * 环境变量：
 *   KB_CERT_THUMBPRINT  证书存储（Cert:\CurrentUser\My）里的 SHA1 指纹，OV/PFX 导入后用；
 *                       Tauri 会先签主 exe 再打 NSIS，安装包内的 app.exe 也带签名
 *   KB_SIGN_COMMAND     自定义签名命令，%1 是文件路径占位符，EV/token/云签名用
 *   KB_TIMESTAMP_URL    RFC3161 时间戳服务器，默认 http://timestamp.comodoca.com
 *                       （本机实测可达；digicert 会被代理拦截），设为空则不带时间戳
 *   KB_DIGEST_ALGO      摘要算法，默认 sha256
 *
 * 用法：
 *   node _tools/build-signed.mjs            # 正常构建（无环境变量时不签名）
 *   node _tools/build-signed.mjs --dry-run  # 只打印将注入的配置补丁，不构建
 *
 * 拿到 OV/EV 证书后：
 *   1) PFX 导入证书存储：
 *      Import-PfxCertificate -FilePath cert.pfx -CertStoreLocation Cert:\CurrentUser\My `
 *        -Password (ConvertTo-SecureString -String $env:KB_CERT_PASSWORD -Force -AsPlainText)
 *   2) $env:KB_CERT_THUMBPRINT = "<指纹>"; npm run tauri:signed
 */
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const appDir = path.join(root, "app");
const dryRun = process.argv.includes("--dry-run");

const thumbprint = (process.env.KB_CERT_THUMBPRINT || "").trim();
const signCommand = (process.env.KB_SIGN_COMMAND || "").trim();
const timestampUrl =
  process.env.KB_TIMESTAMP_URL !== undefined
    ? process.env.KB_TIMESTAMP_URL.trim()
    : "http://timestamp.comodoca.com";
const digest = (process.env.KB_DIGEST_ALGO || "sha256").trim();

const windows = {};
if (signCommand) windows.signCommand = signCommand;
if (thumbprint) {
  windows.certificateThumbprint = thumbprint;
  windows.digestAlgorithm = digest;
  if (timestampUrl) windows.timestampUrl = timestampUrl;
}

if (!thumbprint && !signCommand) {
  console.log("[build-signed] KB_CERT_THUMBPRINT / KB_SIGN_COMMAND not set - building WITHOUT signing.");
}

const patch = Object.keys(windows).length
  ? JSON.stringify({ bundle: { windows } }, null, 2)
  : null;
console.log("[build-signed] config patch:");
console.log(patch ?? "  (none)");

if (dryRun) process.exit(0);

const patchFile = path.join(root, "_test", "_signed-config.json");
if (patch) {
  fs.mkdirSync(path.dirname(patchFile), { recursive: true });
  fs.writeFileSync(patchFile, patch, "utf8");
  console.log(`[build-signed] patch written to ${patchFile}`);
}

const args = ["run", "tauri", "build"];
if (patch) args.push("--", "--config", patchFile);
console.log(`[build-signed] npm ${args.join(" ")}`);

const r = spawnSync("npm", args, {
  cwd: appDir,
  stdio: "inherit",
  shell: process.platform === "win32",
});
process.exit(r.status ?? 1);
