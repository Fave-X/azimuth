import { Search } from "lucide-react";
import CopyButton from "./CopyButton";

type Props = {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  chainHint: string;
  running: boolean;
  compact?: boolean;
};

export default function SearchBar({ value, onChange, onSubmit, chainHint, running, compact = false }: Props) {
  const detected = chainHint !== "AUTO";
  const trimmed = value.trim();

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (trimmed) onSubmit();
      }}
      className={[
        "flex items-center gap-2 rounded-2xl border-2 border-az-hairline bg-white p-2 shadow-sm transition-colors focus-within:border-az-indigo",
        compact ? "flex-wrap sm:flex-nowrap" : "flex-wrap sm:flex-nowrap",
      ].join(" ")}
    >
      <span
        className={[
          "inline-flex h-10 shrink-0 items-center gap-1.5 rounded-xl border px-3 font-mono text-[11px] font-semibold tracking-wide",
          detected
            ? "border-az-indigo/15 bg-az-indigo-soft text-az-indigo-tint"
            : "border-az-hairline bg-az-subtle text-az-muted",
        ].join(" ")}
        title={detected ? `Detected chain: ${chainHint}` : "Paste an address or transaction hash"}
      >
        {chainHint}
      </span>

      <input
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={
          compact
            ? "Address or 64-hex transaction hash"
            : "Paste a wallet address or transaction hash"
        }
        spellCheck={false}
        autoComplete="off"
        aria-label="Address or transaction hash to investigate"
        className="h-10 min-w-0 flex-1 basis-52 bg-transparent px-2 font-mono text-sm text-az-ink placeholder:font-sans placeholder:text-az-muted focus:outline-none"
      />

      <CopyButton
        value={trimmed}
        label="Copy"
        iconOnly={compact}
        className={compact ? "h-10 w-10" : "h-10"}
      />

      <button
        type="submit"
        disabled={running || trimmed.length < 10}
        className={[
          "inline-flex h-10 shrink-0 items-center justify-center gap-1.5 rounded-xl bg-az-indigo px-5 text-sm font-semibold text-white transition-colors hover:bg-az-indigo-hover disabled:opacity-50",
          compact ? "px-4" : "px-5",
        ].join(" ")}
      >
        <Search size={15} strokeWidth={1.5} />
        {running ? "Investigating…" : "Investigate"}
      </button>
    </form>
  );
}
