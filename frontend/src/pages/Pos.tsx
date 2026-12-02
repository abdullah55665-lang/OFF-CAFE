import { Banknote, Car, ChefHat, CreditCard, Minus, Percent, Plus, Receipt, RefreshCw, Smartphone, SplitSquareHorizontal, Trash2, UtensilsCrossed, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Empty, Field, Loading, Modal, Money, StatusBadge, useAction, useLoad } from "../components/ui";
import { get, newKey, post } from "../lib/api";
import { money, num } from "../lib/format";
import { useI18n } from "../lib/i18n";
import { useLiveRefresh } from "../lib/live";
import { useSession } from "../lib/session";
import { useToast } from "../lib/toast";

const SOURCES: [string, string, string][] = [
  ["in_store", "داخل المحل", "In-store"], ["drive_thru", "سيارات", "Drive-through"], ["talabat", "طلبات", "Talabat"],
  ["noon", "نون", "Noon"], ["beanz", "بينز", "BeanZ"], ["phone", "هاتف", "Phone"],
];
const PLATFORMS = new Set(["talabat", "noon", "beanz"]);

export default function PosPage() {
  const { lang, pick, t } = useI18n();
  const { storeId, me, device } = useSession();
  const { push } = useToast();
  const { busy, run } = useAction();
  const ar = lang === "ar";
  const sid = device?.store_id || storeId || me?.stores[0]?.id;
  const menu = useLoad(() => get<any>(`/api/admin/menu?store_id=${sid}`), [sid]);
  const terminals = useLoad(() => get<any[]>(`/api/admin/terminals?store_id=${sid}`), [sid]);
  const openOrders = useLoad(() => get<any[]>(`/api/orders?store_id=${sid}&open_only=true`), [sid]);
  useLiveRefresh(["order.created", "order.updated", "order.paid", "approval.decided"], () => { openOrders.reload(); if (order) refreshOrder(order.id); }, sid);

  const [cat, setCat] = useState<number | "all">("all");
  const [order, setOrder] = useState<any>(null);
  const [draft, setDraft] = useState({ source: "in_store", car_plate: "", car_desc: "", external_order_id: "", customer_name: "" });
  const [payOpen, setPayOpen] = useState(false);
  const [modal, setModal] = useState<null | { kind: "remove" | "cancel" | "discount" | "consumption" | "remake"; line?: any }>(null);
  const [lastReceipt, setLastReceipt] = useState<any>(null);

  useEffect(() => { setOrder(null); }, [sid]);
  const refreshOrder = async (id: string) => { try { setOrder(await get(`/api/orders/${id}`)); } catch { /* */ } };

  const items = useMemo(() => (menu.data?.items || []).filter((i: any) => i.active && (cat === "all" || i.category_id === cat)), [menu.data, cat]);
  const priceFor = (it: any) => (it.channel_prices?.[order?.source || draft.source] ?? it.price);

  const addItem = async (it: any) => {
    setLastReceipt(null);
    if (!order) {
      const body: any = { store_id: sid, source: draft.source, lines: [{ item_id: it.id, qty: "1" }] };
      if (draft.car_plate) body.car_plate = draft.car_plate;
      if (draft.car_desc) body.car_desc = draft.car_desc;
      if (draft.external_order_id) body.external_order_id = draft.external_order_id;
      if (draft.customer_name) body.customer_name = draft.customer_name;
      const o = await run(() => post("/api/orders", body));
      if (o) { setOrder(o); openOrders.reload(); }
      return;
    }
    const o = await run(() => post(`/api/orders/${order.id}/lines`, { item_id: it.id, qty: "1" }));
    if (o) setOrder(o);
  };

  const removeLine = async (line: any) => {
    if (line.kitchen_round_id) { setModal({ kind: "remove", line }); return; }
    const r = await run(() => post(`/api/orders/${order.id}/lines/${line.id}/remove`, {}));
    if (r) setOrder(r.order);
  };

  const sendKitchen = async () => {
    const o = await run(() => post(`/api/orders/${order.id}/kitchen`), ar ? "أُرسل للمطبخ" : "Sent to kitchen");
    if (o) setOrder(o);
  };

  const newOrder = () => { setOrder(null); setDraft({ source: "in_store", car_plate: "", car_desc: "", external_order_id: "", customer_name: "" }); };

  if (!sid) return <Empty title={ar ? "اختر المطعم" : "Choose a store"} />;
  if (menu.loading && !menu.data) return <Loading />;

  const visibleLines = (order?.lines || []).filter((l: any) => l.status !== "removed");
  const unsent = visibleLines.filter((l: any) => l.status === "active" && !l.kitchen_round_id).length;
  const editable = !order || ["draft", "in_kitchen"].includes(order.status);
  const src = order?.source || draft.source;

  return (
    <div>
      {/* Open orders strip: tickets already started (e.g. cars waiting) */}
      {(openOrders.data || []).length > 0 && (
        <div className="section">
          <div className="row between" style={{ marginBottom: 8 }}><h3>{ar ? "طلبات مفتوحة" : "Open orders"}</h3><button className="btn btn-ghost btn-sm" onClick={openOrders.reload}><RefreshCw size={14} /></button></div>
          <div className="open-strip">
            {(openOrders.data || []).map((o: any) => (
              <button key={o.id} className={`open-pill ${order?.id === o.id ? "sel" : ""}`} onClick={() => { setLastReceipt(null); setOrder(o); }}>
                <div className="row between"><b>#{o.number}</b><StatusBadge s={o.status} /></div>
                <div className="small muted">{o.car_plate || pick(o.source_label)}</div>
                <div className="small num">{money(o.total)}</div>
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="pos">
        <div>
          <div className="row-wrap" style={{ marginBottom: 12 }}>
            <button className={`chip ${cat === "all" ? "active" : ""}`} onClick={() => setCat("all")}>{ar ? "الكل" : "All"}</button>
            {(menu.data?.categories || []).filter((c: any) => c.active).map((c: any) => (
              <button key={c.id} className={`chip ${cat === c.id ? "active" : ""}`} onClick={() => setCat(c.id)}>{pick(c)}</button>
            ))}
          </div>
          {items.length === 0 ? <Empty title={ar ? "لا توجد أصناف" : "No items"} hint={ar ? "أضف المنيو من الإعدادات" : "Add the menu in Settings"} /> : (
            <div className="items-grid">
              {items.map((it: any) => (
                <button key={it.id} className="item-btn" disabled={busy || !editable} onClick={() => addItem(it)}>
                  <span className="name">{pick(it)}</span>
                  <span className="price"><Money v={priceFor(it)} /></span>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="card ticket">
          <div className="card-head">
            <div className="row">{order ? <><h2>#{order.number}</h2><StatusBadge s={order.status} /></> : <h2>{ar ? "طلب جديد" : "New order"}</h2>}</div>
            {order && <button className="btn btn-sm" onClick={newOrder}><Plus size={14} />{ar ? "طلب جديد" : "New"}</button>}
          </div>
          <div className="card-body col">
            {lastReceipt && (
              <div className="banner good"><Receipt size={18} /><div className="grow"><div className="t">{ar ? "تم الدفع" : "Paid"} — {lastReceipt.receipt_number}</div><div className="d small">{ar ? "ضريبة" : "VAT"} {money(lastReceipt.vat)}</div></div></div>
            )}
            {!order && (
              <>
                <div className="row-wrap">
                  {SOURCES.map(([id, a, e]) => (
                    <button key={id} className={`chip ${draft.source === id ? "active" : ""}`} onClick={() => setDraft({ ...draft, source: id })}>
                      {id === "drive_thru" ? <Car size={14} /> : PLATFORMS.has(id) ? <Smartphone size={14} /> : null}{ar ? a : e}
                    </button>
                  ))}
                </div>
                {draft.source === "drive_thru" && (
                  <div className="grid grid-2">
                    <Field label={ar ? "رقم السيارة" : "Car plate"}><input className="input ltr" placeholder="DXB A 12345" value={draft.car_plate} onChange={(e) => setDraft({ ...draft, car_plate: e.target.value })} /></Field>
                    <Field label={ar ? "وصف السيارة" : "Car description"}><input className="input" placeholder={ar ? "لاندكروزر أبيض" : "White Land Cruiser"} value={draft.car_desc} onChange={(e) => setDraft({ ...draft, car_desc: e.target.value })} /></Field>
                  </div>
                )}
                {PLATFORMS.has(draft.source) && (
                  <Field label={ar ? "رقم الطلب في المنصة" : "Platform order number"}><input className="input ltr" value={draft.external_order_id} onChange={(e) => setDraft({ ...draft, external_order_id: e.target.value })} /></Field>
                )}
              </>
            )}
            {order && (order.car_plate || order.external_order_id) && (
              <div className="row-wrap">
                <span className="badge primary">{pick(order.source_label)}</span>
                {order.car_plate && <span className="badge"><Car size={12} />{order.car_plate} {order.car_desc || ""}</span>}
                {order.external_order_id && <span className="badge">#{order.external_order_id}</span>}
              </div>
            )}
            {order?.pending_approval && <div className="banner high"><div className="small">{ar ? "يوجد طلب موافقة معلّق على هذا الطلب. ستصل النتيجة هنا مباشرة." : "An approval is pending on this order. The result appears here live."}</div></div>}

            <div className="ticket-lines">
              {visibleLines.length === 0 ? <div className="muted small" style={{ padding: "16px 0", textAlign: "center" }}>{ar ? "اختر الأصناف من القائمة" : "Tap items to add them"}</div> :
                visibleLines.map((l: any) => (
                  <div key={l.id} className="line">
                    <div className="grow">
                      <div style={{ fontWeight: 500 }} className={l.status === "pending_removal" ? "strike" : ""}>{l.qty} × {pick(l)}</div>
                      <div className="row-wrap small muted">
                        {l.kitchen_round_id ? <span className="badge primary"><ChefHat size={11} />{ar ? "في المطبخ" : "sent"}</span> : <span className="badge">{ar ? "لم يُرسل" : "not sent"}</span>}
                        {l.status !== "active" && <StatusBadge s={l.status} />}
                      </div>
                    </div>
                    <span className="num">{money(l.line_total)}</span>
                    {editable && l.status === "active" && (
                      <div className="qty">
                        {l.kitchen_round_id && <button title={ar ? "إعادة تحضير" : "Remake"} onClick={() => setModal({ kind: "remake", line: l })}><RefreshCw size={14} /></button>}
                        <button title={ar ? "حذف" : "Remove"} onClick={() => removeLine(l)}>{l.kitchen_round_id ? <Trash2 size={14} /> : <Minus size={14} />}</button>
                      </div>
                    )}
                  </div>
                ))}
            </div>

            <div className="divider" style={{ margin: "4px 0" }} />
            {order && num(order.discount) > 0 && <div className="total-row"><span>{t("discounts")}</span><span className="num">-{money(order.discount)}</span></div>}
            <div className="total-row big"><span>{t("total")}</span><Money v={order?.total || 0} /></div>

            {order && editable && (
              <div className="col" style={{ gap: 8 }}>
                {unsent > 0 && <button className="btn btn-soft btn-lg btn-block" disabled={busy} onClick={sendKitchen}><ChefHat size={18} />{ar ? `إرسال للمطبخ (${unsent})` : `Send to kitchen (${unsent})`}</button>}
                <button className="btn btn-primary btn-lg btn-block" disabled={busy || order.pending_approval || num(order.total) <= 0} onClick={() => setPayOpen(true)}><Banknote size={18} />{ar ? "دفع" : "Pay"} · <span className="num">{money(order.total)}</span></button>
                <div className="row">
                  <button className="btn btn-sm grow" onClick={() => setModal({ kind: "discount" })}><Percent size={14} />{ar ? "خصم" : "Discount"}</button>
                  <button className="btn btn-sm grow" onClick={() => setModal({ kind: "consumption" })}><UtensilsCrossed size={14} />{ar ? "استهلاك" : "Staff meal"}</button>
                  <button className="btn btn-sm grow" onClick={() => setModal({ kind: "cancel" })}><X size={14} />{ar ? "إلغاء" : "Cancel"}</button>
                </div>
              </div>
            )}
            {order && order.status === "paid" && !lastReceipt && (
              <div className="col" style={{ gap: 8 }}>
                {unsent > 0 && <button className="btn btn-soft btn-lg btn-block" disabled={busy} onClick={sendKitchen}><ChefHat size={18} />{ar ? "إرسال للمطبخ" : "Send to kitchen"}</button>}
              </div>
            )}
          </div>
        </div>
      </div>

      {payOpen && order && (
        <PayModal order={order} terminals={terminals.data || []} onClose={() => setPayOpen(false)} onPaid={(o) => {
          setPayOpen(false);
          setLastReceipt(o.receipt);
          setOrder(o);
          openOrders.reload();
          push({ kind: "good", title: ar ? `تم الدفع — ${o.receipt?.receipt_number}` : `Paid — ${o.receipt?.receipt_number}` });
        }} />
      )}
      {modal && order && <ActionModal kind={modal.kind} line={modal.line} order={order} storeId={sid} onClose={() => setModal(null)} onDone={(o) => { setModal(null); if (o) setOrder(o); openOrders.reload(); }} />}
    </div>
  );
}

function PayModal({ order, terminals, onClose, onPaid }: { order: any; terminals: any[]; onClose: () => void; onPaid: (o: any) => void }) {
  const { lang } = useI18n();
  const ar = lang === "ar";
  const { busy, run } = useAction();
  const [key] = useState(newKey);
  const due = num(order.total) - num(order.paid_total);
  const isPlatform = PLATFORMS.has(order.source);
  const [method, setMethod] = useState<"cash" | "card" | "platform" | "split">(isPlatform ? "platform" : "cash");
  const [terminal, setTerminal] = useState<number | null>(terminals.length === 1 ? terminals[0].id : null);
  const [given, setGiven] = useState("");
  const [splitCash, setSplitCash] = useState("");
  const change = num(given) - due;

  const pay = async () => {
    let allocations: any[] = [];
    if (method === "cash") allocations = [{ method: "cash", amount: due.toFixed(2) }];
    if (method === "card") allocations = [{ method: "card", amount: due.toFixed(2), terminal_id: terminal }];
    if (method === "platform") allocations = [{ method: "platform", amount: due.toFixed(2) }];
    if (method === "split") {
      const c = num(splitCash);
      allocations = [{ method: "cash", amount: c.toFixed(2) }, { method: "card", amount: (due - c).toFixed(2), terminal_id: terminal }];
    }
    const o = await run(() => post(`/api/orders/${order.id}/pay`, { allocations, idempotency_key: key }));
    if (o) onPaid(o);
  };
  const needsTerminal = method === "card" || method === "split";
  const methods = [
    { id: "cash" as const, icon: <Banknote size={22} />, l: ar ? "كاش" : "Cash" },
    { id: "card" as const, icon: <CreditCard size={22} />, l: ar ? "بطاقة" : "Card" },
    { id: "split" as const, icon: <SplitSquareHorizontal size={22} />, l: ar ? "كاش + بطاقة" : "Cash + card" },
    ...(isPlatform ? [{ id: "platform" as const, icon: <Smartphone size={22} />, l: ar ? "مدفوع في المنصة" : "Paid on platform" }] : []),
  ];
  return (
    <Modal title={<span>{ar ? "الدفع" : "Payment"} · <span className="num">{money(due)}</span></span>} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{ar ? "رجوع" : "Back"}</button>
      <button className="btn btn-primary btn-lg" disabled={busy || (needsTerminal && !terminal) || (method === "split" && (num(splitCash) <= 0 || num(splitCash) >= due))} onClick={pay}>{ar ? "تأكيد الدفع" : "Confirm payment"}</button></>}>
      <div className="col">
        <div className="pay-methods">
          {methods.map((m) => <button key={m.id} className={`pay-method ${method === m.id ? "active" : ""}`} onClick={() => setMethod(m.id)}>{m.icon}{m.l}</button>)}
        </div>
        {method === "cash" && (
          <>
            <Field label={ar ? "المبلغ المستلم من العميل (اختياري)" : "Cash received (optional)"}>
              <input className="input input-lg ltr" inputMode="decimal" value={given} onChange={(e) => setGiven(e.target.value)} />
            </Field>
            <div className="keypad-amounts">{[5, 10, 20, 50, 100, 200].filter((v) => v >= due).slice(0, 4).map((v) => <button key={v} className="chip" onClick={() => setGiven(String(v))}>{v}</button>)}</div>
            {num(given) > 0 && <div className={`banner ${change >= 0 ? "good" : "critical"}`}><div className="t">{ar ? "الباقي للعميل" : "Change"}: <span className="num">{money(Math.max(change, 0))}</span></div></div>}
          </>
        )}
        {method === "split" && (
          <Field label={ar ? "الجزء الكاش" : "Cash part"} hint={ar ? `الباقي ${money(due - num(splitCash))} على البطاقة` : `Rest ${money(due - num(splitCash))} on card`}>
            <input className="input input-lg ltr" inputMode="decimal" value={splitCash} onChange={(e) => setSplitCash(e.target.value)} />
          </Field>
        )}
        {needsTerminal && (
          <Field label={ar ? "ماكينة البطاقة التي تم الدفع عليها" : "Card machine used"}>
            <div className="row-wrap">{terminals.filter((x) => x.active).map((x) => <button key={x.id} className={`chip ${terminal === x.id ? "active" : ""}`} onClick={() => setTerminal(x.id)}><CreditCard size={14} />{x.name}</button>)}</div>
          </Field>
        )}
      </div>
    </Modal>
  );
}

function ActionModal({ kind, line, order, storeId, onClose, onDone }: { kind: string; line?: any; order: any; storeId: number; onClose: () => void; onDone: (o?: any) => void }) {
  const { lang, pick } = useI18n();
  const ar = lang === "ar";
  const { busy, run } = useAction();
  const [reason, setReason] = useState("");
  const [amount, setAmount] = useState("");
  const [ben, setBen] = useState<number | null>(null);
  const [ctype, setCtype] = useState("employee_meal");
  const bens = useLoad(() => (kind === "consumption" ? get<any[]>("/api/admin/beneficiaries") : Promise.resolve([])), [kind]);
  const titles: Record<string, string> = {
    remove: ar ? "حذف صنف أُرسل للمطبخ" : "Remove an item already sent",
    cancel: ar ? "إلغاء الطلب" : "Cancel order",
    discount: ar ? "خصم" : "Discount",
    consumption: ar ? "استهلاك بدون دفع" : "Consumption (no payment)",
    remake: ar ? "إعادة تحضير (هدر)" : "Remake (waste)",
  };
  const sent = !!order.first_kitchen_at;
  const note = kind === "remove" || (kind === "cancel" && sent) ? (ar ? "بعد طباعة المطبخ يحتاج هذا موافقة المالك. سيصله الطلب فوراً." : "After kitchen print this needs the owner's approval. He is notified now.")
    : kind === "discount" ? (ar ? "الخصم يحتاج موافقة إلا ضمن الحد المسموح." : "Discounts need approval unless within the allowed limit.")
    : kind === "remake" ? (ar ? "الصنف الأصلي يبقى محسوباً، والإعادة تُسجَّل هدراً وتُطبع للمطبخ." : "The original stays charged; the remake is recorded as waste and printed.") : "";
  const submit = async () => {
    let r: any;
    if (kind === "remove") r = await run(() => post(`/api/orders/${order.id}/lines/${line.id}/remove`, { reason }));
    if (kind === "cancel") r = await run(() => post(`/api/orders/${order.id}/cancel`, { reason: reason || null }));
    if (kind === "discount") r = await run(() => post(`/api/orders/${order.id}/discount`, { amount, reason: reason || null }));
    if (kind === "consumption") r = await run(() => post(`/api/orders/${order.id}/consumption`, { beneficiary_id: ben, type: ctype, note: reason || null }));
    if (kind === "remake") r = await run(() => post(`/api/orders/${order.id}/lines/${line.id}/remake`, { reason }));
    if (r) onDone(r.order || r);
  };
  const needReason = kind === "remove" || kind === "remake" || (kind === "cancel" && sent);
  return (
    <Modal title={titles[kind]} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{ar ? "رجوع" : "Back"}</button>
      <button className={`btn ${kind === "cancel" || kind === "remove" ? "btn-danger" : "btn-primary"}`} disabled={busy || (needReason && !reason.trim()) || (kind === "discount" && !amount) || (kind === "consumption" && !ben)} onClick={submit}>{ar ? "تأكيد" : "Confirm"}</button></>}>
      <div className="col">
        {note && <div className="banner info small">{note}</div>}
        {line && <div style={{ fontWeight: 600 }}>{line.qty} × {pick(line)} — <Money v={line.line_total} /></div>}
        {kind === "discount" && <Field label={ar ? "قيمة الخصم (درهم)" : "Discount (AED)"}><input className="input input-lg ltr" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>}
        {kind === "consumption" && (
          <>
            <Field label={ar ? "الشخص (من القائمة المعتمدة فقط)" : "Person (approved list only)"}>
              <div className="row-wrap">{(bens.data || []).filter((b: any) => b.active && (!b.store_id || b.store_id === storeId)).map((b: any) => (
                <button key={b.id} className={`chip ${ben === b.id ? "active" : ""}`} onClick={() => setBen(b.id)}>{b.name}</button>))}</div>
            </Field>
            <Field label={ar ? "النوع" : "Type"}>
              <select className="input" value={ctype} onChange={(e) => setCtype(e.target.value)}>
                <option value="employee_meal">{ar ? "وجبة موظف" : "Employee meal"}</option>
                <option value="management">{ar ? "استهلاك إدارة / مالك" : "Management / owner"}</option>
                <option value="complimentary">{ar ? "ضيافة معتمدة" : "Complimentary"}</option>
                <option value="pay_later">{ar ? "حساب شخصي (يدفع لاحقاً)" : "Personal account (pay later)"}</option>
              </select>
            </Field>
          </>
        )}
        <Field label={ar ? "السبب" : "Reason"}><textarea className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder={kind === "cancel" ? (ar ? "مثال: العميل غادر" : "e.g. customer left") : ""} /></Field>
      </div>
    </Modal>
  );
}
