import { Car, ChefHat, Printer, RefreshCw, RotateCcw, Search, ShieldAlert, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Drawer, Empty, Field, Loading, Modal, Money, StatusBadge, useAction, useLoad } from "../components/ui";
import { get, post } from "../lib/api";
import { dateTime, money, num, time } from "../lib/format";
import { useI18n } from "../lib/i18n";
import { useLive } from "../lib/live";
import { useSession } from "../lib/session";

const EVENT_LABELS: Record<string, [string, string]> = {
  "order.created": ["إنشاء الطلب", "Order created"], "order.line_added": ["إضافة صنف", "Item added"],
  "order.line_removed": ["حذف صنف قبل المطبخ", "Item removed before kitchen"], "kitchen.sent": ["إرسال للمطبخ", "Sent to kitchen"],
  "kitchen.status": ["حالة المطبخ", "Kitchen status"], "payment.recorded": ["الدفع وإصدار الفاتورة", "Paid, receipt issued"],
  "approval.requested": ["طلب موافقة", "Approval requested"], "approval.decided": ["قرار الموافقة", "Approval decision"],
  "order.cancelled": ["إلغاء قبل المطبخ", "Cancelled before kitchen"], "order.discount": ["خصم", "Discount"],
  "order.reprint": ["إعادة طباعة", "Reprint"], "order.remake": ["إعادة تحضير", "Remake"], "consumption.recorded": ["استهلاك", "Consumption"],
};
const STATUSES = ["", "draft", "in_kitchen", "paid", "completed", "cancelled", "refunded", "consumption"];

export default function OrdersPage() {
  const { t, lang, pick, st } = useI18n();
  const { storeId, me } = useSession();
  const { subscribe } = useLive();
  const [params, setParams] = useSearchParams();
  const ar = lang === "ar";
  const [q, setQ] = useState("");
  const [status, setStatus] = useState(params.get("status") || "");
  const [date, setDate] = useState("");
  const [flash, setFlash] = useState<Set<string>>(new Set());
  const query = useMemo(() => {
    const p = new URLSearchParams();
    if (storeId) p.set("store_id", String(storeId));
    if (status) p.set("status", status);
    if (date) p.set("business_date", date);
    if (q.trim()) p.set("q", q.trim());
    p.set("limit", "200");
    return p.toString();
  }, [storeId, status, date, q]);
  const list = useLoad(() => get<any[]>(`/api/orders?${query}`), [query]);
  const openId = params.get("open");
  const storeName = (id: number) => pick(me?.stores.find((s) => s.id === id));

  // Live: new and changed orders appear immediately, highlighted.
  const reloadRef = useRef(list.reload);
  reloadRef.current = list.reload;
  useEffect(() => subscribe(["order.created", "order.updated", "order.paid"], (e) => {
    if (storeId && e.store_id !== storeId) return;
    if (e.type === "order.created") setFlash((s) => new Set(s).add(e.data.id));
    reloadRef.current();
  }), [subscribe, storeId]);

  const rows = list.data || [];
  const totals = rows.reduce((acc, o) => { acc.n += 1; acc.v += num(o.paid_total) - num(o.refunded_total); return acc; }, { n: 0, v: 0 });

  return (
    <div>
      <div className="card section">
        <div className="card-body row-wrap">
          <div className="row grow" style={{ minWidth: 220 }}>
            <Search size={18} className="muted" />
            <input className="input" placeholder={ar ? "رقم الطلب، رقم الفاتورة، رقم السيارة، رقم طلبات…" : "Order no., receipt, car plate, platform no.…"} value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <select className="input" style={{ width: "auto" }} value={status} onChange={(e) => setStatus(e.target.value)}>
            {STATUSES.map((s) => <option key={s} value={s}>{s ? st(s) : (ar ? "كل الحالات" : "All statuses")}</option>)}
          </select>
          <input className="input" type="date" style={{ width: "auto" }} value={date} onChange={(e) => setDate(e.target.value)} />
          <button className="btn btn-ghost icon-btn" onClick={list.reload} aria-label="refresh"><RefreshCw size={16} /></button>
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div className="row"><h3>{t("orders")}</h3><span className="badge">{totals.n}</span></div>
          <div className="small text-2">{ar ? "صافي المدفوع" : "Net paid"}: <b><Money v={totals.v} /></b></div>
        </div>
        {list.loading && !list.data ? <Loading /> : rows.length === 0 ? <Empty /> : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr>
                <th>#</th><th>{t("time")}</th>{!storeId && <th>{t("store")}</th>}<th>{t("source")}</th><th>{t("employee")}</th>
                <th>{ar ? "الفاتورة" : "Receipt"}</th><th>{t("status")}</th><th className="n">{t("total")}</th>
              </tr></thead>
              <tbody>
                {rows.map((o) => (
                  <tr key={o.id} className={`clickable ${flash.has(o.id) ? "flash" : ""}`} onClick={() => setParams({ open: o.id })}>
                    <td><b>{o.number}</b>{o.is_demo && <span className="badge accent" style={{ marginInlineStart: 6 }}>DEMO</span>}</td>
                    <td className="nowrap small">{time(o.created_at, lang)}<div className="muted">{o.business_date}</div></td>
                    {!storeId && <td className="small">{storeName(o.store_id)}</td>}
                    <td className="small">{pick(o.source_label)}{o.car_plate && <div className="row muted"><Car size={12} />{o.car_plate}</div>}{o.external_order_id && <div className="muted">#{o.external_order_id}</div>}</td>
                    <td className="small">{o.created_by_name}</td>
                    <td className="small num">{o.receipt_number || "—"}</td>
                    <td><div className="row-wrap"><StatusBadge s={o.status} />{o.pending_approval && <span className="badge high"><ShieldAlert size={11} /></span>}</div></td>
                    <td className="n"><span className="num">{money(o.total)}</span>{num(o.refunded_total) > 0 && <div className="small" style={{ color: "var(--high)" }}>-{money(o.refunded_total)}</div>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {openId && <OrderDrawer id={openId} onClose={() => setParams({})} onChanged={list.reload} />}
    </div>
  );
}

export function OrderDrawer({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged?: () => void }) {
  const { t, lang, pick, st } = useI18n();
  const { can, me } = useSession();
  const ar = lang === "ar";
  const { subscribe } = useLive();
  const o = useLoad(() => get<any>(`/api/orders/${id}`), [id]);
  const [modal, setModal] = useState<null | "refund" | "cancel" | "payment">(null);
  const { run } = useAction();
  useEffect(() => subscribe(["order.updated", "order.paid", "approval.decided", "print.status"], (e) => {
    if (e.data?.id === id || e.data?.order_id === id) o.reload();
  }), [subscribe, id]);
  const d = o.data;
  const storeName = (sid: number) => pick(me?.stores.find((s) => s.id === sid));
  return (
    <Drawer onClose={onClose}>
      <div className="modal-head">
        <div className="row">{d && <><h2>#{d.number}</h2><StatusBadge s={d.status} /></>}</div>
        <button className="btn btn-ghost icon-btn" onClick={onClose}><X size={18} /></button>
      </div>
      <div className="modal-body col" style={{ gap: 16, flex: 1 }}>
        {!d ? <Loading /> : <>
          <dl className="kv">
            <dt>{t("store")}</dt><dd>{storeName(d.store_id)}</dd>
            <dt>{t("source")}</dt><dd>{pick(d.source_label)}{d.external_order_id && ` · #${d.external_order_id}`}</dd>
            {(d.car_plate || d.car_desc) && <><dt>{t("car")}</dt><dd className="row"><Car size={14} />{d.car_plate} {d.car_desc}</dd></>}
            <dt>{ar ? "أنشأه" : "Created by"}</dt><dd>{d.created_by_name} · {ar ? "جهاز" : "device"} {d.device_id} · {dateTime(d.created_at, lang)}</dd>
            {d.first_kitchen_at && <><dt>{ar ? "أول طباعة مطبخ" : "First kitchen print"}</dt><dd>{dateTime(d.first_kitchen_at, lang)}</dd></>}
            {d.paid_at && <><dt>{ar ? "الدفع" : "Paid"}</dt><dd>{dateTime(d.paid_at, lang)}</dd></>}
            <dt>{ar ? "اليوم التشغيلي" : "Business date"}</dt><dd>{d.business_date}</dd>
          </dl>

          <div className="paper">
            <h4>{ar ? "الأصناف" : "Items"}</h4>
            <table className="table"><tbody>
              {d.lines.map((l: any) => (
                <tr key={l.id}>
                  <td className={l.status === "removed" ? "strike" : ""}>{l.qty} × {pick(l)}{l.note && <div className="small muted">{l.note}</div>}</td>
                  <td>{l.kitchen_round_id ? <span className="badge primary"><ChefHat size={11} /></span> : null} {l.status !== "active" && <StatusBadge s={l.status} />}</td>
                  <td className="n num">{money(l.line_total)}</td>
                </tr>))}
            </tbody>
              <tfoot>
                {num(d.discount) > 0 && <tr><td colSpan={2}>{t("discounts")}</td><td className="n num">-{money(d.discount)}</td></tr>}
                <tr><td colSpan={2}>{t("total")}</td><td className="n num">{money(d.total)}</td></tr>
                {num(d.waste_total) > 0 && <tr><td colSpan={2}>{ar ? "هدر (إعادة تحضير)" : "Waste (remakes)"}</td><td className="n num">{money(d.waste_total)}</td></tr>}
              </tfoot></table>
          </div>

          {d.payments.length > 0 && (
            <div className="paper">
              <h4>{ar ? "الدفعات" : "Payments"}</h4>
              <table className="table"><tbody>{d.payments.map((p: any) => (
                <tr key={p.id}><td>{st(p.kind) !== p.kind ? st(p.kind) : p.kind === "refund" ? (ar ? "مرتجع" : "Refund") : p.kind === "reversal" ? (ar ? "عكس" : "Reversal") : (ar ? "دفع" : "Payment")}</td>
                  <td>{p.method}{p.terminal_id ? ` · T${p.terminal_id}` : ""}{p.platform ? ` · ${p.platform}` : ""}</td><td className="small muted">{time(p.created_at, lang)}</td>
                  <td className="n num">{money(p.amount)}</td></tr>))}</tbody></table>
              <div className="card-body small">{d.receipts.map((r: any) => <div key={r.receipt_number} className="row between"><span className="num">{r.receipt_number}</span><span>{r.kind}</span><span className="num">{money(r.total)} (VAT {money(r.vat)})</span></div>)}</div>
            </div>
          )}

          {d.approvals.length > 0 && (
            <div className="col">
              <h3>{t("approvals")}</h3>
              {d.approvals.map((a: any) => (
                <div key={a.id} className={`alert-card ${a.status === "pending" ? "high" : a.status === "approved" ? "operational" : "critical"}`}>
                  <span className="stripe" />
                  <div className="grow"><div className="row-wrap"><b>{pick(a.type_label)}</b><StatusBadge s={a.status} /><Money v={a.amount} /></div>
                    <div className="small text-2">{a.requested_by_name} · {a.reason_text}</div>
                    {a.decided_by_name && <div className="small muted">{ar ? "القرار" : "Decision"}: {a.decided_by_name} · {dateTime(a.decided_at, lang)} {a.decision_note ? `· ${a.decision_note}` : ""}</div>}</div>
                </div>))}
            </div>
          )}

          <div>
            <h3 style={{ marginBottom: 8 }}>{ar ? "السجل الكامل" : "Full timeline"}</h3>
            <div className="timeline">
              {d.timeline.map((e: any) => (
                <div key={e.id} className={`tl-item ${e.type.startsWith("approval") ? "warn" : ""}`}>
                  <div className="row-wrap"><b>{pick(EVENT_LABELS[e.type] || [e.type, e.type])}</b><span className="small muted">{dateTime(e.at, lang)}</span></div>
                  <div className="small text-2">{e.actor}{e.device_id ? ` · ${ar ? "جهاز" : "device"} ${e.device_id}` : ""}{e.amount ? ` · ${money(e.amount)}` : ""}{e.reason ? ` · ${e.reason}` : ""}{e.after?.decision ? ` · ${st(e.after.decision)}` : ""}{e.after?.receipt ? ` · ${e.after.receipt}` : ""}</div>
                </div>))}
            </div>
          </div>
          {d.print_jobs.length > 0 && <div className="small muted">{ar ? "الطباعة" : "Printing"}: {d.print_jobs.map((j: any) => `${j.kind}: ${st(j.status)}`).join(" · ")}</div>}
        </>}
      </div>
      {d && (
        <div className="modal-foot" style={{ justifyContent: "flex-start", flexWrap: "wrap" }}>
          {can("orders.view", d.store_id) && <button className="btn btn-sm" onClick={() => run(() => post(`/api/orders/${d.id}/reprint`).then(o.reload), ar ? "أُرسلت للطابعة" : "Sent to printer")}><Printer size={15} />{ar ? "إعادة طباعة" : "Reprint"}</button>}
          {can("pos.sell", d.store_id) && ["paid", "completed"].includes(d.status) && !d.pending_approval && <>
            <button className="btn btn-sm" onClick={() => setModal("refund")}><RotateCcw size={15} />{ar ? "طلب مرتجع" : "Request refund"}</button>
            <button className="btn btn-sm" onClick={() => setModal("payment")}>{ar ? "تغيير طريقة الدفع" : "Change payment method"}</button>
          </>}
          {can("pos.sell", d.store_id) && !["cancelled", "refunded", "consumption"].includes(d.status) && !d.pending_approval &&
            <button className="btn btn-sm btn-danger" onClick={() => setModal("cancel")}><X size={15} />{ar ? "طلب إلغاء" : "Request cancel"}</button>}
        </div>
      )}
      {modal && d && <OrderRequest kind={modal} order={d} onClose={() => setModal(null)} onDone={() => { setModal(null); o.reload(); onChanged?.(); }} />}
    </Drawer>
  );
}

function OrderRequest({ kind, order, onClose, onDone }: { kind: "refund" | "cancel" | "payment"; order: any; onClose: () => void; onDone: () => void }) {
  const { lang } = useI18n();
  const ar = lang === "ar";
  const { busy, run } = useAction();
  const [reason, setReason] = useState("");
  const [amount, setAmount] = useState(String(num(order.paid_total) - num(order.refunded_total)));
  const [paymentId, setPaymentId] = useState<number | null>(order.payments.find((p: any) => p.kind === "payment")?.id ?? null);
  const [method, setMethod] = useState("card");
  const [terminal, setTerminal] = useState<number | null>(null);
  const terminals = useLoad(() => get<any[]>(`/api/admin/terminals?store_id=${order.store_id}`), [order.store_id]);
  const submit = async () => {
    const r = kind === "refund" ? await run(() => post(`/api/orders/${order.id}/refund`, { amount, reason }), ar ? "أُرسل طلب المرتجع للمالك" : "Refund request sent")
      : kind === "cancel" ? await run(() => post(`/api/orders/${order.id}/cancel`, { reason }), ar ? "أُرسل طلب الإلغاء" : "Cancel request sent")
      : await run(() => post(`/api/orders/${order.id}/payment-change`, { payment_id: paymentId, new_method: method, terminal_id: terminal, reason }), ar ? "أُرسل الطلب" : "Request sent");
    if (r) onDone();
  };
  const title = kind === "refund" ? (ar ? "طلب مرتجع" : "Request a refund") : kind === "cancel" ? (ar ? "طلب إلغاء" : "Request cancellation") : (ar ? "تغيير طريقة الدفع" : "Change payment method");
  return (
    <Modal title={title} onClose={onClose} footer={<><button className="btn" onClick={onClose}>{ar ? "رجوع" : "Back"}</button><button className="btn btn-primary" disabled={busy || !reason.trim() || (kind === "payment" && method === "card" && !terminal)} onClick={submit}>{ar ? "إرسال للموافقة" : "Send for approval"}</button></>}>
      <div className="col">
        <div className="banner info small">{ar ? "لا يتم أي إلغاء أو مرتجع إلا بموافقة صاحب الصلاحية، وكل طلب يُسجل باسمك." : "Nothing is cancelled or refunded without approval; every request is recorded under your name."}</div>
        {kind === "refund" && <Field label={ar ? "مبلغ المرتجع" : "Refund amount"}><input className="input ltr" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>}
        {kind === "payment" && <>
          <Field label={ar ? "الدفعة" : "Payment"}><select className="input" value={paymentId ?? ""} onChange={(e) => setPaymentId(Number(e.target.value))}>
            {order.payments.filter((p: any) => p.kind === "payment").map((p: any) => <option key={p.id} value={p.id}>{p.method} · {money(p.amount)}</option>)}</select></Field>
          <Field label={ar ? "الطريقة الصحيحة" : "Correct method"}><select className="input" value={method} onChange={(e) => setMethod(e.target.value)}>
            <option value="cash">{ar ? "كاش" : "Cash"}</option><option value="card">{ar ? "بطاقة" : "Card"}</option><option value="bank">{ar ? "تحويل" : "Bank"}</option></select></Field>
          {method === "card" && <div className="row-wrap">{(terminals.data || []).map((x) => <button key={x.id} className={`chip ${terminal === x.id ? "active" : ""}`} onClick={() => setTerminal(x.id)}>{x.name}</button>)}</div>}
        </>}
        <Field label={ar ? "السبب" : "Reason"}><textarea className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      </div>
    </Modal>
  );
}
