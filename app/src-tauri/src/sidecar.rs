//! Python sidecar 管理：启动、JSON-RPC、超时、路径缓存。
//!
//! 协议见 kb_core.py：每行一个 JSON，请求带 id，响应按 id 匹配。
//! 这里刻意不用 tauri-plugin-shell：自己拿 std::process 更可控，
//! 也避免 sidecar 权限配置在不同 Tauri 小版本间漂移。

use std::collections::HashMap;
use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
#[cfg(windows)]
use std::os::windows::process::CommandExt;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use serde_json::{json, Value};
use tauri::Manager;
use tokio::sync::oneshot;

type Pending = Arc<Mutex<HashMap<u64, oneshot::Sender<Result<Value, String>>>>>;

pub struct Sidecar {
    child: Mutex<Child>,
    stdin: Mutex<ChildStdin>,
    pending: Pending,
    next_id: AtomicU64,
}

impl Sidecar {
    pub fn start(app: &tauri::AppHandle) -> Result<Self, String> {
        let (program, args, packaged) = resolve_command(app)?;
        let mut cmd = Command::new(&program);
        // sidecar 用 PyInstaller console=True 编译，GUI 应用直接 spawn 会弹出一个黑命令行窗口。
        // CREATE_NO_WINDOW 只隐藏窗口，不改 stdio：stdin/stdout 仍是 pipe，JSON-RPC 照常；
        // stderr 改为 null，避免 GUI 程序把 Python 日志丢到一个不存在的控制台。
        #[cfg(windows)]
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
        cmd.args(&args)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .env("PYTHONIOENCODING", "utf-8")
            .env("PYTHONUNBUFFERED", "1");
        // 安装版：安装目录通常不可写，数据（bookshelf/、导出）放用户数据目录
        if packaged {
            if let Ok(dir) = app.path().app_data_dir() {
                let _ = std::fs::create_dir_all(&dir);
                cmd.env("KB_DATA_DIR", dir);
            }
        }
        let mut child = cmd
            .spawn()
            .map_err(|e| format!("启动 sidecar 失败（{}）：{e}", program.display()))?;

        let stdin = child.stdin.take().ok_or("sidecar stdin 不可用")?;
        let stdout = child.stdout.take().ok_or("sidecar stdout 不可用")?;
        let pending: Pending = Arc::new(Mutex::new(HashMap::new()));

        let pending_reader = pending.clone();
        std::thread::spawn(move || {
            let reader = BufReader::new(stdout);
            for line in reader.lines().map_while(Result::ok) {
                let line = line.trim();
                if line.is_empty() {
                    continue;
                }
                let Ok(msg) = serde_json::from_str::<Value>(line) else {
                    eprintln!("[sidecar] 非 JSON 输出：{line}");
                    continue;
                };
                let Some(id) = msg.get("id").and_then(Value::as_u64) else {
                    // ready / task.progress 之类的事件，D2 暂不消费
                    if msg.get("event").is_some() {
                        eprintln!("[sidecar] event: {line}");
                    }
                    continue;
                };
                let Some(tx) = pending_reader.lock().ok().and_then(|mut m| m.remove(&id)) else {
                    continue;
                };
                let ok = msg.get("ok").and_then(Value::as_bool).unwrap_or(false);
                let res = if ok {
                    Ok(msg.get("result").cloned().unwrap_or(Value::Null))
                } else {
                    Err(msg
                        .get("error")
                        .and_then(|e| e.get("message"))
                        .and_then(Value::as_str)
                        .unwrap_or("sidecar 调用失败")
                        .to_string())
                };
                let _ = tx.send(res);
            }
            // 读者线程退出 = sidecar 挂了，唤醒所有等待者
            if let Ok(mut m) = pending_reader.lock() {
                for (_, tx) in m.drain() {
                    let _ = tx.send(Err("sidecar 已退出".into()));
                }
            }
        });

        Ok(Self {
            child: Mutex::new(child),
            stdin: Mutex::new(stdin),
            pending,
            next_id: AtomicU64::new(1),
        })
    }

    pub async fn call(
        &self,
        method: &str,
        params: Value,
        timeout: Duration,
    ) -> Result<Value, String> {
        let id = self.next_id.fetch_add(1, Ordering::SeqCst);
        let (tx, rx) = oneshot::channel();
        self.pending
            .lock()
            .map_err(|_| "pending 锁中毒")?
            .insert(id, tx);

        let line = json!({ "id": id, "method": method, "params": params }).to_string();
        {
            let mut stdin = self.stdin.lock().map_err(|_| "stdin 锁中毒")?;
            writeln!(stdin, "{line}").map_err(|e| format!("写 sidecar 失败：{e}"))?;
            stdin.flush().ok();
        }

        match tokio::time::timeout(timeout, rx).await {
            Ok(Ok(res)) => res,
            Ok(Err(_)) => Err("sidecar 通道已关闭".into()),
            Err(_) => {
                if let Ok(mut m) = self.pending.lock() {
                    m.remove(&id);
                }
                Err(format!("TIMEOUT: {method}"))
            }
        }
    }
}

impl Drop for Sidecar {
    fn drop(&mut self) {
        if let Ok(mut child) = self.child.lock() {
            let _ = child.kill();
        }
    }
}

pub struct CoreState {
    /// None = 启动失败；前台据此显示「核心未启动」，而不是整个应用崩掉
    pub sidecar: Option<Arc<Sidecar>>,
    /// key → 绝对路径；只由 Rust 内部维护，不下发前端
    pub paths: Arc<Mutex<HashMap<String, PathBuf>>>,
    pub loaded_at: Mutex<Option<Instant>>,
}

fn repo_root() -> PathBuf {
    let dev = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..");
    if let Ok(p) = dev.canonicalize() {
        if p.join("kb_core.py").is_file() {
            return p;
        }
    }
    std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(PathBuf::from))
        .unwrap_or_else(|| PathBuf::from("."))
}

/// 返回 (可执行文件, 参数, 是否安装版)。安装版会额外设置 KB_DATA_DIR。
fn resolve_command(app: &tauri::AppHandle) -> Result<(PathBuf, Vec<String>, bool), String> {
    // 只在 release 里找 externalBin：dev 下 Tauri 也会把 sidecar 复制到
    // target/debug，若误用会走 frozen 逻辑、把数据目录切到空的 %APPDATA%。
    if !cfg!(debug_assertions) {
        if let Ok(cur) = std::env::current_exe() {
            if let Some(dir) = cur.parent() {
                for name in ["kb-core.exe", "kb-core"] {
                    let exe = dir.join(name);
                    if exe.is_file() {
                        return Ok((exe, vec![], true));
                    }
                }
            }
        }
        if let Ok(dir) = app.path().resource_dir() {
            for name in ["kb-core.exe", "kb-core"] {
                let exe = dir.join(name);
                if exe.is_file() {
                    return Ok((exe, vec![], true));
                }
            }
        }
    }
    // 开发：仓库内 .venv + kb_core.py；允许 KB_CORE_PYTHON 覆盖
    let root = repo_root();
    let script = root.join("kb_core.py");
    if !script.is_file() {
        return Err("找不到 kb_core.py".into());
    }
    let python = std::env::var("KB_CORE_PYTHON")
        .ok()
        .map(PathBuf::from)
        .filter(|p| p.is_file())
        .or_else(|| {
            let venv = root.join(".venv/Scripts/python.exe");
            venv.is_file().then_some(venv)
        })
        .unwrap_or_else(|| PathBuf::from("python"));
    Ok((python, vec![script.to_string_lossy().to_string()], false))
}

pub async fn refresh_paths(app: &tauri::AppHandle) -> Result<usize, String> {
    let state = app.state::<CoreState>();
    let sidecar = state
        .sidecar
        .as_ref()
        .ok_or_else(|| "sidecar 未启动".to_string())?;
    let value = sidecar
        .call("book.paths", json!({}), Duration::from_secs(20))
        .await?;
    let map = value.as_object().cloned().unwrap_or_default();
    let mut paths = state.paths.lock().map_err(|_| "paths 锁中毒")?;
    paths.clear();
    for (key, v) in map {
        if let Some(p) = v.as_str() {
            paths.insert(key, PathBuf::from(p));
        }
    }
    if let Ok(mut at) = state.loaded_at.lock() {
        *at = Some(Instant::now());
    }
    Ok(paths.len())
}
