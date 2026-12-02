import { Check, KeyRound, Plus, RefreshCw, Send, ShieldCheck, Trash2, X } from "lucide-react";
import QRCode from "qrcode";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Empty, Field, Loading, Modal, Money, StatusBadge, StepUp, Tabs, useAction, useLoad } from "../components/ui";
import { get, patch, post, put } from "../lib/api";
import { dateTime, money } from "../lib/format";
import { useI18n } from "../lib/i18n";
import { useSession } from "../lib/session";

type Tab = "people" | "rights" | "devices" | "stores" | "terminals" | "beneficiaries" | "menu" | "integrations" | "security";

export default function SettingsPage() {
  const { lang } = useI18n();
  const { me, canAny } = useSession();
  const [params] = useSearchParams();
  const ar = lang === "ar";
  const master = !!me?.user.is_master;
  const tabs = ([
    { id: "people", label: ar ? "الموظفون" : "Employees", show: master || canAny("employees.manage") },
    { id: "rights", label: ar ? "الصلاحيات" : "Rights", show: master },
    { id: "devices", label: ar ? "الأجهزة" : "Devices", show: master || canAny("devices.register") },
    { id: "stores", label: ar ? "المطاعم" : "Stores", show: master },
    { id: "terminals", label: ar ? "ماكينات البطاقة" : "Card machines", show: master },
    { id: "beneficiaries", label: ar ? "قائمة الاستهلاك" : "Consumption list", show: master || canAny("beneficiaries.manage") },
    { id: "menu", label: ar ? "المنيو والأسعار" : "Menu & prices", show: master || canAny("catalogue.manage") },
    { id: "integrations", label: ar ? "التنبيهات والربط" : "Alerts & integrations", show: master },
    { id: "security", label: ar ? "حسابي والأمان" : "My account", show: true },
  ] as { id: Tab; label: string; show: boolean }[]).filter((x) => x.show);
  const [tab, setTab] = useState<Tab>((params.get("tab") as Tab) || tabs[0].id);
  return (
    <div className="col" style={{ gap: 16 }}>
      <Tabs value={tab} onChange={setTab} items={tabs} />
      {tab === "people" && <People />}
      {tab === "rights" && <Rights />}
      {tab === "devices" && <Devices />}
      {tab === "stores" && <Stores />}
      {tab === "terminals" && <Terminals />}
      {tab === "beneficiaries" && <Beneficiaries />}
      {tab === "menu" && <Menu />}
      {tab === "integrations" && <Integrations />}
      {tab === "security" && <Security />}
    </div>
  );
}

function useMeta() { return useLoad(() => get<any>("/api/admin/meta"), []); }

function People() {
  const { lang, pick } = useI18n();
  const { me } = useSession();
  const ar = lang === "ar";
  const users = useLoad(() => get<any[]>("/api/admin/users"), []);
  const meta = useMeta();
  const [edit, setEdit] = useState<any>(null);
  if (users.loading && !users.data) return <Loading />;
  return (
    <div className="card">
      <div className="card-head"><h2>{ar ? "الموظفون" : "Employees"}</h2><button className="btn btn-primary btn-sm" onClick={() => setEdit({ role: "cashier", store_ids: [] })}><Plus size={15} />{ar ? "موظف جديد" : "New employee"}</button></div>
      <div className="table-wrap"><table className="table">
        <thead><tr><th>{ar ? "الاسم" : "Name"}</th><th>{ar ? "رقم الموظف" : "No."}</th><th>{ar ? "الدور" : "Role"}</th><th>{ar ? "المطاعم" : "Stores"}</th><th>{ar ? "الدخول" : "Sign-in"}</th><th>{ar ? "الحالة" : "Status"}</th></tr></thead>
        <tbody>{(users.data || []).map((u) => (
          <tr key={u.id} className="clickable" onClick={() => !u.is_master && setEdit(u)}>
            <td><b>{u.full_name}</b>{u.is_master && <span className="badge primary" style={{ marginInlineStart: 6 }}>{ar ? "المالك الرئيسي" : "Master"}</span>}{u.is_partner && !u.is_master && <span className="badge accent" style={{ marginInlineStart: 6 }}>{ar ? "شريك" : "Partner"}</span>}</td>
            <td className="num">{u.employee_code}</td>
            <td>{pick(meta.data?.roles?.[u.role])}</td>
            <td className="small">{u.is_master ? (ar ? "الكل" : "All") : u.store_ids.map((id: number) => pick(me?.stores.find((s) => s.id === id))).join("، ")}</td>
            <td className="small">{u.has_pin && "PIN"} {u.has_password && (ar ? "· كلمة مرور" : "· password")} {u.totp_enabled && "· 2FA"}</td>
            <td>{u.active ? <span className="badge good">{ar ? "فعال" : "Active"}</span> : <span className="badge">{ar ? "موقوف" : "Disabled"}</span>}</td>
          </tr>))}</tbody></table></div>
      {edit && <UserForm u={edit} roles={meta.data?.roles || {}} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); users.reload(); }} />}
    </div>
  );
}

function UserForm({ u, roles, onClose, onSaved }: { u: any; roles: any; onClose: () => void; onSaved: () => void }) {
  const { lang, pick } = useI18n();
  const { me } = useSession();
  const ar = lang === "ar";
  const { busy, run } = useAction();
  const [f, setF] = useState({ full_name: u.full_name || "", employee_code: u.employee_code || "", username: u.username || "", phone: u.phone || "", role: u.role, is_partner: !!u.is_partner, active: u.active ?? true, pin: "", password: "", store_ids: u.store_ids || [] });
  const set = (k: string, v: any) => setF((x) => ({ ...x, [k]: v }));
  const save = async () => {
    const body: any = { ...f, pin: f.pin || null, password: f.password || null, username: f.username || null };
    if (!me?.user.is_master) delete body.is_partner;
    const r = await run(() => (u.id ? patch(`/api/admin/users/${u.id}`, body) : post("/api/admin/users", body)), ar ? "تم الحفظ" : "Saved");
    if (r) onSaved();
  };
  return (
    <Modal title={u.id ? f.full_name : (ar ? "موظف جديد" : "New employee")} onClose={onClose} footer={<><button className="btn" onClick={onClose}>{ar ? "إلغاء" : "Cancel"}</button><button className="btn btn-primary" disabled={busy || !f.full_name || !f.employee_code} onClick={save}>{ar ? "حفظ" : "Save"}</button></>}>
      <div className="col">
        <div className="grid grid-2">
          <Field label={ar ? "الاسم" : "Name"}><input className="input" value={f.full_name} onChange={(e) => set("full_name", e.target.value)} /></Field>
          <Field label={ar ? "رقم الموظف (للدخول)" : "Employee no. (sign-in)"}><input className="input ltr" value={f.employee_code} onChange={(e) => set("employee_code", e.target.value)} /></Field>
          <Field label={ar ? "الدور" : "Role"}><select className="input" value={f.role} onChange={(e) => set("role", e.target.value)}>{Object.entries(roles).filter(([k]) => k !== "master").map(([k, v]: any) => <option key={k} value={k}>{pick(v)}</option>)}</select></Field>
          <Field label={ar ? "الهاتف" : "Phone"}><input className="input ltr" value={f.phone} onChange={(e) => set("phone", e.target.value)} /></Field>
          <Field label={ar ? "رقم سري جديد (4-8 أرقام)" : "New PIN (4-8 digits)"} hint={u.id ? (ar ? "اتركه فارغاً لعدم التغيير" : "Leave empty to keep") : undefined}><input className="input ltr" inputMode="numeric" value={f.pin} onChange={(e) => set("pin", e.target.value.replace(/\D/g, ""))} /></Field>
          <Field label={ar ? "اسم مستخدم (للمدراء فقط)" : "Username (managers only)"}><input className="input ltr" value={f.username} onChange={(e) => set("username", e.target.value)} /></Field>
          {f.username && <Field label={ar ? "كلمة مرور جديدة" : "New password"}><input className="input ltr" type="password" value={f.password} onChange={(e) => set("password", e.target.value)} /></Field>}
        </div>
        <Field label={ar ? "المطاعم" : "Stores"}>
          <div className="row-wrap">{(me?.stores || []).map((s) => <button key={s.id} className={`chip ${f.store_ids.includes(s.id) ? "active" : ""}`} onClick={() => set("store_ids", f.store_ids.includes(s.id) ? f.store_ids.filter((x: number) => x !== s.id) : [...f.store_ids, s.id])}>{pick(s)}</button>)}</div>
        </Field>
        {me?.user.is_master && <label className="check"><input type="checkbox" checked={f.is_partner} onChange={(e) => set("is_partner", e.target.checked)} />{ar ? "شريك (سحبه من الدرج يُسجل سحب شريك ويحتاج تأكيده)" : "Partner (cash he takes is a partner withdrawal he must confirm)"}</label>}
        {u.id && <label className="check"><input type="checkbox" checked={f.active} onChange={(e) => set("active", e.target.checked)} />{ar ? "الحساب فعال" : "Account active"}</label>}
      </div>
    </Modal>
  );
}

/** D-9: the Master Owner grants each approval right to a named person, per store, with amount limit and expiry. */
function Rights() {
  const { lang, pick } = useI18n();
  const { me } = useSession();
  const ar = lang === "ar";
  const meta = useMeta();
  const users = useLoad(() => get<any[]>("/api/admin/users"), []);
  const grants = useLoad(() => get<any[]>("/api/admin/grants"), []);
  const [grant, setGrant] = useState<any>(null);
  const [revoke, setRevoke] = useState<any>(null);
  const { run } = useAction();
  if (!meta.data || !users.data || !grants.data) return <Loading />;
  const rights = meta.data.grantable_rights as Record<string, [string, string]>;
  const staff = users.data.filter((u: any) => !u.is_master && u.active);
  const storeName = (id: number | null) => (id ? pick(me?.stores.find((s) => s.id === id)) : (ar ? "كل المطاعم" : "All stores"));
  return (
    <div className="col" style={{ gap: 14 }}>
      <div className="banner info"><ShieldCheck size={18} /><div className="small">{ar ? "لا أحد يملك صلاحية موافقة إلا إذا منحتها له أنت بالاسم. يمكنك تحديد المطعم والحد الأقصى للمبلغ وتاريخ الانتهاء. كل منح أو سحب يحتاج رقمك السري ويُسجل في السجل وفي تقريرك اليومي." : "Nobody holds an approval right unless you grant it by name, with store, amount limit and expiry. Every grant or revoke needs your PIN and is logged."}</div></div>
      <div className="card">
        <div className="card-head"><h2>{ar ? "جدول الصلاحيات" : "Rights grid"}</h2><span className="small muted">{ar ? "اضغط الخانة للمنح" : "Tap a cell to grant"}</span></div>
        <div className="table-wrap"><table className="table perm-grid">
          <thead><tr><th>{ar ? "الموظف" : "Employee"}</th>{Object.entries(rights).map(([k, v]) => <th key={k} style={{ minWidth: 110, whiteSpace: "normal" }}>{pick(v)}</th>)}</tr></thead>
          <tbody>{staff.map((u: any) => (
            <tr key={u.id}>
              <td><b>{u.full_name}</b><div className="small muted">{pick(meta.data.roles[u.role])}</div></td>
              {Object.keys(rights).map((r) => {
                const gs = grants.data!.filter((g) => g.user_id === u.id && g.right === r);
                return (
                  <td key={r}>
                    {gs.map((g) => (
                      <div key={g.id} className="badge good" style={{ margin: 2, cursor: "pointer" }} title={ar ? "اضغط للسحب" : "Tap to revoke"} onClick={() => setRevoke(g)}>
                        <Check size={11} />{g.store_id ? storeName(g.store_id) : (ar ? "الكل" : "All")}{g.max_amount ? ` ≤${money(g.max_amount)}` : ""}{g.expires_at ? " ⏳" : ""}
                      </div>))}
                    <button className="btn btn-ghost btn-sm" onClick={() => setGrant({ user: u, right: r })} aria-label="grant"><Plus size={14} /></button>
                  </td>);
              })}
            </tr>))}</tbody></table></div>
      </div>
      {grant && <GrantForm user={grant.user} right={grant.right} label={pick(rights[grant.right])} onClose={() => setGrant(null)} onSaved={() => { setGrant(null); grants.reload(); }} />}
      {revoke && <StepUp danger title={ar ? "سحب الصلاحية" : "Revoke right"} onClose={() => setRevoke(null)} onConfirm={(secret) => run(() => post(`/api/admin/grants/${revoke.id}/revoke`, { secret }), ar ? "تم السحب" : "Revoked").then((r) => { if (r) grants.reload(); return r; })}>
        <div>{pick(rights[revoke.right])} — {staff.find((u: any) => u.id === revoke.user_id)?.full_name}</div></StepUp>}
    </div>
  );
}

function GrantForm({ user, right, label, onClose, onSaved }: { user: any; right: string; label: string; onClose: () => void; onSaved: () => void }) {
  const { lang, pick } = useI18n();
  const { me } = useSession();
  const ar = lang === "ar";
  const { run } = useAction();
  const [store, setStore] = useState<string>("");
  const [max, setMax] = useState("");
  const [exp, setExp] = useState("");
  return (
    <StepUp title={ar ? `منح «${label}»` : `Grant «${label}»`} confirmLabel={ar ? "منح الصلاحية" : "Grant"} onClose={onClose} onConfirm={(secret) => run(() => post("/api/admin/grants", {
      user_id: user.id, right, store_id: store ? Number(store) : null, max_amount: max || null, expires_at: exp ? new Date(`${exp}T23:59:00+04:00`).toISOString() : null, secret,
    }), ar ? "تم منح الصلاحية" : "Granted").then((r) => { if (r) onSaved(); return r; })}>
      <div><b>{user.full_name}</b></div>
      <Field label={ar ? "المطعم" : "Store"}><select className="input" value={store} onChange={(e) => setStore(e.target.value)}><option value="">{ar ? "كل المطاعم" : "All stores"}</option>{(me?.stores || []).map((s) => <option key={s.id} value={s.id}>{pick(s)}</option>)}</select></Field>
      <Field label={ar ? "الحد الأقصى للمبلغ (اختياري)" : "Maximum amount (optional)"}><input className="input ltr" inputMode="decimal" value={max} onChange={(e) => setMax(e.target.value)} /></Field>
      <Field label={ar ? "ينتهي في (اختياري)" : "Expires on (optional)"}><input className="input" type="date" value={exp} onChange={(e) => setExp(e.target.value)} /></Field>
    </StepUp>
  );
}

function Devices() {
  const { lang, pick } = useI18n();
  const { me } = useSession();
  const ar = lang === "ar";
  const list = useLoad(() => get<any[]>("/api/admin/devices"), []);
  const users = useLoad(() => get<any[]>("/api/admin/people"), []);
  const { run } = useAction();
  const [owner, setOwner] = useState<Record<number, string>>({});
  const kinds: Record<string, string> = { pos: ar ? "كاشير" : "Cashier", kds: ar ? "مطبخ" : "Kitchen", personal: ar ? "شخصي" : "Personal", print_bridge: ar ? "طابعة" : "Print bridge" };
  if (list.loading && !list.data) return <Loading />;
  const decide = (d: any, approve: boolean) => run(() => post(`/api/admin/devices/${d.id}/decision`, { approve, owner_user_id: owner[d.id] ? Number(owner[d.id]) : d.owner_user_id }).then(list.reload), ar ? "تم" : "Done");
  return (
    <div className="card">
      <div className="card-head"><h2>{ar ? "الأجهزة" : "Devices"}</h2><button className="btn btn-ghost btn-sm" onClick={list.reload}><RefreshCw size={14} /></button></div>
      <div className="table-wrap"><table className="table">
        <thead><tr><th>#</th><th>{ar ? "الاسم" : "Name"}</th><th>{ar ? "النوع" : "Kind"}</th><th>{ar ? "المطعم / الشخص" : "Store / person"}</th><th>{ar ? "آخر ظهور" : "Last seen"}</th><th>{ar ? "الحالة" : "Status"}</th><th></th></tr></thead>
        <tbody>{(list.data || []).map((d) => (
          <tr key={d.id}>
            <td className="num">{d.id}</td><td><b>{d.name}</b><div className="small muted ellipsis" style={{ maxWidth: 220 }}>{d.user_agent}</div></td><td>{kinds[d.kind]}</td>
            <td className="small">{d.store_id ? pick(me?.stores.find((s) => s.id === d.store_id)) : d.kind === "personal" ? (
              d.status === "pending" ? <select className="input" value={owner[d.id] ?? d.owner_user_id ?? ""} onChange={(e) => setOwner({ ...owner, [d.id]: e.target.value })}><option value="">—</option>{(users.data || []).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}</select>
                : (users.data || []).find((u) => u.id === d.owner_user_id)?.full_name) : ""}</td>
            <td className="small">{dateTime(d.last_seen_at, lang)}<div className="muted ltr">{d.last_ip}</div></td>
            <td><StatusBadge s={d.status === "approved" ? "approved" : d.status === "pending" ? "pending" : "denied"} /></td>
            <td className="nowrap">
              {d.status !== "approved" && <button className="btn btn-primary btn-sm" onClick={() => decide(d, true)}><Check size={14} />{ar ? "اعتماد" : "Approve"}</button>}
              {d.status !== "revoked" && <button className="btn btn-sm" onClick={() => decide(d, false)}><X size={14} />{ar ? "إيقاف" : "Revoke"}</button>}
            </td>
          </tr>))}</tbody></table></div>
    </div>
  );
}

function Stores() {
  const { lang } = useI18n();
  const ar = lang === "ar";
  const list = useLoad(() => get<any[]>("/api/admin/stores"), []);
  const [edit, setEdit] = useState<any>(null);
  const { busy, run } = useAction();
  if (list.loading && !list.data) return <Loading />;
  const fields: [string, string, string][] = [
    ["name_ar", ar ? "الاسم بالعربي" : "Arabic name", "text"], ["name_en", ar ? "الاسم بالإنجليزي" : "English name", "text"],
    ["trn", ar ? "الرقم الضريبي TRN" : "TRN", "text"], ["receipt_prefix", ar ? "بادئة الفواتير" : "Receipt prefix", "text"],
    ["closing_late_time", ar ? "تنبيه تأخر التقفيل" : "Late-closing alert", "time"], ["hard_cutover_time", ar ? "نهاية اليوم القصوى" : "Hard cutover", "time"],
    ["shortage_tolerance", ar ? "سماحية العجز (درهم)" : "Shortage tolerance (AED)", "text"], ["unpaid_kitchen_minutes", ar ? "تنبيه طلب مطبخ غير مدفوع (دقيقة)" : "Unpaid kitchen alert (min)", "number"],
    ["cashier_discount_limit", ar ? "خصم مسموح للكاشير بدون موافقة" : "Cashier discount without approval", "text"], ["cashout_limit", ar ? "حد الصرف بدون موافقة" : "Cash-out limit without approval", "text"],
    ["waste_alert_limit", ar ? "تنبيه الهدر فوق" : "Waste alert above", "text"], ["loyverse_store_id", ar ? "رقم المطعم في Loyverse" : "Loyverse store id", "text"],
  ];
  return (
    <div className="grid grid-3">
      {(list.data || []).map((s) => (
        <div key={s.id} className="card card-pad col">
          <div className="row between"><h3>{ar ? s.name_ar : s.name_en}</h3><button className="btn btn-sm" onClick={() => setEdit({ ...s })}>{ar ? "تعديل" : "Edit"}</button></div>
          <div className="kv small">
            <dt>{ar ? "مصدر المبيعات" : "Sales source"}</dt><dd>{s.sales_source === "loyverse" ? "Loyverse" : (ar ? "سلمى" : "SALMA")}</dd>
            <dt>{ar ? "تأخر التقفيل" : "Late closing"}</dt><dd>{s.closing_late_time}</dd>
            <dt>{ar ? "نهاية اليوم" : "Cutover"}</dt><dd>{s.hard_cutover_time}</dd>
            <dt>{ar ? "سماحية العجز" : "Tolerance"}</dt><dd>{money(s.shortage_tolerance)}</dd>
            <dt>{ar ? "رقم السيارة إلزامي" : "Car plate required"}</dt><dd>{s.require_car_plate ? "✓" : "—"}</dd>
          </div>
        </div>))}
      {edit && (
        <Modal title={ar ? edit.name_ar : edit.name_en} onClose={() => setEdit(null)} footer={<><button className="btn" onClick={() => setEdit(null)}>{ar ? "إلغاء" : "Cancel"}</button>
          <button className="btn btn-primary" disabled={busy} onClick={() => run(() => patch(`/api/admin/stores/${edit.id}`, edit).then(() => { setEdit(null); list.reload(); }), ar ? "تم الحفظ" : "Saved")}>{ar ? "حفظ" : "Save"}</button></>}>
          <div className="col">
            <Field label={ar ? "مصدر المبيعات للتقفيل" : "Sales source for closing"} hint={ar ? "Loyverse: التقفيل يقرأ المبيعات من Loyverse حتى يتم الانتقال لسلمى." : "Loyverse: closing reads sales from Loyverse until the store moves to SALMA."}>
              <select className="input" value={edit.sales_source} onChange={(e) => setEdit({ ...edit, sales_source: e.target.value })}><option value="salma">{ar ? "سلمى (نقطة البيع الجديدة)" : "SALMA POS"}</option><option value="loyverse">Loyverse</option></select>
            </Field>
            <div className="grid grid-2">{fields.map(([k, l, type]) => <Field key={k} label={l}><input className="input ltr" type={type} value={edit[k] ?? ""} onChange={(e) => setEdit({ ...edit, [k]: type === "number" ? Number(e.target.value) : e.target.value })} /></Field>)}</div>
            <label className="check"><input type="checkbox" checked={edit.require_car_plate} onChange={(e) => setEdit({ ...edit, require_car_plate: e.target.checked })} />{ar ? "رقم السيارة إلزامي لطلبات السيارات" : "Car plate required for drive-through"}</label>
          </div>
        </Modal>
      )}
    </div>
  );
}

function Terminals() {
  const { lang, pick } = useI18n();
  const { me } = useSession();
  const ar = lang === "ar";
  const list = useLoad(() => get<any[]>("/api/admin/terminals"), []);
  const { busy, run } = useAction();
  const [f, setF] = useState({ store_id: me?.stores[0]?.id || 0, name: "", tid: "" });
  return (
    <div className="card">
      <div className="card-head"><h2>{ar ? "ماكينات البطاقة (Network)" : "Card machines (Network)"}</h2></div>
      <div className="card-body row-wrap">
        <select className="input" style={{ width: "auto" }} value={f.store_id} onChange={(e) => setF({ ...f, store_id: Number(e.target.value) })}>{(me?.stores || []).map((s) => <option key={s.id} value={s.id}>{pick(s)}</option>)}</select>
        <input className="input" style={{ maxWidth: 200 }} placeholder={ar ? "الاسم: ماكينة 1" : "Name: Machine 1"} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        <input className="input ltr" style={{ maxWidth: 160 }} placeholder="TID" value={f.tid} onChange={(e) => setF({ ...f, tid: e.target.value })} />
        <button className="btn btn-primary" disabled={busy || !f.name} onClick={() => run(() => post("/api/admin/terminals", { ...f, tid: f.tid || null }).then(() => { setF({ ...f, name: "", tid: "" }); list.reload(); }))}><Plus size={15} />{ar ? "إضافة" : "Add"}</button>
      </div>
      <table className="table"><tbody>{(list.data || []).map((t) => <tr key={t.id}><td>{pick(me?.stores.find((s) => s.id === t.store_id))}</td><td><b>{t.name}</b></td><td className="num">{t.tid}</td><td>{t.active ? <span className="badge good">✓</span> : "—"}</td></tr>)}</tbody></table>
    </div>
  );
}

function Beneficiaries() {
  const { lang, pick } = useI18n();
  const { me } = useSession();
  const ar = lang === "ar";
  const list = useLoad(() => get<any[]>("/api/admin/beneficiaries"), []);
  const people = useLoad(() => get<any[]>("/api/admin/people"), []);
  const [edit, setEdit] = useState<any>(null);
  const { busy, run } = useAction();
  return (
    <div className="card">
      <div className="card-head"><div><h2>{ar ? "من يحق له الأكل بدون دفع" : "Who may eat without paying"}</h2><div className="small muted">{ar ? "الاستهلاك ضمن المسموح اليومي يُعتمد تلقائياً، وفوقه يحتاج موافقة. غير الموجود في القائمة ممنوع." : "Within the daily allowance is auto-approved; above it needs approval. Anyone not listed is blocked."}</div></div>
        <button className="btn btn-primary btn-sm" onClick={() => setEdit({ name: "", kind: "employee", daily_allowance: "0", active: true, store_id: null, user_id: null })}><Plus size={15} />{ar ? "إضافة" : "Add"}</button></div>
      <table className="table"><thead><tr><th>{ar ? "الاسم" : "Name"}</th><th>{ar ? "النوع" : "Kind"}</th><th>{ar ? "المطعم" : "Store"}</th><th className="n">{ar ? "المسموح يومياً" : "Daily allowance"}</th><th></th></tr></thead>
        <tbody>{(list.data || []).map((b) => <tr key={b.id} className="clickable" onClick={() => setEdit({ ...b })}><td><b>{b.name}</b></td><td>{b.kind}</td><td>{b.store_id ? pick(me?.stores.find((s) => s.id === b.store_id)) : (ar ? "الكل" : "All")}</td><td className="n"><Money v={b.daily_allowance} /></td><td>{b.active ? "" : <span className="badge">{ar ? "موقوف" : "off"}</span>}</td></tr>)}</tbody></table>
      {edit && (
        <Modal title={edit.id ? edit.name : (ar ? "إضافة شخص" : "Add person")} onClose={() => setEdit(null)} footer={<><button className="btn" onClick={() => setEdit(null)}>{ar ? "إلغاء" : "Cancel"}</button>
          <button className="btn btn-primary" disabled={busy || !edit.name} onClick={() => run(() => (edit.id ? patch(`/api/admin/beneficiaries/${edit.id}`, edit) : post("/api/admin/beneficiaries", edit)).then(() => { setEdit(null); list.reload(); }), ar ? "تم الحفظ" : "Saved")}>{ar ? "حفظ" : "Save"}</button></>}>
          <div className="col">
            <Field label={ar ? "الاسم" : "Name"}><input className="input" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
            <Field label={ar ? "مرتبط بموظف (اختياري)" : "Linked employee (optional)"} hint={ar ? "يمنع الموظف من اعتماد استهلاكه فوق المسموح" : "Stops the employee approving his own consumption above allowance"}>
              <select className="input" value={edit.user_id ?? ""} onChange={(e) => setEdit({ ...edit, user_id: e.target.value ? Number(e.target.value) : null })}><option value="">—</option>{(people.data || []).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}</select></Field>
            <Field label={ar ? "النوع" : "Kind"}><select className="input" value={edit.kind} onChange={(e) => setEdit({ ...edit, kind: e.target.value })}><option value="employee">{ar ? "موظف" : "Employee"}</option><option value="management">{ar ? "إدارة" : "Management"}</option><option value="owner">{ar ? "مالك" : "Owner"}</option></select></Field>
            <Field label={ar ? "المطعم" : "Store"}><select className="input" value={edit.store_id ?? ""} onChange={(e) => setEdit({ ...edit, store_id: e.target.value ? Number(e.target.value) : null })}><option value="">{ar ? "كل المطاعم" : "All"}</option>{(me?.stores || []).map((s) => <option key={s.id} value={s.id}>{pick(s)}</option>)}</select></Field>
            <Field label={ar ? "المسموح يومياً (درهم)" : "Daily allowance (AED)"}><input className="input ltr" value={edit.daily_allowance} onChange={(e) => setEdit({ ...edit, daily_allowance: e.target.value })} /></Field>
            <label className="check"><input type="checkbox" checked={edit.active} onChange={(e) => setEdit({ ...edit, active: e.target.checked })} />{ar ? "فعال" : "Active"}</label>
          </div>
        </Modal>
      )}
    </div>
  );
}

function Menu() {
  const { lang, pick } = useI18n();
  const { me, storeId } = useSession();
  const ar = lang === "ar";
  const [sid, setSid] = useState<number>(storeId || me?.stores[0]?.id || 0);
  const menu = useLoad(() => get<any>(`/api/admin/menu?store_id=${sid}`), [sid]);
  const [edit, setEdit] = useState<any>(null);
  const [cat, setCat] = useState({ name_ar: "", name_en: "" });
  const { busy, run } = useAction();
  return (
    <div className="col" style={{ gap: 14 }}>
      <div className="card card-pad row-wrap">
        <select className="input" style={{ width: "auto" }} value={sid} onChange={(e) => setSid(Number(e.target.value))}>{(me?.stores || []).map((s) => <option key={s.id} value={s.id}>{pick(s)}</option>)}</select>
        <div className="grow" />
        <input className="input" style={{ maxWidth: 160 }} placeholder={ar ? "قسم جديد (عربي)" : "New category (AR)"} value={cat.name_ar} onChange={(e) => setCat({ ...cat, name_ar: e.target.value })} />
        <input className="input" style={{ maxWidth: 160 }} placeholder={ar ? "(إنجليزي)" : "(EN)"} value={cat.name_en} onChange={(e) => setCat({ ...cat, name_en: e.target.value })} />
        <button className="btn" disabled={busy || !cat.name_ar} onClick={() => run(() => post("/api/admin/menu/categories", { store_id: sid, ...cat, name_en: cat.name_en || cat.name_ar }).then(() => { setCat({ name_ar: "", name_en: "" }); menu.reload(); }))}><Plus size={15} />{ar ? "قسم" : "Category"}</button>
        <button className="btn btn-primary" onClick={() => setEdit({ store_id: sid, name_ar: "", name_en: "", price: "", category_id: null, channel_prices: {}, active: true })}><Plus size={15} />{ar ? "صنف" : "Item"}</button>
      </div>
      {!menu.data ? <Loading /> : menu.data.items.length === 0 ? <Empty /> : (
        <div className="card"><div className="table-wrap"><table className="table">
          <thead><tr><th>{ar ? "الصنف" : "Item"}</th><th>{ar ? "القسم" : "Category"}</th><th className="n">{ar ? "السعر" : "Price"}</th><th className="n">{ar ? "طلبات" : "Talabat"}</th><th></th></tr></thead>
          <tbody>{menu.data.items.map((i: any) => <tr key={i.id} className="clickable" onClick={() => setEdit({ ...i })}><td><b>{i.name_ar}</b><div className="small muted">{i.name_en}</div></td><td className="small">{pick(menu.data.categories.find((c: any) => c.id === i.category_id))}</td><td className="n num">{money(i.price)}</td><td className="n num small">{i.channel_prices?.talabat ? money(i.channel_prices.talabat) : "—"}</td><td>{!i.active && <span className="badge">{ar ? "موقوف" : "off"}</span>}</td></tr>)}</tbody></table></div></div>
      )}
      {edit && (
        <Modal title={edit.id ? edit.name_ar : (ar ? "صنف جديد" : "New item")} onClose={() => setEdit(null)} footer={<><button className="btn" onClick={() => setEdit(null)}>{ar ? "إلغاء" : "Cancel"}</button>
          <button className="btn btn-primary" disabled={busy || !edit.name_ar || !edit.price} onClick={() => run(() => (edit.id ? patch(`/api/admin/menu/items/${edit.id}`, edit) : post("/api/admin/menu/items", { ...edit, name_en: edit.name_en || edit.name_ar })).then(() => { setEdit(null); menu.reload(); }), ar ? "تم الحفظ" : "Saved")}>{ar ? "حفظ" : "Save"}</button></>}>
          <div className="col">
            <div className="grid grid-2">
              <Field label={ar ? "الاسم بالعربي" : "Arabic name"}><input className="input" value={edit.name_ar} onChange={(e) => setEdit({ ...edit, name_ar: e.target.value })} /></Field>
              <Field label={ar ? "الاسم بالإنجليزي" : "English name"}><input className="input" value={edit.name_en} onChange={(e) => setEdit({ ...edit, name_en: e.target.value })} /></Field>
              <Field label={ar ? "السعر (شامل الضريبة)" : "Price (VAT incl.)"} hint={edit.id ? (ar ? "تغيير السعر يحتاج صلاحية ويُسجل وينبّه المالك" : "Price changes need the right, are logged and alert the owner") : undefined}><input className="input ltr" value={edit.price} onChange={(e) => setEdit({ ...edit, price: e.target.value })} /></Field>
              <Field label={ar ? "القسم" : "Category"}><select className="input" value={edit.category_id ?? ""} onChange={(e) => setEdit({ ...edit, category_id: e.target.value ? Number(e.target.value) : null })}><option value="">—</option>{menu.data.categories.map((c: any) => <option key={c.id} value={c.id}>{pick(c)}</option>)}</select></Field>
              {["talabat", "noon", "beanz"].map((p) => <Field key={p} label={`${ar ? "سعر" : "Price"} ${p}`}><input className="input ltr" value={edit.channel_prices?.[p] ?? ""} onChange={(e) => setEdit({ ...edit, channel_prices: { ...edit.channel_prices, [p]: e.target.value } })} /></Field>)}
            </div>
            <label className="check"><input type="checkbox" checked={edit.active} onChange={(e) => setEdit({ ...edit, active: e.target.checked })} />{ar ? "متاح للبيع" : "Available"}</label>
          </div>
        </Modal>
      )}
    </div>
  );
}

function Integrations() {
  const { lang } = useI18n();
  const ar = lang === "ar";
  const s = useLoad(() => get<any>("/api/admin/settings"), []);
  const refs = useLoad(() => get<any[]>("/api/integrations/loyverse/refs").catch(() => []), []);
  const { busy, run } = useAction();
  const [ids, setIds] = useState("");
  useEffect(() => { if (s.data) setIds((s.data.telegram_chat_ids || []).join(", ")); }, [s.data]);
  if (!s.data) return <Loading />;
  const lv = s.data.loyverse_state;
  return (
    <div className="grid grid-2">
      <div className="card card-pad col">
        <h2>{ar ? "تنبيهات تيليجرام" : "Telegram alerts"}</h2>
        <div className="small text-2">{ar ? "التنبيهات الحرجة والمهمة تصل لتيليجرام حتى لو كان الهاتف مقفلاً. رمز البوت يُضبط في الخادم، وأرقام المحادثات هنا." : "Critical and high alerts reach Telegram even on a locked phone. The bot token is set on the server; chat ids here."}</div>
        <div className="row-wrap"><span className={`badge ${s.data.telegram_bot_configured ? "good" : "high"}`}>{s.data.telegram_bot_configured ? (ar ? "رمز البوت موجود" : "Bot token set") : (ar ? "رمز البوت غير مضبوط في الخادم" : "Bot token missing on server")}</span></div>
        <Field label={ar ? "أرقام المحادثات (Chat IDs)" : "Chat IDs"} hint={ar ? "افصل بينها بفاصلة" : "Comma separated"}><input className="input ltr" value={ids} onChange={(e) => setIds(e.target.value)} /></Field>
        <div className="row">
          <button className="btn btn-primary" disabled={busy} onClick={() => run(() => put("/api/admin/settings/telegram", { ids: ids.split(",").map((x) => x.trim()).filter(Boolean) }).then(s.reload), ar ? "تم الحفظ" : "Saved")}>{ar ? "حفظ" : "Save"}</button>
          <button className="btn" disabled={busy} onClick={() => run(() => post("/api/admin/settings/telegram/test"), ar ? "أُرسلت رسالة اختبار" : "Test sent")}><Send size={15} />{ar ? "رسالة اختبار" : "Send test"}</button>
        </div>
      </div>
      <div className="card card-pad col">
        <h2>Loyverse</h2>
        <div className="small text-2">{ar ? "مراقبة للقراءة فقط: كل مرتجع أو فاتورة ملغاة أو رقم فاتورة ناقص أو بيع باسم Owner يصل كتنبيه فوري. لا يتم تغيير أي شيء في Loyverse." : "Read-only monitoring: every refund, cancelled receipt, missing receipt number or Owner-login sale becomes an instant alert. Nothing is changed in Loyverse."}</div>
        <div className="row-wrap"><span className={`badge ${s.data.loyverse_configured ? "good" : "high"}`}>{s.data.loyverse_configured ? (ar ? "المفتاح مضبوط" : "Token set") : (ar ? "مفتاح Loyverse غير مضبوط في الخادم" : "Loyverse token missing on server")}</span>
          {lv?.last_ok_at && <span className="badge">{ar ? "آخر مزامنة" : "Last sync"} {dateTime(lv.last_ok_at, lang)}</span>}</div>
        <div className="row">
          <button className="btn" disabled={busy || !s.data.loyverse_configured} onClick={() => run(() => post("/api/integrations/loyverse/sync", {}).then(s.reload), ar ? "تمت المزامنة" : "Synced")}><RefreshCw size={15} />{ar ? "مزامنة الآن" : "Sync now"}</button>
          <button className="btn" disabled={busy || !s.data.loyverse_configured} onClick={() => run(() => post("/api/integrations/loyverse/sync", { days: 90 }).then(s.reload), ar ? "تم سحب آخر 90 يوماً" : "Last 90 days pulled")}>{ar ? "سحب آخر 90 يوماً" : "Pull last 90 days"}</button>
        </div>
        {(refs.data || []).length > 0 && <div className="small"><b>{ar ? "أرقام المطاعم في Loyverse (ضعها في إعدادات المطعم):" : "Loyverse store ids (put them in store settings):"}</b>{(refs.data || []).filter((r: any) => r.kind === "store").map((r: any) => <div key={r.id} className="ltr num">{r.name}: {r.id}</div>)}</div>}
      </div>
    </div>
  );
}

function Security() {
  const { lang } = useI18n();
  const { me, refresh } = useSession();
  const ar = lang === "ar";
  const { busy, run } = useAction();
  const [setup, setSetup] = useState<any>(null);
  const [qr, setQr] = useState("");
  const [code, setCode] = useState("");
  const [cur, setCur] = useState("");
  const [pin, setPin] = useState("");
  useEffect(() => { if (setup?.uri) QRCode.toDataURL(setup.uri, { margin: 1, width: 220 }).then(setQr); }, [setup]);
  return (
    <div className="grid grid-2">
      <div className="card card-pad col">
        <div className="row"><ShieldCheck size={20} /><h2>{ar ? "التحقق بخطوتين" : "Two-step verification"}</h2></div>
        {me?.user.totp_enabled ? <div className="banner good"><Check size={18} /><div>{ar ? "مفعّل لحسابك" : "On for your account"}</div></div> : !setup ? (
          <>
            <div className="small text-2">{ar ? "استخدم تطبيق Google Authenticator أو Microsoft Authenticator. بعد التفعيل يُطلب الرمز عند كل دخول بكلمة المرور." : "Use Google or Microsoft Authenticator. After this, sign-in with a password also asks for the code."}</div>
            <button className="btn btn-primary" disabled={busy} onClick={() => run(() => post("/api/auth/totp/setup").then(setSetup))}><KeyRound size={16} />{ar ? "بدء التفعيل" : "Start"}</button>
          </>
        ) : (
          <>
            {qr && <img src={qr} alt="QR" width={220} height={220} style={{ alignSelf: "center", borderRadius: 12 }} />}
            <div className="small muted ltr" style={{ wordBreak: "break-all" }}>{setup.secret}</div>
            <Field label={ar ? "الرمز من التطبيق" : "Code from the app"}><input className="input input-lg ltr" inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} /></Field>
            <button className="btn btn-primary" disabled={busy || code.length < 6} onClick={() => run(() => post("/api/auth/totp/enable", { code }).then(() => { setSetup(null); refresh(); }), ar ? "تم التفعيل" : "Enabled")}>{ar ? "تفعيل" : "Enable"}</button>
          </>
        )}
      </div>
      <div className="card card-pad col">
        <h2>{ar ? "تغيير الرقم السري" : "Change PIN"}</h2>
        <div className="small text-2">{ar ? "الرقم السري يُستخدم لتأكيد الموافقات." : "Your PIN confirms approvals."}</div>
        <Field label={ar ? "الرقم السري أو كلمة المرور الحالية" : "Current PIN or password"}><input className="input ltr" type="password" value={cur} onChange={(e) => setCur(e.target.value)} /></Field>
        <Field label={ar ? "الرقم السري الجديد" : "New PIN"}><input className="input ltr" inputMode="numeric" value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} /></Field>
        <button className="btn btn-primary" disabled={busy || !cur || pin.length < 4} onClick={() => run(() => post("/api/auth/change-secret", { current: cur, new_pin: pin }).then(() => { setCur(""); setPin(""); }), ar ? "تم التغيير" : "Changed")}>{ar ? "حفظ" : "Save"}</button>
      </div>
    </div>
  );
}
