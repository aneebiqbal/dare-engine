"use client";

import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { usePathname } from "next/navigation";
import {
  assistantChat,
  assistantHistory,
  type AssistantContext,
  type AssistantMessage,
} from "@/lib/assistant-api";
import { errorText } from "@/lib/channel-api";
import { Icon } from "./icons";

const SUGGESTIONS = ["Suggest topics", "Research this topic", "Make it funnier"];

/**
 * Creator-workflow surfaces where a floating launcher competes with the one
 * primary action. On a phone it is hidden (the Brain and the topbar Activity
 * remote remain the way in); on desktop it stays.
 */
const FOCUS_ROUTES = [
  "/",
  "/scripts",
  "/studio",
  "/production",
  "/brain",
  "/ideas",
  "/research",
  "/channels",
  "/director",
];

/**
 * Context for a chat message: where the user is, and the topic/idea the page
 * is about when the URL names one. Read at send time, never assumed.
 */
function currentContext(pathname: string): AssistantContext {
  const context: AssistantContext = { pathname };
  const idea = pathname.match(/\/research\/ideas\/([^/?#]+)/);
  if (idea) context.idea_id = decodeURIComponent(idea[1]);
  const topic = pathname.match(/\/topics\/([^/?#]+)/);
  if (topic) context.topic_id = decodeURIComponent(topic[1]);
  if (typeof window !== "undefined") {
    const query = new URLSearchParams(window.location.search);
    context.topic_id = query.get("topic_id") ?? query.get("topic") ?? context.topic_id;
    context.idea_id = query.get("idea_id") ?? context.idea_id;
  }
  return context;
}

function Bubble({ m }: { m: AssistantMessage }) {
  const user = m.role === "user";
  return (
    <li className={`flex ${user ? "justify-end" : "justify-start"}`}>
      <div
        className={`max-w-[85%] whitespace-pre-wrap rounded-md px-3 py-2 text-sm leading-relaxed ${
          user ? "bg-accent-soft text-text" : "bg-surface-2 text-text"
        }`}
      >
        <span className="sr-only">{user ? "You: " : "Assistant: "}</span>
        {m.text}
      </div>
    </li>
  );
}

/**
 * Fixed bottom-right launcher and its dialog. Self-contained: own state, own
 * fetch, no page context required. Mounted once for the whole app.
 */
export function AssistantDock() {
  const pathname = usePathname();
  const quiet =
    !!pathname && FOCUS_ROUTES.some((r) => pathname === r || pathname.startsWith(`${r}/`));
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<AssistantMessage[]>([]);
  const [historyState, setHistoryState] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const previousFocus = useRef<Element | null>(null);
  const loaded = useRef(false);
  const titleId = useId();
  const panelId = useId();
  const inputId = useId();

  // History reloads every time the panel opens, so a chat started in another
  // tab shows up here.
  useEffect(() => {
    if (!open) {
      loaded.current = false;
      return;
    }
    if (loaded.current) return;
    loaded.current = true;
    setHistoryState("loading");
    assistantHistory()
      .then((items) => {
        setMessages(items);
        setHistoryState("ready");
      })
      .catch((e) => {
        setHistoryState("error");
        setError(errorText(e, "Chat history could not be loaded"));
      });
  }, [open]);

  // Focus into the panel on open, trap Tab, close on Escape, return focus on
  // close. Same pattern as the activity sheet in context-rail.tsx.
  useEffect(() => {
    if (!open) return;
    previousFocus.current = document.activeElement;
    const panel = panelRef.current;
    panel?.querySelector<HTMLTextAreaElement>("textarea")?.focus();
    const selector =
      'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        setOpen(false);
        return;
      }
      if (e.key !== "Tab" || !panel) return;
      const items = Array.from(panel.querySelectorAll<HTMLElement>(selector));
      if (items.length === 0) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      if (previousFocus.current instanceof HTMLElement) previousFocus.current.focus();
    };
  }, [open]);

  // Keep the newest exchange in view.
  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, busy, open]);

  async function send(raw: string) {
    const value = raw.trim();
    if (!value || busy) return;
    setBusy(true);
    setError(null);
    setMessages((prev) => [...prev, { id: null, role: "user", text: value, created_at: null }]);
    setText("");
    try {
      const res = await assistantChat(value, currentContext(pathname));
      const reply = res.reply || "…";
      setMessages((prev) => [
        ...prev,
        {
          id: res.message?.id ?? null,
          role: "assistant",
          text: reply,
          created_at: res.message?.created_at ?? null,
        },
      ]);
      window.dispatchEvent(
        new CustomEvent("clipdesk:assistant", { detail: { text: value, reply } }),
      );
    } catch (e) {
      setError(errorText(e, "The assistant could not reply"));
    } finally {
      setBusy(false);
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void send(text);
  }

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={open ? "Close assistant" : "Open assistant"}
        title="Assistant"
        className={`fixed bottom-4 right-[calc(var(--rail-w,0px)+1rem)] z-50 h-12 w-12 items-center justify-center rounded-full border border-text bg-surface text-text shadow-float transition duration-1 ease-out hover:shadow-[4px_4px_0_0_var(--text)] active:scale-[0.98] ${quiet ? "hidden md:flex" : "flex"}`}
      >
        <Icon name={open ? "close" : "spark"} size={20} />
      </button>

      {open && (
        <div className="fixed inset-0 z-40">
          <div
            className="absolute inset-0 bg-black/50"
            onClick={() => setOpen(false)}
            aria-hidden
          />
          <div
            id={panelId}
            ref={panelRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby={titleId}
            className="absolute bottom-20 left-4 right-4 flex h-[min(34rem,calc(100dvh-7rem))] flex-col overflow-hidden rounded-md bg-surface shadow-float ring-surface sm:left-auto sm:right-4 sm:w-[26rem]"
          >
            <div className="flex items-center gap-2 border-b border-border px-4 py-3">
              <h2 id={titleId} className="text-sm font-semibold">
                Assistant
              </h2>
              <span className="ml-auto truncate text-[11px] text-muted">{pathname}</span>
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close assistant"
                className="rounded-md p-1.5 text-muted transition hover:bg-surface-2 hover:text-text"
              >
                <Icon name="close" size={16} />
              </button>
            </div>

            <div
              ref={scrollRef}
              className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto px-4 py-3"
            >
              {historyState === "loading" ? (
                <p className="text-xs text-muted">Loading your conversation…</p>
              ) : null}
              {historyState === "error" ? (
                <p role="alert" className="text-xs text-danger">
                  {error}
                </p>
              ) : null}
              {messages.length === 0 && historyState !== "loading" ? (
                <p className="text-sm text-muted">
                  Ask for topic ideas, research help, or a funnier angle.
                </p>
              ) : null}
              {messages.map((m, i) => (
                <Bubble key={m.id ?? `m${i}`} m={m} />
              ))}
              {busy ? <p className="text-xs text-muted">Assistant is writing…</p> : null}
            </div>

            {error && historyState !== "error" ? (
              <p role="alert" className="px-4 pb-1 text-xs text-danger">
                {error}
              </p>
            ) : null}

            <div className="border-t border-border px-4 pt-3 pb-4">
              <div className="mb-2 flex flex-wrap gap-1.5" role="group" aria-label="Suggestions">
                {SUGGESTIONS.map((s) => (
                  <button
                    key={s}
                    type="button"
                    disabled={busy}
                    onClick={() => void send(s)}
                    className="rounded-full bg-surface-2 px-3 py-1 text-xs text-muted transition duration-1 ease-out hover:text-text disabled:pointer-events-none disabled:opacity-45"
                  >
                    {s}
                  </button>
                ))}
              </div>
              <form onSubmit={onSubmit} className="flex items-end gap-2">
                <label htmlFor={inputId} className="sr-only">
                  Message the assistant
                </label>
                <textarea
                  id={inputId}
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  placeholder="Ask the assistant…"
                  rows={2}
                  className="min-h-[3rem] flex-1 resize-none rounded bg-surface-2 px-3 py-2 text-sm text-text ring-surface transition duration-1 ease-out placeholder:text-muted focus:bg-surface-3"
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      void send(text);
                    }
                  }}
                />
                <button
                  type="submit"
                  disabled={busy || !text.trim()}
                  aria-label="Send message"
                  className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-hi text-hi-ink transition duration-1 ease-out hover:shadow-[4px_4px_0_0_var(--text)] active:scale-[0.98] disabled:pointer-events-none disabled:opacity-45"
                >
                  <Icon name="arrow" size={16} />
                </button>
              </form>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
