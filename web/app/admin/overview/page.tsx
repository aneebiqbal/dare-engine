import { Suspense } from "react";
import { AppPage } from "@/components/app-page";
import { CommandCenter } from "@/components/admin/command-center";
import { PageState } from "@/components/ui";
import { requireAdmin } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function Page() {
  const user = await requireAdmin();
  return (
    <AppPage user={user} eyebrow="Admin" title="Command center" header={false}>
      <Suspense fallback={<PageState loading />}>
        <CommandCenter />
      </Suspense>
    </AppPage>
  );
}
