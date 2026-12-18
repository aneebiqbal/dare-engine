//! Clipdesk desktop shell.
//!
//! The window loads the local app served by the bundled runtime. The Rust side
//! owns what a browser cannot do safely: start/stop the *local* engine as
//! tracked child processes, record the screen with FFmpeg, and read a finished
//! recording back into the studio.
//!
//! Security boundary: every filesystem-touching command is confined to
//! `~/.clipdesk/recordings`; callers can never choose an arbitrary path. Child
//! processes are tracked and shut down individually — nothing is killed by
//! name or pattern.

use std::io::{Read, Write};
use std::path::{Component, Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::Instant;

use serde::{Deserialize, Serialize};
use tauri::{Manager, State};

mod capture;

struct Telemetry(Mutex<Option<capture::TelemetrySession>>);

struct Stack {
    children: Mutex<Vec<Child>>,
    postgres: Mutex<Option<Postgres>>,
    ports: Mutex<Option<Ports>>,
}

/// One measured startup stage. The bundled starting page renders exactly this;
/// it never invents progress.
#[derive(Clone, Serialize)]
struct StageStatus {
    key: String,
    label: String,
    /// pending | active | done | failed
    state: String,
    detail: String,
    started_at: Option<f64>,
    finished_at: Option<f64>,
}

/// The real startup state, read by the starting page and written to
/// `runtime/startup.json` so a failure survives a relaunch.
#[derive(Clone, Serialize)]
struct StartupStatus {
    /// starting | ready | failed | already-running
    state: String,
    stage: String,
    stages: Vec<StageStatus>,
    error: Option<String>,
    url: Option<String>,
    started_at: f64,
    updated_at: f64,
    optional: Vec<String>,
}

struct Startup(Mutex<StartupStatus>);

impl Default for Startup {
    fn default() -> Self {
        Startup(Mutex::new(StartupStatus {
            state: "starting".into(),
            stage: "workspace".into(),
            stages: vec![
                StageStatus {
                    key: "workspace".into(),
                    label: "Preparing local workspace".into(),
                    state: "pending".into(),
                    detail: String::new(),
                    started_at: None,
                    finished_at: None,
                },
                StageStatus {
                    key: "database".into(),
                    label: "Connecting to database".into(),
                    state: "pending".into(),
                    detail: String::new(),
                    started_at: None,
                    finished_at: None,
                },
                StageStatus {
                    key: "application".into(),
                    label: "Starting application".into(),
                    state: "pending".into(),
                    detail: String::new(),
                    started_at: None,
                    finished_at: None,
                },
            ],
            error: None,
            url: None,
            started_at: now_secs(),
            updated_at: now_secs(),
            optional: Vec::new(),
        }))
    }
}

fn now_secs() -> f64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs_f64())
        .unwrap_or(0.0)
}

/// The error returned when another live instance already owns the engine.
const ALREADY_RUNNING: &str = "Clipdesk is already running; bring that window to the front.";

fn stage_begin(startup: &Startup, key: &str) {
    let t = now_secs();
    if let Ok(mut s) = startup.0.lock() {
        for st in s.stages.iter_mut() {
            if st.key == key {
                st.state = "active".into();
                st.started_at = Some(t);
                st.finished_at = None;
            } else if st.state == "active" {
                st.state = "done".into();
                st.finished_at = Some(t);
            }
        }
        s.stage = key.to_string();
        s.updated_at = t;
    }
}

fn stage_detail(startup: &Startup, key: &str, detail: &str) {
    if let Ok(mut s) = startup.0.lock() {
        for st in s.stages.iter_mut() {
            if st.key == key {
                st.detail = detail.to_string();
            }
        }
        s.updated_at = now_secs();
    }
}

fn stage_done(startup: &Startup, key: &str) {
    let t = now_secs();
    if let Ok(mut s) = startup.0.lock() {
        for st in s.stages.iter_mut() {
            if st.key == key {
                st.state = "done".into();
                st.finished_at = Some(t);
            }
        }
        s.updated_at = t;
    }
}

fn stage_fail(startup: &Startup, key: &str, error: &str) {
    let t = now_secs();
    if let Ok(mut s) = startup.0.lock() {
        for st in s.stages.iter_mut() {
            if st.key == key {
                st.state = "failed".into();
                st.finished_at = Some(t);
                st.detail = error.to_string();
            } else if st.state == "active" {
                st.state = "done".into();
                st.finished_at = Some(t);
            }
        }
        s.state = "failed".into();
        s.stage = key.to_string();
        s.error = Some(error.to_string());
        s.updated_at = t;
    }
}

fn stage_optional(startup: &Startup, detail: &str) {
    if let Ok(mut s) = startup.0.lock() {
        s.optional.push(detail.to_string());
        s.updated_at = now_secs();
    }
}

/// Mark whichever stage is active as failed. Callers return errors from many
/// places; this keeps the starting page's failing stage accurate without
/// threading a result through every early return.
fn startup_fail_with(startup: &Startup, error: &str) {
    let key = startup
        .0
        .lock()
        .ok()
        .map(|s| s.stage.clone())
        .filter(|k| !k.is_empty())
        .unwrap_or_else(|| "workspace".into());
    stage_fail(startup, &key, error);
}

fn startup_ready(startup: &Startup, url: &str) {
    let t = now_secs();
    if let Ok(mut s) = startup.0.lock() {
        for st in s.stages.iter_mut() {
            if st.state == "active" || st.state == "pending" {
                st.state = "done".into();
                st.finished_at = Some(t);
            }
        }
        s.state = "ready".into();
        s.url = Some(url.to_string());
        s.updated_at = t;
    }
}

fn startup_already(startup: &Startup, url: &str) {
    let t = now_secs();
    if let Ok(mut s) = startup.0.lock() {
        s.state = "already-running".into();
        s.url = Some(url.to_string());
        s.updated_at = t;
    }
}

fn start_stack_reset(startup: &Startup) {
    let fresh = Startup::default();
    if let (Ok(mut s), Ok(fresh)) = (startup.0.lock(), fresh.0.into_inner()) {
        *s = fresh;
    }
}

/// Write the last startup state next to the engine logs. The starting page and
/// a support report read it even after the process that failed has exited.
fn persist_startup_report(paths: &Paths, startup: &Startup) {
    let status = match startup.0.lock() {
        Ok(s) => s.clone(),
        Err(_) => return,
    };
    let path = paths.data.join("runtime").join("startup.json");
    let _ = std::fs::create_dir_all(path.parent().unwrap_or(&paths.data));
    let _ = std::fs::write(path, serde_json::to_string_pretty(&status).unwrap_or_default());
}

/// The last `lines` lines of a log, for an understandable error.
fn tail(path: &Path, lines: usize) -> String {
    let text = std::fs::read_to_string(path).unwrap_or_default();
    text.lines()
        .rev()
        .take(lines)
        .collect::<Vec<_>>()
        .into_iter()
        .rev()
        .collect::<Vec<_>>()
        .join("\n")
}

struct Postgres {
    pg_ctl: PathBuf,
    data_dir: PathBuf,
}

/// The four local ports one Clipdesk instance owns. Allocated as a block and
/// persisted, so a restart reuses the same ports instead of drifting onto
/// whatever a development stack left behind.
#[derive(Clone, Debug, Serialize, Deserialize)]
struct Ports {
    db: String,
    api: String,
    worker: String,
    web: String,
}

impl Default for Ports {
    fn default() -> Self {
        Ports {
            db: std::env::var("CLIPDESK_DB_PORT").unwrap_or_else(|_| "55432".into()),
            api: std::env::var("CLIPDESK_API_PORT").unwrap_or_else(|_| "3101".into()),
            worker: std::env::var("CLIPDESK_WORKER_PORT").unwrap_or_else(|_| "3102".into()),
            web: std::env::var("CLIPDESK_WEB_PORT").unwrap_or_else(|_| "3100".into()),
        }
    }
}

/// One engine child this app started, recorded so a later launch can reap it
/// after an unexpected exit. Ownership is verified two ways before anything is
/// killed: the pid must still run the exact command line we spawned, and it
/// must no longer be a child of the app instance that started it. A pid that
/// was reused by an unrelated process, or a child still owned by a live app, is
/// left alone.
#[derive(Clone, Debug, Serialize, Deserialize)]
struct ChildRecord {
    label: String,
    pid: u32,
    command: String,
}

/// The engine children left by one app instance, plus that instance's pid.
#[derive(Clone, Debug, Serialize, Deserialize)]
struct ChildrenFile {
    owner_pid: u32,
    children: Vec<ChildRecord>,
}

/// Directories the app is allowed to touch. Created once at startup.
#[derive(Clone)]
struct Paths {
    data: PathBuf,
    recordings: PathBuf,
    /// Read-only bundle resources (the vendored runtime), when packaged.
    resources: PathBuf,
}

/// The URL the window opens: the locally served app, never a caller-supplied
/// remote origin.
#[tauri::command]
fn app_url(stack: State<Stack>) -> String {
    if let Ok(u) = std::env::var("CLIPDESK_APP_URL") {
        if is_loopback_url(&u) {
            return u;
        }
    }
    let web = stack
        .ports
        .lock()
        .ok()
        .and_then(|p| p.as_ref().map(|p| p.web.clone()))
        .or_else(|| std::env::var("CLIPDESK_WEB_PORT").ok())
        .unwrap_or_else(|| "3100".into());
    format!("http://127.0.0.1:{web}/desktop")
}

fn is_loopback_url(url: &str) -> bool {
    let Ok(parsed) = url.parse::<tauri::Url>() else {
        return false;
    };
    matches!(parsed.scheme(), "http" | "https")
        && parsed.host_str().map(is_loopback_host).unwrap_or(false)
}

fn is_loopback_host(host: &str) -> bool {
    host == "localhost"
        || host == "127.0.0.1"
        || host == "::1"
        || host.ends_with(".localhost")
}

/// Lexically normalise a path (resolve `.`/`..`) so confinement can be checked
/// even when the final component does not exist yet.
fn normalise(path: &Path) -> PathBuf {
    let mut out = PathBuf::new();
    for part in path.components() {
        match part {
            Component::RootDir | Component::Prefix(_) => out.push(part.as_os_str()),
            Component::CurDir => {}
            Component::ParentDir => {
                out.pop();
            }
            Component::Normal(segment) => out.push(segment),
        }
    }
    out
}

/// Confine a caller-supplied path to the recordings directory. Symlinks are
/// resolved: a link that escapes the directory is rejected.
fn confined(base: &Path, requested: &str) -> Result<PathBuf, String> {
    if requested.trim().is_empty() {
        return Err("empty path".into());
    }
    let raw = Path::new(requested);
    let joined = if raw.is_absolute() {
        raw.to_path_buf()
    } else {
        base.join(raw)
    };
    let normalised = normalise(&joined);
    if !normalised.starts_with(base) {
        return Err("path escapes the recordings directory".into());
    }
    if let Ok(canonical) = normalised.canonicalize() {
        if !canonical.starts_with(base) {
            return Err("symlink escapes the recordings directory".into());
        }
        return Ok(canonical);
    }
    // The file does not exist yet: still require the parent to be contained.
    let parent = normalised.parent().map(|p| p.to_path_buf()).unwrap_or_default();
    let canonical_parent = parent
        .canonicalize()
        .map_err(|e| format!("could not resolve parent directory: {e}"))?;
    if !canonical_parent.starts_with(base) {
        return Err("parent directory escapes the recordings directory".into());
    }
    Ok(normalised)
}

/// Where recordings made in the app are stored.
#[tauri::command]
fn recordings_dir(paths: State<Paths>) -> Result<String, String> {
    Ok(paths.recordings.to_string_lossy().into_owned())
}

const MAX_READ_BYTES: u64 = 2 * 1024 * 1024 * 1024;

/// Read one finished recording back to the web UI (base64). Only files inside
/// the recordings directory are readable.
#[tauri::command]
fn read_file_b64(path: String, paths: State<Paths>) -> Result<String, String> {
    use base64::Engine as _;
    let file = confined(&paths.recordings, &path)?;
    let meta = std::fs::metadata(&file).map_err(|e| format!("could not stat file: {e}"))?;
    if meta.len() > MAX_READ_BYTES {
        return Err("file is too large to load into the app".into());
    }
    let bytes = std::fs::read(&file).map_err(|e| format!("could not read {}: {e}", file.display()))?;
    Ok(base64::engine::general_purpose::STANDARD.encode(bytes))
}

/// FFmpeg device ids look like `1:0`. Anything else is refused rather than
/// passed through to a subprocess argument.
fn safe_device(device: &str) -> Result<String, String> {
    let ok = !device.is_empty()
        && device.len() <= 16
        && device
            .chars()
            .all(|c| c.is_ascii_digit() || c == ':');
    if ok {
        Ok(device.to_string())
    } else {
        Err("invalid capture device".into())
    }
}

/// A recording region in source pixels. The web layer converts display points
/// through the real scale reported by `capture_sources`.
#[derive(Clone, Deserialize)]
struct Region {
    x: i64,
    y: i64,
    width: u64,
    height: u64,
}

#[derive(Clone, Serialize)]
struct Mark {
    t: f64,
    kind: String,
}

/// One recording session: the screen stream, an optional webcam stream, and the
/// creator's marks. The screen and webcam are separate files so the editor can
/// compose them; the marks are a sidecar next to the screen file.
struct CaptureSession {
    screen: Option<Child>,
    webcam: Option<Child>,
    started: Instant,
    paused: bool,
    marks: Vec<Mark>,
    path: PathBuf,
    webcam_path: Option<PathBuf>,
}

impl CaptureSession {
    fn elapsed(&self) -> f64 {
        self.started.elapsed().as_secs_f64()
    }
}

struct Capture(Mutex<Option<CaptureSession>>);

/// The FFmpeg that ships with the app, unpacked on demand. Falls back to PATH
/// only when the bundle has no runtime (a source checkout), so a packaged app
/// never depends on the user's shell.
fn bundled_ffmpeg(paths: &Paths) -> PathBuf {
    let unpacked = paths.data.join("runtime/ffmpeg/bin/ffmpeg");
    if unpacked.is_file() {
        return unpacked;
    }
    let source = paths.resources.join("runtime-ffmpeg.tar.gz");
    if source.is_file() {
        let dest = paths.data.join("runtime");
        if std::fs::create_dir_all(&dest).is_ok() {
            let ok = Command::new("/usr/bin/tar")
                .arg("-xzf")
                .arg(&source)
                .arg("-C")
                .arg(&dest)
                .status()
                .map(|s| s.success())
                .unwrap_or(false);
            if ok && unpacked.is_file() {
                return unpacked;
            }
        }
    }
    PathBuf::from("ffmpeg")
}

fn spawn_capture(ffmpeg: &Path, args: Vec<String>) -> Result<Child, String> {
    Command::new(ffmpeg)
        .args(&args)
        .stdin(Stdio::null())
        .spawn()
        .map_err(|e| format!("could not start ffmpeg: {e}"))
}

/// The real avfoundation devices. CoreGraphics display ids and FFmpeg device
/// indices are different namespaces, so the creator picks from this list and
/// the toolbar passes the index straight through.
fn parse_device_list(text: &str) -> (Vec<serde_json::Value>, Vec<serde_json::Value>) {
    let mut video: Vec<serde_json::Value> = Vec::new();
    let mut audio: Vec<serde_json::Value> = Vec::new();
    let mut section = "video";
    for line in text.lines() {
        if line.contains("AVFoundation video devices") {
            section = "video";
            continue;
        }
        if line.contains("AVFoundation audio devices") {
            section = "audio";
            continue;
        }
        let Some(idx) = line.find("] [") else {
            continue;
        };
        let rest = &line[idx + 3..];
        let Some(end) = rest.find(']') else {
            continue;
        };
        let entry = serde_json::json!({ "id": rest[..end].trim(), "name": rest[end + 1..].trim() });
        if section == "audio" {
            audio.push(entry);
        } else {
            video.push(entry);
        }
    }
    (video, audio)
}

#[tauri::command]
fn capture_devices(paths: State<Paths>) -> serde_json::Value {
    let ffmpeg = bundled_ffmpeg(&paths);
    let listed = Command::new(&ffmpeg)
        .args([
            "-hide_banner",
            "-f",
            "avfoundation",
            "-list_devices",
            "true",
            "-i",
            "",
        ])
        .output();
    let (video, audio) = match listed {
        Ok(output) => parse_device_list(&format!(
            "{}{}",
            String::from_utf8_lossy(&output.stdout),
            String::from_utf8_lossy(&output.stderr)
        )),
        Err(_) => (Vec::new(), Vec::new()),
    };
    serde_json::json!({ "video": video, "audio": audio })
}

fn write_marks(session: &CaptureSession) -> Result<(), String> {
    let sidecar = PathBuf::from(format!("{}.marks.json", session.path.to_string_lossy()));
    let body = serde_json::to_string(&session.marks).map_err(|e| e.to_string())?;
    std::fs::write(sidecar, body).map_err(|e| e.to_string())
}

fn signal(screen: &mut Option<Child>, webcam: &mut Option<Child>, signal: &str) {
    for child in [screen, webcam].into_iter().flatten() {
        let pid = child.id();
        let _ = Command::new("kill").args([signal, &pid.to_string()]).status();
    }
}

fn stop_children(screen: &mut Option<Child>, webcam: &mut Option<Child>) {
    signal(screen, webcam, "-INT");
    for child in [screen, webcam].into_iter().flatten() {
        for _ in 0..50 {
            match child.try_wait() {
                Ok(Some(_)) => break,
                Ok(None) => std::thread::sleep(std::time::Duration::from_millis(100)),
                Err(_) => break,
            }
        }
        let _ = child.kill();
        let _ = child.wait();
    }
}

/// Record the screen with FFmpeg (avfoundation). The output path is generated
/// by the app inside the recordings directory; a caller-supplied path is
/// deliberately ignored so the write stays confined.
#[tauri::command]
fn capture_start(
    _requested_path: Option<String>,
    device: Option<String>,
    region: Option<Region>,
    webcam: Option<String>,
    paths: State<Paths>,
    capture: State<Capture>,
) -> Result<serde_json::Value, String> {
    let mut guard = capture.0.lock().map_err(|_| "capture state poisoned".to_string())?;
    if guard.is_some() {
        return Err("already recording".into());
    }
    let device = safe_device(&device.unwrap_or_else(|| "1:0".into()))?;
    if let Some(r) = &region {
        if r.width == 0 || r.height == 0 {
            return Err("the recording region is empty".into());
        }
    }
    let millis = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_millis())
        .unwrap_or(0);
    std::fs::create_dir_all(&paths.recordings).map_err(|e| e.to_string())?;
    let out = paths.recordings.join(format!("clipdesk-{millis}.mp4"));
    let ffmpeg = bundled_ffmpeg(&paths);

    let mut args: Vec<String> = vec![
        "-hide_banner".into(),
        "-y".into(),
        "-f".into(),
        "avfoundation".into(),
        "-capture_cursor".into(),
        "1".into(),
        "-i".into(),
        device,
    ];
    if let Some(r) = &region {
        args.push("-vf".into());
        args.push(format!("crop={}:{}:{}:{}", r.width, r.height, r.x, r.y));
    }
    args.push("-pix_fmt".into());
    args.push("yuv420p".into());
    args.push(out.to_string_lossy().into_owned());
    let screen = spawn_capture(&ffmpeg, args)?;

    let mut webcam_child = None;
    let mut webcam_path = None;
    if let Some(web) = webcam {
        let web = safe_device(&web)?;
        let wout = paths.recordings.join(format!("clipdesk-{millis}-webcam.mp4"));
        let wargs: Vec<String> = vec![
            "-hide_banner".into(),
            "-y".into(),
            "-f".into(),
            "avfoundation".into(),
            "-i".into(),
            web,
            "-pix_fmt".into(),
            "yuv420p".into(),
            wout.to_string_lossy().into_owned(),
        ];
        webcam_child = Some(spawn_capture(&ffmpeg, wargs)?);
        webcam_path = Some(wout);
    }

    let path = out.to_string_lossy().into_owned();
    *guard = Some(CaptureSession {
        screen: Some(screen),
        webcam: webcam_child,
        started: Instant::now(),
        paused: false,
        marks: Vec::new(),
        path: out,
        webcam_path,
    });
    Ok(serde_json::json!({ "path": path }))
}

/// Pause the capture. FFmpeg is stopped with SIGSTOP, so no frames are read and
/// the paused interval is not part of the recording; SIGCONT resumes it.
#[tauri::command]
fn capture_pause(capture: State<Capture>) -> Result<serde_json::Value, String> {
    let mut guard = capture.0.lock().map_err(|_| "capture state poisoned".to_string())?;
    let session = guard.as_mut().ok_or_else(|| "not recording".to_string())?;
    if !session.paused {
        signal(&mut session.screen, &mut session.webcam, "-STOP");
        session.paused = true;
    }
    Ok(serde_json::json!({ "paused": true }))
}

/// Resume a paused capture.
#[tauri::command]
fn capture_resume(capture: State<Capture>) -> Result<serde_json::Value, String> {
    let mut guard = capture.0.lock().map_err(|_| "capture state poisoned".to_string())?;
    let session = guard.as_mut().ok_or_else(|| "not recording".to_string())?;
    if session.paused {
        signal(&mut session.screen, &mut session.webcam, "-CONT");
        session.paused = false;
    }
    Ok(serde_json::json!({ "paused": false }))
}

/// Mark an interesting moment. The mark is stored in the session and written to
/// a sidecar next to the recording, so it survives a restart.
#[tauri::command]
fn capture_mark(kind: Option<String>, capture: State<Capture>) -> Result<serde_json::Value, String> {
    let mut guard = capture.0.lock().map_err(|_| "capture state poisoned".to_string())?;
    let session = guard.as_mut().ok_or_else(|| "not recording".to_string())?;
    let kind = kind.unwrap_or_else(|| "moment".into());
    if kind.len() > 32 || !kind.chars().all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_') {
        return Err("invalid mark kind".into());
    }
    let t = session.elapsed();
    session.marks.push(Mark { t, kind: kind.clone() });
    write_marks(session)?;
    Ok(serde_json::json!({ "t": t, "kind": kind }))
}

/// The live session state, so the toolbar can show real elapsed time and marks.
#[tauri::command]
fn capture_state(capture: State<Capture>) -> serde_json::Value {
    let Ok(guard) = capture.0.lock() else {
        return serde_json::json!({ "recording": false, "paused": false, "seconds": 0, "marks": [] });
    };
    match guard.as_ref() {
        None => serde_json::json!({ "recording": false, "paused": false, "seconds": 0, "marks": [] }),
        Some(session) => serde_json::json!({
            "recording": true,
            "paused": session.paused,
            "seconds": session.elapsed(),
            "marks": session.marks,
        }),
    }
}

/// Stop the recording with SIGINT so FFmpeg finalises the MP4 cleanly.
#[tauri::command]
fn capture_stop(capture: State<Capture>) -> Result<serde_json::Value, String> {
    let mut guard = capture.0.lock().map_err(|_| "capture state poisoned".to_string())?;
    let mut session = guard.take().ok_or_else(|| "not recording".to_string())?;
    stop_children(&mut session.screen, &mut session.webcam);
    let _ = write_marks(&session);
    Ok(serde_json::json!({
        "path": session.path.to_string_lossy(),
        "webcam_path": session.webcam_path.as_ref().map(|p| p.to_string_lossy().into_owned()),
        "marks": session.marks,
        "seconds": session.elapsed(),
    }))
}

/// The online displays a creator can record, with real bounds and scale.
#[tauri::command]
fn capture_sources() -> Result<serde_json::Value, String> {
    serde_json::to_value(capture::sources()).map_err(|e| e.to_string())
}

/// The real macOS authorization state, so the UI never claims a permission it
/// does not have.
#[tauri::command]
fn capture_permissions() -> serde_json::Value {
    serde_json::to_value(capture::permissions()).unwrap_or(serde_json::json!({}))
}

/// Ask macOS for Screen Recording. The owner still confirms in System Settings.
#[tauri::command]
fn request_screen_recording() -> bool {
    capture::request_screen_recording()
}

/// Start a recording-session-only pointer collector. Refuses without
/// Accessibility; nothing is recorded.
#[tauri::command]
fn cursor_session_start(telemetry: State<Telemetry>) -> Result<String, String> {
    let mut guard = telemetry.0.lock().map_err(|_| "telemetry state poisoned".to_string())?;
    if guard.is_some() {
        return Err("a pointer telemetry session is already running".into());
    }
    *guard = Some(capture::start_telemetry()?);
    Ok("recording pointer telemetry".into())
}

/// Stop the collector and return the sidecar the web app uploads.
#[tauri::command]
fn cursor_session_stop(telemetry: State<Telemetry>) -> Result<serde_json::Value, String> {
    let mut guard = telemetry.0.lock().map_err(|_| "telemetry state poisoned".to_string())?;
    let Some(mut session) = guard.take() else {
        return Err("no pointer telemetry session is running".into());
    };
    let data = session.finish();
    serde_json::to_value(data).map_err(|e| e.to_string())
}

fn tool(env_key: &str, bundled: &Path, fallback: &str) -> PathBuf {
    if let Ok(path) = std::env::var(env_key) {
        if !path.is_empty() {
            return PathBuf::from(path);
        }
    }
    if bundled.is_file() {
        return bundled.to_path_buf();
    }
    PathBuf::from(fallback)
}

/// Prefer an explicitly bundled runtime, then the per-user installed runtime,
/// then whatever the shell would find on PATH.
fn runtime_tool(
    env_key: &str,
    paths: &Paths,
    name: &str,
    fallback: &str,
) -> PathBuf {
    if let Ok(path) = std::env::var(env_key) {
        if !path.is_empty() {
            return PathBuf::from(path);
        }
    }
    for candidate in [
        paths.resources.join(name),
        paths.data.join("runtime").join(name),
    ] {
        if candidate.is_file() {
            return candidate;
        }
    }
    PathBuf::from(fallback)
}

/// Extract the bundled runtime tarballs into per-user storage on first launch.
fn ensure_unpacked(paths: &Paths) -> Result<(), String> {
    const ARCHIVES: [(&str, &str); 3] = [
        ("runtime-postgres.tar.gz", "postgres/bin/initdb"),
        (
            "runtime-python.tar.gz",
            "python/Python.framework/Versions/3.14/bin/python3",
        ),
        ("runtime-ffmpeg.tar.gz", "ffmpeg/bin/ffmpeg"),
    ];
    let dest = paths.data.join("runtime");
    std::fs::create_dir_all(&dest).map_err(|e| e.to_string())?;
    for (archive, marker) in ARCHIVES {
        let source = paths.resources.join(archive);
        if !source.is_file() {
            return Err(format!("bundled runtime archive missing: {}", source.display()));
        }
        // The runtime tarballs carry more than the marker file (the Python one
        // also carries site-packages), so a missing marker is not enough to know
        // the extraction is current. Stamp each archive by a content
        // fingerprint: an install copies the tarball and changes its mtime, and
        // a mtime stamp would re-extract 230 MB on every update.
        let meta = std::fs::metadata(&source).map_err(|e| e.to_string())?;
        let current = archive_fingerprint(&source)?;
        let stamp = dest.join(format!(".stamp-{}", archive.replace(['/', '.'], "_")));
        // Accept the previous `size:mtime` stamp when its size matches, so an
        // install that only changed the archive's mtime does not re-extract.
        let accepted = match std::fs::read_to_string(&stamp) {
            Ok(old) => old == current || old.split(':').next() == Some(meta.len().to_string().as_str()),
            Err(_) => false,
        };
        if dest.join(marker).is_file() && accepted {
            continue;
        }
        let status = Command::new("/usr/bin/tar")
            .arg("-xzf")
            .arg(&source)
            .arg("-C")
            .arg(&dest)
            .status()
            .map_err(|e| format!("could not run system tar: {e}"))?;
        if !status.success() {
            return Err(format!("extracting {} failed", archive));
        }
        let _ = std::fs::write(&stamp, current);
    }
    Ok(())
}

/// The CA bundle the bundled Python should trust for HTTPS.
///
/// The python.org framework ships no system CA store, so without this every
/// HTTPS request fails with CERTIFICATE_VERIFY_FAILED and the whole research
/// pipeline falls back to deterministic templates (Mission 028 root cause).
fn ca_bundle(paths: &Paths) -> String {
    let certifi = paths.data.join("runtime").join("pysite").join("certifi").join("cacert.pem");
    for candidate in [certifi.to_string_lossy().to_string(), "/etc/ssl/cert.pem".to_string()] {
        if Path::new(&candidate).exists() {
            return candidate;
        }
    }
    String::new()
}

/// The per-install database credential, stored 0600 beside the data directory.
/// A fresh install generates it from the system CSPRNG; an existing install
/// adopts the same file so an upgrade keeps working. It is never a reusable
/// default and never ships in the artifact.
fn db_password_path(paths: &Paths) -> PathBuf {
    paths.data.join("db_password")
}

fn restrict_owner_only(path: &Path) -> Result<(), String> {
    use std::os::unix::fs::PermissionsExt;
    std::fs::set_permissions(path, std::fs::Permissions::from_mode(0o600))
        .map_err(|e| format!("could not restrict {}: {e}", path.display()))
}

fn read_or_create_db_password(paths: &Paths) -> Result<String, String> {
    let path = db_password_path(paths);
    if let Ok(existing) = std::fs::read_to_string(&path) {
        let password = existing.trim().to_string();
        if !password.is_empty() {
            return Ok(password);
        }
    }
    let mut bytes = [0u8; 32];
    let mut rng = std::fs::File::open("/dev/urandom")
        .map_err(|e| format!("could not open /dev/urandom: {e}"))?;
    rng.read_exact(&mut bytes)
        .map_err(|e| format!("could not read /dev/urandom: {e}"))?;
    let password: String = bytes.iter().map(|b| format!("{b:02x}")).collect();
    std::fs::write(&path, format!("{password}\n"))
        .map_err(|e| format!("could not write the database credential: {e}"))?;
    restrict_owner_only(&path)?;
    Ok(password)
}

/// Upgrade an existing trust-authenticated database in place: give the role the
/// install credential, require it for every TCP connection, and reload. Data is
/// never deleted or rewritten; the local socket stays trust so the app's own
/// children can always reach it. Returns true when a change was made.
fn tighten_db_auth(
    pg_ctl: &Path,
    psql: &Path,
    db_dir: &Path,
    port: &str,
    password: &str,
) -> Result<bool, String> {
    let hba = db_dir.join("pg_hba.conf");
    let text = match std::fs::read_to_string(&hba) {
        Ok(text) => text,
        Err(_) => return Ok(false), // not our data directory layout: leave it alone
    };
    let trust_host = text
        .lines()
        .any(|line| line.starts_with("host") && line.split_whitespace().last() == Some("trust"));
    if !trust_host {
        return Ok(false);
    }
    let alter = Command::new(psql)
        .args([
            "-h",
            "127.0.0.1",
            "-p",
            port,
            "-U",
            "clipdesk",
            "-d",
            "clipdesk",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            &format!("ALTER ROLE clipdesk PASSWORD '{password}'"),
        ])
        .env("LC_ALL", "C")
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .output()
        .map_err(|e| format!("could not set the database credential: {e}"))?;
    if !alter.status.success() {
        return Err(String::from_utf8_lossy(&alter.stderr).trim().to_string());
    }
    let tightened: String = text
        .lines()
        .map(|line| {
            let mut parts: Vec<&str> = line.split_whitespace().collect();
            if line.starts_with("host") && parts.last() == Some(&"trust") && !parts.is_empty() {
                let last = parts.len() - 1;
                parts[last] = "scram-sha-256";
                parts.join("\t")
            } else {
                line.to_string()
            }
        })
        .collect::<Vec<_>>()
        .join("\n");
    std::fs::write(&hba, format!("{tightened}\n"))
        .map_err(|e| format!("could not tighten pg_hba.conf: {e}"))?;
    let reload = Command::new(pg_ctl)
        .args(["-D", &db_dir.to_string_lossy(), "reload"])
        .env("LC_ALL", "C")
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .output()
        .map_err(|e| format!("could not reload PostgreSQL: {e}"))?;
    if !reload.status.success() {
        return Err(String::from_utf8_lossy(&reload.stderr).trim().to_string());
    }
    Ok(true)
}

/// A cheap, install-stable fingerprint of a runtime archive: its size plus the
/// head and tail bytes. Reading 128 KB is nothing next to extracting 230 MB.
fn archive_fingerprint(source: &Path) -> Result<String, String> {
    use std::hash::{Hash, Hasher};
    use std::io::Seek;
    let meta = std::fs::metadata(source).map_err(|e| e.to_string())?;
    let size = meta.len();
    let mut hasher = std::collections::hash_map::DefaultHasher::new();
    size.hash(&mut hasher);
    let mut file = std::fs::File::open(source).map_err(|e| e.to_string())?;
    let mut head = [0u8; 65536];
    let n = file.read(&mut head).unwrap_or(0);
    head[..n].hash(&mut hasher);
    if size > n as u64 {
        file.seek(std::io::SeekFrom::End(-65536))
            .map_err(|e| e.to_string())?;
        let mut tail = [0u8; 65536];
        let m = file.read(&mut tail).unwrap_or(0);
        tail[..m].hash(&mut hasher);
    }
    Ok(hasher.finish().to_string())
}

/// Start the local engine as tracked children: Postgres, API, web. The worker
/// and the local model are optional and start after the interface is serving.
/// Nothing is downloaded, no Docker is required and no process is killed by
/// name. Every stage reports real progress to the bundled starting page.
#[tauri::command]
fn start_stack(
    paths: State<Paths>,
    stack: State<Stack>,
    startup: State<Startup>,
) -> Result<String, String> {
    start_stack_reset(&startup);
    let url = start_stack_inner(&paths, &stack, &startup)?;
    persist_startup_report(&paths, &startup);
    Ok(format!("Local engine started on {url}"))
}

fn start_stack_inner(paths: &Paths, stack: &Stack, startup: &Startup) -> Result<String, String> {
    {
        let children = stack.children.lock().map_err(|_| "stack state poisoned".to_string())?;
        if !children.is_empty() {
            return Err("local engine is already running".into());
        }
    }

    stage_begin(startup, "workspace");
    stage_detail(startup, "workspace", "clearing processes left by a crashed launch");

    // A previous instance that was killed (or crashed) cannot run its own
    // shutdown, so its engine children would keep the old ports forever. Reap
    // only children we can prove are ours and that are no longer parented by a
    // live Clipdesk. This runs before the port block is chosen, so an orphan
    // API cannot make a fresh launch look like a second instance.
    reap_orphans(paths);

    // Packaged layout: resources/app holds the code; a source build falls back
    // to CLIPDESK_HOME / the repo. Computed before the ownership check so an
    // orphaned listener can be recognised as this app's own runtime.
    let packaged_root = paths.resources.join("app");
    let root = if packaged_root.join("api").is_dir() {
        packaged_root
    } else {
        std::env::var("CLIPDESK_HOME")
            .map(PathBuf::from)
            .unwrap_or_else(|_| repo_root())
    };
    let web_root = if paths.resources.join("web-standalone").is_dir() {
        paths.resources.join("web-standalone")
    } else {
        root.join("web").join(".next").join("standalone")
    };

    // A second application instance shares this data directory. If a previous
    // instance already owns the local engine, say so instead of starting a
    // rival stack that would fight it for the same ports. A listener that is
    // merely an orphan from a build that predates the child record is reclaimed
    // first: it is identified by its real command line and its reparented
    // state, never by the port alone.
    let runtime_dir = paths.data.join("runtime");
    let ports_file = runtime_dir.join("ports.json");
    let preferred: Ports = std::fs::read_to_string(&ports_file)
        .ok()
        .and_then(|s| serde_json::from_str::<Ports>(&s).ok())
        .unwrap_or_default();
    if let Some((database, _deployment)) = api_identity(&preferred.api) {
        if database == "clipdesk" && !reap_orphaned_listener(&preferred.api, &root, "api") {
            let url = format!("http://127.0.0.1:{}/desktop", preferred.web);
            startup_already(startup, &url);
            persist_startup_report(paths, startup);
            return Err(ALREADY_RUNNING.into());
        }
    }
    // Clear any other orphaned listeners from the preferred block so a restart
    // reuses its ports instead of drifting and leaving the old processes behind.
    for (port, role) in [(&preferred.api, "api"), (&preferred.worker, "worker")] {
        if reap_orphaned_listener(port, &root, role) {
            eprintln!("reclaimed an orphaned {role} on port {port}");
        }
    }
    if reap_orphaned_web(&preferred.web, &web_root) {
        eprintln!("reclaimed an orphaned web on port {}", preferred.web);
    }
    let mut ports = allocate_ports(&preferred)?;
    // A previous launch may have left this app's own PostgreSQL running. Adopt
    // its actual port: allocating a fresh port and starting a second postmaster
    // on the same data directory fails on the postmaster lock.
    let db_dir = paths.data.join("postgres");
    if db_dir.join("PG_VERSION").is_file() {
        if let Some(existing) = running_postgres_port(&db_dir) {
            ports.db = existing;
        }
    }
    std::fs::create_dir_all(&runtime_dir)
        .map_err(|e| format!("could not create the runtime directory: {e}"))?;
    std::fs::write(&ports_file, serde_json::to_string(&ports).unwrap_or_default())
        .map_err(|e| format!("could not record the local ports: {e}"))?;
    *stack.ports.lock().map_err(|_| "stack state poisoned".to_string())? = Some(ports.clone());

    ensure_unpacked(paths)?;
    stage_detail(startup, "workspace", "local runtimes ready");
    stage_done(startup, "workspace");
    stage_begin(startup, "database");

    let python = runtime_tool(
        "CLIPDESK_PYTHON",
        paths,
        "python/bin/python3",
        "python3",
    );
    let node = runtime_tool("CLIPDESK_NODE", paths, "node/bin/node", "node");
    let ffmpeg = runtime_tool(
        "CLIPDESK_FFMPEG",
        paths,
        "ffmpeg/bin/ffmpeg",
        "ffmpeg",
    );
    let ffprobe = runtime_tool(
        "CLIPDESK_FFPROBE",
        paths,
        "ffmpeg/bin/ffprobe",
        "ffprobe",
    );
    let pg_ctl = runtime_tool("CLIPDESK_PGCTL", &paths, "postgres/bin/pg_ctl", "pg_ctl");
    let pg_bin = pg_ctl
        .parent()
        .map(|p| p.to_path_buf())
        .unwrap_or_default();
    let initdb = tool("CLIPDESK_INITDB", &pg_bin.join("initdb"), "initdb");

    let socket_dir = paths.data.join("run");
    let log_dir = paths.data.join("logs");
    for dir in [&db_dir, &socket_dir, &log_dir] {
        std::fs::create_dir_all(dir).map_err(|e| format!("could not create {}: {e}", dir.display()))?;
    }
    let log_path = log_dir.join("stack.log");
    let log_file = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(&log_path)
        .map_err(|e| format!("could not open log: {e}"))?;

    // First-run database initialisation. Data lives under the user's app data
    // directory and survives application updates. Every TCP connection requires
    // the per-install credential; only the local socket (same user, same
    // machine) stays trust, so another local account cannot read the database.
    let marker = db_dir.join("PG_VERSION");
    let db_password = read_or_create_db_password(paths)?;
    if !marker.is_file() {
        let pwfile = paths.data.join("db_password_init");
        std::fs::write(&pwfile, format!("{db_password}\n"))
            .map_err(|e| format!("could not write the init credential: {e}"))?;
        restrict_owner_only(&pwfile)?;
        let status = Command::new(&initdb)
            .args([
                "-D",
                &db_dir.to_string_lossy(),
                "-U",
                "clipdesk",
                "--auth-local=trust",
                "--auth-host=scram-sha-256",
                "--pwfile",
                &pwfile.to_string_lossy(),
                // LC_ALL=C below would make initdb choose SQL_ASCII, and a
                // SQL_ASCII database hands text back to psycopg as bytes. Pin
                // UTF8 explicitly; C locale keeps sort order stable.
                "--encoding=UTF8",
                "--locale=C",
            ])
            .current_dir(&root)
            .env("LC_ALL", "C")
            .stdout(Stdio::null())
            .stderr(Stdio::piped())
            .output()
            .map_err(|e| format!("could not run initdb (PostgreSQL not bundled?): {e}"))?;
        let _ = std::fs::remove_file(&pwfile);
        if !status.status.success() {
            return Err(String::from_utf8_lossy(&status.stderr).trim().to_string());
        }
    }

    let port = ports.db.clone();
    // A previous launch may have left PostgreSQL running (the app does not get a
    // clean shutdown callback on every exit path). Adopt it only when it is
    // ours — the data directory this app initialised. A server we did not start
    // belongs to someone else, and creating a database on it would be a
    // destructive mistake.
    if port_accepts(&port) && !db_dir.join("PG_VERSION").is_file() {
        return Err(format!(
            "port {port} is already in use by {}; Clipdesk will not adopt a \
             database it did not create. Quit that server or set CLIPDESK_DB_PORT.",
            port_owner(&port).unwrap_or_else(|| "another process".into())
        ));
    }
    if !port_accepts(&port) {
        stage_detail(startup, "database", "starting PostgreSQL");
        // Quote the socket directory: app-data paths can contain spaces.
        let socket_arg = format!(
            "-h 127.0.0.1 -p {port} -k '{}'",
            socket_dir.to_string_lossy().replace('\'', "'\\''")
        );
        let mut pg = Command::new(&pg_ctl);
        pg.args([
            "-D",
            &db_dir.to_string_lossy(),
            "-o",
            &socket_arg,
            "-l",
            &log_path.to_string_lossy(),
            "-t",
            "60",
            "start",
        ]);
        let status = pg
            .current_dir(&root)
            .env("LC_ALL", "C")
            .stdout(Stdio::null())
            .stderr(Stdio::piped())
            .output()
            .map_err(|e| format!("could not start PostgreSQL (not bundled?): {e}"))?;
        if !status.status.success() {
            let stderr = String::from_utf8_lossy(&status.stderr).trim().to_string();
            let log = tail(&log_path, 20);
            return Err(if log.is_empty() {
                stderr
            } else {
                format!("{stderr}\n{log}")
            });
        }
        if !wait_for_port(&port, 30) {
            let log = tail(&log_path, 20);
            return Err(format!(
                "PostgreSQL did not accept connections on port {port}; last log lines:\n{log}"
            ));
        }
    } else {
        stage_detail(startup, "database", "PostgreSQL is already running");
    }

    // First run only: create the application database. An "already exists"
    // error means a previous launch initialised it, which is fine.
    let createdb = tool("CLIPDESK_CREATEDB", &pg_bin.join("createdb"), "createdb");
    // An install created before per-install credentials used trust for TCP.
    // Upgrade it in place before the application connects, so the first run of
    // this build is already authenticated and the owner's data is untouched.
    let psql = tool("CLIPDESK_PSQL", &pg_bin.join("psql"), "psql");
    match tighten_db_auth(&pg_ctl, &psql, &db_dir, &port, &db_password) {
        Ok(true) => stage_detail(startup, "database", "secured the local database credential"),
        Ok(false) => {}
        Err(error) => return Err(error),
    }
    let status = Command::new(&createdb)
        .args([
            "-h",
            "127.0.0.1",
            "-p",
            &port,
            "-U",
            "clipdesk",
            "clipdesk",
        ])
        .env("LC_ALL", "C")
        .env("PGPASSWORD", &db_password)
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .output()
        .map_err(|e| format!("could not run createdb (PostgreSQL not bundled?): {e}"))?;
    if !status.status.success() {
        let stderr = String::from_utf8_lossy(&status.stderr);
        if !stderr.contains("already exists") {
            return Err(stderr.trim().to_string());
        }
    }
    *stack.postgres.lock().map_err(|_| "stack state poisoned".to_string())? = Some(Postgres {
        pg_ctl,
        data_dir: db_dir.clone(),
    });
    stage_done(startup, "database");
    stage_begin(startup, "application");

    let database_url = format!(
        "postgresql://clipdesk:{db_password}@127.0.0.1:{port}/clipdesk"
    );
    let api_port = ports.api.clone();
    let worker_port = ports.worker.clone();
    let web_port = ports.web.clone();
    let mut children: Vec<Child> = Vec::new();

    // Every child (API, worker, web) spawns ffmpeg by name. A GUI launch has a
    // minimal PATH, so the bundled tool directory is prepended for all of them.
    let tool_dir = ffmpeg.parent().map(|p| p.to_string_lossy().into_owned())
        .unwrap_or_default();
    let child_path = match std::env::var("PATH") {
        Ok(existing) if !existing.is_empty() => format!("{tool_dir}:{existing}"),
        _ => tool_dir.clone(),
    };

    // The standalone app uses the local Ollama when it is reachable. Without
    // this the API fell back to the recorded fixture and every AI surface
    // failed with "llm_recorded.json not found" (Mission 026).
    let local_model = std::net::TcpStream::connect_timeout(
        &"127.0.0.1:11434".parse().map_err(|e| format!("bad ollama addr: {e}"))?,
        std::time::Duration::from_millis(300),
    )
    .is_ok();

    let spawn = |label: &str, program: &Path, args: &[String], cwd: &Path| -> Result<(Child, String), String> {
        let command = format!("{} {}", program.display(), args.join(" "));
        let mut log = log_file.try_clone().map_err(|e| e.to_string())?;
        writeln!(log, "$ {}", command)
            .map_err(|e| e.to_string())?;
        let out = std::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(log_dir.join(format!("{label}.log")))
            .map_err(|e| e.to_string())?;
        let err = out.try_clone().map_err(|e| e.to_string())?;
        let mut cmd = Command::new(program);
        cmd.args(args)
            .current_dir(cwd)
            .env("DATABASE_URL", database_url.as_str())
            .env("DATABASE_URL_DIRECT", database_url.as_str())
            .env("PYTHONPATH", format!(
                "{}/api:{}/shared:{}/.pm2/py:{}",
                root.display(), root.display(), root.display(),
                paths.data.join("runtime").join("pysite").display()
            ))
            .env("STORAGE_DRIVER", "local")
            .env("STORAGE_LOCAL_DIR", paths.data.join("storage").to_string_lossy().as_ref())
            .env("CLIPDESK_DEV_AUTH", "0")
            // This binary is the desktop app, not the hosted service: it may
            // open local signup for the machine's first account (see
            // auth.sign_up). Hosted sets nothing.
            .env("CLIPDESK_DISTRIBUTION", "desktop")
            .env("CLIPDESK_FFMPEG", ffmpeg.to_string_lossy().as_ref())
            .env("CLIPDESK_FFPROBE", ffprobe.to_string_lossy().as_ref())
            // The app runs its Python from Contents/Resources/app inside the
            // signed bundle. Python's default bytecode cache writes __pycache__
            // next to every module, which adds files to the bundle and breaks
            // `codesign --verify --deep` after the first run. Never write it.
            .env("PYTHONDONTWRITEBYTECODE", "1")
            .env("PATH", child_path.as_str())
            .stdin(Stdio::null())
            .stdout(Stdio::from(out))
            .stderr(Stdio::from(err));
        // The bundled Python has no system CA store; without this every HTTPS
        // research request fails with CERTIFICATE_VERIFY_FAILED.
        let ca = ca_bundle(paths);
        if !ca.is_empty() {
            cmd.env("SSL_CERT_FILE", ca.as_str())
                .env("REQUESTS_CA_BUNDLE", ca.as_str())
                .env("CURL_CA_BUNDLE", ca.as_str());
        }
        if local_model {
            cmd.env("EXECUTION_MODE", "LOCAL_DIRECT")
                .env("LLM_PROVIDER", "openai")
                .env("LLM_BASE_URL", "http://127.0.0.1:11434/v1")
                .env("LLM_MODEL", "qwen3.6:35b-mlx");
        }
        cmd.spawn()
            .map(|child| (child, command))
            .map_err(|e| format!("could not start {}: {e}", program.display()))
    };
    let mut records: Vec<ChildRecord> = Vec::new();

    let (api, api_command) = spawn(
        "api",
        &python,
        &[
            "-m".into(),
            "uvicorn".into(),
            "--app-dir".into(),
            root.join("api").to_string_lossy().into_owned(),
            "app.main:app".into(),
            "--host".into(),
            "127.0.0.1".into(),
            "--port".into(),
            api_port.clone(),
        ],
        &root,
    )?;
    records.push(ChildRecord { label: "api".into(), pid: api.id(), command: api_command });
    let api_pid = api.id();
    children.push(api);

    // The API owns migrations, so the rest of the stack waits for it. Bounded:
    // a database lock must not hold the window forever.
    stage_detail(startup, "application", "waiting for the application API");
    if !wait_for_own_port(&api_port, api_pid, 45) {
        terminate_children(&mut children);
        return Err(format!(
            "the local API did not become ready; last log lines:\n{}",
            tail(&log_dir.join("api.log"), 15)
        ));
    }
    // An accepting TCP connection is not proof this is *our* API: an unrelated
    // service left on the port would otherwise be mistaken for the engine.
    // The API reports which database it actually serves. The probe retries:
    // uvicorn can own the listening socket a few seconds before it can serve
    // the first request, and a single shot on a fresh install (migrations still
    // settling) failed the whole launch.
    match wait_for_identity(&api_port, 30) {
        Some((database, _)) if database == "clipdesk" => {}
        other => {
            terminate_children(&mut children);
            return Err(match other {
                Some((database, _)) => format!(
                    "port {api_port} is answering, but its database is '{database}', not this \
                     app's 'clipdesk'. Clipdesk will not use another stack's API."
                ),
                None => format!(
                    "the service on port {api_port} did not report a Clipdesk runtime identity; \
                     Clipdesk will not use another stack's API."
                ),
            });
        }
    }

    // The interface is essential. Start it before the optional worker so the
    // window can open as soon as the app is serving; AI never blocks it.
    if !web_root.is_dir() {
        terminate_children(&mut children);
        return Err("the bundled application interface is missing from the app".into());
    }
    {
        let mut log = log_file.try_clone().map_err(|e| e.to_string())?;
        writeln!(log, "$ {} server.js", node.display()).map_err(|e| e.to_string())?;
        let web_log = std::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(log_dir.join("web.log"))
            .map_err(|e| e.to_string())?;
        let web_err = web_log.try_clone().map_err(|e| e.to_string())?;
        let web = Command::new(&node)
            .arg("server.js")
            .current_dir(&web_root)
            .env("DATABASE_URL", database_url.as_str())
            .env("API_URL", format!("http://127.0.0.1:{}", api_port))
            .env("PORT", &web_port)
            .env("HOSTNAME", "127.0.0.1")
            .stdin(Stdio::null())
            .stdout(Stdio::from(web_log))
            .stderr(Stdio::from(web_err))
            .spawn()
            .map_err(|e| format!("could not start {}: {e}", node.display()))?;
        records.push(ChildRecord {
            label: "web".into(), pid: web.id(),
            command: format!("{} server.js", node.display()),
        });
        children.push(web);
    }
    stage_detail(startup, "application", "waiting for the application interface");
    if !wait_for_port(&web_port, 20) {
        terminate_children(&mut children);
        return Err(format!(
            "the application interface did not become ready; last log lines:\n{}",
            tail(&log_dir.join("web.log"), 15)
        ));
    }

    let (worker, worker_command) = spawn(
        "worker",
        &python,
        &[
            "-m".into(),
            "uvicorn".into(),
            "--app-dir".into(),
            root.join("worker").to_string_lossy().into_owned(),
            "worker_app.main:app".into(),
            "--host".into(),
            "127.0.0.1".into(),
            "--port".into(),
            worker_port,
        ],
        &root,
    )?;
    records.push(ChildRecord { label: "worker".into(), pid: worker.id(), command: worker_command });
    children.push(worker);
    if !local_model {
        stage_optional(
            startup,
            "local AI model is offline; browsing, recording, editing and export stay available",
        );
    }

    write_children(paths, &records)?;
    *stack.children.lock().map_err(|_| "stack state poisoned".to_string())? = children;
    let url = format!("http://127.0.0.1:{}/desktop", web_port);
    stage_done(startup, "application");
    startup_ready(startup, &url);
    persist_startup_report(paths, startup);
    Ok(url)
}

/// Bounded readiness check: is anything accepting connections on this port?
/// Polls against a deadline so the caller can turn a timeout into an
/// actionable error instead of an indefinite wait.
fn wait_for_port(port: &str, seconds: u64) -> bool {
    let address = format!("127.0.0.1:{port}").parse().unwrap();
    let deadline = std::time::Instant::now() + std::time::Duration::from_secs(seconds);
    loop {
        if std::net::TcpStream::connect_timeout(
            &address,
            std::time::Duration::from_millis(400),
        )
        .is_ok()
        {
            return true;
        }
        if std::time::Instant::now() >= deadline {
            return false;
        }
        std::thread::sleep(std::time::Duration::from_millis(250));
    }
}

/// Wait until *our* child is the listener on `port`. A connect probe alone can
/// be answered by an unrelated service that was already bound, which would make
/// a dead web server look ready.
fn wait_for_own_port(port: &str, pid: u32, seconds: u64) -> bool {
    let deadline = std::time::Instant::now() + std::time::Duration::from_secs(seconds);
    loop {
        if port_listener_pid(port) == Some(pid) {
            return true;
        }
        if std::time::Instant::now() >= deadline {
            return false;
        }
        std::thread::sleep(std::time::Duration::from_millis(250));
    }
}

/// Stop children started during a failed launch so nothing is orphaned.
fn terminate_children(children: &mut Vec<Child>) {
    for mut child in children.drain(..) {
        let pid = child.id();
        let _ = Command::new("kill").args(["-TERM", &pid.to_string()]).status();
        for _ in 0..20 {
            match child.try_wait() {
                Ok(Some(_)) => break,
                Ok(None) => std::thread::sleep(std::time::Duration::from_millis(100)),
                Err(_) => break,
            }
        }
        let _ = child.kill();
        let _ = child.wait();
    }
}

// ---------------------------------------------------------------------------
// Application-owned child lifecycle
// ---------------------------------------------------------------------------

/// The parent pid of a process, or `None` when it is gone.
fn process_ppid(pid: u32) -> Option<u32> {
    let out = Command::new("ps")
        .args(["-p", &pid.to_string(), "-o", "ppid="])
        .output()
        .ok()?;
    if !out.status.success() {
        return None;
    }
    String::from_utf8_lossy(&out.stdout).trim().parse::<u32>().ok()
}

/// The full command line of a process, or `None` when it is gone.
fn process_command(pid: u32) -> Option<String> {
    let out = Command::new("ps")
        .args(["-p", &pid.to_string(), "-o", "command="])
        .output()
        .ok()?;
    if !out.status.success() {
        return None;
    }
    let command = String::from_utf8_lossy(&out.stdout).trim().to_string();
    if command.is_empty() {
        None
    } else {
        Some(command)
    }
}

/// Whether a recorded child is an orphan this launch may reap.
///
/// `child_command` is the command line currently running under the recorded
/// pid and `ppid` its current parent. Both come from `ps`; `None` means the
/// process is gone. The decision is pure so it can be tested without a process
/// table.
fn orphan_decision(owner_pid: u32, child: &ChildRecord,
                   child_command: Option<&str>, ppid: Option<u32>) -> bool {
    let command = match child_command {
        Some(command) => command,
        None => return false, // already gone
    };
    if command != child.command && !command.starts_with(&child.command) {
        return false; // the pid was reused by an unrelated process
    }
    // A child still parented by the instance that started it is owned by a live
    // app, not an orphan. Anything else (reparented to launchd, or an owner that
    // is gone) is ours to reap.
    ppid != Some(owner_pid)
}

fn is_orphan(owner_pid: u32, child: &ChildRecord) -> bool {
    orphan_decision(owner_pid, child, process_command(child.pid).as_deref(),
                     process_ppid(child.pid))
}

/// Terminate one pid this app owns: SIGTERM, a bounded wait, then SIGKILL.
fn terminate_pid(pid: u32) {
    terminate_pids(&[pid]);
}

/// Terminate several owned pids together. Signalling them as a group and
/// waiting once keeps a crash-recovery launch from paying the graceful-shutdown
/// wait once per child (three children × 3 s would miss the startup target).
fn terminate_pids(pids: &[u32]) {
    for pid in pids {
        let _ = Command::new("kill").args(["-TERM", &pid.to_string()]).status();
    }
    let deadline = std::time::Instant::now() + std::time::Duration::from_secs(3);
    loop {
        let any_alive = pids.iter().any(|pid| {
            Command::new("kill")
                .args(["-0", &pid.to_string()])
                .status()
                .map(|s| s.success())
                .unwrap_or(false)
        });
        if !any_alive || std::time::Instant::now() >= deadline {
            break;
        }
        std::thread::sleep(std::time::Duration::from_millis(100));
    }
    for pid in pids {
        let _ = Command::new("kill").args(["-KILL", &pid.to_string()]).status();
    }
}

fn children_path(paths: &Paths) -> PathBuf {
    paths.data.join("runtime").join("children.json")
}

/// Reap engine children left behind by an app instance that is no longer alive.
/// Returns how many were terminated. Nothing is killed unless the recorded
/// command line still matches and the child is no longer parented by its owner.
fn reap_orphans(paths: &Paths) -> usize {
    let path = children_path(paths);
    let Ok(text) = std::fs::read_to_string(&path) else {
        return 0;
    };
    let Ok(file) = serde_json::from_str::<ChildrenFile>(&text) else {
        return 0;
    };
    let victims: Vec<u32> = file
        .children
        .iter()
        .filter(|child| is_orphan(file.owner_pid, child))
        .map(|child| child.pid)
        .collect();
    let reaped = victims.len();
    terminate_pids(&victims);
    // A record belonging to a live instance is left in place: that instance
    // still owns its children, and deleting the record would strand them if it
    // were later killed. Only a dead owner's record is forgotten.
    if process_ppid(file.owner_pid).is_none() {
        let _ = std::fs::remove_file(&path);
    }
    reaped
}

fn write_children(paths: &Paths, children: &[ChildRecord]) -> Result<(), String> {
    let runtime_dir = paths.data.join("runtime");
    std::fs::create_dir_all(&runtime_dir)
        .map_err(|e| format!("could not create the runtime directory: {e}"))?;
    let file = ChildrenFile {
        owner_pid: std::process::id(),
        children: children.to_vec(),
    };
    std::fs::write(children_path(paths), serde_json::to_string(&file).unwrap_or_default())
        .map_err(|e| format!("could not record the engine children: {e}"))
}

/// The pid listening on a local TCP port, or `None` when nothing is.
fn port_listener_pid(port: &str) -> Option<u32> {
    let out = Command::new("lsof")
        .args(["-nP", &format!("-iTCP:{port}"), "-sTCP:LISTEN"])
        .output()
        .ok()?;
    if !out.status.success() {
        return None;
    }
    for line in String::from_utf8_lossy(&out.stdout).lines().skip(1) {
        if let Some(pid) = line.split_whitespace().nth(1) {
            if let Ok(value) = pid.parse() {
                return Some(value);
            }
        }
    }
    None
}

/// The working directory of a live process, or `None`.
fn process_cwd(pid: u32) -> Option<String> {
    let out = Command::new("lsof")
        .args(["-a", "-p", &pid.to_string(), "-d", "cwd", "-Fn"])
        .output()
        .ok()?;
    if !out.status.success() {
        return None;
    }
    for line in String::from_utf8_lossy(&out.stdout).lines() {
        if let Some(path) = line.strip_prefix('n') {
            return Some(path.to_string());
        }
    }
    None
}

/// Reclaim an orphaned engine listener from a build that predates the child
/// record. Verified three ways: the pid is reparented to launchd, its command
/// line runs this app's own runtime (`root/api` or `root/worker`), and it
/// carries the port. A listener that merely shares the port is never touched.
fn reap_orphaned_listener(port: &str, root: &Path, role: &str) -> bool {
    let pid = match port_listener_pid(port) {
        Some(pid) => pid,
        None => return false,
    };
    if process_ppid(pid) != Some(1) {
        return false;
    }
    let command = match process_command(pid) {
        Some(command) => command,
        None => return false,
    };
    let expected = root.join(role).to_string_lossy().into_owned();
    if !command.contains(&expected) || !command.contains(port) {
        return false;
    }
    terminate_pid(pid);
    true
}

/// Reclaim an orphaned web listener: its command line is just `node server.js`,
/// so ownership is verified by its working directory matching this app's
/// bundled web root and by being reparented to launchd.
fn reap_orphaned_web(port: &str, web_root: &Path) -> bool {
    let pid = match port_listener_pid(port) {
        Some(pid) => pid,
        None => return false,
    };
    if process_ppid(pid) != Some(1) {
        return false;
    }
    match process_cwd(pid) {
        Some(cwd) if cwd == web_root.to_string_lossy() => {
            terminate_pid(pid);
            true
        }
        _ => false,
    }
}

#[allow(dead_code)]
fn ureq_health(url: &str) -> std::io::Result<()> {
    use std::io::{Read, Write};
    let address = url
        .strip_prefix("http://")
        .and_then(|rest| rest.split('/').next())
        .unwrap_or("127.0.0.1:3101");
    let mut stream = std::net::TcpStream::connect(address)?;
    stream.write_all(format!("GET /healthz HTTP/1.0\r\nHost: {address}\r\n\r\n").as_bytes())?;
    let mut buf = [0u8; 64];
    let _ = stream.read(&mut buf)?;
    Ok(())
}

/// Stop only the children this app started. SIGTERM first, then SIGKILL after a
/// bounded wait. Never touches unrelated processes.
#[tauri::command]
fn stop_stack(paths: State<Paths>, stack: State<Stack>) -> Result<String, String> {
    let message = stop_stack_state(&stack)?;
    // A clean stop means the next launch must not reap live processes.
    let _ = std::fs::remove_file(children_path(&paths));
    Ok(message)
}

/// The shutdown half of the engine lifecycle, callable from the window-close
/// path and from the Tauri exit event.
fn stop_stack_state(stack: &Stack) -> Result<String, String> {
    let mut children = stack.children.lock().map_err(|_| "stack state poisoned".to_string())?;
    let mut stopped = 0;
    for mut child in children.drain(..) {
        let pid = child.id();
        let _ = Command::new("kill").args(["-TERM", &pid.to_string()]).status();
        for _ in 0..30 {
            match child.try_wait() {
                Ok(Some(_)) => break,
                Ok(None) => std::thread::sleep(std::time::Duration::from_millis(100)),
                Err(_) => break,
            }
        }
        let _ = child.kill();
        let _ = child.wait();
        stopped += 1;
    }
    let mut pg = stack.postgres.lock().map_err(|_| "stack state poisoned".to_string())?;
    if let Some(pg) = pg.take() {
        let _ = Command::new(&pg.pg_ctl)
            .args([
                "-D",
                &pg.data_dir.to_string_lossy(),
                "-m",
                "fast",
                "stop",
            ])
            .stdout(Stdio::null())
            .stderr(Stdio::piped())
            .output();
    }
    Ok(format!("stopped {stopped} managed processes and PostgreSQL"))
}

/// Whether a local TCP port is already accepting connections.
fn port_accepts(port: &str) -> bool {
    use std::net::{TcpStream, ToSocketAddrs};
    let Ok(addrs) = ("127.0.0.1", port.parse::<u16>().unwrap_or(0)).to_socket_addrs() else {
        return false;
    };
    addrs
        .into_iter()
        .any(|addr| TcpStream::connect_timeout(&addr, std::time::Duration::from_millis(400)).is_ok())
}

/// The port of this app's own running PostgreSQL, read from its postmaster.pid.
/// `None` when the data directory has no live postmaster, so the app may start
/// one. The pid file's data-directory line must match, so a stale file from a
/// different directory is never trusted.
fn running_postgres_port(db_dir: &Path) -> Option<String> {
    let text = std::fs::read_to_string(db_dir.join("postmaster.pid")).ok()?;
    let mut lines = text.lines();
    let pid = lines.next()?.trim();
    let dir = lines.next()?.trim();
    if dir != db_dir.to_string_lossy() {
        return None;
    }
    let alive = Command::new("kill")
        .args(["-0", pid])
        .status()
        .map(|s| s.success())
        .unwrap_or(false);
    if !alive {
        return None;
    }
    let _start_time = lines.next()?;
    lines.next().map(|s| s.trim().to_string())
}

/// Who is listening on a local port, for a readable startup error.
fn port_owner(port: &str) -> Option<String> {
    let out = Command::new("lsof")
        .args(["-nP", &format!("-iTCP:{port}"), "-sTCP:LISTEN"])
        .output()
        .ok()?;
    if !out.status.success() {
        return None;
    }
    let text = String::from_utf8_lossy(&out.stdout);
    text.lines().nth(1).and_then(|line| {
        let mut parts = line.split_whitespace();
        let name = parts.next()?;
        let pid = parts.next()?;
        Some(format!("{name} (pid {pid})"))
    })
}

/// Pick three adjacent free ports for the web, API and worker, keeping the
/// database port when it is free. Walking by tens keeps instances apart.
fn allocate_ports(preferred: &Ports) -> Result<Ports, String> {
    // A real listener check, not a connect probe: an IPv6-only listener (for
    // example Docker on *:3100) can refuse a 127.0.0.1 connection while still
    // holding the port, and binding it would fail.
    let free = |p: &str| port_listener_pid(p).is_none();
    if free(&preferred.db) && free(&preferred.api) && free(&preferred.worker) && free(&preferred.web)
    {
        return Ok(preferred.clone());
    }
    let start: u32 = preferred.web.parse().unwrap_or(3100);
    for step in 0..120u32 {
        let base = start + step * 10;
        let web = base.to_string();
        let api = (base + 1).to_string();
        let worker = (base + 2).to_string();
        if free(&web) && free(&api) && free(&worker) {
            let db = if free(&preferred.db) {
                preferred.db.clone()
            } else {
                let mut candidate: u32 = preferred.db.parse().unwrap_or(55432);
                loop {
                    let value = candidate.to_string();
                    if free(&value) {
                        break value;
                    }
                    candidate += 1;
                    if candidate > 65000 {
                        return Err("no free local port for the database".into());
                    }
                }
            };
            return Ok(Ports { db, api, worker, web });
        }
    }
    Err("could not find three adjacent free local ports for the app, API and worker".into())
}

/// The identity the API on `port` reports: (database name, deployment id).
/// `None` when nothing answers with a Clipdesk runtime payload.
fn api_identity(port: &str) -> Option<(String, String)> {
    use std::net::TcpStream;
    let address = format!("127.0.0.1:{port}");
    let mut stream = TcpStream::connect(&address).ok()?;
    stream
        .set_read_timeout(Some(std::time::Duration::from_millis(2000)))
        .ok()?;
    stream
        .write_all(
            format!("GET /healthz/runtime HTTP/1.0\r\nHost: {address}\r\nConnection: close\r\n\r\n")
                .as_bytes(),
        )
        .ok()?;
    let mut raw = String::new();
    stream.read_to_string(&mut raw).ok()?;
    let body = raw.split("\r\n\r\n").nth(1)?.trim();
    let value: serde_json::Value = serde_json::from_str(body).ok()?;
    let database = value.get("database")?.get("name")?.as_str()?.to_string();
    let deployment = value
        .get("deployment_id")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_string();
    Some((database, deployment))
}

/// Poll the runtime identity until the API can serve it, or the bounded window
/// ends. A single probe raced uvicorn's first-request readiness on a fresh
/// install and failed an otherwise healthy launch.
fn wait_for_identity(port: &str, seconds: u64) -> Option<(String, String)> {
    let deadline = std::time::Instant::now() + std::time::Duration::from_secs(seconds);
    loop {
        if let Some(identity) = api_identity(port) {
            return Some(identity);
        }
        if std::time::Instant::now() >= deadline {
            return None;
        }
        std::thread::sleep(std::time::Duration::from_millis(500));
    }
}

fn repo_root() -> PathBuf {
    // CARGO_MANIFEST_DIR is <repo>/desktop/src-tauri in a source build.
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .and_then(Path::parent)
        .map(|p| p.to_path_buf())
        .unwrap_or_else(|| PathBuf::from("."))
}

/// The real startup state, polled by the bundled starting page.
#[tauri::command]
fn startup_status(startup: State<Startup>) -> Result<serde_json::Value, String> {
    let status = startup
        .0
        .lock()
        .map_err(|_| "startup state poisoned".to_string())?;
    serde_json::to_value(&*status).map_err(|e| e.to_string())
}

/// A full diagnostics report: the startup state, resolved paths and ports, and
/// the tail of every engine log. This is what "Copy error report" sends.
#[tauri::command]
fn startup_report(
    paths: State<Paths>,
    stack: State<Stack>,
    startup: State<Startup>,
) -> Result<String, String> {
    let status = startup
        .0
        .lock()
        .map_err(|_| "startup state poisoned".to_string())?
        .clone();
    let ports = stack.ports.lock().ok().and_then(|p| p.clone());
    let managed = stack
        .children
        .lock()
        .map(|c| c.len())
        .unwrap_or(0);
    let log_dir = paths.data.join("logs");
    let report = serde_json::json!({
        "state": status.state,
        "stage": status.stage,
        "error": status.error,
        "url": status.url,
        "started_at": status.started_at,
        "updated_at": status.updated_at,
        "stages": status.stages,
        "optional": status.optional,
        "app": {
            "bundle_id": "com.clipdesk.missions",
            "exe": std::env::current_exe()
                .map(|p| p.to_string_lossy().into_owned())
                .unwrap_or_default(),
            "resources": paths.resources.to_string_lossy(),
            "data": paths.data.to_string_lossy(),
            "recordings": paths.recordings.to_string_lossy(),
        },
        "ports": ports,
        "managed_children": managed,
        "ollama_reachable": port_accepts("11434"),
        "logs": {
            "stack": tail(&log_dir.join("stack.log"), 40),
            "api": tail(&log_dir.join("api.log"), 40),
            "web": tail(&log_dir.join("web.log"), 40),
            "worker": tail(&log_dir.join("worker.log"), 40),
            "postgres": tail(&log_dir.join("pg.log"), 30),
        },
        "report_file": paths.data.join("runtime").join("startup.json").to_string_lossy(),
    });
    serde_json::to_string_pretty(&report).map_err(|e| e.to_string())
}

/// Open the app window once the engine is serving. Shared by the launch path
/// and the recovery controls on the starting page.
fn navigate_app(handle: &tauri::AppHandle, url: &str) {
    if let Ok(parsed) = url.parse::<tauri::Url>() {
        if let Some(window) = handle.get_webview_window("app") {
            let _ = window.navigate(parsed);
        }
    }
}

/// Re-run the startup sequence without stopping a live engine. Used by the
/// starting page's "Retry" control.
#[tauri::command]
fn retry_startup(app: tauri::AppHandle) -> Result<String, String> {
    std::thread::spawn(move || {
        let paths: State<Paths> = app.state();
        let stack: State<Stack> = app.state();
        let startup: State<Startup> = app.state();
        start_stack_reset(&startup);
        let target = start_stack_inner(paths.inner(), stack.inner(), startup.inner());
        if let Err(e) = &target {
            startup_fail_with(&startup, e);
        }
        persist_startup_report(paths.inner(), &startup);
        if let Ok(url) = target {
            navigate_app(&app, &url);
        }
    });
    Ok("retrying the local engine".into())
}

/// Stop the engine this instance started, then start it again. Never touches a
/// live instance's children or the database data directory.
#[tauri::command]
fn restart_stack(app: tauri::AppHandle) -> Result<String, String> {
    std::thread::spawn(move || {
        let paths: State<Paths> = app.state();
        let stack: State<Stack> = app.state();
        let startup: State<Startup> = app.state();
        let _ = stop_stack_state(stack.inner());
        let _ = std::fs::remove_file(children_path(paths.inner()));
        start_stack_reset(&startup);
        let target = start_stack_inner(paths.inner(), stack.inner(), startup.inner());
        if let Err(e) = &target {
            startup_fail_with(&startup, e);
        }
        persist_startup_report(paths.inner(), &startup);
        if let Ok(url) = target {
            navigate_app(&app, &url);
        }
    });
    Ok("restarting the local engine".into())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_paths_outside_recordings() {
        let base = std::env::temp_dir().join("clipdesk-acl-confine-test");
        std::fs::create_dir_all(&base).unwrap();
        let base = std::fs::canonicalize(&base).unwrap();
        assert!(confined(&base, "/etc/passwd").is_err());
        assert!(confined(&base, "../secret").is_err());
        assert!(confined(&base, "a/../../secret").is_err());
        assert_eq!(
            confined(&base, "clip.mp4").unwrap(),
            base.join("clip.mp4")
        );
        assert_eq!(
            confined(&base, &base.join("other-clip.mp4").to_string_lossy()).unwrap(),
            base.join("other-clip.mp4")
        );
    }

    #[test]
    fn only_loopback_urls_are_allowed() {
        assert!(is_loopback_url("http://localhost:3100"));
        assert!(is_loopback_url("http://127.0.0.1:3100"));
        assert!(!is_loopback_url("https://evil.example.com"));
        assert!(!is_loopback_url("file:///etc/passwd"));
    }

    #[test]
    fn capture_device_is_validated() {
        assert_eq!(safe_device("1:0").unwrap(), "1:0");
        assert_eq!(safe_device("0:").unwrap(), "0:");
        assert!(safe_device("1:0; rm -rf /").is_err());
        assert!(safe_device("-f").is_err());
    }

    #[test]
    fn avfoundation_device_list_is_parsed() {
        let text = "\
[AVFoundation indev @ 0x1] AVFoundation video devices:
[AVFoundation indev @ 0x1] [0] FaceTime HD Camera
[AVFoundation indev @ 0x1] [1] Capture screen 0
[AVFoundation indev @ 0x1] AVFoundation audio devices:
[AVFoundation indev @ 0x1] [0] MacBook Pro Microphone
";
        let (video, audio) = parse_device_list(text);
        let ids: Vec<&str> = video.iter().filter_map(|v| v["id"].as_str()).collect();
        assert_eq!(ids, vec!["0", "1"]);
        assert_eq!(video[1]["name"], "Capture screen 0");
        assert_eq!(audio.len(), 1);
        assert_eq!(audio[0]["name"], "MacBook Pro Microphone");
    }

    #[test]
    fn a_missing_postmaster_file_means_no_running_postgres() {
        let missing = std::env::temp_dir().join("clipdesk-no-postmaster-here");
        assert!(running_postgres_port(&missing).is_none());
    }

    #[test]
    fn a_closed_port_has_no_owner_or_identity() {
        // Port 1 on loopback is not a listener in the test sandbox.
        assert!(port_owner("1").is_none());
        assert!(api_identity("1").is_none());
    }

    #[test]
    fn a_closed_port_never_becomes_an_identity() {
        // The retry window must end instead of hanging a launch forever.
        assert!(wait_for_identity("1", 1).is_none());
    }

    #[test]
    fn allocated_ports_are_a_self_consistent_block() {
        let preferred = Ports {
            db: "55432".into(),
            api: "3191".into(),
            worker: "3192".into(),
            web: "3190".into(),
        };
        let p = allocate_ports(&preferred).expect("a free port block");
        let web: u32 = p.web.parse().unwrap();
        assert_eq!(p.api.parse::<u32>().unwrap(), web + 1);
        assert_eq!(p.worker.parse::<u32>().unwrap(), web + 2);
    }

    #[test]
    fn region_comes_from_the_web_layer() {
        let r: Region = serde_json::from_value(serde_json::json!(
            { "x": 10, "y": 20, "width": 1280, "height": 720 }
        ))
        .expect("region deserialises");
        assert_eq!((r.x, r.y, r.width, r.height), (10, 20, 1280, 720));
    }

    #[test]
    fn only_reparented_children_with_a_matching_command_are_reaped() {
        let owner = 4242;
        let child = ChildRecord {
            label: "api".into(),
            pid: 99,
            command: "/runtime/python -m uvicorn --app-dir /app/api".into(),
        };
        // Still parented by the live owner: not an orphan.
        assert!(!orphan_decision(owner, &child, Some(&child.command), Some(owner)));
        // Reparented to launchd after the owner died: orphan.
        assert!(orphan_decision(owner, &child, Some(&child.command), Some(1)));
        // The pid was reused by an unrelated process: never killed.
        assert!(!orphan_decision(owner, &child, Some("/usr/bin/other"), Some(1)));
        // Already gone: nothing to do.
        assert!(!orphan_decision(owner, &child, None, None));
        // A command line that extends the recorded one (ps shows more args) is
        // still the same child.
        assert!(orphan_decision(
            owner,
            &child,
            Some("/runtime/python -m uvicorn --app-dir /app/api --port 3121"),
            Some(1)
        ));
        // A different command that merely starts with the same binary is not.
        assert!(!orphan_decision(
            owner,
            &child,
            Some("/runtime/python -m http.server"),
            Some(1)
        ));
    }

    #[test]
    fn a_closed_port_reaps_nothing() {
        // Port 1 is not a listener in the test sandbox.
        assert!(port_listener_pid("1").is_none());
        assert!(!reap_orphaned_listener("1", Path::new("/nonexistent"), "api"));
        assert!(!reap_orphaned_web("1", Path::new("/nonexistent")));
    }

    #[test]
    fn archive_fingerprint_is_stable_and_content_sensitive() {
        let dir = std::env::temp_dir().join("clipdesk-fingerprint-test");
        std::fs::create_dir_all(&dir).unwrap();
        let a = dir.join("a.tar.gz");
        let b = dir.join("b.tar.gz");
        std::fs::write(&a, b"same content").unwrap();
        std::fs::write(&b, b"same content").unwrap();
        assert_eq!(archive_fingerprint(&a).unwrap(), archive_fingerprint(&b).unwrap());
        std::fs::write(&b, b"different").unwrap();
        assert_ne!(archive_fingerprint(&a).unwrap(), archive_fingerprint(&b).unwrap());
    }

    #[test]
    fn startup_stages_advance_and_report_the_failing_stage() {
        let startup = Startup::default();
        stage_begin(&startup, "workspace");
        stage_done(&startup, "workspace");
        stage_begin(&startup, "database");
        startup_fail_with(&startup, "boom");
        let status = startup.0.lock().unwrap();
        assert_eq!(status.state, "failed");
        assert_eq!(status.stages[0].state, "done");
        assert_eq!(status.stages[1].state, "failed");
        assert_eq!(status.error.as_deref(), Some("boom"));
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .manage(Capture(Mutex::new(None)))
        .manage(Telemetry(Mutex::new(None)))
        .manage(Stack {
            children: Mutex::new(Vec::new()),
            postgres: Mutex::new(None),
            ports: Mutex::new(None),
        })
        .manage(Startup::default())
        .setup(|app| {
            let data = app
                .path()
                .app_data_dir()
                .unwrap_or_else(|_| dirs_fallback());
            let recordings = data.join("recordings");
            std::fs::create_dir_all(&recordings).map_err(|e| e.to_string())?;
            let recordings = std::fs::canonicalize(&recordings).map_err(|e| e.to_string())?;
            let mut resources = app
                .path()
                .resource_dir()
                .unwrap_or_else(|_| data.join("resources"));
            // Some launch contexts report the app-data directory instead of the
            // bundle's Resources. The bundled layout is the source of truth, so
            // fall back to <exe>/../Resources when the reported path has no
            // bundled app or web runtime.
            let has_bundle = resources.join("app").join("api").is_dir()
                || resources.join("web-standalone").is_dir();
            if !has_bundle {
                if let Ok(exe) = std::env::current_exe() {
                    if let Some(candidate) = exe.parent().and_then(Path::parent).map(|p| p.join("Resources")) {
                        if candidate.join("app").join("api").is_dir()
                            || candidate.join("web-standalone").is_dir()
                        {
                            resources = candidate;
                        }
                    }
                }
            }
            app.manage(Paths {
                data: data.clone(),
                recordings,
                resources,
            });

            // The window opens on a local starting page, then navigates to the
            // app once the local engine is actually serving. Starting the engine
            // on launch is what makes the first run one click instead of a
            // manual "start the stack" step.
            let _window = tauri::WebviewWindowBuilder::new(
                app,
                "app",
                tauri::WebviewUrl::App("starting.html".into()),
            )
            .title("Clipdesk")
            .inner_size(1440.0, 900.0)
            .build()?;

            let handle = app.handle().clone();
            std::thread::spawn(move || {
                let paths: tauri::State<Paths> = handle.state();
                let stack: tauri::State<Stack> = handle.state();
                let startup: tauri::State<Startup> = handle.state();
                start_stack_reset(&startup);
                let target = start_stack_inner(paths.inner(), stack.inner(), startup.inner());
                let url = match target {
                    Ok(url) => Some(url),
                    Err(e) => {
                        // Already-running is not a failure: open the live app.
                        if e == ALREADY_RUNNING {
                            startup
                                .0
                                .lock()
                                .ok()
                                .and_then(|s| s.url.clone())
                        } else {
                            eprintln!("local engine did not start: {e}");
                            startup_fail_with(&startup, &e);
                            None
                        }
                    }
                };
                persist_startup_report(paths.inner(), &startup);
                // On a real failure the starting page stays up and shows the
                // error and the recovery controls; it never lands on a dead URL.
                if let Some(url) = url {
                    navigate_app(&handle, &url);
                }
            });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            app_url,
            recordings_dir,
            start_stack,
            stop_stack,
            startup_status,
            startup_report,
            retry_startup,
            restart_stack,
            capture_start,
            capture_stop,
            capture_pause,
            capture_resume,
            capture_mark,
            capture_state,
            capture_devices,
            capture_sources,
            capture_permissions,
            request_screen_recording,
            cursor_session_start,
            cursor_session_stop,
            read_file_b64
        ])
        .run(tauri::generate_context!())
        .expect("error while running Clipdesk");
}

fn dirs_fallback() -> PathBuf {
    let home = std::env::var("HOME").unwrap_or_else(|_| ".".into());
    PathBuf::from(home).join(".clipdesk")
}
