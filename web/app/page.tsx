import { AppPage } from "@/components/app-page";
import { DiscoverFeed } from "@/components/creator/discover-feed";
import { LandingPage } from "@/components/landing-page";
import { api } from "@/lib/api";
import { getMe } from "@/lib/server";
import { redirect } from "next/navigation";

export const dynamic = "force-dynamic";

/**
 * The front door (Mission 027).
 *
 * A signed-out visitor goes to `/landing`, which owns the marketing surface
 * and its canonical URL, so `/` and `/landing` are never duplicate content.
 * A signed-in creator lands on Discover.
 */
export default async function Home() {
  const user = await getMe();
  if (!user) redirect("/landing");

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