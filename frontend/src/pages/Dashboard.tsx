import { ArrowLeft, ArrowRight, BookCheck, Car, CheckCircle2, ClipboardList, MonitorSmartphone, ReceiptText, Users } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bars, Empty, LevelBadge, LevelIcon, Loading, Money, StatusBadge, StepUp, useAction, useLoad } from "../components/ui";
import { get, post } from "../lib/api";
import { dayLabel, money, num, time } from "../lib/format";
import { useI18n } from "../lib/i18n";
import { useLiveRefresh } from "../lib/live";
import { useSession } from "../lib/session";

const LIVE_TYPES = ["order.created", "order.updated", "order.paid", "closing.submitted", "closing.updated", "alert.created",
  "alert.updated", "approval.created", "approval.decided", "cash.movement", "consumption.recorded", "shift.changed"];

export default function DashboardPage() {
  const { t, lang, pick } = useI18n();
  const { storeId, setStoreId, isApprover } = useSession();
  const navigate = useNavigate();
  const ar = lang === "ar";
  const dash = useLoad(() => get<any>("/api/dashboard"), []);
  const alerts = useLoad(() => get<any[]>("/api/alerts?open_only=true&limit=50"), []);
  const approvals = useLoad(() => (isApprover ? get<any[]>("/api/approvals?status=pending") : Promise.resolve([])), [isApprover]);
  const feed = useLoad(() => get<any[]>("/api/orders?limit=12"), []);
  useLiveRefresh(LIVE_TYPES, () => { dash.reload(); alerts.reload(); approvals.reload(); feed.reload(); });

  if (dash.loading && !dash.data) return <Loading />;
  const d = dash.data;
  if (!d) return <Empty />;
  const tiles = storeId ? d.stores.filter((s: any) => s.store_id === storeId) : d.stores;
  const total = storeId ? tiles[0] : d.total;
  const serious = (alerts.data || []).filter((a) => (a.level === "critical" || a.level === "high") && (!storeId || a.store_id === storeId || !a.store_id));
  const myApprovals = (approvals.data || []).filter((a) => a.can_decide && (!storeId || a.store_id === storeId));
  const storeName = (id: number) => pick(d.stores.find((s: any) => s.store_id === id));
  const Arrow = ar ? ArrowLeft : ArrowRight;

  return (
    <div>
      {/* Warnings first: the owner must see problems before numbers */}
      <section className="section">
        {serious.length === 0 ? (
          <div className="banner good"><CheckCircle2 size={20} /><div><div className="t">{ar ? "لا توجد تحذيرات مهمة الآن" : "No serious warnings right now"}</div><div className="d small">{ar ? "أي حذف أو مرتجع أو عجز أو فرق سيظهر هنا فوراً." : "Any cancellation, refund, shortage or mismatch shows here instantly."}</div></div></div>
        ) : (
          <div className="card">
            <div className="card-head">
              <div className="row"><h2>{ar ? "تحذيرات تحتاج انتباهك" : "Warnings that need you"}</h2><span className="count">{serious.length}</span></div>
              <button className="btn btn-sm" onClick={() => navigate("/alerts")}>{ar ? "كل التنبيهات" : "All alerts"}<Arrow size={14} /></button>
            </div>
            <div className="card-body col">
              {serious.slice(0, 4).map((a) => (
                <div key={a.id} className={`alert-card ${a.level}`} onClick={() => navigate(`/alerts/${a.id}`)} style={{ cursor: "pointer" }}>
                  <span className="stripe" />
                  <div className="ico"><LevelIcon level={a.level} /></div>
                  <div className="grow">
                    <div className="row-wrap"><LevelBadge level={a.level} />{a.store_id && <span className="badge">{storeName(a.store_id)}</span>}<span className="small muted">{time(a.last_at, lang)}</span>{a.count > 1 && <span className="badge">×{a.count}</span>}</div>
                    <div style={{ fontWeight: 600, marginTop: 4 }}>{ar ? a.title_ar : a.title_en}</div>
                    {(ar ? a.body_ar : a.body_en) && <div className="body">{ar ? a.body_ar : a.body_en}</div>}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Hero + stat tiles */}
      <section className="section hero-grid">
        <div className="card hero">
          <div className="hero-label">{t("net_sales")} · {storeId ? storeName(storeId) : t("all_stores")}</div>
          <div className="hero-value num">{money(total.net_sales)}<span className="cur">{t("aed")}</span></div>
          <div className="small muted">{ar ? "اليوم التشغيلي الحالي، يتحدث لحظياً" : "Current business day, updating live"} · {total.order_count} {t("orders_count")}</div>
        </div>
        <div className="grid grid-4">
          <Stat label={t("cash_sales")} v={total.cash_sales} />
          <Stat label={t("card_sales")} v={total.card_sales} />
          <Stat label={t("platform_sales")} v={total.platform_sales} />
          <Stat label={t("refunds")} v={total.refunds} warn={num(total.refunds) > 0} onClick={() => navigate("/orders?status=refunded")} />
          <Stat label={t("consumption")} v={total.consumption_total} onClick={() => navigate("/closing")} />
          <Stat label={t("expenses")} v={total.expenses} onClick={() => navigate("/cash")} />
          <Stat label={t("withdrawals")} v={total.withdrawals} onClick={() => navigate("/reports?tab=money")} />
          <Stat label={ar ? "قيمة الملغي بعد المطبخ" : "Cancelled after kitchen"} v={total.cancelled_value} warn={num(total.cancelled_value) > 0} onClick={() => navigate("/orders?status=cancelled")} />
        </div>
      </section>

      {/* Pending approvals for this approver */}
      {myApprovals.length > 0 && (
        <section className="section card">
          <div className="card-head"><div className="row"><BookCheck size={18} /><h2>{ar ? "بانتظار قرارك" : "Waiting for your decision"}</h2><span className="count">{myApprovals.length}</span></div>
            <button className="btn btn-sm" onClick={() => navigate("/approvals")}>{t("approvals")}<Arrow size={14} /></button></div>
          <div className="card-body col">{myApprovals.slice(0, 3).map((a) => <QuickApproval key={a.id} a={a} storeName={storeName(a.store_id)} onDone={() => { approvals.reload(); dash.reload(); }} />)}</div>
        </section>
      )}

      {/* Per-store cards */}
      <section className="section">
        <div className="section-head"><h2>{ar ? "المطاعم" : "Stores"}</h2>{storeId && <button className="btn btn-sm" onClick={() => setStoreId(null)}>{t("all_stores")}</button>}</div>
        <div className="grid grid-3">
          {tiles.map((s: any) => (
            <div key={s.store_id} className="card store-card">
              <div className="row between">
                <div><div className="name">{pick(s)}</div><div className="small muted">{dayLabel(s.business_date, lang)}</div></div>
                <div className="col" style={{ alignItems: "flex-end", gap: 4 }}>
                  {s.day_status && <StatusBadge s={s.day_status} />}
                  {s.closing_status && s.closing_status !== "draft" && <StatusBadge s={s.closing_status} />}
                </div>
              </div>
              <div style={{ fontSize: 26, fontWeight: 600, marginTop: 10 }}><Money v={s.net_sales} /></div>
              <div className="kpis">
                <Mini l={t("cash_sales")} v={money(s.cash_sales)} />
                <Mini l={t("card_sales")} v={money(s.card_sales)} />
                <Mini l={t("platform_sales")} v={money(s.platform_sales)} />
                <Mini l={t("orders_count")} v={s.order_count} />
                <Mini l={t("open_orders")} v={s.open_orders} />
                <Mini l={t("refunds")} v={money(s.refunds)} />
              </div>
              {s.variance !== null && s.variance !== undefined && (
                <div className={`banner ${num(s.variance) < -5 ? "critical" : "good"}`} style={{ marginTop: 12, padding: "8px 12px" }}>
                  <div className="small">{t("expected_cash")} <b className="num">{money(s.expected_cash)}</b> · {t("counted_cash")} <b className="num">{money(s.counted_cash)}</b> · {t("variance")} <b className="num">{money(s.variance)}</b></div>
                </div>
              )}
              <div className="row-wrap" style={{ marginTop: 12 }}>
                {s.pending_approvals > 0 && <span className="badge high"><BookCheck size={12} />{s.pending_approvals} {t("pending_approvals")}</span>}
                {Object.entries(s.alerts || {}).map(([lvl, n]: any) => <span key={lvl} className={`badge ${lvl}`}><LevelIcon level={lvl} size={12} />{n}</span>)}
                <span className="badge"><Users size={12} />{s.active_staff}</span>
                <span className="badge"><MonitorSmartphone size={12} />{s.devices_online}/{s.devices_total}</span>
                {s.sales_source === "loyverse" && <span className="badge accent">Loyverse</span>}
              </div>
              <div className="row" style={{ marginTop: 12 }}>
                <button className="btn btn-sm grow" onClick={() => { setStoreId(s.store_id); navigate("/orders"); }}><ReceiptText size={15} />{t("orders")}</button>
                <button className="btn btn-sm grow" onClick={() => { setStoreId(s.store_id); navigate(s.closing_id && s.closing_status !== "draft" ? `/closing/${s.closing_id}` : "/closing"); }}><ClipboardList size={15} />{t("closing")}</button>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="section grid grid-2">
        <div className="card">
          <div className="card-head"><h3>{ar ? "آخر الطلبات (مباشر)" : "Latest orders (live)"}</h3><button className="btn btn-sm" onClick={() => navigate("/orders")}>{t("orders")}<Arrow size={14} /></button></div>
          <div className="table-wrap">
            {(feed.data || []).length === 0 ? <Empty /> : (
              <table className="table"><tbody>
                {(feed.data || []).filter((o) => !storeId || o.store_id === storeId).slice(0, 10).map((o) => (
                  <tr key={o.id} className="clickable" onClick={() => navigate(`/orders?open=${o.id}`)}>
                    <td><b>#{o.number}</b> <span className="small muted">{storeName(o.store_id)}</span></td>
                    <td className="small">{pick(o.source_label)}{o.car_plate && <span className="row small muted"><Car size={12} />{o.car_plate}</span>}</td>
                    <td className="small muted">{o.created_by_name}</td>
                    <td><StatusBadge s={o.status} /></td>
                    <td className="n"><span className="num">{money(o.total)}</span></td>
                  </tr>))}
              </tbody></table>
            )}
          </div>
        </div>
        <div className="card">
          <div className="card-head"><h3>{ar ? "المبيعات حسب المصدر اليوم" : "Sales by source today"}</h3></div>
          <div className="card-body">
            <Bars rows={sourceRows(tiles, pick)} />
          </div>
        </div>
      </section>
    </div>
  );
}

function sourceRows(tiles: any[], pick: (x: any) => string) {
  const labels: Record<string, [string, string]> = {
    in_store: ["داخل المحل", "In-store"], drive_thru: ["سيارات", "Drive-through"], talabat: ["طلبات", "Talabat"], noon: ["نون", "Noon"],
    beanz: ["بينز", "BeanZ"], delivery: ["توصيل", "Delivery"], phone: ["هاتف", "Phone"], other: ["أخرى", "Other"],
  };
  const acc: Record<string, { net: number; count: number }> = {};
  tiles.forEach((s) => Object.entries(s.by_source || {}).forEach(([k, v]: any) => {
    acc[k] = acc[k] || { net: 0, count: 0 };
    acc[k].net += num(v.net);
    acc[k].count += v.count;
  }));
  return Object.entries(acc).sort((a, b) => b[1].net - a[1].net).map(([k, v]) => ({ label: pick(labels[k] || [k, k]), value: v.net, hint: `${v.count} · ${money(v.net)}` }));
}

function Stat({ label, v, warn, onClick }: { label: string; v: any; warn?: boolean; onClick?: () => void }) {
  return (
    <div className={`card stat ${onClick ? "clickable" : ""}`} onClick={onClick} role={onClick ? "button" : undefined}>
      <div className="label">{label}</div>
      <div className="value" style={warn ? { color: "var(--high)" } : undefined}><Money v={v} /></div>
    </div>
  );
}

function Mini({ l, v }: { l: string; v: any }) {
  return <div className="mini"><span className="l">{l}</span><span className="v">{v}</span></div>;
}

function QuickApproval({ a, storeName, onDone }: { a: any; storeName: string; onDone: () => void }) {
  const { lang, pick, t } = useI18n();
  const { run } = useAction();
  const [mode, setMode] = useState<null | boolean>(null);
  const ar = lang === "ar";
  return (
    <div className="alert-card high">
      <span className="stripe" />
      <div className="grow">
        <div className="row-wrap"><span className="badge">{storeName}</span><span className="small muted">{time(a.requested_at, lang)}</span>{a.minutes_since_kitchen !== null && <span className="small muted">{ar ? `بعد ${a.minutes_since_kitchen} دقيقة من المطبخ` : `${a.minutes_since_kitchen} min after kitchen`}</span>}</div>
        <div style={{ fontWeight: 600, marginTop: 4 }}>{pick(a.type_label)} {a.order_number ? `#${a.order_number}` : ""} — <Money v={a.amount} /></div>
        <div className="small text-2">{a.requested_by_name}{a.car_plate ? ` · ${a.car_plate}` : ""} · {a.reason_text}</div>
      </div>
      <div className="col" style={{ gap: 6 }}>
        <button className="btn btn-primary btn-sm" onClick={() => setMode(true)}>{t("approve")}</button>
        <button className="btn btn-sm" onClick={() => setMode(false)}>{t("deny")}</button>
      </div>
      {mode !== null && (
        <StepUp title={`${mode ? t("approve") : t("deny")}: ${pick(a.type_label)}`} danger={!mode} onClose={() => setMode(null)}
          onConfirm={(secret, note) => run(() => post(`/api/approvals/${a.id}/decide`, { approve: mode, secret, note }), ar ? "تم حفظ القرار" : "Decision saved").then((r) => { if (r) onDone(); return r; })}>
          <div className="text-2">{a.reason_text}</div>
        </StepUp>
      )}
    </div>
  );
}
