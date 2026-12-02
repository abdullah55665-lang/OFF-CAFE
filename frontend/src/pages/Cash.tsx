import { ArrowDownToLine, Banknote, BriefcaseBusiness, Clock, Fuel, HandCoins, LogIn, LogOut, ShoppingBasket, Truck, UserRound, Users, UtensilsCrossed, Wallet } from "lucide-react";
import { useState } from "react";
import { Empty, Field, Loading, Money, PhotoInput, StatusBadge, StepUp, useAction, useLoad } from "../components/ui";
import { get, post } from "../lib/api";
import { money, time } from "../lib/format";
import { useI18n } from "../lib/i18n";
import { useLiveRefresh } from "../lib/live";
import { useSession } from "../lib/session";

const TYPES: { id: string; icon: React.ReactNode; ar: string; en: string }[] = [
  { id: "supplier_purchase", icon: <ShoppingBasket size={18} />, ar: "مشتريات مورد", en: "Supplier purchase" },
  { id: "operating_expense", icon: <Fuel size={18} />, ar: "مصروف تشغيلي", en: "Operating expense" },
  { id: "overtime", icon: <Clock size={18} />, ar: "أوفر تايم", en: "Overtime" },
  { id: "wage", icon: <BriefcaseBusiness size={18} />, ar: "راتب / أجر", en: "Wage" },
  { id: "advance", icon: <HandCoins size={18} />, ar: "سلفة", en: "Advance" },
  { id: "reimbursement", icon: <UserRound size={18} />, ar: "تعويض موظف", en: "Reimbursement" },
  { id: "withdrawal", icon: <Wallet size={18} />, ar: "سحب مالك / شريك", en: "Owner/partner withdrawal" },
  { id: "supplier_payment", icon: <Truck size={18} />, ar: "سداد رصيد مورد", en: "Supplier balance payment" },
  { id: "float_adjust", icon: <Banknote size={18} />, ar: "تعديل فكة", en: "Change adjustment" },
  { id: "pay_in", icon: <ArrowDownToLine size={18} />, ar: "إيداع في الدرج", en: "Pay-in" },
];

export default function CashPage() {
  const { lang, t } = useI18n();
  const { storeId, device, me, can } = useSession();
  const ar = lang === "ar";
  const sid = device?.store_id || storeId || me?.stores[0]?.id;
  const canRecord = !!sid && can("cash.record", sid) && device?.kind !== "personal";
  const list = useLoad(() => (sid ? get<any[]>(`/api/cash/movements?store_id=${sid}`) : Promise.resolve([])), [sid]);
  const mine = useLoad(() => get<any[]>("/api/cash/my-withdrawals"), []);
  const shifts = useLoad(() => (sid && canRecord ? get<any[]>(`/api/shifts?store_id=${sid}`) : Promise.resolve([])), [sid, canRecord]);
  useLiveRefresh(["cash.movement", "approval.decided", "shift.changed"], () => { list.reload(); mine.reload(); shifts.reload(); }, sid);
  const myShift = (shifts.data || []).find((s) => s.user_id === me?.user.id && s.status === "open");
  const { run } = useAction();
  const [confirming, setConfirming] = useState<any>(null);
  const pendingMine = (mine.data || []).filter((m) => m.status === "unconfirmed");

  return (
    <div className="col" style={{ gap: 18 }}>
      {pendingMine.length > 0 && (
        <div className="card">
          <div className="card-head"><h2>{ar ? "سحوبات باسمك تحتاج تأكيدك" : "Withdrawals in your name to confirm"}</h2></div>
          <div className="card-body col">
            {pendingMine.map((m) => (
              <div key={m.id} className="alert-card high"><span className="stripe" />
                <div className="grow"><b><Money v={m.amount} /></b> <span className="small muted">{m.business_date} · {ar ? "سجّله" : "by"} {m.created_by_name}</span></div>
                <button className="btn btn-primary btn-sm" onClick={() => setConfirming(m)}>{t("confirm")}</button>
              </div>))}
            <div className="small muted">{ar ? "السحب غير المؤكد يُحسب عجزاً في الدرج حتى تؤكده بنفسك. هذا يمنع كتابة «البوس أخذ» لتغطية نقص." : "An unconfirmed withdrawal counts as a shortage until you confirm it, so nobody can write 'the boss took it' to cover a gap."}</div>
          </div>
        </div>
      )}

      {canRecord && (
        <div className="card card-pad row between">
          <div className="row"><Users size={18} /><div><b>{ar ? "ورديتي" : "My shift"}</b><div className="small muted">{myShift ? `${ar ? "بدأت" : "Started"} ${time(myShift.opened_at, lang)}` : (ar ? "لم تبدأ الوردية" : "Not started")}</div></div></div>
          {myShift ? <button className="btn" onClick={() => run(() => post(`/api/shifts/${myShift.id}/close`, {}).then(shifts.reload), ar ? "تم إنهاء الوردية" : "Shift closed")}><LogOut size={16} />{ar ? "إنهاء الوردية" : "End shift"}</button>
            : <button className="btn btn-primary" onClick={() => run(() => post("/api/shifts/open", { store_id: sid }).then(shifts.reload), ar ? "بدأت الوردية" : "Shift started")}><LogIn size={16} />{ar ? "بدء الوردية" : "Start shift"}</button>}
        </div>
      )}

      {canRecord && <MovementForm storeId={sid!} onSaved={list.reload} />}

      <div className="card">
        <div className="card-head"><h2>{ar ? "فواتير اليوم (حركات الدرج)" : "Today's cash-outs and pay-ins"}</h2></div>
        {list.loading && !list.data ? <Loading /> : (list.data || []).length === 0 ? <Empty /> : (
          <div className="table-wrap"><table className="table">
            <thead><tr><th>{ar ? "النوع" : "Type"}</th><th>{ar ? "التفاصيل" : "Details"}</th><th>{ar ? "الدفع" : "Paid by"}</th><th>{t("employee")}</th><th>{t("status")}</th><th className="n">{t("amount")}</th></tr></thead>
            <tbody>{(list.data || []).map((m) => (
              <tr key={m.id}>
                <td>{ar ? m.type_label[0] : m.type_label[1]}{m.after_count && <div><span className="badge high">{ar ? "بعد العدّ" : "after count"}</span></div>}</td>
                <td className="small">{m.supplier_name || m.person_name || ""} {m.invoice_no ? `#${m.invoice_no}` : ""} {m.description || ""}{!m.has_evidence && ["supplier_purchase", "operating_expense", "reimbursement"].includes(m.type) && <div><span className="badge medium">{ar ? "بدون صورة" : "no photo"}</span></div>}</td>
                <td className="small">{m.payment_method === "cash" ? (ar ? "من الدرج" : "drawer") : m.payment_method}</td>
                <td className="small">{m.created_by_name}<div className="muted">{time(m.created_at, lang)}</div></td>
                <td><StatusBadge s={m.status} /></td>
                <td className="n"><span className="num">{m.direction === "in" ? "+" : "-"}{money(m.amount)}</span></td>
              </tr>))}</tbody></table></div>
        )}
      </div>

      {confirming && (
        <StepUp title={ar ? `تأكيد سحب ${money(confirming.amount)} درهم` : `Confirm withdrawal of AED ${money(confirming.amount)}`} onClose={() => setConfirming(null)}
          onConfirm={(secret) => run(() => post(`/api/cash/movements/${confirming.id}/confirm`, { secret }), ar ? "تم التأكيد" : "Confirmed").then((r) => { if (r) { mine.reload(); list.reload(); } return r; })} />
      )}
    </div>
  );
}

function MovementForm({ storeId, onSaved }: { storeId: number; onSaved: () => void }) {
  const { lang } = useI18n();
  const ar = lang === "ar";
  const { busy, run } = useAction();
  const people = useLoad(() => get<any[]>("/api/admin/people"), []);
  const suppliers = useLoad(() => get<any[]>("/api/admin/suppliers"), []);
  const empty = { type: "supplier_purchase", amount: "", payment_method: "cash", description: "", supplier_name: "", invoice_no: "", invoice_total: "", vat_amount: "", person_user_id: "", person_name: "", photo_file_id: null as string | null };
  const [f, setF] = useState(empty);
  const set = (k: string, v: any) => setF((x) => ({ ...x, [k]: v }));
  const personTypes = ["wage", "overtime", "advance", "reimbursement"];
  const save = async () => {
    const body: any = { store_id: storeId, type: f.type, amount: f.amount, payment_method: f.payment_method, description: f.description || null, photo_file_id: f.photo_file_id };
    if (f.type.startsWith("supplier")) Object.assign(body, { supplier_name: f.supplier_name, invoice_no: f.invoice_no || null, invoice_total: f.invoice_total || null, vat_amount: f.vat_amount || null });
    if (personTypes.includes(f.type) || f.type === "withdrawal") Object.assign(body, { person_user_id: f.person_user_id ? Number(f.person_user_id) : null, person_name: f.person_name || null });
    const r = await run(() => post("/api/cash/movements", body));
    if (r) { setF({ ...empty, type: f.type }); onSaved(); }
  };
  const partners = (people.data || []).filter((p) => p.is_partner);
  return (
    <div className="card">
      <div className="card-head"><h2>{ar ? "تسجيل مصروف أو حركة درج" : "Record an expense or drawer movement"}</h2></div>
      <div className="card-body col">
        <div className="type-grid">
          {TYPES.map((tp) => <button key={tp.id} className={`type-btn ${f.type === tp.id ? "active" : ""}`} onClick={() => set("type", tp.id)}>{tp.icon}<span>{ar ? tp.ar : tp.en}</span></button>)}
        </div>
        <div className="grid grid-3">
          <Field label={ar ? "المبلغ المدفوع (درهم)" : "Amount paid (AED)"}><input className="input input-lg ltr" inputMode="decimal" value={f.amount} onChange={(e) => set("amount", e.target.value)} /></Field>
          {!["withdrawal", "pay_in", "advance", "float_adjust"].includes(f.type) && (
            <Field label={ar ? "طريقة الدفع" : "Paid with"} hint={ar ? "فقط الكاش يُخصم من الدرج" : "Only cash reduces the drawer"}>
              <select className="input" value={f.payment_method} onChange={(e) => set("payment_method", e.target.value)}>
                <option value="cash">{ar ? "كاش من الدرج" : "Cash from drawer"}</option><option value="card">{ar ? "بطاقة" : "Card"}</option><option value="bank">{ar ? "تحويل" : "Bank"}</option>
              </select></Field>
          )}
          {f.type.startsWith("supplier") && <>
            <Field label={ar ? "المورد" : "Supplier"}><input className="input" list="suppliers" value={f.supplier_name} onChange={(e) => set("supplier_name", e.target.value)} />
              <datalist id="suppliers">{(suppliers.data || []).map((s) => <option key={s.id} value={s.name} />)}</datalist></Field>
            <Field label={ar ? "رقم الفاتورة" : "Invoice no."}><input className="input ltr" value={f.invoice_no} onChange={(e) => set("invoice_no", e.target.value)} /></Field>
            {f.type === "supplier_purchase" && <Field label={ar ? "إجمالي الفاتورة" : "Invoice total"} hint={ar ? "إذا دفعت أقل يبقى رصيد على المورد" : "If you paid less, the rest stays as supplier balance"}><input className="input ltr" inputMode="decimal" value={f.invoice_total} onChange={(e) => set("invoice_total", e.target.value)} /></Field>}
            {f.type === "supplier_purchase" && <Field label={ar ? "الضريبة في الفاتورة" : "VAT on invoice"}><input className="input ltr" inputMode="decimal" value={f.vat_amount} onChange={(e) => set("vat_amount", e.target.value)} /></Field>}
          </>}
          {personTypes.includes(f.type) && (
            <Field label={ar ? "الموظف" : "Employee"}>
              <select className="input" value={f.person_user_id} onChange={(e) => set("person_user_id", e.target.value)}>
                <option value="">{ar ? "— اختر أو اكتب الاسم أدناه —" : "— choose or type below —"}</option>
                {(people.data || []).map((p) => <option key={p.id} value={p.id}>{p.full_name}</option>)}
              </select>
              {!f.person_user_id && <input className="input" placeholder={ar ? "اسم الشخص" : "Person's name"} value={f.person_name} onChange={(e) => set("person_name", e.target.value)} />}
            </Field>
          )}
          {f.type === "withdrawal" && (
            <Field label={ar ? "الشريك الذي أخذ المبلغ" : "Partner who took the cash"} hint={ar ? "يبقى السحب «غير مؤكد» حتى يؤكده الشريك من جهازه" : "Stays 'unconfirmed' until the partner confirms on his device"}>
              <select className="input" value={f.person_user_id} onChange={(e) => set("person_user_id", e.target.value)}>
                <option value="">—</option>{partners.map((p) => <option key={p.id} value={p.id}>{p.full_name}</option>)}
              </select></Field>
          )}
          <Field label={ar ? "الوصف" : "Description"}><input className="input" value={f.description} onChange={(e) => set("description", e.target.value)} /></Field>
        </div>
        <div className="row between">
          <PhotoInput value={f.photo_file_id} onChange={(id) => set("photo_file_id", id)} storeId={storeId} />
          <button className="btn btn-primary btn-lg" disabled={busy || !f.amount} onClick={save}>{ar ? "حفظ" : "Save"}</button>
        </div>
      </div>
    </div>
  );
}
