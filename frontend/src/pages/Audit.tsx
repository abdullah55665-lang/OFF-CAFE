import { CheckCircle2, Search, ShieldAlert, ShieldCheck } from "lucide-react";
import { useMemo, useState } from "react";
import { Empty, Loading, useAction, useLoad } from "../components/ui";
import { get } from "../lib/api";
import { dateTime, money } from "../lib/format";
import { useI18n } from "../lib/i18n";
import { useSession } from "../lib/session";

export default function AuditPage() {
  const { lang } = useI18n();
  const { storeId, me } = useSession();
  const ar = lang === "ar";
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [start, setStart] = useState("");
  const qs = useMemo(() => {
    const p = new URLSearchParams({ limit: "300" });
    if (storeId) p.set("store_id", String(storeId));
    if (q) p.set("q", q);
    if (type) p.set("event_type", type);
    if (start) { p.set("start", start); p.set("end", start); }
    return p.toString();
  }, [storeId, q, type, start]);
  const list = useLoad(() => get<any[]>(`/api/audit?${qs}`), [qs]);
  const [verify, setVerify] = useState<any[] | null>(null);
  const { busy, run } = useAction();
  const types = ["", "order", "kitchen", "payment", "approval", "cash", "closing", "consumption", "rights", "auth", "device", "user", "menu", "loyverse"];
  return (
    <div className="col" style={{ gap: 14 }}>
      <div className="card card-pad row-wrap">
        <div className="row grow" style={{ minWidth: 200 }}><Search size={18} className="muted" /><input className="input" placeholder={ar ? "رقم طلب، موظف، سبب…" : "Order id, employee, reason…"} value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <select className="input" style={{ width: "auto" }} value={type} onChange={(e) => setType(e.target.value)}>{types.map((t) => <option key={t} value={t}>{t || (ar ? "كل الأنواع" : "All types")}</option>)}</select>
        <input className="input" type="date" style={{ width: "auto" }} value={start} onChange={(e) => setStart(e.target.value)} />
        {me?.user.is_master && <button className="btn" disabled={busy} onClick={() => run(() => get<any[]>("/api/audit/verify").then(setVerify))}><ShieldCheck size={16} />{ar ? "فحص سلامة السجل" : "Verify integrity"}</button>}
      </div>
      {verify && (
        <div className={`banner ${verify.every((v) => v.ok) ? "good" : "critical"}`}>
          {verify.every((v) => v.ok) ? <CheckCircle2 size={18} /> : <ShieldAlert size={18} />}
          <div><div className="t">{verify.every((v) => v.ok) ? (ar ? "السجل سليم ولم يُعدَّل" : "The log is intact") : (ar ? "تم اكتشاف تعديل في السجل!" : "Tampering detected!")}</div>
            <div className="d small">{verify.map((v) => `${v.chain}: ${v.checked} ${v.ok ? "✓" : `✗ @${v.broken_at}`}`).join(" · ")}</div></div>
        </div>
      )}
      <div className="card">
        {list.loading && !list.data ? <Loading /> : (list.data || []).length === 0 ? <Empty /> : (
          <div className="table-wrap"><table className="table">
            <thead><tr><th>{ar ? "الوقت" : "Time"}</th><th>{ar ? "الحدث" : "Event"}</th><th>{ar ? "من" : "Who"}</th><th>{ar ? "الجهاز" : "Device"}</th><th>{ar ? "التفاصيل" : "Details"}</th><th className="n">{ar ? "المبلغ" : "Amount"}</th><th>Hash</th></tr></thead>
            <tbody>{(list.data || []).map((e) => (
              <tr key={e.id}>
                <td className="small nowrap">{dateTime(e.at, lang)}</td>
                <td><code className="small">{e.type}</code></td>
                <td className="small">{e.actor}<div className="muted">{e.actor_role}</div></td>
                <td className="small">{e.device_id ?? "—"}<div className="muted ltr">{e.ip}</div></td>
                <td className="small" style={{ maxWidth: 360 }}><div className="ellipsis" title={JSON.stringify(e.after || e.before)}>{e.reason || JSON.stringify(e.after || e.before || {})}</div></td>
                <td className="n num small">{e.amount ? money(e.amount) : ""}</td>
                <td className="small muted ltr">{e.seq}:{e.hash}</td>
              </tr>))}</tbody></table></div>
        )}
      </div>
    </div>
  );
}
