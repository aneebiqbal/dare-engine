import { Suspense } from "react";

import { AppPage } from "@/components/app-page";
import { DirectorToday } from "@/components/director";
import { PageState } from "@/components/ui";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function DirectorPage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Director" title="Today" header={false}>
      <Suspense fallback={<PageState loading />}>
        <DirectorToday />
      </Suspense>
    </AppPage>
  );
}
