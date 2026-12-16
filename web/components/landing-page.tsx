import { LICENSE_NAME } from "@/components/landing/content";
import { MotionRoot } from "@/components/landing/motion";
import { Nav } from "@/components/landing/nav";
import { readRelease, readRepo, primaryDownload, formatSize } from "@/components/landing/release";
import { Footer } from "@/components/landing/sections/footer";
import { Hero } from "@/components/landing/sections/hero";
import { Problem } from "@/components/landing/sections/problem";
import { MeetBrain } from "@/components/landing/sections/brain";
import { Ideas } from "@/components/landing/sections/ideas";
import { Demo } from "@/components/landing/sections/demo";
import { Script } from "@/components/landing/sections/script";
import { LocalFirst } from "@/components/landing/sections/local";
import { OpenSource } from "@/components/landing/sections/open-source";
import { Launch } from "@/components/landing/sections/launch";
import { Faq } from "@/components/landing/sections/faq";
import { Finale } from "@/components/landing/sections/finale";

/* The launch page composition, shared by `/` (signed-out visitors) and
   `/landing`. Eleven scenes; research, persona, Shorts, learning, creator
   gallery and mission were built (see sections/) but are not mounted. */

export async function LandingPage() {
  const release = readRelease();
  const repo = await readRepo();
  const download = primaryDownload(release);
  // A star count is shown only when it is real and worth showing.
  const repoMeta =
    repo.stars !== null && repo.stars >= 25 ? `★ ${repo.stars.toLocaleString("en-US")}` : repo.license ?? LICENSE_NAME;

  return (
    <>
      <a className="cd-skip" href="#cd-main">
        Skip to content
      </a>
      <Nav repoMeta={repoMeta} />
      <main id="cd-main">
        <Hero
          download={
            download
              ? {
                  url: download.href as string,
                  label: `Download for macOS${formatSize(download.size) ? ` · ${formatSize(download.size)}` : ""}`,
                }
              : null
          }
        />
        <Problem />
        <MeetBrain />
        <Ideas />
        <Demo />
        <Script />
        <LocalFirst />
        <OpenSource repo={repo} />
        <Launch release={release} />
        <Faq />
        <Finale />
      </main>
      <Footer />
      <MotionRoot />
    </>
  );
}
