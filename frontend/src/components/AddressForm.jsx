// Shared by the Profile page and checkout. Controlled: parent owns the value.
export const EMPTY_ADDRESS = { line1: "", line2: "", city: "", state: "", pincode: "" };

export const addressComplete = (a) => !!(a?.line1?.trim() && a?.city?.trim() && a?.state?.trim() && /^\d{6}$/.test(a?.pincode || ""));

// Send only filled fields (the API rejects empty strings for required parts and doesn't want a blank line2).
export const cleanAddress = (a) => Object.fromEntries(Object.entries(a).filter(([, v]) => typeof v === "string" && v.trim()).map(([k, v]) => [k, v.trim()]));

export default function AddressForm({ value, onChange }) {
  const set = (k) => (e) => onChange({ ...value, [k]: e.target.value });
  return (
    <div className="addr">
      <input placeholder="Address line 1" value={value.line1} onChange={set("line1")} maxLength={200} required />
      <input placeholder="Address line 2 (optional)" value={value.line2 || ""} onChange={set("line2")} maxLength={200} />
      <input placeholder="City" value={value.city} onChange={set("city")} maxLength={100} required />
      <input placeholder="State" value={value.state} onChange={set("state")} maxLength={100} required />
      <input placeholder="PIN code (6 digits)" value={value.pincode} onChange={set("pincode")} inputMode="numeric" maxLength={6} pattern="\d{6}" required />
    </div>
  );
}
