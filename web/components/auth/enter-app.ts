/**
 * Enter the signed-in app after an authentication POST.
 *
 * The root layout reads the session once and mounts `AppChrome` from it. A
 * client-side `router.push` does not re-render that layout, so the shell keeps
 * the signed-out user and the sidebar/topbar never appear. A full document load
 * re-renders the layout with the new session.
 */
export function enterApp(path = "/"): void {
  window.location.assign(path);
}
