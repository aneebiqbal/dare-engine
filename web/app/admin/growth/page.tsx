import { Suspense } from "react";
import { AppPage } from "@/components/app-page";
import { AdminGrowth } from "@/components/admin/growth";
import { PageState } from "@/components/ui";
import { requireAdmin } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function Page() {
  const user = await requireAdmin();
  return (
    <AppPage user={user} eyebrow="Admin" title="Growth" header={false}>
      <Suspense fallback={<PageState loading />}>
        <AdminGrowth />
      </Suspense>
    </AppPage>
  );
}
