"use client";
import { useEffect, useState } from "react";

/** Numeric input that commits on blur/Enter and rejects out-of-range values with a visible hint. */
export function NumField({ value, onCommit, min, max, step, width, testId, nullable }: {
  value: number | null; onCommit: (v: number | null) => void; min?: number; max?: number; step?: number | "any"; width?: number | string; testId?: string; nullable?: boolean;
}) {
  const [txt, setTxt] = useState(value === null ? "" : String(value));
  const [bad, setBad] = useState(false);
  useEffect(() => { setTxt(value === null ? "" : String(value)); setBad(false); }, [value]);
  const commit = () => {
    if (txt.trim() === "" && nullable) { setBad(false); onCommit(null); return; }
    const v = Number(txt);
    if (!Number.isFinite(v) || (min !== undefined && v < min) || (max !== undefined && v > max)) { setBad(true); return; }
    setBad(false);
    if (v !== value) onCommit(v);
  };
  return (
    <input type="number" data-testid={testId} value={txt} min={min} max={max} step={step ?? "any"} style={{ width, borderColor: bad ? "var(--bad)" : undefined }}
      title={bad ? `Must be between ${min ?? "-∞"} and ${max ?? "∞"}` : undefined}
      onChange={(e) => setTxt(e.target.value)} onBlur={commit} onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
  );
}
