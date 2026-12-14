import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ArrowClockwise, CaretLeft, CaretRight, MagnifyingGlassMinus, MagnifyingGlassPlus, X } from "@phosphor-icons/react";
import { BrandLoader } from "./BrandLoader";
import type { MapPhoto } from "./api";
import useDialogFocus from "./useDialogFocus";

type Props = {
  items: MapPhoto[];
  index: number;
  title: string;
  stage?: string;
  select: (next: number) => void;
  close: () => void;
};

function MediaFrame({ item, title, step }: { item: MapPhoto; title: string; step: (delta:number) => void }) {
  const [zoom, setZoom] = useState(1);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const [attempt, setAttempt] = useState(0);
  const start = useRef<{x:number; y:number} | null>(null);
  const pane = useRef<HTMLDivElement>(null);
  const video = item.type === "video";
  useEffect(() => {
    const el = pane.current;
    if (el) {
      el.scrollLeft = (el.scrollWidth - el.clientWidth) / 2;
      el.scrollTop = (el.scrollHeight - el.clientHeight) / 2;
    }
  }, [zoom]);
  return <div className="viewer-stage">
    {status === "loading" && <BrandLoader label={video ? "Загрузка видео" : "Загрузка фотографии"}/>}
    {status === "error" ? <div className="viewer-failure" role="alert">
      Материал не удалось открыть.
      <button type="button" onClick={() => {setAttempt(n => n+1);setStatus("loading");}}>
        <ArrowClockwise size={18}/>Повторить
      </button>
    </div> : video ?
      <video key={attempt} controls playsInline src={item.src} poster={item.poster || undefined}
        aria-label={item.alt || title} preload="metadata" onLoadedMetadata={() => setStatus("ready")} onError={() => setStatus("error")}/> :
      <div className="viewer-image" ref={pane} tabIndex={zoom > 1 ? 0 : -1}
        onTouchStart={event => {
          const point = event.touches[0];
          start.current = zoom === 1 && event.touches.length === 1 ? {x:point.clientX,y:point.clientY} : null;
        }}
        onTouchEnd={event => {
          const from = start.current;
          start.current = null;
          if (!from) return;
          const touch = event.changedTouches[0];
          const dx = touch.clientX - from.x;
          if (Math.abs(dx) > Math.max(50, Math.abs(touch.clientY-from.y)*1.6)) step(dx < 0 ? 1 : -1);
        }}>
        <img key={attempt} src={item.src} alt={item.alt || title} referrerPolicy="no-referrer"
          onDoubleClick={() => setZoom(zoom === 1 ? 2 : 1)}
          style={{width:zoom*100+"%",height:zoom*100+"%"}} onLoad={() => setStatus("ready")} onError={() => setStatus("error")}/>
      </div>}
    {!video && status === "ready" && <div className="viewer-zoom">
      <button type="button" disabled={zoom <= 1} aria-label="Уменьшить фото" onClick={() => setZoom(zoom-.5)}><MagnifyingGlassMinus size={20}/></button>
      <button type="button" aria-label="Исходный масштаб" onClick={() => setZoom(1)}>{zoom*100}%</button>
      <button type="button" disabled={zoom >= 3} aria-label="Увеличить фото" onClick={() => setZoom(zoom+.5)}><MagnifyingGlassPlus size={20}/></button>
    </div>}
  </div>;
}

export default function MediaViewer({items,index,title,stage,select,close}:Props) {
  const dialog = useDialogFocus<HTMLDivElement>(true, close);
  const rail = useRef<HTMLDivElement>(null);
  const item = items[index];
  const step = (delta:number) => { if (items[index+delta]) select(index+delta); };
  useEffect(() => {
    const old = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = old; };
  }, []);
  useEffect(() => {
    rail.current?.children[index]?.scrollIntoView({block:"nearest",inline:"nearest"});
  },[index]);
  if (!item) return null;
  return createPortal(<div className="viewer-backdrop" ref={dialog} role="dialog" aria-modal="true"
    aria-label="Просмотр фото и видео" tabIndex={-1}
    onClick={event => { if (event.target === event.currentTarget) close(); }}
    onKeyDown={event => {
      if (event.target instanceof HTMLVideoElement || event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      event.preventDefault();
      step(event.key === "ArrowLeft" ? -1 : 1);
    }}>
    <section className="viewer-window">
      <header><strong>{title}</strong><span>{index+1} из {items.length}</span>
        <button type="button" onClick={close} aria-label="Закрыть просмотр"><X size={22}/></button>
      </header>
      <MediaFrame key={index} item={item} title={title} step={step}/>
      <footer>
        {items.length > 1 && <button type="button" aria-label="Предыдущий материал" disabled={!index} onClick={() => step(-1)}><CaretLeft size={22}/></button>}
        <div className="viewer-copy" aria-live="polite">
          <strong>{item.caption || item.alt || (item.type === "video" ? "Видео объекта" : "Фотография объекта")}</strong>
          {(stage || item.updated_at) && <small>{[stage,item.updated_at].filter(Boolean).join(" · ")}</small>}
        </div>
        {items.length > 1 && <button type="button" aria-label="Следующий материал" disabled={index === items.length-1} onClick={() => step(1)}><CaretRight size={22}/></button>}
      </footer>
      {items.length > 1 && <div className="viewer-thumbs" ref={rail}>
        {items.map((photo,i) => <button key={i} type="button" onClick={() => select(i)}
          aria-pressed={i===index} aria-label={`Материал ${i+1}`}>
          {photo.type === "video" ? "▶ "+(i+1) : <img src={photo.src} referrerPolicy="no-referrer" alt=""/>}
        </button>)}
      </div>}
    </section>
  </div>,document.body);
}
