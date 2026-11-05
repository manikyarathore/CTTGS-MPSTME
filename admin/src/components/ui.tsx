import clsx from "clsx";
import { ButtonHTMLAttributes, forwardRef, InputHTMLAttributes, ReactNode, SelectHTMLAttributes, useEffect, useRef } from "react";
import { X } from "lucide-react";

export function Button({ variant = "quiet", size = "md", className, ...p }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "quiet" | "danger" | "ghost"; size?: "sm" | "md" }) {
  return (
    <button
      {...p}
      className={clsx(
        "inline-flex items-center justify-center gap-2 rounded-full font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-45",
        size === "sm" ? "h-8 px-3.5 text-[13px]" : "h-10 px-5 text-sm",
        variant === "primary" && "shine font-semibold",
        variant === "quiet" && "border border-grid-strong bg-sheet text-ink hover:border-ink",
        variant === "danger" && "border border-bad/50 bg-sheet text-bad hover:bg-bad/10",
        variant === "ghost" && "text-ink-2 hover:bg-grid/50 hover:text-ink",
        className,
      )}
    />
  );
}

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input({ className, ...p }, ref) {
  return (
    <input ref={ref} {...p}
      className={clsx("h-10 rounded-xl border border-grid-strong bg-sheet px-3.5 text-sm", !/(^|\s)w-/.test(className || "") && "w-full", " text-ink placeholder:text-ink-3 focus:border-signal focus:outline-none", className)} />
  );
});

export function Select({ className, children, ...p }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select {...p}
      className={clsx("h-10 rounded-xl border border-grid-strong bg-sheet px-3.5 text-sm text-ink focus:border-signal focus:outline-none", className)}>
      {children}
    </select>
  );
}

export function Field({ label, hint, children, className }: { label: string; hint?: string; children: ReactNode; className?: string }) {
  return (
    <label className={clsx("flex flex-col gap-1.5", className)}>
      <span className="text-[13px] font-medium text-ink-2">{label}</span>
      {children}
      {hint && <span className="text-xs text-ink-3">{hint}</span>}
    </label>
  );
}

/** a sheet laid on the drafting table: content groups, not decoration */
export function Sheet({ title, aside, children, className, pad = true }:
  { title?: ReactNode; aside?: ReactNode; children: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={clsx("lit min-w-0 border border-grid bg-sheet", className)}>
      {(title || aside) && (
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-grid px-5 py-4">
          {title && <h2 className="acc-title text-[15px]">{title}</h2>}
          {aside}
        </header>
      )}
      <div className={pad ? "p-5" : ""}>{children}</div>
    </section>
  );
}

export function PageHead({ title, children, lead }: { title: string; lead?: ReactNode; children?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-[70ch]">
        <h1 className="display text-[36px] leading-[1] sm:text-[52px]">{title}<span className="text-signal">.</span></h1>
        {lead && <p className="mt-2 text-[15px] text-ink-2">{lead}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}

export function Dot({ tone }: { tone: "ok" | "bad" | "warn" | "idle" | "live" }) {
  return (
    <span className={clsx("inline-block size-2 shrink-0 rounded-full",
      tone === "ok" && "bg-ok", tone === "bad" && "bg-bad", tone === "warn" && "bg-warn", tone === "idle" && "bg-ink-3",
      tone === "live" && "animate-pulse bg-signal")} />
  );
}

export function Segmented<T extends string>({ value, options, onChange, label }:
  { value: T; options: { value: T; label: string; icon?: ReactNode }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-full border border-grid-strong bg-sheet p-0.5">
      {options.map((o) => (
        <button key={o.value} role="radio" aria-checked={value === o.value} onClick={() => onChange(o.value)}
          className={clsx("flex h-8 items-center gap-1.5 rounded-full px-3.5 text-[13px] font-medium transition-colors",
            value === o.value ? "shine font-semibold" : "text-ink-2 hover:text-ink")}>
          {o.icon}{o.label}
        </button>
      ))}
    </div>
  );
}

export function Drawer({ open, onClose, title, children, width = 440 }:
  { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; width?: number }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} onClose={onClose} onClick={(e) => e.target === ref.current && onClose()}
      style={{ width: `min(${width}px, 100vw)` }}
      className="fixed inset-y-0 right-0 left-auto m-0 h-full max-h-none border-l border-grid-strong bg-sheet p-0 text-ink">
      <div className="flex h-full flex-col">
        <header className="flex items-start justify-between gap-3 border-b border-grid px-5 py-4">
          <div className="wide min-w-0 text-[17px] font-semibold">{title}</div>
          <Button variant="ghost" size="sm" onClick={onClose} aria-label="Close"><X size={16} /></Button>
        </header>
        <div className="flex-1 overflow-y-auto px-5 py-4">{children}</div>
      </div>
    </dialog>
  );
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="graph-fine flex flex-col items-start gap-3 rounded-[18px] border border-dashed border-grid-strong bg-sheet/60 px-6 py-10">
      <h3 className="wide text-lg font-semibold">{title}</h3>
      {children && <div className="max-w-[60ch] text-sm text-ink-2">{children}</div>}
      {action}
    </div>
  );
}

export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-2 text-sm text-ink-3">
      <span className="size-4 animate-spin rounded-full border-2 border-grid-strong border-t-signal" />{label}
    </div>
  );
}

export function Bar({ value, max, over }: { value: number; max: number; over?: boolean }) {
  const pct = Math.min(100, (value / Math.max(max, 1)) * 100);
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-grid">
      <div className={clsx("h-full rounded-full", over ? "bg-bad" : "bg-signal")} style={{ width: `${pct}%` }} />
    </div>
  );
}

export function Table({ children }: { children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-sm [&_td]:border-t [&_td]:border-grid [&_td]:px-4 [&_td]:py-2.5 [&_th]:bg-sheet-2 [&_th]:px-4 [&_th]:py-2.5 [&_th]:text-left [&_th]:font-mono [&_th]:text-[11px] [&_th]:font-semibold [&_th]:uppercase [&_th]:tracking-[0.1em] [&_th]:text-ink-3">
        {children}
      </table>
    </div>
  );
}
