import { createPortal } from "react-dom";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { CalendarBlank, CheckCircle, HardHat, PauseCircle, SquaresFour, X, Check, MagnifyingGlass } from "@phosphor-icons/react";
import { normalizeCategoryLabel, type StatusGroup } from "./mapPresentation";

import { useSymbolFor } from "./categoryDesign";

export function CategoryIcon({ name, size = 22 }: { name: string; size?: number }) {
  const { path, color } = useSymbolFor()(name);
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none"
      stroke={color} strokeWidth="2.1" strokeLinejoin="round" strokeLinecap="round">
      <path d={path} />
    </svg>
  );
}

export function CategoryBadge({ name }: { name: string }) {
  return <span className="category-badge" title={name || "Без категории"} style={{ backgroundColor: useSymbolFor()(name).color + "15" }}>
    <CategoryIcon name={name} />
  </span>;
}

const statuses = { done: CheckCircle, active: HardHat, paused: PauseCircle, planned: CalendarBlank, all: SquaresFour };
export function StatusIcon({ status }: { status: StatusGroup | "" }) {
  const Mark = statuses[status || "all"];
  return <Mark className={"status-icon is-" + status} size={17} weight="fill" aria-hidden="true" />;
}

export function CategoryDialog({title, close, children}: {title:string; close:()=>void; children:ReactNode}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const node = ref.current!;
    node.showModal();
    return () => node.close();
  }, []);
  return createPortal(<dialog className="direction-dialog" ref={ref} aria-labelledby={titleId}
    onKeyDown={event => {
      if (event.key === "Escape") {event.stopPropagation(); event.preventDefault(); close();}
    }}
    onCancel={event => {event.preventDefault(); close();}}
    onClick={event => {if (event.target === event.currentTarget) close();}}>
    <div className="direction-inner">
      <header><h2 id={titleId}>{title}</h2><button type="button" onClick={close} aria-label="Закрыть"><X size={21}/></button></header>
      {children}
    </div>
  </dialog>,document.body);
}

type BarProps = {
  categories: string[];
  active: string;
  countFor: (category: string) => number;
  allStatusesCount: (category: string) => number;
  onChange: (category: string) => void;
  showAllStatuses: (category: string) => void;
};

export function CategoryList({categories, active, countFor, allStatusesCount, onChange, showAllStatuses, close}: BarProps & {close:()=>void}) {
  const [query, setQuery] = useState("");
  const search = normalizeCategoryLabel(query);
  const matches = categories.filter(name => normalizeCategoryLabel(name).includes(search));
  const firstUnavailable = matches.findIndex(name => !allStatusesCount(name) && name !== active);
  const select = (name:string, all = false) => {
    (all ? showAllStatuses : onChange)(name);
    close();
  };
  return <CategoryDialog title="Направления" close={close}>
    <label className="direction-search"><MagnifyingGlass size={20}/>
      <input type="search" placeholder="Поиск по названию" aria-label="Найти направление" value={query} onChange={event => setQuery(event.target.value)} />
    </label>
    <div className="direction-options">
      {!search && <button type="button" aria-pressed={!active} onClick={() => select("")}>
        <SquaresFour size={23}/><span>Все направления</span>{!active && <Check size={18}/>}
      </button>}
      {matches.map((name, index) => {
        const chosen = normalizeCategoryLabel(active) === normalizeCategoryLabel(name);
        const count = countFor(name);
        const available = !count && allStatusesCount(name);
        return <div key={name}>
          {index === firstUnavailable && <p className="direction-unavailable">Нет проектов по выбранным условиям</p>}
          <button type="button" aria-pressed={chosen} disabled={!chosen && !count && !available}
          onClick={() => select(chosen ? "" : name, !!available && !chosen)}>
          <CategoryIcon name={name}/><span>{name}
            {!!available && !chosen && <small>Показать все статусы</small>}
          </span>{chosen && <Check size={18}/>}<b>{available || count}</b>
        </button></div>;
      })}
      {!matches.length && <p role="status">Ничего не найдено</p>}
    </div>
  </CategoryDialog>;
}

export function CategoryBar(props: BarProps) {
  const {categories, active, countFor, allStatusesCount, onChange, showAllStatuses} = props;
  const [open, setOpen] = useState(false);
  const [width, setWidth] = useState(0);
  const symbolFor = useSymbolFor();
  const [hint, setHint] = useState("");
  const dock = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const available = hint ? allStatusesCount(hint) : 0;
  useEffect(() => {
    if (!hint) return;
    const outside = (event: PointerEvent) => {
      if (!dock.current?.contains(event.target as Node)) setHint("");
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [hint]);
  function dismiss() {
    setHint("");
    trigger.current?.focus({ preventScroll: true });
  }
  useEffect(() => {
    if (!dock.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(dock.current);
    return () => observer.disconnect();
  }, [categories.length]);
  if (!categories.length) return null;
  const slots = Math.max(2, Math.min(8, Math.floor((width - 10) / (width < 560 ? 77 : 109))));
  const quick = categories.filter(name => allStatusesCount(name) || name === active).slice(0, slots - 1);
  if (active && !quick.includes(active)) quick[quick.length - 1] = active;
  return (
    <div className="category-dock" role="group" aria-label="Быстрый выбор направления" ref={dock}
      onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setHint(""); }}
      onKeyDown={event => { if (hint && event.key === "Escape") { event.preventDefault(); dismiss(); } }}>
      <div className="category-strip">
        {quick.map(name => {
          const info = symbolFor(name);
          const chosen = normalizeCategoryLabel(active) === normalizeCategoryLabel(name);
          const count = countFor(name);
          const title = chosen ? "Показать все направления" : name + " · " + count;
          return <button type="button" key={name} className={!count && !chosen ? "empty-category" : ""}
            aria-label={name + " · " + count} aria-pressed={chosen} title={title}
            aria-expanded={!count && !chosen ? hint === name : undefined}
            style={{ color: info.color }} onClick={event => {
              if (!chosen && !count) {
                trigger.current = event.currentTarget;
                setHint(hint === name ? "" : name);
                return;
              }
              setHint("");
              onChange(chosen ? "" : name);
            }}>
            <CategoryIcon name={name} size={23} />
            <span>{info.label}</span>
          </button>;
        })}
        <button type="button" className="directions-all" aria-label={`Все направления, ${categories.length}`}
          aria-haspopup="dialog" onClick={() => {setHint("");setOpen(true);}}>
          <SquaresFour size={23} weight="duotone"/><span>Все · {categories.length}</span>
        </button>
      </div>
      {open && <CategoryList {...props} close={() => setOpen(false)}/>}
      {hint && <div className="category-hint" role="status">
        <button type="button" aria-label="Закрыть подсказку" onClick={dismiss}><X size={18}/></button>
        <strong>{hint}</strong>
        <span>{available ? "С выбранным статусом проектов нет." : "Нет проектов по выбранным условиям."}</span>
        {available > 0 && <button type="button" onClick={() => { dismiss(); showAllStatuses(hint); }}>
          Показать все статусы · {available}
        </button>}
      </div>}
    </div>
  );
}
