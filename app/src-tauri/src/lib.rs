// Tauri 壳：sidecar 管理 + kb:// 本地书协议。
//
// D2 起，书架与书籍路径都来自 Python sidecar（kb_core.py）；
// 前端拿不到绝对路径，kb:// 只查 Rust 内维护的 key→path 白名单。

mod sidecar;

use std::collections::HashMap;
use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use serde_json::{json, Value};
use tauri::http::{Request, Response, StatusCode};
use tauri::Manager;
use tauri_plugin_dialog::DialogExt;

use sidecar::{CoreState, Sidecar};

/// 前端可调用的 sidecar 方法：(方法名, 超时秒)。
/// book.paths / book.ensure 属内部方法（kb:// 与 ensure_book 命令专用），不在此表。
const METHODS: &[(&str, u64)] = &[
    ("ping", 20),
    ("shelf.list", 20),
    ("book.meta", 20),
    ("progress.get", 20),
    ("progress.set", 20),
    ("progress.historyGet", 20),
    ("progress.historyAdd", 20),
    ("progress.pinSet", 20),
    ("progress.pinClear", 20),
    ("progress.pins", 20),
    ("progress.kbList", 20),
    ("progress.resolve", 20),
    ("locator.resolve", 20),
    ("stats.add", 20),
    ("stats.get", 20),
    ("stats.overview", 20),
    ("stats.pageDwell", 20),
    ("stats.pageDwellGet", 20),
    ("bookmark.list", 20),
    ("bookmark.add", 20),
    ("bookmark.remove", 20),
    ("annotation.list", 20),
    ("annotation.add", 20),
    ("annotation.style", 20),
    ("annotation.remove", 20),
    ("overview", 20),
    ("highlights", 20),
    ("vocab", 20),
    ("inbox.list", 20),
    ("inbox.convert", 20),
    ("inbox.import", 60),
    ("calibre.state", 20),
    // 公版书检索要等多个源，投递/导出/合成/迁移也要几十秒，不能统一 20s
    ("free.search", 90),
    ("classics.build", 240),
    ("deliver.run", 240),
    ("export.books", 240),
    ("export.annotations", 60),
    ("tts.synth", 240),
    ("migrate.run", 240),
    ("free.state", 20),
    ("deliver.state", 20),
    ("deliver.inspect", 20),
    ("deliver.eml", 20),
    ("deliver.smtp", 120),
    ("tts.voices", 20),
    ("free.enqueue", 20),
    ("migrate.status", 20),
    ("dict.lookup", 20),
    ("plugins.list", 20),
    ("plugins.gateSet", 20),
    ("plugins.setEnabled", 20),
];

/// 查方法表：未登记的方法一律拒绝；登记的同时给出该方法的超时。
fn method_timeout(method: &str) -> Option<Duration> {
    METHODS
        .iter()
        .find(|(name, _)| *name == method)
        .map(|(_, secs)| Duration::from_secs(*secs))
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
        .and_then(|p| p.parent().map(Path::to_path_buf))
        .unwrap_or_else(|| PathBuf::from("."))
}

fn parse_range(header: &str, len: u64) -> Option<(u64, u64)> {
    let spec = header.trim().strip_prefix("bytes=")?;
    let (a, b) = spec.split_once('-')?;
    let start: u64 = if a.is_empty() { 0 } else { a.parse().ok()? };
    let end: u64 = if b.is_empty() {
        len.saturating_sub(1)
    } else {
        b.parse().ok()?
    };
    if start > end || start >= len {
        return None;
    }
    Some((start, end.min(len.saturating_sub(1))))
}

fn cors_headers(builder: tauri::http::response::Builder) -> tauri::http::response::Builder {
    builder
        .header("Access-Control-Allow-Origin", "*")
        .header("Access-Control-Allow-Methods", "GET, OPTIONS")
        .header("Access-Control-Allow-Headers", "Range")
        .header("Access-Control-Max-Age", "86400")
}

fn empty(status: StatusCode) -> Response<Vec<u8>> {
    cors_headers(Response::builder().status(status))
        .body(Vec::new())
        .unwrap()
}

fn serve_file(path: &Path, req: Request<Vec<u8>>) -> Response<Vec<u8>> {
    // Range 属于非简单请求头，zip.js 读 EPUB 前会先发 OPTIONS 预检
    if req.method() == tauri::http::Method::OPTIONS {
        return empty(StatusCode::NO_CONTENT);
    }

    let Ok(mut file) = File::open(path) else {
        return empty(StatusCode::NOT_FOUND);
    };
    let Ok(meta) = file.metadata() else {
        return empty(StatusCode::INTERNAL_SERVER_ERROR);
    };
    let len = meta.len();

    let range = req
        .headers()
        .get("range")
        .and_then(|v| v.to_str().ok())
        .and_then(|v| parse_range(v, len));

    let content_type = match path.extension().and_then(|e| e.to_str()).unwrap_or("") {
        "epub" => "application/epub+zip",
        "wav" => "audio/wav",
        _ => "application/octet-stream",
    };

    if let Some((start, end)) = range {
        let size = (end - start + 1) as usize;
        let mut buf = vec![0u8; size];
        if file.seek(SeekFrom::Start(start)).is_err() || file.read_exact(&mut buf).is_err() {
            return empty(StatusCode::INTERNAL_SERVER_ERROR);
        }
        return cors_headers(
            Response::builder()
                .status(StatusCode::PARTIAL_CONTENT)
                .header("Content-Type", content_type)
                .header("Accept-Ranges", "bytes")
                .header("Content-Length", size.to_string())
                .header("Content-Range", format!("bytes {start}-{end}/{len}")),
        )
        .body(buf)
        .unwrap();
    }

    let mut buf = Vec::with_capacity(len as usize);
    if file.read_to_end(&mut buf).is_err() {
        return empty(StatusCode::INTERNAL_SERVER_ERROR);
    }
    cors_headers(
        Response::builder()
            .status(StatusCode::OK)
            .header("Content-Type", content_type)
            .header("Accept-Ranges", "bytes")
            .header("Content-Length", len.to_string()),
    )
    .body(buf)
    .unwrap()
}

#[tauri::command]
async fn core_call(
    state: tauri::State<'_, CoreState>,
    method: String,
    params: Option<Value>,
) -> Result<Value, String> {
    let Some(timeout) = method_timeout(&method) else {
        return Err(format!("method not allowed: {method}"));
    };
    let sidecar = state
        .sidecar
        .as_ref()
        .ok_or_else(|| "CORE_DOWN: 核心未启动".to_string())?;
    let mut result = sidecar
        .call(&method, params.unwrap_or_else(|| json!({})), timeout)
        .await?;
    // 安全边界：绝对路径只在 Rust 内使用
    if method == "book.meta" {
        if let Some(obj) = result.as_object_mut() {
            obj.remove("path");
        }
    }
    Ok(result)
}

#[tauri::command]
async fn refresh_shelf_paths(app: tauri::AppHandle) -> Result<usize, String> {
    sidecar::refresh_paths(&app).await
}

/// TXT/MOBI → EPUB。成功后把转换产物写进 kb:// 路径缓存，前端只拿到 ok/converted。
#[tauri::command]
async fn ensure_book(
    state: tauri::State<'_, CoreState>,
    key: String,
) -> Result<Value, String> {
    let sidecar = state
        .sidecar
        .as_ref()
        .ok_or_else(|| "CORE_DOWN: 核心未启动".to_string())?;
    let res = sidecar
        .call("book.ensure", json!({ "key": key }), Duration::from_secs(180))
        .await?;

    if res.get("ok").and_then(Value::as_bool).unwrap_or(false) {
        if let Some(path) = res.get("path").and_then(Value::as_str) {
            if let Ok(mut map) = state.paths.lock() {
                map.insert(key.clone(), PathBuf::from(path));
            }
        }
    }

    let mut out = res.as_object().cloned().unwrap_or_default();
    out.remove("path");
    Ok(Value::Object(out))
}

/// 添加书籍：弹系统文件选择框，把选中的本地文件交给 sidecar 复制进 inbox。
/// 绝对路径只在 Rust 内流转（FilePath→String 直接进 sidecar 参数），不下发前端。
#[tauri::command]
async fn import_books(app: tauri::AppHandle) -> Result<Value, String> {
    use tauri_plugin_dialog::FilePath;

    let (tx, rx) = tokio::sync::oneshot::channel::<Option<Vec<FilePath>>>();
    app.dialog()
        .file()
        .add_filter("电子书", &["epub", "mobi", "azw3", "azw", "prc", "txt", "md", "pdf", "fb2", "cbz"])
        .set_title("选择要添加的书籍")
        .pick_files(move |picked| {
            let _ = tx.send(picked);
        });
    let files = rx
        .await
        .map_err(|_| "文件选择对话框已关闭".to_string())?
        .ok_or_else(|| "未选择文件".to_string())?;

    let paths: Vec<String> = files
        .into_iter()
        .filter_map(|f| f.into_path().ok())
        .map(|p| p.to_string_lossy().into_owned())
        .collect();
    if paths.is_empty() {
        return Err("未选择有效文件".to_string());
    }

    let state = app.state::<CoreState>();
    let sidecar = state
        .sidecar
        .as_ref()
        .ok_or_else(|| "CORE_DOWN: 核心未启动".to_string())?;
    let res = sidecar
        .call("inbox.import", json!({ "paths": paths }), Duration::from_secs(60))
        .await?;
    // 新书进 inbox 后刷新 kb:// 的 key→path 缓存；失败不阻塞结果返回
    if res.get("ok").and_then(Value::as_bool).unwrap_or(false) {
        if let Err(e) = sidecar::refresh_paths(&app).await {
            eprintln!("[core] 导入后刷新路径缓存失败：{e}");
        }
    }
    Ok(res)
}

/// F-03：保存自产标注。sidecar 只回 base64（JSON Lines 不能塞裸字节），
/// 绝对路径只在 Rust 内出现，前端拿到的是对话框确认后的最终路径。
#[tauri::command]
async fn save_text_file(
    app: tauri::AppHandle,
    name: String,
    content_b64: String,
) -> Result<String, String> {
    use base64::{engine::general_purpose::STANDARD, Engine as _};
    use tauri_plugin_dialog::FilePath;

    let bytes = STANDARD
        .decode(content_b64.as_bytes())
        .map_err(|e| format!("标注内容解码失败：{}", e))?;
    let ext = name.rsplit('.').next().unwrap_or("txt");

    let (tx, rx) = tokio::sync::oneshot::channel::<Option<FilePath>>();
    app.dialog()
        .file()
        .add_filter("标注", &[ext])
        .set_title("保存标注")
        .set_file_name(&name)
        .save_file(move |p| {
            let _ = tx.send(p);
        });
    let picked = rx
        .await
        .map_err(|_| "保存对话框已关闭".to_string())?
        .ok_or_else(|| "已取消保存".to_string())?;

    let path = picked
        .into_path()
        .map_err(|_| "保存路径无效".to_string())?;
    std::fs::write(&path, bytes).map_err(|e| format!("写文件失败：{}", e))?;
    Ok(path.to_string_lossy().into_owned())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        // updater 插件常驻，但 tauri.conf.json 里没有 updater.endpoints 时
        // check() 直接返回 None，不会联网、不会弹窗——默认形态等同未启用。
        // 只有 build-updater 注入配置后 check() 才真正检查更新。
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![
            core_call,
            refresh_shelf_paths,
            ensure_book,
            import_books,
            save_text_file
        ])
        .setup(|app| {
            let handle = app.handle().clone();
            let state = match Sidecar::start(&handle) {
                Ok(sc) => CoreState {
                    sidecar: Some(Arc::new(sc)),
                    paths: Arc::new(Mutex::new(HashMap::new())),
                    loaded_at: Mutex::new(None),
                },
                Err(e) => {
                    eprintln!("[core] sidecar 启动失败：{e}");
                    CoreState {
                        sidecar: None,
                        paths: Arc::new(Mutex::new(HashMap::new())),
                        loaded_at: Mutex::new(None),
                    }
                }
            };
            app.manage(state);

            // 预加载 key→path：kb:// 的 Range 请求不能等异步 IPC
            let h = handle.clone();
            tauri::async_runtime::spawn(async move {
                match sidecar::refresh_paths(&h).await {
                    Ok(n) => eprintln!("[core] 已缓存 {n} 本书的路径"),
                    Err(e) => eprintln!("[core] 预加载书目路径失败：{e}"),
                }
            });
            Ok(())
        })
        .register_asynchronous_uri_scheme_protocol("kb", |ctx, request, responder| {
            let app = ctx.app_handle().clone();
            std::thread::spawn(move || {
                let path = request.uri().path().trim_start_matches('/');
                let id = path.strip_prefix("book/").unwrap_or("");
                let file: Option<PathBuf> = {
                    let state = app.state::<CoreState>();
                    state.paths.lock().ok().and_then(|m| m.get(id).cloned())
                };
                match file.as_deref() {
                    Some(p) => responder.respond(serve_file(p, request)),
                    None => responder.respond(empty(StatusCode::NOT_FOUND)),
                }
            });
        })
        // 后端 TTS 产物：只读 tools/cache/tts/，文件名白名单
        .register_asynchronous_uri_scheme_protocol("tts", |_ctx, request, responder| {
            std::thread::spawn(move || {
                let name = request.uri().path().trim_start_matches('/');
                let safe = !name.is_empty()
                    && !name.contains("..")
                    && name
                        .chars()
                        .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_' || c == '.');
                if !safe {
                    responder.respond(empty(StatusCode::BAD_REQUEST));
                    return;
                }
                let path = repo_root()
                    .join("tools")
                    .join("cache")
                    .join("tts")
                    .join(name);
                if path.is_file() {
                    responder.respond(serve_file(&path, request));
                } else {
                    responder.respond(empty(StatusCode::NOT_FOUND));
                }
            });
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
