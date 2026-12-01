"use client";

import { useCallback, useEffect, useState } from "react";
import { api, type Job } from "@/lib/api";
import { Badge, Card, EmptyState, PageState, Table, Td, Tr } from "@/components/ui";
import { Section, StatusBadge, WorkHeader } from "./work";

type Device = {
  id: string;
  name: string;
  fingerprint: string | null;
  capabilities: string[];
  status: string;
  paired_at: string | null;
  last_seen_at: string | null;
  created_at: string;
};

const STATE_LABEL: Record<string, string> = {
  WAITING_FOR_WORKER: "waiting for worker",
  queued: "queued",
  running: "running",
  done: "completed",
  failed: "failed",
  partially_completed: "partially completed",
};

export function LocalWorkers() {
  const [devices, setDevices] = useState<Device[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [d, j] = await Promise.all([
        api.adminWorkerDevices(),
        api.adminJobs("?page_size=100"),
      ]);
      setDevices(d.items);
      // Local jobs are the ones with a capability; research/media jobs are not.
      setJobs((j.items || []).filter((job) => (job as Job & { capability?: string }).capability));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load local workers");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), 15000);
    return () => clearInterval(timer);
  }, [load]);

  const online = devices.filter((d) => d.status === "paired").length;

  return (
    <div className="flex flex-col gap-6">
      <WorkHeader
        eyebrow="System"
        title="Local AI workers"
        status={loading ? "idle" : online ? "done" : "needs"}
        actions={
          <span className="font-mono text-xs text-muted">
            {online} paired · {devices.filter((d) => d.status === "pending").length} awaiting pairing
          </span>
        }
      />
      <PageState loading={loading} error={error} empty={!loading && devices.length === 0}
        emptyTitle="No local devices"
        emptyBody="Pair a local machine to run inference, transcription and media jobs off the cloud.">
        <Section title="Devices" count={devices.length}>
          <Card>
            <Table head={["Name", "Status", "Capabilities", "Last seen", "Fingerprint"]}>
              {devices.map((device) => (
                <Tr key={device.id}>
                  <Td>
                    <span className="font-medium">{device.name}</span>
                    <span className="block text-xs text-muted">
                      {device.status === "pending" ? "awaiting pairing" : `paired ${device.paired_at?.slice(0, 10) ?? ""}`}
                    </span>
                  </Td>
                  <Td>
                    <Badge tone={device.status === "paired" ? "success" : device.status === "revoked" ? "danger" : "muted"}>
                      {device.status}
                    </Badge>
                  </Td>
                  <Td>
                    <div className="flex flex-wrap gap-1">
                      {device.capabilities.map((c) => (
                        <Badge key={c} tone="muted">{c}</Badge>
                      ))}
                    </div>
                  </Td>
                  <Td>{device.last_seen_at?.slice(0, 16).replace("T", " ") ?? "never"}</Td>
                  <Td>
                    <span className="font-mono text-xs">{device.fingerprint ?? "—"}</span>
                  </Td>
                </Tr>
              ))}
            </Table>
          </Card>
        </Section>

        <Section title="Local jobs" count={jobs.length}>
          {jobs.length === 0 ? (
            <Card>
              <EmptyState title="No local jobs yet"
                body="Local jobs appear here as WAITING_FOR_WORKER, then queued, running and completed." />
            </Card>
          ) : (
            <Card>
              <Table head={["Capability", "State", "Stage", "Updated"]}>
                {jobs.map((job) => {
                  const state = (job as Job & { capability?: string }).capability
                    ? (job.state === "queued" ? "WAITING_FOR_WORKER" : job.state)
                    : job.state;
                  return (
                    <Tr key={job.id}>
                      <Td>{(job as Job & { capability?: string }).capability}</Td>
                      <Td>
                        <StatusBadge
                          status={job.state === "failed" ? "failed" : job.state === "done" ? "done" : job.state === "running" ? "running" : "idle"}
                          label={STATE_LABEL[state] ?? state}
                        />
                      </Td>
                      <Td>{job.stage ?? "—"}</Td>
                      <Td>{job.updated_at?.slice(0, 16).replace("T", " ") ?? "—"}</Td>
                    </Tr>
                  );
                })}
              </Table>
            </Card>
          )}
        </Section>
      </PageState>
    </div>
  );
}
