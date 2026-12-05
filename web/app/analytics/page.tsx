import { AppPage } from "@/components/app-page";
import { CreatorAnalytics } from "@/components/creator/analytics";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function AnalyticsPage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Analytics" title="Creator analytics" header={false}>
      <CreatorAnalytics />
    </AppPage>
  );
}
