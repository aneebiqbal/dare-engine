import { LICENSE_NAME } from "@/components/landing/content";
import { MotionRoot } from "@/components/landing/motion";
import { Nav } from "@/components/landing/nav";
import { readRelease, readRepo } from "@/components/landing/release";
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

/* The page is deliberately short: eleven scenes. Research, persona, Shorts,
   learning, creator gallery and mission were built (see sections/) but are not
   mounted; their substance lives in the Brain, the demo and the FAQ. */

/* Static with hourly revalidation: the page is cacheable at the edge and the
   only dynamic facts (release manifest, public repo counters) refresh on their own. */
export const revalidate = 3600;

export default async function Landing() {
  const release = readRelease();
  const repo = await readRepo();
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
        <Hero />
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
