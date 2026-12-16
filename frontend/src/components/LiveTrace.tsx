import { useEffect, useRef } from "react";

export type TraceItem = {
  id: number;
  tool: string;
  title: string;
  detail: string;
  status: "running" | "ok" | "error" | "info";
  meta?: string;
};

type Props = {
  items: TraceItem[];
  live?: boolean;
};

const DOT_CLASS: Record<TraceItem["status"], string> = {
  running: "bg-az-indigo animate-pulse",
  ok: "bg-az-safe-bright",
  error: "bg-az-coral-bright",
  info: "bg-az-hairline-strong",
};

export default function LiveTrace({ items, live = false }: Props) {
  const listRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (live && listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [items, live]);

  return (
    <div
      ref={listRef}
      className="max-h-56 overflow-y-auto rounded-lg border border-az-hairline bg-white"
      aria-live="polite"
      aria-label="Execution trace"
    >
      {items.length === 0 && (
        <p className="px-4 py-4 text-sm text-az-muted">Waiting for the first chain call…</p>
      )}
      {items.map((item) => (
        <div
          key={item.id}
          className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1 border-b border-az-hairline/70 px-3.5 py-2.5 text-xs last:border-b-0 sm:flex-nowrap"
        >
          <span className={`mt-1 h-1.5 w-1.5 shrink-0 rounded-full ${DOT_CLASS[item.status]}`} />
          <span className="min-w-0 max-w-full truncate font-medium text-az-ink sm:w-[34%]" title={item.title}>
            {item.title}
          </span>
          <span className="min-w-0 flex-1 truncate font-mono text-[11px] text-az-muted" title={item.detail}>
            {item.detail}
          </span>
          <span className="shrink-0 font-mono text-[11px] text-az-muted tabular-nums">
            {item.meta ?? (item.status === "running" ? "running…" : "")}
          </span>
        </div>
      ))}
    </div>
  );
}
