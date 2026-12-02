import { AlertOctagon, Calculator, CheckCircle2, CreditCard, FileDown, Lock, PenLine, RotateCcw, Smartphone, Wallet } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Empty, ErrorBox, Field, Loading, Money, PhotoInput, StatusBadge, errorText, useAction, useLoad } from "../components/ui";
import { ApiError, get, openFile, post } from "../lib/api";
import { dayLabel, money, num, time } from "../lib/format";
import { useI18n } from "../lib/i18n";
import { useLiveRefresh } from "../lib/live";
import { useSession } from "../lib/session";

export default function ClosingPage() {
  const { id } = useParams();
  const { storeId, device, me, canAny } = useSession();
  const { lang, pick } = useI18n();
  const ar = lang === "ar";
  const navigate = useNavigate();
  const sid = device?.store_id || storeId || (me?.stores.length === 1 ? me.stores[0].id : null);
  const canPerform = canAny("closing.perform");
  const data = useLoad(() => (id ? get<any>(`/api/closings/${id}`) : sid && canPerform ? get<any>(`/api/closings/current?store_id=${sid}`) : Promise.resolve(null)), [id, sid]);
  const history = useLoad(() => (canAny("reports.view") ? get<any[]>(`/api/closings${sid ? `?store_id=${sid}` : ""}`) : Promise.resolve([])), [sid]);
  useLiveRefresh(["order.paid", "order.updated", "cash.movement", "consumption.recorded", "closing.submitted", "closing.updated", "approval.decided"], () => { data.reload(); history.reload(); }, sid);

  if (!id && !sid) {
    return (
      <div className="col">
        <Empty title={ar ? "اختر المطعم من الأعلى" : "Choose a store at the top"} />
        <History rows={history.data || []} onOpen={(cid) => navigate(`/closing/${cid}`)} stores={me?.stores || []} />
      </div>
    );
  }
  if (data.loading && !data.data) return <Loading />;
  if (data.error) return <ErrorBox error={data.error} />;
  const c = data.data;
  return (
    <div className="col" style={{ gap: 18 }}>
      {c && (c.status === "draft" ? <Wizard c={c} reload={data.reload} /> : <Submitted c={c} reload={data.reload} />)}
      {canAny("reports.view") && <History rows={history.data || []} onOpen={(cid) => navigate(`/closing/${cid}`)} stores={me?.stores || []} />}
    </div>
  );
}

function Header({ c }: { c: any }) {
  const { lang, st } = useI18n();
  const ar = lang === "ar";
  return (
    <div className="card card-pad row between" style={{ flexWrap: "wrap", gap: 12 }}>
      <div>
        <h1>{ar ? c.store_name_ar : c.store_name_en}</h1>
        <div className="text-2">{ar ? "التاريخ" : "Date"}: <b>{dayLabel(c.business_date, lang)}</b> · {ar ? "نسخة" : "version"} {c.version}</div>
        <div className="small muted">{ar ? "بداية اليوم" : "Day opened"} {time(c.day_opened_at, lang)} · {ar ? "حالة اليوم" : "Day"}: {st(c.day_status)}</div>
      </div>
      <div className="col" style={{ alignItems: "flex-end" }}><StatusBadge s={c.status} />{c.submitted_by && <div className="small muted">{ar ? "أرسله" : "By"} {c.submitted_by}</div>}</div>
    </div>
  );
}

const STEPS = [
  ["مراجعة المفتوح", "Open items"], ["عدّ الدرج", "Count drawer"], ["ماكينات البطاقة", "Card machines"],
  ["المنصات", "Platforms"], ["المراجعة", "Review"], ["الإرسال", "Submit"],
];

function Wizard({ c, reload }: { c: any; reload: () => void }) {
  const { lang } = useI18n();
  const ar = lang === "ar";
  const [step, setStep] = useState(c.counted ? 2 : 0);
  const openCount = c.open_items.open_kitchen_orders.length + c.open_items.pending_approvals.length + c.open_items.unconfirmed_withdrawals.length;
  return (
    <>
      <Header c={c} />
      <div className="steps">
        {STEPS.map((s, i) => (
          <button key={i} className={`step ${i === step ? "active" : i < step ? "done" : ""}`} onClick={() => (i <= 1 || c.counted) && setStep(i)}>
            <div className="small">{i + 1}</div><div>{ar ? s[0] : s[1]}</div>
          </button>
        ))}
      </div>
      {step === 0 && <OpenItems c={c} next={() => setStep(c.counted ? 2 : 1)} openCount={openCount} />}
      {step === 1 && <Count c={c} reload={reload} next={() => setStep(2)} />}
      {step === 2 && <Machines c={c} reload={reload} next={() => setStep(3)} />}
      {step === 3 && <Platforms c={c} reload={reload} next={() => setStep(4)} />}
      {step === 4 && <><PaperSheet c={c} /><div className="row" style={{ justifyContent: "flex-end" }}><button className="btn btn-primary btn-lg" onClick={() => setStep(5)}>{ar ? "التالي: الإرسال" : "Next: submit"}</button></div></>}
      {step === 5 && <Submit c={c} reload={reload} goCount={() => setStep(1)} />}
    </>
  );
}

function OpenItems({ c, next, openCount }: { c: any; next: () => void; openCount: number }) {
  const { lang } = useI18n();
  const ar = lang === "ar";
  const navigate = useNavigate();
  const o = c.open_items;
  return (
    <div className="card">
      <div className="card-head"><h2>{ar ? "قبل العدّ: أشياء مفتوحة" : "Before counting: open items"}</h2></div>
      <div className="card-body col">
        {openCount === 0 ? <div className="banner good"><CheckCircle2 size={18} /><div>{ar ? "لا توجد طلبات مفتوحة أو موافقات معلقة." : "No open orders or pending approvals."}</div></div> : <>
          {o.open_kitchen_orders.length > 0 && <div className="banner high"><AlertOctagon size={18} /><div className="grow"><div className="t">{ar ? "طلبات أُرسلت للمطبخ ولم تُدفع" : "Kitchen orders not paid"}</div>
            <div className="d small">{o.open_kitchen_orders.map((x: any) => `#${x.number}${x.car_plate ? ` (${x.car_plate})` : ""} ${money(x.total)}`).join(" · ")}</div>
            <div className="d small">{ar ? "كل طلب يجب أن يُدفع أو يُسجل استهلاكاً أو يُلغى بموافقة." : "Each must be paid, settled as consumption, or cancelled with approval."}</div></div>
            <button className="btn btn-sm" onClick={() => navigate("/pos")}>{ar ? "فتح البيع" : "Open POS"}</button></div>}
          {o.pending_approvals.length > 0 && <div className="banner high"><div className="grow"><div className="t">{ar ? `${o.pending_approvals.length} طلب موافقة معلّق` : `${o.pending_approvals.length} pending approvals`}</div></div></div>}
          {o.unconfirmed_withdrawals.length > 0 && <div className="banner high"><Wallet size={18} /><div className="grow"><div className="t">{ar ? "سحوبات غير مؤكدة" : "Unconfirmed withdrawals"}</div><div className="d small">{ar ? "تُحسب عجزاً حتى يؤكدها الشريك." : "Counted as shortage until the partner confirms."} {o.unconfirmed_withdrawals.map((m: any) => money(m.amount)).join(" · ")}</div></div></div>}
        </>}
        <div className="kv"><dt>{ar ? "داخل الدرج أمس" : "Cash in drawer yesterday"}</dt><dd><Money v={c.figures.opening_cash} /></dd></div>
        <div className="row" style={{ justifyContent: "flex-end" }}><button className="btn btn-primary btn-lg" onClick={next}>{ar ? "التالي" : "Next"}</button></div>
      </div>
    </div>
  );
}

function Count({ c, reload, next }: { c: any; reload: () => void; next: () => void }) {
  const { lang } = useI18n();
  const ar = lang === "ar";
  const { busy, run } = useAction();
  const [q, setQ] = useState<Record<string, string>>(() => Object.fromEntries(c.denominations.map((d: string) => [d, c.count_breakdown?.[d] ? String(c.count_breakdown[d]) : ""])));
  const total = useMemo(() => c.denominations.reduce((s: number, d: string) => s + num(d) * num(q[d]), 0), [q, c.denominations]);
  const submit = async () => {
    const breakdown = Object.fromEntries(Object.entries(q).filter(([, v]) => num(v) > 0).map(([k, v]) => [k, Math.floor(num(v))]));
    const r = await run(() => post(`/api/closings/${c.id}/count`, { breakdown }));
    if (r) { reload(); next(); }
  };
  return (
    <div className="card">
      <div className="card-head"><div className="row"><Calculator size={18} /><h2>{ar ? "داخل الدرج الآن — عدّ أعمى" : "Cash in drawer now — blind count"}</h2></div></div>
      <div className="card-body col">
        <div className="banner info small"><Lock size={16} /><div>{ar ? "المبلغ المتوقع مخفي حتى تُرسل العدّ. بعد الإرسال لا يمكن تعديل العدّ، وأي إعادة عدّ تُسجَّل كعدّ جديد." : "The expected amount stays hidden until you submit. After that the count cannot be edited; a recount is recorded as a new count."}</div></div>
        {c.counted && <div className="banner high small">{ar ? `تم العدّ مسبقاً (${money(c.counted_cash)}). هذا سيكون إعادة عدّ مسجلة.` : `Already counted (${money(c.counted_cash)}). This will be a recorded recount.`}</div>}
        <div className="denoms">
          {c.denominations.map((d: string) => (
            <div key={d} className="denom">
              <span className="face num">{num(d) < 1 ? `${num(d) * 100}f` : d}</span>
              <span className="muted">×</span>
              <input className="input ltr" inputMode="numeric" value={q[d]} onChange={(e) => setQ({ ...q, [d]: e.target.value.replace(/[^0-9]/g, "") })} aria-label={d} />
              <span className="small muted num grow" style={{ textAlign: "end" }}>{money(num(d) * num(q[d]))}</span>
            </div>
          ))}
        </div>
        <div className="row between"><div className="big-block">{ar ? "المجموع" : "Total"}: <Money v={total} /></div>
          <button className="btn btn-primary btn-lg" disabled={busy} onClick={submit}>{ar ? "إرسال العدّ" : "Submit count"}</button></div>
      </div>
    </div>
  );
}

function Machines({ c, reload, next }: { c: any; reload: () => void; next: () => void }) {
  const { lang } = useI18n();
  const ar = lang === "ar";
  return (
    <div className="card">
      <div className="card-head"><div className="row"><CreditCard size={18} /><h2>{ar ? "ماكينة — تقرير Z لكل ماكينة" : "Card machines — Z report per machine"}</h2></div></div>
      <div className="card-body col">
        <div className="small muted">{ar ? "اطبع تقرير Z من كل ماكينة وصوّره وأدخل الإجمالي وعدد العمليات كما هو مطبوع." : "Print each machine's Z report, photograph it, and type the total and transaction count exactly as printed."}</div>
        {c.figures.machines.length === 0 && <Empty title={ar ? "لا توجد ماكينات معرّفة لهذا المطعم" : "No card machines set up for this store"} />}
        {c.figures.machines.map((m: any) => <ZRow key={m.terminal_id} c={c} m={m} reload={reload} />)}
        <div className="row" style={{ justifyContent: "flex-end" }}><button className="btn btn-primary btn-lg" onClick={next}>{ar ? "التالي" : "Next"}</button></div>
      </div>
    </div>
  );
}

function ZRow({ c, m, reload }: { c: any; m: any; reload: () => void }) {
  const { lang } = useI18n();
  const ar = lang === "ar";
  const { busy, run } = useAction();
  const [total, setTotal] = useState("");
  const [count, setCount] = useState("");
  const [batch, setBatch] = useState("");
  const [photo, setPhoto] = useState<string | null>(null);
  const done = m.z_total !== null && m.z_total !== undefined;
  return (
    <div className="paper">
      <h4 className="row between"><span>{m.name} {m.tid && <span className="small muted">TID {m.tid}</span>}</span>{done && <span className="badge good"><CheckCircle2 size={12} />{money(m.z_total)}</span>}</h4>
      {done ? (
        <div className="card-body small">{ar ? "الإجمالي" : "Total"} <b className="num">{money(m.z_total)}</b> · {ar ? "العمليات" : "Transactions"} <b>{m.z_count}</b>{m.recorded_total !== undefined && m.recorded_total !== null && <> · {ar ? "المسجل في النظام" : "Recorded"} <b className="num">{money(m.recorded_total)}</b> ({m.recorded_count})</>}</div>
      ) : (
        <div className="card-body col">
          <div className="grid grid-3">
            <Field label={ar ? "إجمالي تقرير Z" : "Z total"}><input className="input input-lg ltr" inputMode="decimal" value={total} onChange={(e) => setTotal(e.target.value)} /></Field>
            <Field label={ar ? "عدد العمليات" : "Transactions"}><input className="input input-lg ltr" inputMode="numeric" value={count} onChange={(e) => setCount(e.target.value)} /></Field>
            <Field label={ar ? "رقم الدفعة (Batch)" : "Batch no."}><input className="input input-lg ltr" value={batch} onChange={(e) => setBatch(e.target.value)} /></Field>
          </div>
          <div className="row between"><PhotoInput value={photo} onChange={setPhoto} storeId={c.store_id} label={ar ? "صورة تقرير Z" : "Z report photo"} />
            <button className="btn btn-primary" disabled={busy || !total} onClick={() => run(() => post(`/api/closings/${c.id}/z-reports`, { terminal_id: m.terminal_id, total, txn_count: Number(count || 0), batch_no: batch || null, photo_file_id: photo }).then(reload))}>{ar ? "حفظ" : "Save"}</button></div>
        </div>
      )}
    </div>
  );
}

function Platforms({ c, reload, next }: { c: any; reload: () => void; next: () => void }) {
  const { lang, pick } = useI18n();
  const ar = lang === "ar";
  return (
    <div className="card">
      <div className="card-head"><div className="row"><Smartphone size={18} /><h2>{ar ? "المنصات — طلبات، نون، بينز" : "Platforms — Talabat, Noon, BeanZ"}</h2></div></div>
      <div className="card-body col">
        <div className="small muted">{ar ? "من جهاز كل منصة: إجمالي اليوم وعدد الطلبات. اتركها فارغة إذا لم يكن هناك طلبات." : "From each platform's device: the day total and order count. Leave empty if none."}</div>
        {c.figures.platforms.map((p: any) => <PlatformRow key={p.platform} c={c} p={p} reload={reload} label={pick(p.label)} />)}
        <div className="row" style={{ justifyContent: "flex-end" }}><button className="btn btn-primary btn-lg" onClick={next}>{ar ? "التالي" : "Next"}</button></div>
      </div>
    </div>
  );
}

function PlatformRow({ c, p, reload, label }: { c: any; p: any; reload: () => void; label: string }) {
  const { lang } = useI18n();
  const ar = lang === "ar";
  const { busy, run } = useAction();
  const [total, setTotal] = useState("");
  const [count, setCount] = useState("");
  const [photo, setPhoto] = useState<string | null>(null);
  const done = p.entered_total !== null && p.entered_total !== undefined;
  return (
    <div className="paper">
      <h4 className="row between"><span>{label}</span>{done && <span className="badge good">{money(p.entered_total)} · {p.entered_count}</span>}</h4>
      {!done && (
        <div className="card-body row-wrap">
          <input className="input ltr" style={{ maxWidth: 160 }} placeholder={ar ? "الإجمالي" : "Total"} inputMode="decimal" value={total} onChange={(e) => setTotal(e.target.value)} />
          <input className="input ltr" style={{ maxWidth: 120 }} placeholder={ar ? "عدد الطلبات" : "Orders"} inputMode="numeric" value={count} onChange={(e) => setCount(e.target.value)} />
          <PhotoInput value={photo} onChange={setPhoto} storeId={c.store_id} label={ar ? "صورة" : "Photo"} />
          <button className="btn btn-primary" disabled={busy || !total} onClick={() => run(() => post(`/api/closings/${c.id}/platforms`, { platform: p.platform, total, order_count: Number(count || 0), photo_file_id: photo }).then(reload))}>{ar ? "حفظ" : "Save"}</button>
        </div>
      )}
    </div>
  );
}

/** The paper sheet, in its familiar order, calculated by SALMA. */
function PaperSheet({ c }: { c: any }) {
  const { lang, st, pick } = useI18n();
  const ar = lang === "ar";
  const f = c.figures;
  const r = c.registers;
  const [showReceipts, setShowReceipts] = useState(false);
  return (
    <div className="grid grid-2">
      <div className="paper card">
        <h4>{ar ? "فواتير اليوم" : "Cash-outs (daily invoices)"}</h4>
        <table className="table"><tbody>
          {r.cash_outs.length === 0 && <tr><td className="muted">—</td></tr>}
          {r.cash_outs.map((m: any, i: number) => (
            <tr key={m.id}><td className="small muted">{i + 1}</td><td>{ar ? m.type_label[0] : m.type_label[1]}<div className="small muted">{m.supplier_name || m.person_name || m.description}</div></td>
              <td><StatusBadge s={m.status} />{m.payment_method !== "cash" && <span className="badge">{m.payment_method}</span>}</td><td className="n num">{money(m.amount)}</td></tr>))}
        </tbody><tfoot><tr><td colSpan={3}>{ar ? "الإجمالي (نقدي)" : "Total (cash)"}</td><td className="n num">{money(num(f.cashouts) + num(f.withdrawals_confirmed))}</td></tr></tfoot></table>
      </div>
      <div className="paper card">
        <h4>{ar ? "مبيعات اليوم (الاستهلاك بالأسماء)" : "Named consumption"}</h4>
        <table className="table"><tbody>
          {r.consumption.length === 0 && <tr><td className="muted">—</td></tr>}
          {r.consumption.map((x: any, i: number) => (
            <tr key={x.id}><td className="small muted">{i + 1}</td><td>{x.beneficiary}<div className="small muted">{x.items}</div></td><td><StatusBadge s={x.status} /></td><td className="n num">{money(x.amount)}</td></tr>))}
        </tbody><tfoot><tr><td colSpan={3}>{ar ? "الإجمالي" : "Total"}</td><td className="n num">{money(f.consumption_total)}</td></tr></tfoot></table>
      </div>
      <div className="paper card">
        <h4>{ar ? "صافي مبيع اليوم" : "Net sales of the day"}</h4>
        <table className="table"><tbody>
          {c.revealed ? <>
            <Row l={ar ? "إجمالي المبيعات" : "Gross sales"} v={f.gross_sales} />
            <Row l={ar ? "الخصومات" : "Discounts"} v={f.discounts} />
            <Row l={ar ? "المرتجعات" : "Refunds"} v={f.refunds} />
            <Row l={ar ? "صافي مبيع اليوم" : "Net sales"} v={f.net_sales} strong />
            <Row l={ar ? "كاش" : "Cash"} v={f.cash_sales} />
            <Row l={ar ? "بطاقة" : "Card"} v={f.card_sales} />
            <Row l={ar ? "منصات" : "Platforms"} v={f.platform_sales} />
            <Row l={ar ? "ضريبة القيمة المضافة 5%" : "VAT 5%"} v={f.vat} />
          </> : <tr><td className="muted">{ar ? "تظهر بعد العدّ" : "Shown after the count"}</td></tr>}
        </tbody></table>
      </div>
      <div className="paper card">
        <h4>{ar ? "الدرج" : "Drawer"}</h4>
        <table className="table"><tbody>
          <Row l={ar ? "داخل الدرج أمس" : "Opening (yesterday)"} v={f.opening_cash} />
          {c.revealed && <>
            <Row l={ar ? "+ مبيعات كاش" : "+ cash sales"} v={f.cash_sales} />
            <Row l={ar ? "+ إيداعات" : "+ pay-ins"} v={f.payins} />
            <Row l={ar ? "− مرتجعات كاش" : "− cash refunds"} v={f.cash_refunds} />
            <Row l={ar ? "− فواتير اليوم" : "− cash-outs"} v={f.cashouts} />
            <Row l={ar ? "− سحوبات مؤكدة" : "− confirmed withdrawals"} v={f.withdrawals_confirmed} />
            <Row l={ar ? "المتوقع" : "Expected"} v={f.expected_cash} strong />
            <Row l={ar ? "داخل الدرج الآن" : "Counted now"} v={f.counted_cash} strong />
            <Row l={ar ? "الفرق" : "Variance"} v={f.variance} strong tone={num(f.variance) < -num(c.tolerance) ? "bad" : num(f.variance) > num(c.tolerance) ? "warn" : "ok"} />
            {num(f.withdrawals_unconfirmed) > 0 && <Row l={ar ? "سحوبات غير مؤكدة (غير مخصومة)" : "Unconfirmed withdrawals (not deducted)"} v={f.withdrawals_unconfirmed} tone="warn" />}
          </>}
        </tbody></table>
      </div>
      <div className="paper card">
        <h4>{ar ? "ماكينة" : "Card machines"}</h4>
        <table className="table"><tbody>
          {f.machines.map((m: any) => <tr key={m.terminal_id}><td>{m.name}</td><td className="n num">{money(m.z_total)}</td>{c.revealed && m.recorded_total !== undefined && <td className="n small muted num">{ar ? "مسجل" : "rec."} {money(m.recorded_total)}</td>}</tr>)}
        </tbody></table>
      </div>
      <div className="paper card">
        <h4>{ar ? "المنصات" : "Platforms"}</h4>
        <table className="table"><tbody>
          {f.platforms.map((p: any) => <tr key={p.platform}><td>{pick(p.label)}</td><td className="n num">{money(p.entered_total)}</td><td className="n small">{p.entered_count ?? "—"}</td></tr>)}
        </tbody></table>
      </div>
      <div className="paper card" style={{ gridColumn: "1 / -1" }}>
        <h4 className="row between"><span>{ar ? "سجل الفواتير" : "Receipt register"} ({r.receipts.length})</span><button className="btn btn-sm" onClick={() => setShowReceipts(!showReceipts)}>{showReceipts ? (ar ? "إخفاء" : "Hide") : (ar ? "عرض" : "Show")}</button></h4>
        {showReceipts && <div className="table-wrap"><table className="table"><thead><tr><th>{ar ? "الفاتورة" : "Receipt"}</th><th>{ar ? "الطلب" : "Order"}</th><th>{ar ? "الوقت" : "Time"}</th><th>{ar ? "الموظف" : "Employee"}</th><th>{ar ? "السيارة" : "Car"}</th><th>{ar ? "الدفع" : "Paid by"}</th><th className="n">{ar ? "المبلغ" : "Amount"}</th></tr></thead>
          <tbody>{r.receipts.map((x: any) => <tr key={x.receipt_number}><td className="num small">{x.receipt_number}</td><td>{x.order_number ?? ""}</td><td className="small">{time(x.time, lang)}</td><td className="small">{x.employee}</td><td className="small">{x.car_plate || ""}</td><td className="small">{(x.methods || []).join(", ")}{x.cancelled && <span className="badge critical">{st("cancelled")}</span>}</td><td className="n num">{money(x.amount)}</td></tr>)}</tbody></table></div>}
      </div>
    </div>
  );
}

function Row({ l, v, strong, tone }: { l: string; v: any; strong?: boolean; tone?: "ok" | "bad" | "warn" }) {
  const color = tone === "bad" ? "var(--critical)" : tone === "warn" ? "var(--high)" : tone === "ok" ? "var(--good)" : undefined;
  return <tr><td style={strong ? { fontWeight: 600 } : undefined}>{l}</td><td className="n num" style={{ fontWeight: strong ? 700 : 400, color }}>{money(v)}</td></tr>;
}

function Submit({ c, reload, goCount }: { c: any; reload: () => void; goCount: () => void }) {
  const { lang } = useI18n();
  const ar = lang === "ar";
  const navigate = useNavigate();
  const [declared, setDeclared] = useState("");
  const [explanation, setExplanation] = useState("");
  const [blocked, setBlocked] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const submit = async (force: boolean) => {
    setBusy(true); setErr(null);
    try {
      await post(`/api/closings/${c.id}/submit`, { declared_net_sales: declared || null, explanation: explanation || null, force });
      reload();
    } catch (e) {
      if (e instanceof ApiError && e.detail.code === "closing_blocked") setBlocked(e.detail);
      else setErr(errorText(e, lang));
    } finally { setBusy(false); }
  };
  return (
    <div className="card">
      <div className="card-head"><div className="row"><PenLine size={18} /><h2>{ar ? "الإرسال والتوقيع" : "Submit and sign"}</h2></div></div>
      <div className="card-body col">
        {blocked && (
          <div className="banner critical" style={{ flexDirection: "column" }}>
            <div className="row"><AlertOctagon size={22} /><div className="t" style={{ fontSize: 17 }}>{ar ? blocked.ar : blocked.en}</div></div>
            {blocked.causes?.length > 0 && <div className="d"><b>{ar ? "أسباب محتملة:" : "Likely causes:"}</b><ul style={{ margin: "4px 0" }}>{blocked.causes.map((x: any, i: number) => <li key={i}>{ar ? x.ar : x.en}</li>)}</ul></div>}
            <div className="row-wrap">
              <button className="btn btn-sm" onClick={goCount}><RotateCcw size={14} />{ar ? "إعادة العدّ" : "Recount"}</button>
              <button className="btn btn-sm" onClick={() => navigate("/cash")}><Wallet size={14} />{ar ? "إضافة مصروف ناقص (بإثبات)" : "Add a missing documented cash-out"}</button>
            </div>
          </div>
        )}
        <Field label={ar ? "صافي المبيعات حسب رأيك (اختياري)" : "Net sales as you believe (optional)"} hint={ar ? "لا يغيّر أي حساب. النظام يقارنه بالمحسوب وينبّه إذا اختلف." : "Never changes any calculation. SALMA compares it and alerts if different."}>
          <input className="input ltr" inputMode="decimal" value={declared} onChange={(e) => setDeclared(e.target.value)} />
        </Field>
        <Field label={ar ? "ملاحظات / شرح (إلزامي عند وجود عجز أو استثناء)" : "Notes / explanation (required with a shortage or exception)"}>
          <textarea className="input" value={explanation} onChange={(e) => setExplanation(e.target.value)} />
        </Field>
        {err && <div className="banner critical">{err}</div>}
        <div className="row" style={{ justifyContent: "flex-end", flexWrap: "wrap" }}>
          {blocked && <button className="btn btn-danger btn-lg" disabled={busy || !explanation.trim()} onClick={() => submit(true)}>{ar ? "إرسال مع تسجيل العجز / الاستثناء" : "Submit with recorded shortage / exception"}</button>}
          <button className="btn btn-primary btn-lg" disabled={busy} onClick={() => submit(false)}>{ar ? "إرسال التقفيل" : "Submit closing"}</button>
        </div>
        {blocked && <div className="small muted">{ar ? "الإرسال مع العجز يسجّل العجز باسم الكاشير بشكل دائم ويرسل تنبيهاً حرجاً للمالك." : "Submitting with a shortage records it permanently against the cashier and sends a critical alert to the owner."}</div>}
      </div>
    </div>
  );
}

function Submitted({ c, reload }: { c: any; reload: () => void }) {
  const { lang } = useI18n();
  const ar = lang === "ar";
  const { me, can } = useSession();
  const { busy, run } = useAction();
  const navigate = useNavigate();
  const [note, setNote] = useState("");
  const f = c.figures;
  const short = num(f.variance) < -num(c.tolerance);
  return (
    <>
      <Header c={c} />
      <div className={`banner ${c.status === "submitted_ok" || c.status === "acknowledged" ? "good" : short ? "critical" : "high"}`}>
        {c.status === "submitted_ok" || c.status === "acknowledged" ? <CheckCircle2 size={20} /> : <AlertOctagon size={20} />}
        <div className="grow">
          <div className="t">{ar ? "المتوقع" : "Expected"} <span className="num">{money(f.expected_cash)}</span> · {ar ? "المعدود" : "Counted"} <span className="num">{money(f.counted_cash)}</span> · {ar ? "الفرق" : "Variance"} <span className="num">{money(f.variance)}</span></div>
          {c.explanation && <div className="d small">{c.explanation}</div>}
          {c.acknowledged_by && <div className="d small">{ar ? "اعتمده" : "Acknowledged by"} {c.acknowledged_by} {c.ack_note ? `— ${c.ack_note}` : ""}</div>}
        </div>
        <button className="btn btn-sm" onClick={() => run(() => openFile(`/api/closings/${c.id}/pdf`))}><FileDown size={15} />PDF</button>
      </div>
      <PaperSheet c={c} />
      {(me?.user.is_master || can("approve.shortage", c.store_id) || can("closing.review", c.store_id)) && c.status !== "superseded" && (
        <div className="card card-pad col">
          <Field label={ar ? "ملاحظة المالك / المراجع" : "Owner / reviewer note"}><input className="input" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
          <div className="row-wrap">
            {["submitted_ok", "submitted_surplus", "submitted_exceptions"].includes(c.status) && (me?.user.is_master || can("approve.shortage", c.store_id)) &&
              <button className="btn btn-primary" disabled={busy} onClick={() => run(() => post(`/api/closings/${c.id}/acknowledge`, { note }).then(reload), ar ? "تم الاعتماد" : "Acknowledged")}><CheckCircle2 size={16} />{ar ? "اعتماد التقفيل" : "Acknowledge"}</button>}
            {c.status === "submitted_shortage" && <button className="btn" onClick={() => navigate("/approvals")}>{ar ? "اعتماد العجز من الموافقات" : "Clear the shortage in Approvals"}</button>}
            {can("closing.review", c.store_id) && <button className="btn" disabled={busy || !note.trim()} onClick={() => run(() => post(`/api/closings/${c.id}/revise`, { note }).then((n: any) => navigate(`/closing/${n.id}`)), ar ? "أُنشئت نسخة تصحيح" : "Correction version created")}><RotateCcw size={16} />{ar ? "نسخة تصحيح" : "Correction version"}</button>}
          </div>
        </div>
      )}
    </>
  );
}

function History({ rows, onOpen, stores }: { rows: any[]; onOpen: (id: number) => void; stores: any[] }) {
  const { lang, pick } = useI18n();
  const ar = lang === "ar";
  if (!rows.length) return null;
  return (
    <div className="card">
      <div className="card-head"><h3>{ar ? "سجل التقفيلات" : "Closing history"}</h3></div>
      <div className="table-wrap"><table className="table">
        <thead><tr><th>{ar ? "التاريخ" : "Date"}</th><th>{ar ? "المطعم" : "Store"}</th><th>{ar ? "الحالة" : "Status"}</th><th className="n">{ar ? "صافي المبيعات" : "Net sales"}</th><th className="n">{ar ? "المتوقع" : "Expected"}</th><th className="n">{ar ? "المعدود" : "Counted"}</th><th className="n">{ar ? "الفرق" : "Variance"}</th><th>{ar ? "أرسله" : "By"}</th></tr></thead>
        <tbody>{rows.map((x) => (
          <tr key={x.id} className="clickable" onClick={() => onOpen(x.id)}>
            <td className="nowrap">{x.business_date}{x.version > 1 && <span className="small muted"> v{x.version}</span>}</td>
            <td className="small">{pick(stores.find((s) => s.id === x.store_id))}</td>
            <td><StatusBadge s={x.status} /></td>
            <td className="n num">{money(x.net_sales)}</td><td className="n num">{money(x.expected_cash)}</td><td className="n num">{money(x.counted_cash)}</td>
            <td className="n num" style={{ color: num(x.variance) < -5 ? "var(--critical)" : undefined }}>{money(x.variance)}</td>
            <td className="small">{x.submitted_by || "—"}</td>
          </tr>))}</tbody></table></div>
    </div>
  );
}
