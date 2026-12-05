import { Suspense } from "react";
import { AppPage } from "@/components/app-page";
import { AdminAnalytics } from "@/components/admin/analytics";
import { PageState } from "@/components/ui";
import { requireAdmin } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function Page() {
  const user = await requireAdmin();
  return (
    <AppPage user={user} eyebrow="Admin" title="Analytics" header={false}>
      <Suspense fallback={<PageState loading />}>
        <AdminAnalytics />
      </Suspense>
    </AppPage>
  );
}
