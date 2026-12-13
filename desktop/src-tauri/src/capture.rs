//! Native capture sources, permission state and pointer telemetry.
//!
//! Screen capture itself is done by FFmpeg (`capture_start`/`capture_stop` in
//! `lib.rs`). This module adds what FFmpeg cannot: the real macOS authorization
//! state, the online displays a creator can pick, and a recording-session-only
//! pointer collector built on a CoreGraphics event tap.
//!
//! The collector never runs outside an explicit session, never reads the
//! keyboard, and writes only normalised coordinates with a recording-relative
//! timestamp. It requires Accessibility authorization; when that is missing the
//! command returns a plain error and no tap is installed.

use std::ffi::c_void;
use std::sync::{Arc, Mutex};
use std::time::Instant;

use serde::Serialize;

// ---------------------------------------------------------------------------
// CoreGraphics / CoreFoundation FFI (only what this module needs)
// ---------------------------------------------------------------------------

#[repr(C)]
#[derive(Clone, Copy)]
struct CGPoint {
    x: f64,
    y: f64,
}

#[repr(C)]
#[derive(Clone, Copy)]
struct CGRect {
    origin: CGPoint,
    size: CGSize,
}

#[repr(C)]
#[derive(Clone, Copy)]
struct CGSize {
    width: f64,
    height: f64,
}

type EventTapCallback = extern "C" fn(*mut c_void, u64, *mut c_void, *mut c_void) -> *mut c_void;

#[link(name = "CoreGraphics", kind = "framework")]
extern "C" {
    fn CGMainDisplayID() -> u32;
    fn CGGetOnlineDisplayList(max: u32, list: *mut u32, count: *mut u32) -> i32;
    fn CGDisplayBounds(display: u32) -> CGRect;
    fn CGDisplayPixelsWide(display: u32) -> usize;
    fn CGDisplayPixelsHigh(display: u32) -> usize;
    fn CGPreflightScreenCaptureAccess() -> bool;
    fn CGRequestScreenCaptureAccess() -> bool;
    fn CGEventGetLocation(event: *mut c_void) -> CGPoint;
    fn CGEventTapCreate(
        tap: i32,
        place: i32,
        options: i32,
        events_of_interest: u64,
        callback: EventTapCallback,
        user_info: *mut c_void,
    ) -> *mut c_void;
    fn CGEventTapEnable(tap: *mut c_void, enable: bool);
}

#[link(name = "CoreFoundation", kind = "framework")]
extern "C" {
    fn CFRunLoopGetCurrent() -> *mut c_void;
    fn CFRunLoopAddSource(rl: *mut c_void, source: *mut c_void, mode: *mut c_void);
    fn CFRunLoopRun();
    static kCFRunLoopCommonModes: *mut c_void;
}

#[link(name = "ApplicationServices", kind = "framework")]
extern "C" {
    fn AXIsProcessTrusted() -> bool;
}

const kCGHIDEventTap: i32 = 0;
const kCGHeadInsertEventTap: i32 = 0;
const kCGEventTapOptionListenOnly: i32 = 1;

const kCGEventLeftMouseDown: u64 = 1;
const kCGEventLeftMouseUp: u64 = 2;
const kCGEventRightMouseDown: u64 = 3;
const kCGEventRightMouseUp: u64 = 4;
const kCGEventMouseMoved: u64 = 5;
const kCGEventLeftMouseDragged: u64 = 6;
const kCGEventRightMouseDragged: u64 = 7;
const kCGEventOtherMouseDown: u64 = 25;
const kCGEventOtherMouseUp: u64 = 26;
const kCGEventOtherMouseDragged: u64 = 27;

fn event_mask() -> u64 {
    (1u64 << kCGEventLeftMouseDown)
        | (1u64 << kCGEventLeftMouseUp)
        | (1u64 << kCGEventRightMouseDown)
        | (1u64 << kCGEventRightMouseUp)
        | (1u64 << kCGEventMouseMoved)
        | (1u64 << kCGEventLeftMouseDragged)
        | (1u64 << kCGEventRightMouseDragged)
        | (1u64 << kCGEventOtherMouseDown)
        | (1u64 << kCGEventOtherMouseUp)
        | (1u64 << kCGEventOtherMouseDragged)
}

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

#[derive(Clone, Serialize)]
pub struct CaptureSource {
    pub id: u32,
    pub x: f64,
    pub y: f64,
    pub width: f64,
    pub height: f64,
    pub pixels_wide: usize,
    pub pixels_high: usize,
    pub scale: f64,
    pub main: bool,
}

#[derive(Clone, Serialize)]
pub struct PermissionState {
    pub screen_recording: bool,
    pub accessibility: bool,
    /// Microphone and camera are reported by the web layer through
    /// `navigator.mediaDevices`; the native side cannot preflight them without
    /// an AVCaptureDevice query, so they are surfaced honestly as `None`.
    pub microphone: Option<bool>,
    pub camera: Option<bool>,
}

#[derive(Clone, Serialize)]
pub struct PointerSample {
    pub t: f64,
    pub x: f64,
    pub y: f64,
    pub v: bool,
}

#[derive(Clone, Serialize)]
pub struct ClickSample {
    pub t: f64,
    pub x: f64,
    pub y: f64,
    pub button: String,
}

#[derive(Clone, Serialize, Default)]
pub struct Telemetry {
    pub source_width: f64,
    pub source_height: f64,
    pub samples: Vec<PointerSample>,
    pub clicks: Vec<ClickSample>,
}

// ---------------------------------------------------------------------------
// Sources and permissions
// ---------------------------------------------------------------------------

/// The online displays a creator can record. Bounds are in points; the scale is
/// pixels per point, so a Retina display reports 2.0.
pub fn sources() -> Vec<CaptureSource> {
    let mut ids = [0u32; 64];
    let mut count: u32 = 0;
    let result = unsafe { CGGetOnlineDisplayList(ids.len() as u32, ids.as_mut_ptr(), &mut count) };
    let main = unsafe { CGMainDisplayID() };
    let mut out = Vec::new();
    if result != 0 {
        return out;
    }
    for &id in ids.iter().take(count as usize) {
        let bounds = unsafe { CGDisplayBounds(id) };
        let pw = unsafe { CGDisplayPixelsWide(id) };
        let ph = unsafe { CGDisplayPixelsHigh(id) };
        let scale = if bounds.size.width > 0.0 {
            pw as f64 / bounds.size.width
        } else {
            1.0
        };
        out.push(CaptureSource {
            id,
            x: bounds.origin.x,
            y: bounds.origin.y,
            width: bounds.size.width,
            height: bounds.size.height,
            pixels_wide: pw,
            pixels_high: ph,
            scale,
            main: id == main,
        });
    }
    out
}

pub fn permissions() -> PermissionState {
    PermissionState {
        screen_recording: unsafe { CGPreflightScreenCaptureAccess() },
        accessibility: unsafe { AXIsProcessTrusted() },
        microphone: None,
        camera: None,
    }
}

pub fn request_screen_recording() -> bool {
    unsafe { CGRequestScreenCaptureAccess() }
}

// ---------------------------------------------------------------------------
// Pointer telemetry collector
// ---------------------------------------------------------------------------

struct Collector {
    started: Instant,
    telemetry: Telemetry,
    /// The main display bounds in points, used to normalise the global location.
    bounds: CGRect,
}

impl Collector {
    fn new() -> Self {
        let bounds = unsafe { CGDisplayBounds(CGMainDisplayID()) };
        Collector {
            started: Instant::now(),
            telemetry: Telemetry {
                source_width: bounds.size.width,
                source_height: bounds.size.height,
                samples: Vec::new(),
                clicks: Vec::new(),
            },
            bounds,
        }
    }

    fn record(&mut self, kind: u64, event: *mut c_void) {
        let t = self.started.elapsed().as_secs_f64();
        let location = unsafe { CGEventGetLocation(event) };
        // The global origin is the top-left of the main display; a second
        // display can have a negative origin, so subtract the main origin.
        let x = (location.x - self.bounds.origin.x) / self.bounds.size.width;
        let y = (location.y - self.bounds.origin.y) / self.bounds.size.height;
        let x = x.clamp(0.0, 1.0);
        let y = y.clamp(0.0, 1.0);
        let is_click = matches!(
            kind,
            kCGEventLeftMouseDown | kCGEventRightMouseDown | kCGEventOtherMouseDown
        );
        if is_click {
            let button = match kind {
                kCGEventRightMouseDown => "right",
                kCGEventOtherMouseDown => "other",
                _ => "left",
            };
            self.telemetry.clicks.push(ClickSample {
                t: round4(t),
                x: round4(x),
                y: round4(y),
                button: button.to_string(),
            });
        }
        // Drags and moves share the same position stream.
        self.telemetry.samples.push(PointerSample {
            t: round4(t),
            x: round4(x),
            y: round4(y),
            v: true,
        });
    }
}

fn round4(value: f64) -> f64 {
    (value * 10000.0).round() / 10000.0
}

extern "C" fn tap_callback(
    _proxy: *mut c_void,
    kind: u64,
    event: *mut c_void,
    user_info: *mut c_void,
) -> *mut c_void {
    let collector = unsafe { &mut *(user_info as *mut Collector) };
    collector.record(kind, event);
    // Listen-only: always return the event so the creator's session is unaffected.
    event
}

pub struct TelemetrySession {
    pub handle: Arc<Mutex<Collector>>,
    pub thread: Option<std::thread::JoinHandle<()>>,
    pub tap: *mut c_void,
    user_info: *mut c_void,
}

// The tap is a CoreFoundation object toggled only through thread-safe C calls;
// the collector behind the pointer is a Mutex.
unsafe impl Send for TelemetrySession {}

impl Drop for TelemetrySession {
    fn drop(&mut self) {
        unsafe { CGEventTapEnable(self.tap, false) };
    }
}

/// Start a recording-session-only pointer collector. Returns an error when
/// Accessibility is not granted — no tap is installed and nothing is recorded.
pub fn start_telemetry() -> Result<TelemetrySession, String> {
    if !unsafe { AXIsProcessTrusted() } {
        return Err("Accessibility is not granted to this app. Enable it in \
                    System Settings → Privacy & Security → Accessibility."
            .into());
    }
    let collector = Arc::new(Mutex::new(Collector::new()));
    let user_info = Arc::into_raw(collector.clone()) as *mut c_void;
    let tap = unsafe {
        CGEventTapCreate(
            kCGHIDEventTap,
            kCGHeadInsertEventTap,
            kCGEventTapOptionListenOnly,
            event_mask(),
            tap_callback,
            user_info,
        )
    };
    if tap.is_null() {
        // Release the Arc we leaked into the raw pointer.
        drop(unsafe { Arc::from_raw(user_info as *mut Mutex<Collector>) });
        return Err("could not create the pointer event tap".into());
    }
    unsafe { CGEventTapEnable(tap, true) };
    let handle = Arc::clone(&collector);
    let tap_addr = tap as usize;
    let thread = std::thread::spawn(move || unsafe {
        let tap = tap_addr as *mut c_void;
        let run_loop = CFRunLoopGetCurrent();
        CFRunLoopAddSource(run_loop, tap, kCFRunLoopCommonModes);
        CFRunLoopRun();
    });
    Ok(TelemetrySession {
        handle,
        thread: Some(thread),
        tap,
        user_info,
    })
}

impl TelemetrySession {
    /// Stop collecting and return the sidecar. The run loop thread is left to be
    /// cleaned up when the process exits; the tap is disabled by `Drop`.
    pub fn finish(&mut self) -> Telemetry {
        unsafe { CGEventTapEnable(self.tap, false) };
        // Reclaim the Arc handed to the event tap.
        drop(unsafe { Arc::from_raw(self.user_info as *mut Mutex<Collector>) });
        let collector = self.handle.lock().map(|c| c.telemetry.clone()).unwrap_or_default();
        collector
    }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn online_displays_have_positive_bounds() {
        let list = sources();
        assert!(!list.is_empty());
        let main = list.iter().find(|s| s.main).expect("a main display");
        assert!(main.width > 0.0 && main.height > 0.0);
        assert!(main.scale >= 1.0);
    }

    #[test]
    fn permission_state_is_reported_honestly() {
        let state = permissions();
        // The values depend on TCC; the contract is that they are real.
        assert_eq!(state.microphone, None);
        assert_eq!(state.camera, None);
    }

    #[test]
    fn telemetry_requires_accessibility() {
        // In a CI/test process without Accessibility this must refuse, not crash.
        if !unsafe { AXIsProcessTrusted() } {
            assert!(start_telemetry().is_err());
        }
    }
}
