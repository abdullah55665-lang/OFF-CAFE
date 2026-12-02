import { Check, CheckCircle2, ExternalLink } from "lucide-react";
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Empty, LevelBadge, LevelIcon, Loading, Modal, Tabs, useAction, useLoad } from "../components/ui";
import { get, post } from "../lib/api";
import { dateTime } from "../lib/format";
import { LEVELS, useI18n } from "../lib/i18n";
import { useLiveRefresh } from "../lib/live";
import { useSession } from "../lib/session";

export default function AlertsPage() {
  const { lang, pick } = useI18n();
  const { storeId, me } = useSession();
  const { id } = useParams();
  const navigate = useNavigate();
  const ar = lang === "ar";
  const [level, setLevel] = useState<string>("all");
  const [openOnly, setOpenOnly] = useState(true);
  const list = useLoad(() => get<any[]>(`/api/alerts?open_only=${openOnly}&limit=300${storeId ? `&store_id=${storeId}` : ""}`), [openOnly, storeId]);
  useLiveRefresh(["alert.created", "alert.updated"], list.reload);
  const rows = (list.data || []).filter((a) => level === "all" || a.level === level);
  const counts = (list.data || []).reduce((acc: Record<string, number>, a) => { acc[a.level] = (acc[a.level] || 0) + 1; return acc; }, {});
  const storeName = (sid: number | null) => (sid ? pick(me?.stores.find((s) => s.id === sid)) : ar ? "عام" : "General");
  const selected = id ? (list.data || []).find((a) => String(a.id) === id) : null;

  return (
    <div className="col" style={{ gap: 14 }}>
      <div className="row between" style={{ flexWrap: "wrap", gap: 10 }}>
        <Tabs value={level} onChange={setLevel} items={[
          { id: "all", label: <>{ar ? "الكل" : "All"} <span className="count soft">{(list.data || []).length}</span></> },
          ...Object.keys(LEVELS).map((l) => ({ id: l, label: <><LevelIcon level={l} size={14} />{pick(LEVELS[l])}{counts[l] ? <span className={`count ${l === "critical" ? "" : "soft"}`}>{counts[l]}</span> : null}</> })),
        ]} />
        <label className="check"><input type="checkbox" checked={openOnly} onChange={(e) => setOpenOnly(e.target.checked)} />{ar ? "غير المعالجة فقط" : "Open only"}</label>
      </div>
      {list.loading && !list.data ? <Loading /> : rows.length === 0 ? <Empty icon={<CheckCircle2 size={24} />} title={ar ? "لا توجد تنبيهات" : "No alerts"} /> : (
        <div className="col">
          {rows.map((a) => <AlertRow key={a.id} a={a} storeName={storeName(a.store_id)} onOpen={() => navigate(`/alerts/${a.id}`)} />)}
        </div>
      )}
      {selected && <AlertDetail a={selected} storeName={storeName(selected.store_id)} onClose={() => navigate("/alerts")} onDone={() => { list.reload(); navigate("/alerts"); }} />}
    </div>
  );
}

function AlertRow({ a, storeName, onOpen }: { a: any; storeName: string; onOpen: () => void }) {
  const { lang } = useI18n();
  const ar = lang === "ar";
  return (
    <div className={`alert-card ${a.level}`} onClick={onOpen} style={{ cursor: "pointer", opacity: a.ack_at ? 0.65 : 1 }}>
      <span className="stripe" />
      <div className="ico"><LevelIcon level={a.level} /></div>
      <div className="grow">
        <div className="row-wrap"><LevelBadge level={a.level} /><span className="badge">{storeName}</span><span className="small muted">{dateTime(a.last_at, lang)}</span>{a.count > 1 && <span className="badge">×{a.count}</span>}{a.ack_at && <span className="badge good"><Check size={11} />{ar ? "تمت المعالجة" : "Handled"}</span>}</div>
        <div style={{ fontWeight: 600, marginTop: 4 }}>{ar ? a.title_ar : a.title_en}</div>
        {(ar ? a.body_ar : a.body_en) && <div className="body">{ar ? a.body_ar : a.body_en}</div>}
      </div>
    </div>
  );
}

function AlertDetail({ a, storeName, onClose, onDone }: { a: any; storeName: string; onClose: () => void; onDone: () => void }) {
  const { lang } = useI18n();
  const ar = lang === "ar";
  const navigate = useNavigate();
  const { busy, run } = useAction();
  const [note, setNote] = useState("");
  const d = a.data || {};
  return (
    <Modal title={<span className="row"><LevelBadge level={a.level} />{storeName}</span>} onClose={onClose} footer={<>
      {!a.ack_at && <button className="btn btn-primary" disabled={busy} onClick={() => run(() => post(`/api/alerts/${a.id}/ack`, { note }).then(onDone), ar ? "تم" : "Done")}><Check size={16} />{ar ? "تمت المعالجة" : "Mark handled"}</button>}
      <button className="btn" onClick={onClose}>{ar ? "إغلاق" : "Close"}</button></>}>
      <div className="col">
        <h3>{ar ? a.title_ar : a.title_en}</h3>
        {(ar ? a.body_ar : a.body_en) && <div className="text-2" style={{ whiteSpace: "pre-line" }}>{ar ? a.body_ar : a.body_en}</div>}
        <div className="small muted">{ar ? "أول مرة" : "First"} {dateTime(a.created_at, lang)} · {ar ? "آخر مرة" : "Last"} {dateTime(a.last_at, lang)} · ×{a.count}</div>
        <div className="row-wrap">
          {d.order_id && <button className="btn btn-sm" onClick={() => navigate(`/orders?open=${d.order_id}`)}><ExternalLink size={14} />{ar ? "فتح الطلب" : "Open order"}</button>}
          {d.approval_id && <button className="btn btn-sm" onClick={() => navigate("/approvals")}><ExternalLink size={14} />{ar ? "الموافقات" : "Approvals"}</button>}
          {d.closing_id && <button className="btn btn-sm" onClick={() => navigate(`/closing/${d.closing_id}`)}><ExternalLink size={14} />{ar ? "فتح التقفيل" : "Open closing"}</button>}
          {d.receipt_number && <span className="badge">{d.receipt_number}</span>}
        </div>
        {a.ack_at ? <div className="banner good small">{ar ? "عولج" : "Handled"} {dateTime(a.ack_at, lang)} {a.ack_note ? `— ${a.ack_note}` : ""}</div> :
          <textarea className="input" placeholder={ar ? "ملاحظة: ماذا وجدت؟" : "Note: what did you find?"} value={note} onChange={(e) => setNote(e.target.value)} />}
      </div>
    </Modal>
  );
}
