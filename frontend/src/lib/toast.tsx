import { AlertTriangle, Bell, CheckCircle2, ShoppingBag, XCircle } from "lucide-react";
import { createContext, useCallback, useContext, useState } from "react";

export type Toast = { id: number; title: string; body?: string; kind?: "info" | "good" | "error" | "critical" | "high" | "order"; onClick?: () => void };
type Ctx = { push: (t: Omit<Toast, "id">) => void };
const ToastCtx = createContext<Ctx>({ push: () => {} });

let seq = 1;

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((t: Omit<Toast, "id">) => {
    const id = seq++;
    setItems((xs) => [...xs.slice(-3), { ...t, id }]);
    const ms = t.kind === "critical" ? 12000 : t.kind === "error" ? 7000 : 4500;
    window.setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), ms);
  }, []);
  const icon = (k?: Toast["kind"]) =>
    k === "good" ? <CheckCircle2 size={18} /> : k === "error" ? <XCircle size={18} /> :
    k === "critical" || k === "high" ? <AlertTriangle size={18} /> : k === "order" ? <ShoppingBag size={18} /> : <Bell size={18} />;
  return (
    <ToastCtx.Provider value={{ push }}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`toast ${t.kind || ""}`} onClick={() => { t.onClick?.(); setItems((xs) => xs.filter((x) => x.id !== t.id)); }}>
            <div className="ico">{icon(t.kind)}</div>
            <div className="grow">
              <div style={{ fontWeight: 600 }}>{t.title}</div>
              {t.body && <div className="small text-2" style={{ whiteSpace: "pre-line" }}>{t.body}</div>}
            </div>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export const useToast = () => useContext(ToastCtx);
