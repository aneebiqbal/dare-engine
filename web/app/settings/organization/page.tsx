import { AppPage } from "@/components/app-page";
import { OrganizationSettings } from "@/components/organization-settings";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function SettingsOrganizationPage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Settings" title="Organizations">
      <OrganizationSettings />
    </AppPage>
  );
}
