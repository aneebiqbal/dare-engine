import { Suspense } from "react";

import { AppPage } from "@/components/app-page";
import { DirectorHome } from "@/components/director-home";
import { PageState } from "@/components/ui";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

/**
 * The Director is the creator's project destination: which video is next and
 * what to do in it. The operations board that used to sit here moved to the
 * production page's team panel; the per-video workflow is `/director/[ideaId]`.
 */
export default async function DirectorPage() {
  const user = await requireUser();
  return (
    <AppPage
      user={user}
      eyebrow="Director"
      title="Your videos, from plan to publish"
      header={false}
    >
      <Suspense fallback={<PageState loading />}>
        <DirectorHome />
      </Suspense>
    </AppPage>
  );
}
