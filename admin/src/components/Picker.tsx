import clsx from "clsx";
import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, Search } from "lucide-react";

export type Opt = { id: string; label: string; hint?: string; group?: string };

/** searchable picker: type to filter, arrows + Enter to choose */
export function Picker({ value, options, onChange, placeholder = "Search", label }:
  { value: string; options: Opt[]; onChange: (id: string) => void; placeholder?: string; label: string }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [hi, setHi] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const cur = options.find((o) => o.id === value);
  const list = useMemo(() => {
    const t = q.trim().toLowerCase();
    return (t ? options.filter((o) => (o.label + " " + (o.hint || "") + " " + (o.group || "")).toLowerCase().includes(t)) : options).slice(0, 200);
  }, [q, options]);
  useEffect(() => setHi(0), [q, open]);
  useEffect(() => {
    const off = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", off);
    return () => document.removeEventListener("mousedown", off);
  }, []);
  const choose = (o?: Opt) => { if (o) { onChange(o.id); setOpen(false); setQ(""); } };
  return (
    <div ref={box} className="relative w-full sm:w-[340px]">
      <button type="button" aria-haspopup="listbox" aria-expanded={open} aria-label={label} onClick={() => setOpen((v) => !v)}
        className="flex h-10 w-full items-center justify-between gap-2 rounded-md border border-grid-strong bg-sheet px-3 text-left text-sm">
        <span className="truncate font-medium">{cur?.label ?? <span className="text-ink-3">{placeholder}</span>}</span>
        <ChevronDown size={16} className="shrink-0 text-ink-3" />
      </button>
      {open && (
        <div className="absolute left-0 top-11 z-30 w-full overflow-hidden rounded-lg border border-grid-strong bg-sheet shadow-[0_16px_40px_-16px_rgba(10,25,60,.5)]">
          <div className="flex items-center gap-2 border-b border-grid px-3">
            <Search size={15} className="text-ink-3" />
            <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder={placeholder}
              onKeyDown={(e) => {
                if (e.key === "ArrowDown") { e.preventDefault(); setHi((h) => Math.min(h + 1, list.length - 1)); }
                if (e.key === "ArrowUp") { e.preventDefault(); setHi((h) => Math.max(h - 1, 0)); }
                if (e.key === "Enter") choose(list[hi]);
                if (e.key === "Escape") setOpen(false);
              }}
              className="h-10 flex-1 bg-transparent text-sm outline-none" />
          </div>
          <ul role="listbox" className="max-h-[340px] overflow-y-auto py-1">
            {list.map((o, i) => (
              <li key={o.id} role="option" aria-selected={o.id === value} onMouseEnter={() => setHi(i)} onClick={() => choose(o)}
                className={clsx("flex cursor-pointer items-baseline justify-between gap-3 px-3 py-2 text-sm",
                  i === hi && "bg-paper", o.id === value && "font-semibold")}>
                <span className="truncate">{o.label}</span>
                {o.hint && <span className="shrink-0 text-xs text-ink-3">{o.hint}</span>}
              </li>
            ))}
            {!list.length && <li className="px-3 py-3 text-sm text-ink-3">Nothing matches “{q}”.</li>}
          </ul>
        </div>
      )}
    </div>
  );
}
