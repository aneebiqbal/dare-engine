import { Suspense } from "react";
import { AppPage } from "@/components/app-page";
import { BrainRoom } from "@/components/admin/brain-room";
import { PageState } from "@/components/ui";
import { requireAdmin } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function Page() {
  const user = await requireAdmin();
  return (
    <AppPage user={user} eyebrow="Admin" title="Brain control room" header={false}>
      <Suspense fallback={<PageState loading />}>
        <BrainRoom />
      </Suspense>
    </AppPage>
  );
}
