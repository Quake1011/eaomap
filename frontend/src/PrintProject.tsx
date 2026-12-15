import { dateLabel } from "./InspectionNews";
import { QRCodeSVG } from "qrcode.react";
import { Printer } from "@phosphor-icons/react";
import { CategoryDialog } from "./projectSymbols";
import type { MapObject } from "./api";

export default function PrintProject({ item, close }: { item: MapObject; close: () => void }) {
  const url = location.origin + "/?object=" + item.db_id;
  const p = item.passport;
  return (
    <CategoryDialog title="Печать и QR-код" close={close}>
      <article className="print-project">
        <div className="qr-box">
          <QRCodeSVG value={url} size={146} marginSize={4} level="M" title="Открыть проект на карте ЕАО" />
          <div>
            <small>Карта проектов ЕАО</small>
            <h3>{item.name}</h3>
            {item.verification_status === "demo" && <strong>Демонстрационная запись</strong>}
          </div>
        </div>
        <p>{[item.district, item.locality, item.approximate_address].filter(Boolean).join(" · ")}</p>
        <p>
          {item.category} · {item.status} · {item.year}
        </p>
        {item.description && <p>{item.description}</p>}
        {p?.outcome && <p>{p.outcome}</p>}
        {p?.condition && (
          <p>
            Состояние · {p.condition}
          </p>
        )}
        {item.contractor && <p>Подрядчик · {item.contractor}</p>}
        {item.start_date && <p>Начало работ · {dateLabel(item.start_date)}</p>}
        {p?.completedOn ? <p>Окончание работ · {dateLabel(p.completedOn)}</p> :
          item.deadline && <p>Плановый срок завершения · {dateLabel(item.deadline)}</p>}
        {p?.attributes?.map((a) => (
          <p key={a.label}>
            {a.label} · {a.value} {a.unit}
          </p>
        ))}
        {!!p?.events?.length && <h4>История проекта</h4>}
        {p?.events?.map((e, i) => (
          <p key={i}>
            {e.date} · {e.title}
          </p>
        ))}
        {!!p?.inspections?.length && <h4>Проверки объекта</h4>}
        {p?.inspections?.map((visit, index) => (
          <p key={index}>{[dateLabel(visit.date), visit.description].filter(Boolean).join(" · ")}</p>
        ))}
        {item.source_name && (
          <p>
            Источник · {item.source_name} {item.source_date}
          </p>
        )}
        <a href={url}>{url}</a>
        <button type="button" onClick={() => window.print()}>
          <Printer size={18} />
          Распечатать или сохранить PDF
        </button>
      </article>
    </CategoryDialog>
  );
}
