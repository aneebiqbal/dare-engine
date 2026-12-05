import { LandingPage } from "@/components/landing-page";

/* Static with hourly revalidation: the page is cacheable at the edge and the
   only dynamic facts (release manifest, public repo counters) refresh on their own. */
export const revalidate = 3600;

export default function Landing() {
  return <LandingPage />;
}
