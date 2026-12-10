"use client";
import { useStore } from "@/lib/store";
import { Icon } from "@/components/ui/Icon";
export function Notices() {
  const { error, notice, dismissNotice } = useStore();
  if (!error && !notice) return null;
  return (
    <div className={`banner${error ? "" : " ok"}`} role="alert" data-testid="banner">
      <span>{error ?? notice}</span><button className="btn small" aria-label="Dismiss" onClick={dismissNotice}><Icon name="x" size={14} /></button>
    </div>
  );
}
