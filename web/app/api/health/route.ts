import { readFile } from "node:fs/promises";
import path from "node:path";
import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";

// The commit this web release was built from. scripts/deploy-pm2.sh writes
// `.release-commit` into the standalone build it serves; a dev server has none.
async function webRelease(): Promise<string | null> {
  try {
    const text = await readFile(path.join(process.cwd(), ".release-commit"), "utf8");
    return text.trim() || null;
  } catch {
    return null;
  }
}

export async function GET() {
  const api = process.env.API_URL ?? "http://api:8000";
  const release = await webRelease();
  try {
    const [ready, version] = await Promise.all([
      fetch(`${api}/healthz/ready`, { cache: "no-store" }),
      fetch(`${api}/healthz/version`, { cache: "no-store" }).catch(() => null),
    ]);
    const body = await ready.json().catch(() => null);
    const identity = version?.ok ? await version.json().catch(() => null) : null;
    const apiRelease: string | null = identity?.build_label ?? null;
    // Web writes a short hash, the API the full one: same commit = same prefix.
    const inSync = release && apiRelease ? apiRelease.startsWith(release) : null;
    return NextResponse.json(
      {
        web: "ok",
        release,
        api: body ?? "unreachable",
        api_release: apiRelease,
        in_sync: inSync,
        api_source_digest: identity?.source_digest ?? null,
      },
      { status: ready.ok ? 200 : 502 },
    );
  } catch {
    return NextResponse.json({ web: "ok", release, api: "unreachable" }, { status: 502 });
  }
}
