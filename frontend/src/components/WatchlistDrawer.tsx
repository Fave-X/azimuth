import {
  AlertTriangle,
  ArrowUpRight,
  Bell,
  BellRing,
  Check,
  Clock,
  ExternalLink,
  Loader2,
  Plus,
  RefreshCw,
  Trash2,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { WatchAlert, WatchedWallet } from "../api/types";
import {
  chainDisplay,
  detectChain,
  fmtDateTimeParts,
  fmtUsd,
  shortAddr,
} from "../lib/format";

export type AddWatchInput = {
  address: string;
  label: string;
  webhook_url: string;
};

type Props = {
  open: boolean;
  onClose: () => void;
  staticMode: boolean;
  watches: WatchedWallet[];
  alerts: WatchAlert[];
  unreadCount: number;
  error: string | null;
  notice: string | null;
  autoCheck: boolean;
  checking: boolean;
  notificationPermission: NotificationPermission | "unsupported";
  onAdd: (input: AddWatchInput) => Promise<boolean>;
  onRemove: (watchId: string) => Promise<void>;
  onCheck: (watchId?: string) => Promise<void>;
  onTestPing: (watchId: string) => Promise<void>;
  onMarkRead: () => Promise<void>;
  onInvestigate: (address: string) => void;
  onToggleAutoCheck: (value: boolean) => void;
  onEnableNotifications: () => Promise<void>;
};

function directionTone(direction: string | null): string {
  if (direction === "in") return "border-az-safe-border bg-az-safe-soft text-az-safe";
  if (direction === "out") return "border-az-coral-border bg-az-coral-soft text-az-coral";
  if (direction === "test") return "border-az-indigo/20 bg-az-indigo-soft text-az-indigo-tint";
  return "border-az-hairline bg-white text-az-muted";
}

function directionLabel(direction: string | null): string {
  if (direction === "in") return "IN";
  if (direction === "out") return "OUT";
  if (direction === "test") return "TEST";
  return "SELF";
}

export default function WatchlistDrawer({
  open,
  onClose,
  staticMode,
  watches,
  alerts,
  unreadCount,
  error,
  notice,
  autoCheck,
  checking,
  notificationPermission,
  onAdd,
  onRemove,
  onCheck,
  onTestPing,
  onMarkRead,
  onInvestigate,
  onToggleAutoCheck,
  onEnableNotifications,
}: Props) {
  const [address, setAddress] = useState("");
  const [label, setLabel] = useState("");
  const [webhookUrl, setWebhookUrl] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [localError, setLocalError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  useEffect(() => {
    if (open) setLocalError(null);
  }, [open]);

  const sortedAlerts = useMemo(() => {
    return [...alerts].sort((a, b) => {
      const aTime = new Date(a.timestamp || a.created_at).getTime();
      const bTime = new Date(b.timestamp || b.created_at).getTime();
      return (Number.isNaN(bTime) ? 0 : bTime) - (Number.isNaN(aTime) ? 0 : aTime);
    });
  }, [alerts]);

  const watchById = useMemo(() => {
    const map = new Map<string, WatchedWallet>();
    for (const watch of watches) map.set(watch.id, watch);
    return map;
  }, [watches]);

  if (!open) return null;

  const chainHint = detectChain(address);
  const notificationLabel =
    notificationPermission === "granted"
      ? "Browser alerts enabled"
      : notificationPermission === "denied"
        ? "Browser alerts blocked"
        : notificationPermission === "unsupported"
          ? "Browser alerts unavailable"
          : "Enable browser alerts";

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    const trimmed = address.trim();
    if (!trimmed || submitting) return;
    setSubmitting(true);
    setLocalError(null);
    try {
      const ok = await onAdd({
        address: trimmed,
        label: label.trim(),
        webhook_url: webhookUrl.trim(),
      });
      if (ok) {
        setAddress("");
        setLabel("");
        setWebhookUrl("");
      }
    } finally {
      setSubmitting(false);
    }
  };

  const runWatchAction = async (key: string, action: () => Promise<void>) => {
    if (busyKey) return;
    setBusyKey(key);
    setLocalError(null);
    try {
      await action();
    } finally {
      setBusyKey(null);
    }
  };

  const shownError = localError || error;

  return (
    <>
      <div
        className="fixed inset-0 z-50 bg-az-ink/25 backdrop-blur-[2px]"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside
        className="fixed inset-y-0 right-0 z-50 flex w-full max-w-lg flex-col border-l border-az-hairline bg-white shadow-2xl"
        role="dialog"
        aria-modal="true"
        aria-label="Wallet watchlist"
      >
        <header className="flex items-center justify-between gap-3 border-b border-az-hairline px-5 py-4">
          <div className="flex min-w-0 items-center gap-2.5">
            <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-az-indigo/15 bg-az-indigo-soft text-az-indigo">
              <Bell size={16} strokeWidth={1.5} />
            </span>
            <div className="min-w-0">
              <h3 className="flex items-center gap-2 truncate text-sm font-semibold text-az-ink">
                Watchlist
                {unreadCount > 0 && (
                  <span className="inline-flex min-w-[18px] items-center justify-center rounded-full border border-az-coral-border bg-az-coral-soft px-1.5 py-0.5 text-[10px] font-semibold leading-none text-az-coral tabular-nums">
                    {unreadCount > 99 ? "99+" : unreadCount}
                  </span>
                )}
              </h3>
              <p className="truncate text-[11px] text-az-muted">
                Live pings for new wallet transfers
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close watchlist"
            className="inline-flex items-center gap-1.5 rounded-lg border border-az-hairline bg-white px-2.5 py-1.5 text-xs font-medium text-az-muted transition-colors hover:border-az-hairline-strong hover:text-az-ink"
          >
            <X size={14} strokeWidth={1.5} />
            Esc
          </button>
        </header>

        <div className="flex-1 overflow-y-auto px-5 py-5">
          {staticMode ? (
            <div className="space-y-4">
              <div className="rounded-xl border border-az-hairline bg-az-subtle p-4">
                <div className="flex items-start gap-3">
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl border border-az-indigo/15 bg-white text-az-indigo">
                    <Bell size={17} strokeWidth={1.5} />
                  </span>
                  <div>
                    <h4 className="text-sm font-semibold text-az-ink">
                      Live wallet alerts need the live backend
                    </h4>
                    <p className="mt-1 text-sm leading-relaxed text-az-body">
                      The static GitHub Pages demo serves 7 recorded replay bundles. Wallet
                      watching, polling, browser notifications, and webhook pings run on the live
                      Render app.
                    </p>
                    <a
                      href="https://azimuth-a3h5.onrender.com/"
                      target="_blank"
                      rel="noreferrer"
                      className="mt-3 inline-flex items-center gap-1.5 rounded-xl bg-az-indigo px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-az-indigo-hover"
                    >
                      Open live app
                      <ExternalLink size={13} strokeWidth={1.5} />
                    </a>
                  </div>
                </div>
              </div>
              <p className="text-xs leading-relaxed text-az-muted">
                Live app: https://azimuth-a3h5.onrender.com/
              </p>
            </div>
          ) : (
            <div className="space-y-5">
              {shownError && (
                <div className="flex items-start gap-2.5 rounded-xl border border-az-coral-border bg-az-coral-soft p-3.5 text-sm text-az-coral">
                  <AlertTriangle size={16} strokeWidth={1.5} className="mt-0.5 shrink-0" />
                  <p className="text-xs leading-relaxed">{shownError}</p>
                </div>
              )}
              {notice && !shownError && (
                <div className="flex items-start gap-2.5 rounded-xl border border-az-safe-border bg-az-safe-soft p-3 text-xs text-az-safe">
                  <Check size={15} strokeWidth={1.5} className="mt-0.5 shrink-0" />
                  <p className="leading-relaxed">{notice}</p>
                </div>
              )}

              <section aria-label="Add wallet to watchlist">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <h4 className="inline-flex items-center gap-1.5 text-sm font-semibold text-az-ink">
                    <Plus size={15} strokeWidth={1.5} className="text-az-indigo" />
                    Add wallet
                  </h4>
                  <span className="rounded-md border border-az-hairline bg-az-subtle px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wide text-az-body">
                    {chainHint === "AUTO" ? "Auto-detect" : chainHint}
                  </span>
                </div>
                <form
                  onSubmit={submit}
                  className="space-y-2.5 rounded-xl border border-az-hairline bg-az-subtle p-3.5"
                >
                  <input
                    value={address}
                    onChange={(event) => setAddress(event.target.value)}
                    placeholder="Wallet address"
                    aria-label="Wallet address to watch"
                    className="h-10 w-full rounded-xl border border-az-hairline-strong bg-white px-3 font-mono text-xs text-az-ink placeholder:font-sans placeholder:text-az-muted focus:border-az-indigo focus:outline-none focus:ring-2 focus:ring-az-indigo/20"
                  />
                  <div className="grid gap-2.5 sm:grid-cols-2">
                    <input
                      value={label}
                      onChange={(event) => setLabel(event.target.value)}
                      placeholder='Label (e.g. "My Solana Wallet")'
                      aria-label="Optional wallet label"
                      className="h-10 w-full rounded-xl border border-az-hairline-strong bg-white px-3 text-xs text-az-ink placeholder:text-az-muted focus:border-az-indigo focus:outline-none focus:ring-2 focus:ring-az-indigo/20"
                    />
                    <input
                      value={webhookUrl}
                      onChange={(event) => setWebhookUrl(event.target.value)}
                      placeholder="https://discord.com/api/webhooks/..."
                      aria-label="Optional Discord webhook URL"
                      className="h-10 w-full rounded-xl border border-az-hairline-strong bg-white px-3 font-mono text-[11px] text-az-ink placeholder:font-sans placeholder:text-az-muted focus:border-az-indigo focus:outline-none focus:ring-2 focus:ring-az-indigo/20"
                    />
                  </div>
                  <p className="text-[11px] leading-relaxed text-az-muted">
                    Optional Discord webhook. HTTPS only; localhost and private targets are
                    rejected.
                  </p>
                  <button
                    type="submit"
                    disabled={submitting || !address.trim()}
                    className="inline-flex h-10 w-full items-center justify-center gap-1.5 rounded-xl bg-az-indigo px-4 text-xs font-semibold text-white transition-colors hover:bg-az-indigo-hover disabled:opacity-50"
                  >
                    {submitting ? (
                      <Loader2 size={14} strokeWidth={1.5} className="animate-spin" />
                    ) : (
                      <Bell size={14} strokeWidth={1.5} />
                    )}
                    {submitting ? "Watching..." : "Watch wallet"}
                  </button>
                </form>
              </section>

              <section aria-label="Live watch controls">
                <div className="flex flex-wrap items-center gap-2 rounded-xl border border-az-hairline bg-white p-3">
                  <button
                    type="button"
                    onClick={() => void onEnableNotifications()}
                    disabled={
                      notificationPermission === "granted" ||
                      notificationPermission === "unsupported"
                    }
                    className={[
                      "inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition-colors disabled:cursor-default",
                      notificationPermission === "granted"
                        ? "border-az-safe-border bg-az-safe-soft text-az-safe"
                        : "border-az-indigo/15 bg-az-indigo-soft text-az-indigo-tint hover:border-az-indigo/40",
                    ].join(" ")}
                  >
                    {notificationPermission === "granted" ? (
                      <Check size={13} strokeWidth={1.5} />
                    ) : (
                      <BellRing size={13} strokeWidth={1.5} />
                    )}
                    {notificationLabel}
                  </button>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={autoCheck}
                    onClick={() => onToggleAutoCheck(!autoCheck)}
                    className={[
                      "inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition-colors",
                      autoCheck
                        ? "border-az-safe-border bg-az-safe-soft text-az-safe"
                        : "border-az-hairline bg-white text-az-body hover:border-az-hairline-strong",
                    ].join(" ")}
                  >
                    <span
                      className={`h-2 w-2 rounded-full ${autoCheck ? "bg-az-safe-bright" : "bg-az-hairline-strong"}`}
                    />
                    Auto-check 60s
                  </button>
                  <button
                    type="button"
                    onClick={() => void onCheck()}
                    disabled={checking}
                    className="ml-auto inline-flex items-center gap-1.5 rounded-lg border border-az-hairline bg-white px-2.5 py-1.5 text-xs font-semibold text-az-body transition-colors hover:border-az-hairline-strong hover:text-az-ink disabled:opacity-50"
                  >
                    <RefreshCw
                      size={13}
                      strokeWidth={1.5}
                      className={checking ? "animate-spin" : ""}
                    />
                    {checking ? "Checking..." : "Check now"}
                  </button>
                </div>
              </section>

              <section aria-label="Watched wallets">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <h4 className="text-sm font-semibold text-az-ink">Watched wallets</h4>
                  <span className="font-mono text-[11px] text-az-muted tabular-nums">
                    {watches.length}
                  </span>
                </div>
                {watches.length === 0 ? (
                  <p className="rounded-xl border border-az-hairline bg-az-subtle px-3.5 py-3 text-xs text-az-muted">
                    No wallets watched yet. Add one above or click Watch on any wallet report.
                  </p>
                ) : (
                  <div className="space-y-2.5">
                    {watches.map((watch) => {
                      const checked = fmtDateTimeParts(watch.last_checked_at);
                      const name = watch.label || "Unlabelled wallet";
                      const pingKey = `ping-${watch.id}`;
                      const checkKey = `check-${watch.id}`;
                      const removeKey = `remove-${watch.id}`;
                      return (
                        <article
                          key={watch.id}
                          className="rounded-xl border border-az-hairline bg-white p-3.5"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="min-w-0">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="truncate text-sm font-semibold text-az-ink">
                                  {name}
                                </span>
                                <span className="rounded-md border border-az-hairline bg-az-subtle px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wide text-az-body">
                                  {watch.chain}
                                </span>
                                {watch.webhook_url && (
                                  <span className="rounded-md border border-az-indigo/15 bg-az-indigo-soft px-1.5 py-0.5 text-[10px] font-semibold text-az-indigo-tint">
                                    webhook
                                  </span>
                                )}
                              </div>
                              <p
                                className="mt-1 font-mono text-xs text-az-body"
                                title={watch.address}
                              >
                                {shortAddr(watch.address, 10, 8)}
                              </p>
                              <p className="mt-1 inline-flex items-center gap-1 text-[11px] text-az-muted">
                                <Clock size={11} strokeWidth={1.5} />
                                {watch.last_checked_at
                                  ? `Checked ${checked.date} ${checked.time}`
                                  : "Not checked yet"}
                              </p>
                            </div>
                            <button
                              type="button"
                              onClick={() =>
                                void runWatchAction(removeKey, () => onRemove(watch.id))
                              }
                              disabled={busyKey === removeKey}
                              aria-label={`Remove ${name}`}
                              title="Remove wallet"
                              className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-az-hairline bg-white text-az-muted transition-colors hover:border-az-coral-border hover:bg-az-coral-soft hover:text-az-coral disabled:opacity-50"
                            >
                              {busyKey === removeKey ? (
                                <Loader2 size={14} strokeWidth={1.5} className="animate-spin" />
                              ) : (
                                <Trash2 size={14} strokeWidth={1.5} />
                              )}
                            </button>
                          </div>
                          <div className="mt-3 flex flex-wrap gap-2">
                            <button
                              type="button"
                              onClick={() =>
                                void runWatchAction(pingKey, () => onTestPing(watch.id))
                              }
                              disabled={busyKey === pingKey}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-az-indigo/15 bg-az-indigo-soft px-2.5 py-1.5 text-xs font-semibold text-az-indigo-tint transition-colors hover:border-az-indigo/40 disabled:opacity-50"
                            >
                              {busyKey === pingKey ? (
                                <Loader2 size={13} strokeWidth={1.5} className="animate-spin" />
                              ) : (
                                <BellRing size={13} strokeWidth={1.5} />
                              )}
                              Test ping
                            </button>
                            <button
                              type="button"
                              onClick={() =>
                                void runWatchAction(checkKey, () => onCheck(watch.id))
                              }
                              disabled={busyKey === checkKey}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-az-hairline bg-white px-2.5 py-1.5 text-xs font-semibold text-az-body transition-colors hover:border-az-hairline-strong hover:text-az-ink disabled:opacity-50"
                            >
                              <RefreshCw
                                size={13}
                                strokeWidth={1.5}
                                className={busyKey === checkKey ? "animate-spin" : ""}
                              />
                              Check
                            </button>
                            <button
                              type="button"
                              onClick={() => onInvestigate(watch.address)}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-az-hairline bg-white px-2.5 py-1.5 text-xs font-semibold text-az-body transition-colors hover:border-az-indigo/30 hover:bg-az-indigo-soft hover:text-az-indigo-tint"
                            >
                              Investigate
                              <ArrowUpRight size={13} strokeWidth={1.5} />
                            </button>
                          </div>
                        </article>
                      );
                    })}
                  </div>
                )}
              </section>

              <section aria-label="Recent watch alerts">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <h4 className="text-sm font-semibold text-az-ink">Recent alerts</h4>
                  {unreadCount > 0 && (
                    <button
                      type="button"
                      onClick={() => void onMarkRead()}
                      className="text-[11px] font-semibold text-az-indigo-tint underline-offset-2 hover:underline"
                    >
                      Mark all read ({unreadCount})
                    </button>
                  )}
                </div>
                {sortedAlerts.length === 0 ? (
                  <p className="rounded-xl border border-az-hairline bg-az-subtle px-3.5 py-3 text-xs text-az-muted">
                    No alerts yet. New transfers and test pings appear here.
                  </p>
                ) : (
                  <div className="space-y-2.5">
                    {sortedAlerts.map((alert) => {
                      const when = fmtDateTimeParts(alert.timestamp || alert.created_at);
                      const isTest = alert.direction === "test";
                      const watch = watchById.get(alert.watch_id);
                      const usdNumber =
                        alert.usd_value !== null && alert.usd_value !== ""
                          ? Number(alert.usd_value)
                          : null;
                      const amountText = isTest
                        ? "[TEST ALERT]"
                        : [alert.amount, alert.symbol].filter(Boolean).join(" ");
                      return (
                        <article
                          key={alert.id}
                          className={[
                            "rounded-xl border p-3.5",
                            isTest
                              ? "border-az-indigo/20 bg-az-indigo-soft/50"
                              : "border-az-hairline bg-az-subtle",
                          ].join(" ")}
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-2">
                              <span
                                className={`rounded-md border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${directionTone(alert.direction)}`}
                              >
                                {directionLabel(alert.direction)}
                              </span>
                              <span className="font-mono text-xs font-semibold text-az-ink tabular-nums">
                                {amountText}
                              </span>
                              {!isTest &&
                                usdNumber !== null &&
                                Number.isFinite(usdNumber) && (
                                  <span className="font-mono text-[11px] text-az-muted tabular-nums">
                                    {fmtUsd(usdNumber)}
                                  </span>
                                )}
                            </div>
                            <span className="font-mono text-[10px] text-az-muted tabular-nums">
                              {when.date} · {when.time}
                            </span>
                          </div>
                          <p className="mt-2 text-xs leading-relaxed text-az-body">
                            {watch?.label && (
                              <span className="font-semibold text-az-ink">
                                {watch.label} ·{" "}
                              </span>
                            )}
                            {chainDisplay(alert.chain)} · counterparty{" "}
                            <span
                              className="font-mono text-az-ink"
                              title={alert.counterparty ?? ""}
                            >
                              {shortAddr(alert.counterparty || "", 8, 6) || "unknown"}
                            </span>
                          </p>
                          <div className="mt-3 flex flex-wrap items-center gap-2">
                            {alert.explorer_url && (
                              <a
                                href={alert.explorer_url}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 rounded-lg border border-az-hairline bg-white px-2.5 py-1.5 text-[11px] font-semibold text-az-body transition-colors hover:border-az-hairline-strong hover:text-az-ink"
                              >
                                Explorer
                                <ExternalLink size={12} strokeWidth={1.5} />
                              </a>
                            )}
                            <button
                              type="button"
                              onClick={() => onInvestigate(alert.address)}
                              className="inline-flex items-center gap-1 rounded-lg border border-az-indigo/15 bg-white px-2.5 py-1.5 text-[11px] font-semibold text-az-indigo-tint transition-colors hover:border-az-indigo/40 hover:bg-az-indigo-soft"
                            >
                              Investigate
                              <ArrowUpRight size={12} strokeWidth={1.5} />
                            </button>
                          </div>
                        </article>
                      );
                    })}
                  </div>
                )}
              </section>
            </div>
          )}
        </div>

        {!staticMode && (
          <footer className="border-t border-az-hairline px-5 py-3 text-[11px] leading-relaxed text-az-muted">
            Browser alerts poll every 60s while this tab is open. For 24/7 Discord pings on Render
            free tier, ping POST /api/watch/check from a free cron every 5 minutes.
          </footer>
        )}
      </aside>
    </>
  );
}
