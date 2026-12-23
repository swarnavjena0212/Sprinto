"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api/endpoints";
import type {
  ApiAssessment,
  ContactsOverview,
  ConversationDetail,
  Conversations,
  DraftQueue,
  MeetingList,
  PipelineRun,
  QualificationQueueItem,
} from "@/lib/api/types";
import { costJobs, type AiCall } from "./costs";

export interface WallData {
  run?: PipelineRun | null;
  companies?: number;
  fit?: QualificationQueueItem[];
  contacts?: ContactsOverview;
  drafts?: DraftQueue;
  conversations?: Conversations;
  meetings?: MeetingList;
  threads: ConversationDetail[];
  /** Why each of the best companies fits, by company. */
  fits: Record<string, ApiAssessment>;
  calls: AiCall[];
  /** All saved AI records have been read, so the total is complete. */
  costReady: boolean;
}

const EMPTY: WallData = { threads: [], fits: {}, calls: [], costReady: false };
const PAUSE_MS = 5_000;
const PAUSE_RUNNING_MS = 2_500;
/** Slow-moving numbers and AI usage are read every third round. */
const SLOW_EVERY = 3;
const AT_ONCE = 3;
const MAX_THREADS = 20;

/**
 * Keeps the wall up to date. The loop only ever reads: it never opens, starts or changes anything.
 * One round starts after the last one ends, and nothing is read while the tab is hidden.
 */
export function useWall() {
  const [data, setData] = useState<WallData>(EMPTY);
  const [online, setOnline] = useState<boolean | null>(null);

  useEffect(() => {
    const stop = new AbortController();
    const { signal } = stop;
    const done = new Map<string, AiCall[]>();
    const threads = new Map<string, ConversationDetail>();
    const fits = new Map<string, ApiAssessment>();
    const merge = (part: Partial<WallData>) => {
      if (!signal.aborted) setData((d) => ({ ...d, ...part }));
    };

    /** Shows each answer as it lands; a failed one keeps the last known value. */
    async function read<K extends keyof WallData>(key: K, request: Promise<WallData[K]>) {
      try {
        const value = await request;
        merge({ [key]: value } as Partial<WallData>);
        return value;
      } catch {
        return undefined;
      }
    }

    async function readThreads(list: Conversations) {
      const changed = list.items
        .slice(0, MAX_THREADS)
        .filter((c) => threads.get(c.id)?.updated_at !== c.updated_at);
      await eachOf(changed, async (c) => {
        threads.set(c.id, await api.conversation(c.id, signal));
      });
      const ids = new Set(list.items.map((c) => c.id));
      merge({ threads: [...threads.values()].filter((t) => ids.has(t.id)) });
    }

    /** Read once per run: a fit does not change after the run. */
    async function readFits(run: PipelineRun) {
      const key = (id: string) => `${run.id}:${id}`;
      const missing = run.top.filter((t) => !fits.has(key(t.company_id)));
      if (missing.length === 0) return;
      await eachOf(missing, async ({ company_id }) => {
        const fit = await api.getAssessment(company_id, signal);
        if (fit) fits.set(key(company_id), fit);
      });
      merge({
        fits: Object.fromEntries([...fits.values()].map((f) => [f.company_id, f])),
      });
    }

    async function eachOf<T>(items: T[], work: (item: T) => Promise<void>) {
      const queue = [...items];
      const worker = async () => {
        for (let next = queue.shift(); next && !signal.aborted; next = queue.shift())
          await work(next).catch(() => undefined); // tried again next round
      };
      await Promise.all(Array.from({ length: AT_ONCE }, worker));
    }

    async function loop() {
      for (let round = 0; !signal.aborted; round++) {
        if (document.hidden) await visible(signal);
        const [run, conversations, meetings, drafts] = await Promise.all([
          read("run", api.latestRun(signal)),
          read("conversations", api.conversations(signal)),
          read("meetings", api.meetings(signal)),
          read("drafts", api.outreachQueue({}, signal)),
        ]);
        if (signal.aborted) return;
        setOnline([run, conversations, meetings, drafts].some((v) => v !== undefined));
        if (conversations) await readThreads(conversations);
        if (run) await readFits(run);

        if (round % SLOW_EVERY === 0) {
          const [, fit, contacts] = await Promise.all([
            read(
              "companies",
              api.listCompanies({ page: 1, pageSize: 1 }, signal).then((p) => p.total),
            ),
            read("fit", api.qualificationOverview(signal)),
            read("contacts", api.contactsOverview(signal)),
          ]);
          const jobs = costJobs(run?.id, fit, contacts, drafts);
          await eachOf(
            jobs.filter((j) => !done.has(j.key)),
            async (job) => {
              const found = await job.load();
              done.set(
                job.key,
                found.filter((c) => c !== null),
              );
              merge({
                calls: [...new Map([...done.values()].flat().map((c) => [c.id, c])).values()],
              });
            },
          );
          if (fit && contacts && drafts) merge({ costReady: jobs.every((j) => done.has(j.key)) });
        }
        await pause(run?.status === "running" ? PAUSE_RUNNING_MS : PAUSE_MS, signal);
      }
    }

    void loop();
    return () => stop.abort();
  }, []);

  /** Right after an email is changed or sent, without waiting for the next round. */
  const refresh = useCallback(async () => {
    const [run, drafts] = await Promise.allSettled([api.latestRun(), api.outreachQueue({})]);
    setData((d) => ({
      ...d,
      run: run.status === "fulfilled" ? run.value : d.run,
      drafts: drafts.status === "fulfilled" ? drafts.value : d.drafts,
    }));
  }, []);

  return { data, online, refresh };
}

const pause = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => (clearTimeout(timer), resolve()), { once: true });
  });

const visible = (signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    const check = () => {
      if (document.hidden && !signal.aborted) return;
      document.removeEventListener("visibilitychange", check);
      resolve();
    };
    document.addEventListener("visibilitychange", check);
    signal.addEventListener("abort", check, { once: true });
  });
