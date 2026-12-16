import "server-only";
import fs from "node:fs";
import path from "node:path";
import { LINKS } from "./content";

/* Real release facts, read on the server. Nothing is shown that cannot be verified. */

export type Download = {
  id: string;
  title: string;
  requirements: string;
  file: string;
  url: string;
  size: number;
  sha256: string;
  /** Honest signing/notarization state, shown next to the download. */
  signing?: string;
  href: string | null;
};

export type Release = {
  version: string;
  downloads: Download[];
  /** One-line status of the release train itself (e.g. "Developer Preview"). */
  channel?: string;
};

/** The download a visitor should use, or null when nothing is published. */
export function primaryDownload(release: Release): Download | null {
  return release.downloads.find((d) => d.href) ?? null;
}

export function readRelease(): Release {
  try {
    const raw = JSON.parse(fs.readFileSync(path.join(process.cwd(), "releases", "manifest.json"), "utf8"));
    const downloads: Download[] = (raw.downloads ?? []).map((d: Download) => {
      let href: string | null = d.url || null;
      if (!href && d.file) {
        const name = path.basename(d.file);
        href = fs.existsSync(path.join(process.cwd(), "public", "downloads", name)) ? `/downloads/${name}` : null;
      }
      return { ...d, href };
    });
    return { version: raw.version ?? "", downloads, channel: raw.channel ?? "" };
  } catch {
    return { version: "", downloads: [] };
  }
}

export type RepoFacts = { stars: number | null; license: string | null };

/** Public repository facts from GitHub, cached for an hour. Null when unreachable: the page then shows no number. */
export async function readRepo(): Promise<RepoFacts> {
  const m = LINKS.repo.match(/github\.com\/([^/]+\/[^/]+)$/);
  if (!m) return { stars: null, license: null };
  try {
    const res = await fetch(`https://api.github.com/repos/${m[1]}`, {
      headers: { Accept: "application/vnd.github+json" },
      next: { revalidate: 3600 },
      signal: AbortSignal.timeout(4000),
    });
    if (!res.ok) return { stars: null, license: null };
    const d = await res.json();
    return {
      stars: typeof d.stargazers_count === "number" ? d.stargazers_count : null,
      license: d.license?.spdx_id ?? null,
    };
  } catch {
    return { stars: null, license: null };
  }
}

export function formatSize(bytes: number): string {
  if (!bytes) return "";
  const mb = bytes / (1024 * 1024);
  return mb >= 1 ? `${mb.toFixed(0)} MB` : `${Math.round(bytes / 1024)} KB`;
}
