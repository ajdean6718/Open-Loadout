import { useEffect, useState } from "react";
import { api, money } from "../lib/api";
import { useStore } from "../lib/store";
import { Tag, useAction } from "./ui";

const digits = (v: string) => v.replace(/[^\d]/g, "");

/** Cash you are carrying that is not banked yet. Over your limit it turns amber and says so. */
export function Cash() {
  const profile = useStore((s) => s.state!.profile);
  const atm = useStore((s) => s.state!.nearby.find((i) => i.category === "atm" && i.where));
  const [editing, setEditing] = useState(false);
  const [cash, setCash] = useState("");
  const [warnAt, setWarnAt] = useState("");
  const { run, busy, error } = useAction();
  const over = profile.cash_over_threshold;
  const limit = profile.cash_warning_threshold;
  const amount = money(profile.unbanked_cash);
  const put = (body: Record<string, unknown>) => run("profile", () => api.put("/api/profile", body));

  useEffect(() => {
    if (editing) {
      setCash(String(profile.unbanked_cash));
      setWarnAt(String(limit));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editing]);

  return (
    <section className="panel cash" aria-label="Carrying" data-bar={over ? "amber" : undefined}>
      <div className="cash-top">
        <div className="cash-row">
          <h2 className="label m-0">Carrying</h2>
          <div className="cash-side">
            {over ? <Tag tone="amber" glyph="warn">Bank it</Tag> : <span className="cash-limit">Limit {money(limit)}</span>}
            <button type="button" className="cash-edit" aria-expanded={editing} title="Change what you are carrying, or your limit" onClick={() => setEditing(!editing)}>{editing ? "Close" : "Edit"}</button>
          </div>
        </div>
        <div className="cash-row">
          <p className="cash-amount" data-long={amount.length > 10 || undefined}>{amount}</p>
          <button type="button" className="btn btn-sm cash-bank" disabled={profile.unbanked_cash === 0 || busy !== null} onClick={() => void put({ unbanked_cash: 0 })}>Banked it</button>
        </div>
      </div>
      <div className="cash-meter" aria-hidden="true"><span style={{ transform: `scaleX(${limit > 0 ? Math.min(1, profile.unbanked_cash / limit) : 0})` }} /></div>
      {over && <p className="cash-note">{money(profile.unbanked_cash - limit)} over your {money(limit)} limit.{atm ? ` Nearest ATM: ${atm.where}.` : ""}</p>}
      {editing && (
        <form className="cash-form" onSubmit={(e) => { e.preventDefault(); void put({ unbanked_cash: Number(cash) || 0, cash_warning_threshold: Number(warnAt) || 0 }).then((ok) => ok && setEditing(false)); }}>
          <label>
            <span className="label">Carrying</span>
            <input className="field" inputMode="numeric" value={cash} onChange={(e) => setCash(digits(e.target.value))} />
          </label>
          <label>
            <span className="label">Warn me at</span>
            <input className="field" inputMode="numeric" value={warnAt} onChange={(e) => setWarnAt(digits(e.target.value))} />
          </label>
          <button type="submit" className="btn btn-sm" disabled={busy !== null}>Save</button>
          <p className="cash-help">The cash he reads off the picture updates this by itself.</p>
        </form>
      )}
      {error && <p className="form-error cash-error" role="alert">{error}</p>}
    </section>
  );
}
