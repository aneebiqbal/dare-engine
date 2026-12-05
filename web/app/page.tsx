import { AppPage } from "@/components/app-page";
import { CreatorToday } from "@/components/creator/today";
import { LandingPage } from "@/components/landing-page";
import { getMe } from "@/lib/server";
import "./landing/landing.css";

export const dynamic = "force-dynamic";

/**
 * The front door. A signed-out visitor sees the launch page; a signed-in
 * creator goes straight to their desk. `/landing` still serves the same page
 * for existing links and the launch kit.
 */
export default async function Home() {
  const user = await getMe();
  // The launch stylesheet is scoped under `.cd`; without the wrapper the
  // signed-out front door renders unstyled and its marquee overflows.
  if (!user) return <div className="cd"><LandingPage /></div>;
  return (
    <AppPage user={user} eyebrow="Clipdesk" title="Today" header={false}>
      <CreatorToday displayName={user.display_name} />
    </AppPage>
  );
}
