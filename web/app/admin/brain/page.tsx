import { Suspense } from "react";
import { AppPage } from "@/components/app-page";
import { BrainOps } from "@/components/admin/brain-ops";
import { PageState } from "@/components/ui";
import { requireAdmin } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function Page() {
  const user = await requireAdmin();
  return (
    <AppPage user={user} eyebrow="Admin" title="Brain operations" header={false}>
      <Suspense fallback={<PageState loading />}>
        <BrainOps />
      </Suspense>
    </AppPage>
  );
}
