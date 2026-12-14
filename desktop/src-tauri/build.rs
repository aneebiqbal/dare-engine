fn main() {
    // App commands are ACL-managed: this autogenerates allow-/deny- permissions
    // for each command, which `capabilities/default.json` then grants to the
    // `app` window.
    let attributes = tauri_build::Attributes::new().app_manifest(
        tauri_build::AppManifest::new().commands(&[
            "app_url",
            "recordings_dir",
            "start_stack",
            "stop_stack",
            "capture_start",
            "capture_stop",
            "capture_pause",
            "capture_resume",
            "capture_mark",
            "capture_state",
            "capture_devices",
            "capture_sources",
            "capture_permissions",
            "request_screen_recording",
            "cursor_session_start",
            "cursor_session_stop",
            "read_file_b64",
        ]),
    );
    tauri_build::try_build(attributes).expect("failed to build Tauri");
}
