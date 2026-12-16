import { AppPage } from "@/components/app-page";
import { DiscoverFeed } from "@/components/creator/discover-feed";
import { LandingPage } from "@/components/landing-page";
import { api } from "@/lib/api";
import { getMe } from "@/lib/server";
import "./landing/landing.css";

export const dynamic = "force-dynamic";

/**
 * The front door (Mission 027).
 *
 * A signed-out visitor sees the launch page. A signed-in creator lands on
 * Discover: a small editorial feed of today's genuinely different video
 * concepts, not a dashboard of internal stages.
 */
export default async function Home() {
  const user = await getMe();
  if (!user) return <div className="cd"><LandingPage /></div>;

  let channelId = "";
  try {
    const res = await api.channels();
    channelId = res.items[0]?.id ?? "";
  } catch {
    channelId = "";
  }

  return (
    <AppPage user={user} eyebrow="Discover" title="Discover" header={false}>
      <DiscoverFeed channelId={channelId || null} />
    </AppPage>
  );
}