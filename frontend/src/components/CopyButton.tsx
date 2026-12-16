import { Check, Copy } from "lucide-react";
import { useState } from "react";

type Props = {
  value: string;
  label?: string;
  iconOnly?: boolean;
  className?: string;
};

export default function CopyButton({ value, label = "Copy", iconOnly = false, className = "" }: Props) {
  const [copied, setCopied] = useState(false);

  const copy = async (event: React.MouseEvent) => {
    event.stopPropagation();
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1400);
    } catch {
      setCopied(false);
    }
  };

  return (
    <button
      type="button"
      onClick={copy}
      title={copied ? "Copied" : label}
      aria-label={`${copied ? "Copied" : label} ${value}`}
      className={[
        "inline-flex shrink-0 items-center justify-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors",
        copied
          ? "border-az-safe-border bg-az-safe-soft text-az-safe"
          : "border-az-hairline bg-white text-az-muted hover:border-az-hairline-strong hover:text-az-ink",
        iconOnly ? "h-8 w-8 px-0 py-0" : "",
        className,
      ].join(" ")}
    >
      {copied ? <Check size={14} strokeWidth={1.5} /> : <Copy size={14} strokeWidth={1.5} />}
      {!iconOnly && <span>{copied ? "Copied" : label}</span>}
    </button>
  );
}
