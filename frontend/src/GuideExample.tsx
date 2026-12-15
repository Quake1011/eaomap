import {
  ArrowRight, BellSimple, CalendarBlank, CaretDown, CaretLeft, CaretRight, Check, CheckCircle,
  Clock, CloudArrowUp, FileCsv, FloppyDisk, Funnel, GraduationCap, House, ImageSquare, List,
  LockSimple, MagnifyingGlass, MagnifyingGlassPlus, MapPin, Monitor, Moon, Plus, SignOut,
  Sun, Trash, User, WarningCircle, X,
} from "@phosphor-icons/react";
import type { GuideStep } from "./adminGuideTopics";

function MapExample({ polygon }: {polygon:boolean}) {
  const vertices = [[89,32],[202,20],[227,84],[107,94]];
  return <svg className="lesson-map" viewBox="0 0 320 115" aria-label={polygon
    ? "Контур из четырёх вершин. Соедините четвёртую точку с первой."
    : "Проверьте положение метки относительно улиц и зданий."} role="img">
    <rect width="320" height="115" fill="#e4edeb"/>
    <path d="M253 0H320V115H292Z M60 14L216 0L255 98L90 116Z" fill="#c0dfc2"/>
    <path d="M0 4L160 115M0 66L320 17M65 0L101 115M217 0L262 115" stroke="white" strokeWidth="9" fill="none"/>
    <path stroke="#b8c6cc" strokeWidth="13" d="M10 31L40 51 M24 90L72 82 M117 26L149 21 M139 70L148 93 M275 53L307 48 M277 75L309 70"/>
    {polygon ? <>
      <path d="M89 32L202 20L227 84L107 94" stroke="#154dac" strokeWidth="3" fill="#417ee547"/>
      <path d="M107 94L89 32" stroke="#154dac" strokeWidth="3" strokeDasharray="5 4"/>
      <path d="M88 64L96 52L108 59" stroke="#154dac" strokeWidth="3" fill="none"/>
      {vertices.map(([x,y],i)=><g key={i}><circle cx={x} cy={y} r="12" fill={i?"#154dac":"#b9313c"} stroke="white" strokeWidth="2"/>
        <text x={x} y={y+4} textAnchor="middle" fill="white" fontWeight="800" fontSize="13">{i+1}</text></g>)}
    </> : <MapPin x="140" y="21" size={44} weight="fill" color="#254da4"/>}
  </svg>;
}

function Entrance({after}: {after:boolean}) {
  return <svg viewBox="0 0 170 94" role="img" aria-label={after ? "У входа добавлен пандус" : "У входа только ступени"}>
    <rect width="170" height="94" fill="#d2e7fb"/>
    <path fill="#8abb93" d="M0 60L30 42L75 66L150 30L170 46V94H0Z"/>
    <path fill="#f3dbb7" d="M18 14H152V82H18Z"/>
    <path fill="#456384" d="M12 9H158V17H12Z M62 29H100V71H62Z M26 31H49V56H26Z M114 31H139V56H114Z"/>
    <path stroke="#fff" strokeWidth="2" d="M81 30V70M38 31V56M126 31V56M26 42H49M114 42H139"/>
    <path fill="#a2b3c2" d="M0 82H170V94H0ZM54 70H107V76H112V82H49V76H54Z"/>
    {after && <path d="M102 70L165 84M102 56L165 70M104 56V70M155 68V82" stroke="#17549b" strokeWidth="3" fill="none"/>}
  </svg>;
}

function Illustration({diagram}:Pick<GuideStep,"diagram">) {
  switch(diagram) {
    case "polygon": case "pin": return <MapExample polygon={diagram==="polygon"}/>;
    case "geo": return <div className="lesson-line"><code>GeoJSON</code><ArrowRight/><code>[132.92, 48.79]</code></div>;
    case "compare": return <div className="lesson-pair">{["До работ","После работ"].map((stage,i)=>
      <div key={stage}><Entrance after={!!i}/><small>Этап работ</small><span>{stage}<CaretDown/></span></div>)}</div>;
    case "viewer": return <div className="lesson-viewer"><Entrance after/><div className="lesson-line">
      <CaretLeft/>1 / 2<CaretRight/><MagnifyingGlassPlus/>Esc <X/></div></div>;
    case "palette": return <div className="lesson-line">{["#2361bc","#147756","#a75813","#9b4160"].map((color,i)=>
      <i key={color} style={{background:color}}>{!i&&<Check weight="bold"/>}</i>)}<ArrowRight/><i style={{background:"#2361bc"}}><GraduationCap/></i></div>;
    case "sections": return <div className="lesson-stack">{["2. Адрес","4. Источник","5. Медиа"].map(t=>
      <span key={t}>{t}<CheckCircle/></span>)}</div>;
    case "checklist": return <div className="lesson-stack">{["Источник подтверждён","Координаты проверены","Фото добавлено"].map(t=>
      <span key={t}><CheckCircle weight="fill"/>{t}</span>)}</div>;
    case "theme": return <div className="lesson-stack"><span><Monitor/>Авто<Check/></span><span><Sun/>Светлая</span><span><Moon/>Тёмная</span></div>;
    case "table": return <table className="lesson-table"><thead><tr><th>№</th><th>Объект</th><th>Год</th></tr></thead>
      <tbody><tr><td>01</td><td>Школьный двор</td><td>2026</td></tr><tr><td>02</td><td>Читальный зал</td><td>2026</td></tr></tbody></table>;
    case "upload": return <div className="lesson-upload"><CloudArrowUp size={26}/>Выберите файл</div>;
    case "menu": case "bell": return <div className="lesson-line"><List weight="bold"/><House/>Обзор<Monitor/><BellSimple weight={diagram==="bell"?"fill":"regular"}/></div>;
    default: return null;
  }
}

const fieldIcons: Partial<Record<GuideStep["diagram"],typeof User>> = {people:User,privacy:LockSimple,history:Clock,search:MagnifyingGlass,filter:Funnel,
  photo:ImageSquare,csv:FileCsv,save:FloppyDisk,danger:WarningCircle,review:CheckCircle};
export default function GuideExample({step}:{step:GuideStep}) {
  const {diagram,action,fields}=step;
  const Icon=fieldIcons[diagram];
  const ActionIcon=diagram==="danger"||action==="Убрать"?Trash:action==="Выйти"?SignOut:action?.startsWith("Добавить")?Plus:action==="Найти"?MagnifyingGlass:null;
  return <figure className="lesson-example">
    <figcaption>Пример</figcaption>
    <div className="lesson-sheet">
      <Illustration diagram={diagram}/>
      {fields.map(([label,value,note],index)=><div key={label} className="lesson-field">
        <small>{label}</small>
        <span className={(step.target?label===step.target:!action&&index===fields.length-1)?"lesson-target":""}>
          {Icon?<Icon/>:label.includes("Дата")?<CalendarBlank/>:null}
          {value||<em>Оставьте пустым</em>}
          {diagram==="filter"&&<CaretDown/>}
        </span>
        {note&&<b>{note}</b>}
        {diagram==="stats"&&<progress value={value==="100"?100:index?8:12} max={value==="100"?100:12}/>}
      </div>)}
      {action&&<div className="lesson-action"><ArrowRight weight="bold"/><span className={diagram==="danger"?"is-danger":""}>{ActionIcon&&<ActionIcon/>}{action}</span></div>}
    </div>
  </figure>;
}
