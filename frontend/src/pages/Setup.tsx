import { ChefHat, Coffee, Languages, MonitorSmartphone, Smartphone } from "lucide-react";
import { useEffect, useState } from "react";
import { Field, useAction } from "../components/ui";
import { get, post, tokens } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useSession } from "../lib/session";

/** First screen on a new device: register it. The owner approves it (or signs in on it himself). */
export default function SetupPage() {
  const { lang, setLang, pick } = useI18n();
  const { refreshDevice } = useSession();
  const { busy, run } = useAction();
  const [stores, setStores] = useState<any[]>([]);
  const [kind, setKind] = useState<"personal" | "pos" | "kds">("personal");
  const [name, setName] = useState("");
  const [storeId, setStoreId] = useState<number | "">("");
  const ar = lang === "ar";
  useEffect(() => { get<any[]>("/api/public/stores").then(setStores).catch(() => {}); }, []);

  const kinds = [
    { id: "personal" as const, icon: <Smartphone size={22} />, t: ar ? "جهازي الشخصي" : "My personal device", d: ar ? "للمالك والمدراء: المتابعة والموافقات" : "Owner & managers: monitoring and approvals" },
    { id: "pos" as const, icon: <MonitorSmartphone size={22} />, t: ar ? "جهاز بيع (كاشير)" : "Cashier device", d: ar ? "جهاز المطعم للطلبات والدفع" : "Store device for orders and payments" },
    { id: "kds" as const, icon: <ChefHat size={22} />, t: ar ? "شاشة المطبخ" : "Kitchen screen", d: ar ? "تعرض الطلبات للمطبخ" : "Shows orders to the kitchen" },
  ];

  const submit = () => run(async () => {
    const r = await post<{ device_token: string }>("/api/devices/register", { name: name.trim(), kind, store_id: kind === "personal" ? null : storeId || null });
    tokens.device = r.device_token;
    await refreshDevice();
  });

  return (
    <div className="center-screen">
      <div className="card auth-card card-pad" style={{ maxWidth: 520 }}>
        <div className="row between" style={{ marginBottom: 18 }}>
          <div className="row"><div className="brand-mark"><Coffee size={20} /></div><div><div className="brand-name">{ar ? "سلمى" : "SALMA"}</div><div className="brand-sub">{ar ? "تسجيل جهاز جديد" : "Register a new device"}</div></div></div>
          <button className="btn btn-sm" onClick={() => setLang(ar ? "en" : "ar")}><Languages size={15} />{ar ? "English" : "العربية"}</button>
        </div>
        <p className="text-2" style={{ marginTop: 0 }}>{ar ? "كل جهاز يُسجَّل باسمه حتى نعرف من أي جهاز تم كل إجراء. لن يعمل الجهاز حتى يعتمده المالك." : "Every device is registered by name, so every action shows which device it came from. It works only after the owner approves it."}</p>
        <div className="col" style={{ gap: 8, marginBottom: 14 }}>
          {kinds.map((k) => (
            <button key={k.id} className={`type-btn ${kind === k.id ? "active" : ""}`} onClick={() => setKind(k.id)}>
              {k.icon}<div><div>{k.t}</div><div className="small muted" style={{ fontWeight: 400 }}>{k.d}</div></div>
            </button>
          ))}
        </div>
        <div className="col">
          <Field label={ar ? "اسم الجهاز" : "Device name"} hint={ar ? "مثال: آيفون عبدالله، كاشير 1 أوف كافيه" : "e.g. Abdullah's iPhone, OFF CAFE cashier 1"}>
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          {kind !== "personal" && (
            <Field label={ar ? "المطعم" : "Store"}>
              <select className="input" value={storeId} onChange={(e) => setStoreId(e.target.value ? Number(e.target.value) : "")}>
                <option value="">—</option>
                {stores.map((s) => <option key={s.id} value={s.id}>{pick(s)}</option>)}
              </select>
            </Field>
          )}
          <button className="btn btn-primary btn-lg btn-block" disabled={busy || name.trim().length < 2 || (kind !== "personal" && !storeId)} onClick={submit}>
            {ar ? "تسجيل الجهاز" : "Register device"}
          </button>
        </div>
      </div>
    </div>
  );
}
