import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Bars, Columns, Empty, ErrorBox, Field, Loading, Money, Tabs, useLoad } from "../components/ui";
import { get } from "../lib/api";
import { money, num, todayISO } from "../lib/format";
import { useI18n } from "../lib/i18n";
import { useSession } from "../lib/session";

type Tab = "sales" | "money" | "pnl" | "loyverse";

export default function ReportsPage() {
  const { lang } = useI18n();
  const { storeId } = useSession();
  const [params] = useSearchParams();
  const ar = lang === "ar";
  const [tab, setTab] = useState<Tab>((params.get("tab") as Tab) || "sales");
  const [start, setStart] = useState(todayISO(-6));
  const [end, setEnd] = useState(todayISO());
  const qs = `start=${start}&end=${end}${storeId ? `&store_id=${storeId}` : ""}`;
  const presets: [string, number][] = [[ar ? "اليوم" : "Today", 0], [ar ? "٧ أيام" : "7 days", 6], [ar ? "٣٠ يوم" : "30 days", 29], [ar ? "٩٠ يوم" : "90 days", 89]];
  return (
    <div className="col" style={{ gap: 16 }}>
      <div className="card card-pad row-wrap" style={{ alignItems: "flex-end" }}>
        <Tabs value={tab} onChange={setTab} items={[
          { id: "sales", label: ar ? "المبيعات" : "Sales" }, { id: "money", label: ar ? "المصروفات والسحوبات" : "Expenses & withdrawals" },
          { id: "pnl", label: ar ? "الأرباح والضريبة" : "P&L and VAT" }, { id: "loyverse", label: "Loyverse" },
        ]} />
        <div className="grow" />
        <div className="row-wrap">{presets.map(([l, d]) => <button key={l} className={`chip ${start === todayISO(-d) && end === todayISO() ? "active" : ""}`} onClick={() => { setStart(todayISO(-d)); setEnd(todayISO()); }}>{l}</button>)}</div>
        <Field label={ar ? "من" : "From"}><input className="input" type="date" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
        <Field label={ar ? "إلى" : "To"}><input className="input" type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
      </div>
      {tab === "sales" && <Sales qs={qs} />}
      {tab === "money" && <MoneyReport qs={qs} />}
      {tab === "pnl" && <Pnl qs={qs} />}
      {tab === "loyverse" && <LoyverseReport qs={qs} />}
    </div>
  );
}

function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return <div className="card"><div className="card-head"><h3>{title}</h3></div><div className="card-body">{children}</div></div>;
}

function Sales({ qs }: { qs: string }) {
  const { lang, pick } = useI18n();
  const { me } = useSession();
  const ar = lang === "ar";
  const r = useLoad(() => get<any>(`/api/reports/sales?${qs}`), [qs]);
  if (r.loading && !r.data) return <Loading />;
  if (r.error) return <ErrorBox error={r.error} />;
  const d = r.data;
  const methods: Record<string, string> = { cash: ar ? "كاش" : "Cash", card: ar ? "بطاقة" : "Card", platform: ar ? "منصات" : "Platforms", bank: ar ? "تحويل" : "Bank" };
  const hours = Array.from({ length: 24 }, (_, h) => ({ label: String(h), value: num(d.by_hour[String(h)]?.net) })).filter((x, i, a) => a.slice(i).some((y) => y.value > 0) && a.slice(0, i + 1).some((y) => y.value > 0));
  return (
    <div className="grid grid-2">
      <Card title={ar ? "حسب المطعم" : "By store"}><Bars rows={Object.entries(d.by_store).map(([k, v]: any) => ({ label: pick(me?.stores.find((s) => String(s.id) === k)), value: num(v.net), hint: `${v.count} ${ar ? "طلب" : "orders"}` }))} /></Card>
      <Card title={ar ? "حسب طريقة الدفع (صافي)" : "By payment method (net)"}><Bars rows={Object.entries(d.by_method).map(([k, v]: any) => ({ label: methods[k] || k, value: num(v) }))} /></Card>
      <Card title={ar ? "حسب المصدر" : "By source"}><Bars rows={Object.entries(d.by_source).map(([, v]: any) => ({ label: pick(v.label), value: num(v.net), hint: `${v.count}` }))} /></Card>
      <Card title={ar ? "حسب الساعة" : "By hour"}>{hours.length ? <Columns rows={hours} /> : <Empty />}</Card>
      <Card title={ar ? "حسب الموظف" : "By employee"}>
        <div className="table-wrap"><table className="table"><thead><tr><th>{ar ? "الموظف" : "Employee"}</th><th className="n">{ar ? "طلبات" : "Orders"}</th><th className="n">{ar ? "صافي" : "Net"}</th><th className="n">{ar ? "مرتجعات" : "Refunds"}</th><th className="n">{ar ? "طلبات إلغاء/مرتجع" : "Cancel/refund requests"}</th></tr></thead>
          <tbody>{Object.entries(d.by_employee).map(([k, v]: any) => <tr key={k}><td>{k}</td><td className="n">{v.count}</td><td className="n num">{money(v.net)}</td><td className="n num">{money(v.refunds)}</td><td className="n" style={{ color: v.cancel_requests > 2 ? "var(--high)" : undefined }}>{v.cancel_requests}</td></tr>)}</tbody></table></div>
      </Card>
      <Card title={ar ? "أكثر الأصناف مبيعاً" : "Top items"}><Bars rows={Object.entries(d.by_item).slice(0, 12).map(([k, v]: any) => ({ label: k, value: num(v.net), hint: `× ${num(v.qty)}` }))} /></Card>
    </div>
  );
}

function MoneyReport({ qs }: { qs: string }) {
  const { lang, pick } = useI18n();
  const ar = lang === "ar";
  const r = useLoad(() => get<any>(`/api/reports/money?${qs}`), [qs]);
  if (r.loading && !r.data) return <Loading />;
  if (r.error) return <ErrorBox error={r.error} />;
  const d = r.data;
  return (
    <div className="grid grid-2">
      <Card title={ar ? "فواتير اليوم حسب النوع" : "Cash-outs by type"}><Bars rows={Object.values(d.by_type).map((v: any) => ({ label: pick(v.label), value: num(v.total) }))} /></Card>
      <Card title={ar ? "سحوبات الملاك والشركاء" : "Owner & partner withdrawals"}>
        <table className="table"><thead><tr><th>{ar ? "الشريك" : "Partner"}</th><th className="n">{ar ? "مؤكد" : "Confirmed"}</th><th className="n">{ar ? "غير مؤكد" : "Unconfirmed"}</th></tr></thead>
          <tbody>{Object.entries(d.withdrawals).map(([k, v]: any) => <tr key={k}><td>{k}</td><td className="n num">{money(v.confirmed)}</td><td className="n num" style={{ color: num(v.unconfirmed) > 0 ? "var(--high)" : undefined }}>{money(v.unconfirmed)}</td></tr>)}</tbody></table>
      </Card>
      <Card title={ar ? "الاستهلاك حسب الشخص" : "Consumption by person"}>
        <table className="table"><thead><tr><th>{ar ? "الشخص" : "Person"}</th><th className="n">{ar ? "معتمد" : "Approved"}</th><th className="n">{ar ? "معلق" : "Pending"}</th><th className="n">{ar ? "مرفوض" : "Denied"}</th></tr></thead>
          <tbody>{Object.entries(d.consumption).map(([k, v]: any) => <tr key={k}><td>{k}</td><td className="n num">{money(v.approved)}</td><td className="n num">{money(v.pending)}</td><td className="n num">{money(v.denied)}</td></tr>)}</tbody></table>
      </Card>
      <Card title={ar ? "أرصدة الموردين" : "Supplier balances"}>
        <table className="table"><thead><tr><th>{ar ? "المورد" : "Supplier"}</th><th className="n">{ar ? "الفواتير" : "Invoiced"}</th><th className="n">{ar ? "المدفوع" : "Paid"}</th><th className="n">{ar ? "المتبقي" : "Outstanding"}</th></tr></thead>
          <tbody>{Object.entries(d.supplier_balances).map(([k, v]: any) => <tr key={k}><td>{k}</td><td className="n num">{money(v.invoiced)}</td><td className="n num">{money(v.paid)}</td><td className="n num">{money(v.outstanding)}</td></tr>)}</tbody></table>
      </Card>
      <Card title={ar ? "سلف الموظفين" : "Employee advances"}>
        <Bars rows={Object.entries(d.advances).map(([k, v]: any) => ({ label: k, value: num(v) }))} />
      </Card>
      <Card title={ar ? "ضريبة المدخلات (من فواتير الموردين)" : "Input VAT (supplier invoices)"}><div style={{ fontSize: 26, fontWeight: 600 }}><Money v={d.input_vat} /></div></Card>
    </div>
  );
}

function Pnl({ qs }: { qs: string }) {
  const { lang } = useI18n();
  const ar = lang === "ar";
  const r = useLoad(() => get<any>(`/api/reports/pnl?${qs}`), [qs]);
  if (r.loading && !r.data) return <Loading />;
  if (r.error) return <ErrorBox error={r.error} />;
  const rows: [string, string][] = [
    ["net_sales", ar ? "صافي المبيعات (شامل الضريبة)" : "Net sales (VAT incl.)"], ["vat_output", ar ? "ضريبة المخرجات" : "Output VAT"],
    ["net_sales_ex_vat", ar ? "صافي المبيعات بدون ضريبة" : "Net sales ex VAT"], ["purchases", ar ? "مشتريات الموردين" : "Supplier purchases"],
    ["wages", ar ? "الرواتب والأوفر تايم" : "Wages & overtime"], ["operating_expenses", ar ? "مصروفات تشغيلية" : "Operating expenses"],
    ["result", ar ? "النتيجة التقريبية" : "Approximate result"], ["vat_input", ar ? "ضريبة المدخلات" : "Input VAT"], ["vat_payable", ar ? "الضريبة المستحقة تقريباً" : "Approx. VAT payable"],
  ];
  const stores = Object.keys(r.data || {});
  return (
    <div className="card">
      <div className="card-head"><h3>{ar ? "الأرباح والخسائر المبسطة" : "Simple P&L"}</h3><span className="small muted">{ar ? "سحوبات الملاك لا تُخصم من الربح. التكلفة الفعلية للمواد تظهر بعد تفعيل المخزون." : "Owner withdrawals are not expenses. Real food cost comes with inventory."}</span></div>
      <div className="table-wrap"><table className="table">
        <thead><tr><th></th>{stores.map((s) => <th key={s} className="n">{s}</th>)}</tr></thead>
        <tbody>{rows.map(([k, l]) => <tr key={k}><td style={k === "result" ? { fontWeight: 700 } : undefined}>{l}</td>{stores.map((s) => <td key={s} className="n num" style={k === "result" ? { fontWeight: 700 } : undefined}>{money(r.data[s][k])}</td>)}</tr>)}</tbody>
      </table></div>
    </div>
  );
}

function LoyverseReport({ qs }: { qs: string }) {
  const { lang, dir } = useI18n() as any;
  const ar = lang === "ar";
  const r = useLoad(() => get<any>(`/api/reports/loyverse?${qs}`), [qs]);
  if (r.loading && !r.data) return <Loading />;
  if (r.error) return <ErrorBox error={r.error} />;
  const d = r.data;
  if (!Object.keys(d.by_day).length) return <Empty title={ar ? "لا توجد بيانات Loyverse بعد" : "No Loyverse data yet"} hint={ar ? "أدخل مفتاح Loyverse في إعدادات الخادم ثم شغّل المزامنة من الإعدادات." : "Set the Loyverse token on the server, then run a sync from Settings."} />;
  return (
    <div className="col" style={{ gap: 14 }}>
      <div className="card"><div className="card-head"><h3>{ar ? "حسب اليوم: الإجمالي مقابل المرتجعات والإلغاء" : "By day: gross vs refunds and cancellations"}</h3></div>
        <div className="table-wrap"><table className="table"><thead><tr><th>{ar ? "اليوم" : "Day"}</th><th className="n">{ar ? "الإجمالي" : "Gross"}</th><th className="n">{ar ? "المرتجعات" : "Refunds"}</th><th className="n">{ar ? "الملغي" : "Cancelled"}</th><th className="n">{ar ? "الصافي" : "Net"}</th></tr></thead>
          <tbody>{Object.entries(d.by_day).map(([k, v]: any) => <tr key={k}><td>{k}</td><td className="n num">{money(v.gross)}</td><td className="n num" style={{ color: num(v.refunds) ? "var(--critical)" : undefined }}>{money(v.refunds)}</td><td className="n num" style={{ color: num(v.cancelled) ? "var(--critical)" : undefined }}>{money(v.cancelled)}</td><td className="n num">{money(v.net)}</td></tr>)}</tbody></table></div></div>
      <div className="grid grid-2">
        <Card title={ar ? "حسب الجهاز (بادئة رقم الفاتورة)" : "By device (receipt prefix)"}>
          <table className="table"><thead><tr><th>{ar ? "الجهاز" : "Device"}</th><th className="n">{ar ? "مبيعات" : "Sales"}</th><th className="n">{ar ? "مرتجعات" : "Refunds"}</th><th className="n">{ar ? "ملغي" : "Cancelled"}</th></tr></thead>
            <tbody>{Object.entries(d.by_device).map(([k, v]: any) => <tr key={k}><td>#{k}</td><td className="n num">{money(v.sales)}</td><td className="n num">{money(v.refunds)}</td><td className="n num">{money(v.cancelled)}</td></tr>)}</tbody></table></Card>
        <Card title={ar ? "حسب الموظف" : "By employee"}>
          <table className="table"><thead><tr><th>{ar ? "الموظف" : "Employee"}</th><th className="n">{ar ? "مبيعات" : "Sales"}</th><th className="n">{ar ? "مرتجعات" : "Refunds"}</th><th className="n">{ar ? "ملغي" : "Cancelled"}</th></tr></thead>
            <tbody>{Object.entries(d.by_employee).map(([k, v]: any) => <tr key={k}><td>{k}</td><td className="n num">{money(v.sales)}</td><td className="n num">{money(v.refunds)}</td><td className="n num">{money(v.cancelled)}</td></tr>)}</tbody></table></Card>
      </div>
      <Card title={ar ? "كل المرتجعات والإلغاءات" : "Every refund and cancellation"}>
        <div className="table-wrap"><table className="table"><thead><tr><th>{ar ? "الفاتورة" : "Receipt"}</th><th>{ar ? "النوع" : "Type"}</th><th>{ar ? "الموظف" : "Employee"}</th><th>{ar ? "الجهاز" : "Device"}</th><th>{ar ? "الوقت" : "Time"}</th><th className="n">{ar ? "المبلغ" : "Amount"}</th></tr></thead>
          <tbody>{d.events.map((e: any) => <tr key={e.receipt_number}><td className="num">{e.receipt_number}</td><td>{e.type === "refund" ? (ar ? "مرتجع" : "Refund") : (ar ? "ملغي" : "Cancelled")}</td><td>{e.employee}</td><td>#{e.device}</td><td className="small">{new Date(e.at).toLocaleString(ar ? "ar-AE" : "en-GB", { timeZone: "Asia/Dubai" })}</td><td className="n num">{money(e.total)}</td></tr>)}</tbody></table></div>
      </Card>
    </div>
  );
}
