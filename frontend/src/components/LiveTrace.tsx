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

export default function LiveTrace({ items, live = false }: Props) {
  const listRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (live && listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [items, live]);

  return (
    <section className="trace" aria-live="polite" aria-label="Execution trace">
      <div className="trace-head">
        <span>{live ? "Live trace" : "Execution trace"}</span>
        <span>{items.length} step{items.length === 1 ? "" : "s"}</span>
      </div>
      <div className="trace-list" ref={listRef}>
        {items.length === 0 && <span className="muted small">waiting for the first adapter call…</span>}
        {items.map((item) => (
          <div key={item.id} className={`trace-item ${item.status}`}>
            <span className="trace-dot" />
            <span className="trace-title" title={item.title}>{item.title}</span>
            <span className="trace-detail" title={item.detail}>{item.detail}</span>
            <span className="trace-meta">{item.meta ?? (item.status === "running" ? "…" : "")}</span>
          </div>
        ))}
      </div>
    </section>
  );
}
