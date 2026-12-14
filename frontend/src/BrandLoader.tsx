import mark from "./loading-mark.svg";
import still from "./united-russia.svg";

export function BrandLoader({ label, full = false }: { label: string; full?: boolean }) {
  return <div role="status" className={full ? "brand-wait full" : "brand-wait"}>
    <picture>
      <source media="(prefers-reduced-motion: reduce)" srcSet={still} />
      <img src={mark} alt="" width="147" height="66" />
    </picture>
    <span>{label}</span>
  </div>;
}
