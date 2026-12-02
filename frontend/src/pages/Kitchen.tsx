import { Car, CheckCheck, ChefHat, Flame, PackageCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { Empty, Loading, useAction, useLoad } from "../components/ui";
import { get, post } from "../lib/api";
import { minutesSince, time } from "../lib/format";
import { useI18n } from "../lib/i18n";
import { chime, useLive } from "../lib/live";
import { useSession } from "../lib/session";

export default function KitchenPage() {
  const { lang, pick } = useI18n();
  const { storeId, device, me } = useSession();
  const { subscribe } = useLive();
  const { run } = useAction();
  const ar = lang === "ar";
  const sid = device?.store_id || storeId || me?.stores[0]?.id;
  const data = useLoad(() => get<any[]>(`/api/kitchen?store_id=${sid}`), [sid]);
  const [, tick] = useState(0);
  useEffect(() => { const i = setInterval(() => tick((x) => x + 1), 30000); return () => clearInterval(i); }, []);
  useEffect(() => subscribe(["kitchen.round", "order.updated"], (e) => {
    if (e.store_id !== sid) return;
    if (e.type === "kitchen.round" && !e.data.status) chime("order");
    data.reload();
  }), [subscribe, sid]);

  if (!sid) return <Empty />;
  if (data.loading && !data.data) return <Loading />;
  const rounds = data.data || [];
  const cols: { id: string; title: string; icon: React.ReactNode; next?: string; nextLabel?: string }[] = [
    { id: "new", title: ar ? "جديد" : "New", icon: <ChefHat size={18} />, next: "preparing", nextLabel: ar ? "بدء التحضير" : "Start" },
    { id: "preparing", title: ar ? "قيد التحضير" : "Preparing", icon: <Flame size={18} />, next: "ready", nextLabel: ar ? "جاهز" : "Ready" },
    { id: "ready", title: ar ? "جاهز للتسليم" : "Ready", icon: <PackageCheck size={18} />, next: "done", nextLabel: ar ? "تم التسليم" : "Handed over" },
  ];
  const setStatus = (r: any, status: string) => run(() => post(`/api/kitchen/rounds/${r.round_id}/status`, { status }).then(data.reload));

  return (
    <div className="kds">
      {cols.map((c) => {
        const items = rounds.filter((r) => r.status === c.id);
        return (
          <div key={c.id} className="kds-col">
            <div className="row between" style={{ marginBottom: 10 }}><div className="row">{c.icon}<h3>{c.title}</h3></div><span className="count soft">{items.length}</span></div>
            {items.length === 0 && <div className="muted small" style={{ textAlign: "center", padding: 18 }}>—</div>}
            {items.map((r) => {
              const mins = minutesSince(r.sent_at);
              const cancelled = r.order_status === "cancelled" || r.order_status === "refunded";
              return (
                <div key={r.round_id} className={`kds-card ${mins >= 15 && c.id !== "ready" ? "late" : ""}`} style={cancelled ? { opacity: .6 } : undefined}>
                  <div className="row between">
                    <div className="num-big">#{r.order_number}{r.round_no > 1 && <span className="small muted"> · {ar ? "دفعة" : "round"} {r.round_no}</span>}</div>
                    <div className="small muted">{time(r.sent_at, lang)} · {mins}{ar ? "د" : "m"}</div>
                  </div>
                  <div className="row-wrap small">
                    <span className="badge primary">{pick({ ar: { in_store: "داخل المحل", drive_thru: "سيارات", talabat: "طلبات", noon: "نون", beanz: "بينز" }[r.source as string] || r.source, en: r.source })}</span>
                    {r.car_plate && <span className="badge"><Car size={12} />{r.car_plate} {r.car_desc || ""}</span>}
                    {cancelled && <span className="badge critical">{ar ? "ملغي — لا تحضّر" : "Cancelled — stop"}</span>}
                  </div>
                  <ul style={{ margin: "10px 0", paddingInlineStart: 18 }}>
                    {r.lines.map((l: any, i: number) => (
                      <li key={i} style={{ fontSize: 16, fontWeight: 600 }} className={l.status === "removed" ? "strike" : ""}>{l.qty} × {pick(l)}{l.note && <div className="small muted" style={{ fontWeight: 400 }}>{l.note}</div>}</li>
                    ))}
                  </ul>
                  {c.next && !cancelled && <button className="btn btn-primary btn-block" onClick={() => setStatus(r, c.next!)}><CheckCheck size={16} />{c.nextLabel}</button>}
                </div>
              );
            })}
          </div>
        );
      })}
    </div>
  );
}
