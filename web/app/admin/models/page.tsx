import { Suspense } from "react";
import { AppPage } from "@/components/app-page";
import { ModelsDevices } from "@/components/admin/models-devices";
import { PageState } from "@/components/ui";
import { requireAdmin } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function Page() {
  const user = await requireAdmin();
  return (
    <AppPage user={user} eyebrow="Admin" title="Models & devices" header={false}>
      <Suspense fallback={<PageState loading />}>
        <ModelsDevices />
      </Suspense>
    </AppPage>
  );
}
