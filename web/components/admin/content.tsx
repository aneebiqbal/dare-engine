"use client";

import { AdminIdeas } from "@/components/admin";
import { AdminCalendar } from "@/components/calendar";
import { PageHead } from "@/components/dash/kit";
import { AdminLongForm } from "@/components/longform";
import { Projects } from "@/components/projects";
import { Studio } from "@/components/studio";
import { Mark } from "@/components/ui";
import { TabbedWorkspaces } from "./tabbed";

export function AdminContent({ initialTab }: { initialTab?: string; initialChannel?: string }) {
  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index="Command center · Work"
        title={
          <>
            Content and <Mark>production</Mark>
          </>
        }
        lede="Every idea, script and project on the platform, from first concept to a scheduled post. Review ideas, assign them, follow projects through recording and clips."
      />
      <TabbedWorkspaces
        label="Content and production"
        initial={initialTab}
        tabs={[
          { id: "ideas", label: "Ideas", render: () => <AdminIdeas /> },
          { id: "projects", label: "Projects", render: () => <Projects /> },
          { id: "long-form", label: "Long-form", render: () => <AdminLongForm /> },
          { id: "calendar", label: "Calendar", render: () => <AdminCalendar /> },
          { id: "studio", label: "Clip studio", render: () => <Studio /> },
        ]}
      />
    </div>
  );
}
