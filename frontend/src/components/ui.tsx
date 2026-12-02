import { AlertOctagon, AlertTriangle, Camera, Check, Info, Inbox, KeyRound, Loader2, Wrench, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, uploadFile } from "../lib/api";
import { money } from "../lib/format";
import { LEVELS, useI18n } from "../lib/i18n";
import { useToast } from "../lib/toast";

export function Money({ v, compact, cur = true }: { v: any; compact?: boolean; cur?: boolean }) {
  const { t } = useI18n();
  return (
    <span className="nowrap">
      <span className="num">{money(v, compact)}</span>
      {cur && <span className="cur muted small" style={{ marginInlineStart: 4 }}>{t("aed")}</span>}
    </span>
  );
}

export function Spinner({ size = 22 }: { size?: number }) {
  return <div className="spinner" style={{ width: size, height: size }} />;
}

export function Loading() {
  const { t } = useI18n();
  return <div className="empty"><div className="row" style={{ justifyContent: "center" }}><Spinner /> <span>{t("loading")}</span></div></div>;
}

export function Empty({ title, hint, icon }: { title?: string; hint?: string; icon?: React.ReactNode }) {
  const { t } = useI18n();
  return (
    <div className="empty">
      <div className="ico">{icon || <Inbox size={24} />}</div>
      <div style={{ fontWeight: 600, color: "var(--text-2)" }}>{title || t("nothing_here")}</div>
      {hint && <div className="small" style={{ marginTop: 4 }}>{hint}</div>}
    </div>
  );
}

export function StatusBadge({ s }: { s: string }) {
  const { st } = useI18n();
  const cls: Record<string, string> = {
    paid: "good", completed: "good", approved: "good", submitted_ok: "good", acknowledged: "good", confirmed: "good",
    sent_to_printer: "good", ready: "good", closed: "good",
    cancelled: "critical", refunded: "high", denied: "critical", submitted_shortage: "critical", failed: "critical", unclosed: "critical",
    pending: "high", pending_approval: "high", unconfirmed: "high", submitted_exceptions: "high", submitted_surplus: "medium",
    in_kitchen: "primary", preparing: "primary", new: "accent", consumption: "accent", queued: "operational", draft: "",
    pending_removal: "high", waste: "medium", open: "primary",
  };
  return <span className={`badge ${cls[s] ?? ""}`}>{st(s)}</span>;
}

export const LevelIcon = ({ level, size = 18 }: { level: string; size?: number }) =>
  level === "critical" ? <AlertOctagon size={size} /> : level === "high" ? <AlertTriangle size={size} /> :
  level === "medium" ? <Info size={size} /> : <Wrench size={size} />;

export function LevelBadge({ level }: { level: string }) {
  const { pick } = useI18n();
  return <span className={`badge ${level}`}><LevelIcon level={level} size={13} />{pick(LEVELS[level])}</span>;
}

export function Modal({ title, onClose, children, footer, wide }: { title: React.ReactNode; onClose: () => void; children: React.ReactNode; footer?: React.ReactNode; wide?: boolean }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${wide ? "wide" : ""}`} role="dialog" aria-modal="true">
        <div className="modal-head"><h2>{title}</h2><button className="btn btn-ghost icon-btn" onClick={onClose} aria-label="close"><X size={18} /></button></div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

export function Drawer({ onClose, children }: { onClose: () => void; children: React.ReactNode }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (<><div className="drawer-overlay" onClick={onClose} /><div className="drawer" role="dialog">{children}</div></>);
}

export function Field({ label, hint, children }: { label: React.ReactNode; hint?: React.ReactNode; children: React.ReactNode }) {
  return <div className="field"><label>{label}</label>{children}{hint && <div className="hint">{hint}</div>}</div>;
}

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { id: T; label: React.ReactNode }[] }) {
  return (
    <div className="tabs" role="tablist">
      {items.map((i) => (
        <button key={i.id} role="tab" aria-selected={value === i.id} className={value === i.id ? "active" : ""} onClick={() => onChange(i.id)}>{i.label}</button>
      ))}
    </div>
  );
}

export function errorText(e: any, lang: string): string {
  if (e instanceof ApiError) return (lang === "ar" ? e.detail.ar : e.detail.en) || e.detail.en || e.message;
  return String(e?.message || e);
}

/** Run an async action with a busy flag; show the server's bilingual error as a toast. */
export function useAction() {
  const { lang } = useI18n();
  const { push } = useToast();
  const [busy, setBusy] = useState(false);
  const run = useCallback(async <T,>(fn: () => Promise<T>, ok?: string): Promise<T | undefined> => {
    setBusy(true);
    try {
      const r = await fn();
      if (ok) push({ title: ok, kind: "good" });
      return r;
    } catch (e) {
      push({ title: errorText(e, lang), kind: "error" });
      return undefined;
    } finally {
      setBusy(false);
    }
  }, [lang, push]);
  return { busy, run };
}

/** Load data and reload on demand. */
export function useLoad<T>(fn: () => Promise<T>, deps: any[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const reload = useCallback(async () => {
    try {
      const d = await fnRef.current();
      setData(d);
      setError(null);
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { setLoading(true); reload(); /* eslint-disable-next-line */ }, deps);
  return { data, error, loading, reload, setData };
}

export function ErrorBox({ error }: { error: any }) {
  const { lang } = useI18n();
  if (!error) return null;
  return <div className="banner critical"><AlertTriangle size={18} /><div>{errorText(error, lang)}</div></div>;
}

/** Step-up confirmation (PIN or password) for approvals, grants and withdrawal confirmations. */
export function StepUp({ title, onConfirm, onClose, children, danger, confirmLabel }: {
  title: string; onConfirm: (secret: string, note: string) => Promise<any>; onClose: () => void; children?: React.ReactNode; danger?: boolean; confirmLabel?: string;
}) {
  const { t } = useI18n();
  const [secret, setSecret] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true);
    try { const r = await onConfirm(secret, note); if (r !== undefined) onClose(); } finally { setBusy(false); }
  };
  return (
    <Modal title={title} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t("cancel")}</button>
      <button className={`btn ${danger ? "btn-danger" : "btn-primary"}`} disabled={!secret || busy} onClick={submit}>
        {busy ? <Loader2 size={16} className="spin" /> : <Check size={16} />}{confirmLabel || t("confirm")}
      </button></>}>
      <div className="col">
        {children}
        <Field label={t("note")}><input className="input" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        <Field label={<span className="row"><KeyRound size={14} /> {t("step_up_title")}</span>} hint={t("step_up_hint")}>
          <input className="input input-lg ltr" type="password" inputMode="numeric" autoComplete="current-password" autoFocus value={secret}
            onChange={(e) => setSecret(e.target.value)} onKeyDown={(e) => e.key === "Enter" && secret && submit()} />
        </Field>
      </div>
    </Modal>
  );
}

export function PhotoInput({ value, onChange, storeId, label }: { value?: string | null; onChange: (id: string | null) => void; storeId?: number; label?: string }) {
  const { lang } = useI18n();
  const { push } = useToast();
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<string | null>(null);
  const ref = useRef<HTMLInputElement>(null);
  return (
    <div className="row">
      <input ref={ref} type="file" accept="image/*,application/pdf" capture="environment" hidden onChange={async (e) => {
        const f = e.target.files?.[0];
        if (!f) return;
        setBusy(true);
        try {
          const r = await uploadFile(f, storeId);
          onChange(r.id);
          if (f.type.startsWith("image/")) setPreview(URL.createObjectURL(f));
        } catch (err) { push({ title: errorText(err, lang), kind: "error" }); } finally { setBusy(false); }
      }} />
      <button type="button" className="btn btn-soft" onClick={() => ref.current?.click()} disabled={busy}>
        {busy ? <Spinner size={16} /> : <Camera size={16} />}
        {label || (lang === "ar" ? "صورة الفاتورة" : "Receipt photo")}
      </button>
      {value && (preview ? <img src={preview} className="photo-thumb" alt="" /> : <span className="badge good"><Check size={12} />{lang === "ar" ? "تم الرفع" : "Uploaded"}</span>)}
      {value && <button type="button" className="btn btn-ghost btn-sm" onClick={() => { onChange(null); setPreview(null); }}><X size={14} /></button>}
    </div>
  );
}

/** Horizontal bars: one series, single hue, value at the tip, hover tooltip. */
export function Bars({ rows, format = (v: number) => money(v) }: { rows: { label: string; value: number; hint?: string }[]; format?: (v: number) => string }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(1, ...rows.map((r) => Math.abs(r.value)));
  if (!rows.length) return <Empty />;
  return (
    <div className="bars" role="list">
      {rows.map((r, i) => (
        <div key={r.label + i} className="bar-row" role="listitem" onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}
          aria-label={`${r.label}: ${format(r.value)}`}>
          <div className="lbl ellipsis" title={r.label}>{r.label}</div>
          <div className="bar-track"><div className="bar-fill" style={{ width: `${(Math.abs(r.value) / max) * 100}%` }} /></div>
          <div className="val">{format(r.value)}</div>
          {hover === i && r.hint && <div className="tip">{r.hint}</div>}
        </div>
      ))}
    </div>
  );
}

/** Vertical columns for a time axis (e.g. sales per hour). */
export function Columns({ rows, format = (v: number) => money(v) }: { rows: { label: string; value: number }[]; format?: (v: number) => string }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(1, ...rows.map((r) => r.value));
  if (!rows.length) return <Empty />;
  return (
    <div>
      <div className="cols" style={{ direction: "ltr" }}>
        {rows.map((r, i) => (
          <div key={r.label} className="col-bar" onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} aria-label={`${r.label}: ${format(r.value)}`}>
            {hover === i && <div className="tip" style={{ top: -30, insetInlineStart: "auto" }}>{r.label} · {format(r.value)}</div>}
            <div className="fill" style={{ height: `${(r.value / max) * 100}%` }} />
          </div>
        ))}
      </div>
      <div className="col-axis">{rows.map((r) => <span key={r.label}>{r.label}</span>)}</div>
    </div>
  );
}
