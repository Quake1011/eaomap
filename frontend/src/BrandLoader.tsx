import mark from "./loading-mark.svg";

export function BrandLoader({ label, full = false }: { label: string; full?: boolean }) {
  return <div role="status" className={full ? "brand-wait full" : "brand-wait"}>
    <img src={mark} alt="" width="137" height="35" />
    <span>{label}</span>
  </div>;
}
