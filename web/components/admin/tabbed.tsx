"use client";

import { useCallback, useState, type ReactNode } from "react";
import { Tabs } from "@/components/ui";
import { Embedded } from "@/components/work";

export type TabDef = { id: string; label: string; render: () => ReactNode };

/**
 * A consolidated admin page: several existing workspaces behind one set of
 * tabs. The active tab lives in `?tab=` so deep links and the old routes'
 * redirects land on the right panel. Only the active workspace is mounted, so
 * a hidden tab never polls.
 */
export function TabbedWorkspaces({ tabs, initial, label }: { tabs: TabDef[]; initial?: string; label: string }) {
  const [active, setActive] = useState(tabs.some((t) => t.id === initial) ? (initial as string) : tabs[0].id);
  const change = useCallback((id: string) => {
    setActive(id);
    const url = new URL(window.location.href);
    url.searchParams.set("tab", id);
    window.history.replaceState(null, "", url);
  }, []);
  const current = tabs.find((t) => t.id === active) ?? tabs[0];
  return (
    <div className="flex min-w-0 flex-col gap-8">
      <div aria-label={label} className="-mx-1 max-w-full self-start overflow-x-auto px-1 py-1">
        <Tabs tabs={tabs.map(({ id, label: l }) => ({ id, label: l }))} active={current.id} onChange={change} />
      </div>
      <div role="tabpanel" aria-label={current.label} className="min-w-0 border-t-[1.5px] border-text pt-8">
        <Embedded>{current.render()}</Embedded>
      </div>
    </div>
  );
}
