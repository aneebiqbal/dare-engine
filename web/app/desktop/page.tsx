import { AppPage } from "@/components/app-page";
import { DesktopHome } from "@/components/desktop/home";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

/** The desktop home the native window opens. */
export default async function DesktopPage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Desktop" title="Record. Cut. Ship." header={false}>
      <DesktopHome />
    </AppPage>
  );
}
