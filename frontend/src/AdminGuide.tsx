import { useRef, useState } from "react";
import {
  ArrowLeft, ArrowRight, BookOpen, CaretDown, CaretRight, ListBullets, MagnifyingGlass, X,
} from "@phosphor-icons/react";
import useDialogFocus from "./useDialogFocus";
import { topics, type GuideStep, type Topic } from "./adminGuideTopics";
import GuideExample from "./GuideExample";
import "./admin-guide.css";

const sections = ["Основное","Адрес","Сроки и команда","Источник","Медиа","Паспорт и проверки","Границы","История","Версии"];
const normalize = (value:string) => value.toLocaleLowerCase("ru").replaceAll("ё","е").trim();

function findTarget(step:GuideStep) {
  if (step.section===undefined) return null;
  const section = document.getElementById("editor-section-"+step.section);
  if (!section) return null;
  const field = step.target;
  if (field) {
    for (const label of section.querySelectorAll("label")) {
      const text = label.querySelector(":scope > span")?.textContent ?? label.textContent;
      if (text?.replace(/\s*\*?\s*$/, "")===field && label.control) return {element:label.control,name:field};
    }
  }
  if (step.action && step.action!=="Убрать") {
    for (const button of section.querySelectorAll<HTMLButtonElement>("button:enabled")) {
      if (button.textContent.trim().replace(/^\+\s*/, "")===step.action) return {element:button,name:step.action};
    }
  }
  return {element:section,name:sections[step.section]};
}

function firstStep(view:string, available: Topic[]) {
  if (view === "editor") {
    const midpoint = window.innerHeight / 2;
    const distances = sections.map((_,i) => {
      const box = document.getElementById("editor-section-"+i)?.getBoundingClientRect();
      return box ? Math.max(box.top-midpoint,midpoint-box.bottom,0) : Infinity;
    });
    const active = distances.indexOf(Math.min(...distances));
    const topic = available.find(t => t.steps.some(step => step.section === active && step.diagram!=="sections"));
    if (topic) return {topic, index: topic.steps.findIndex(step => step.section === active)};
  }
  return {topic:available[0],index:0};
}

export default function AdminGuide({role,view,allowed,close,navigate}:{
  role:string;view:string;allowed:readonly string[];close:()=>void;navigate:(view:string)=>void;
}) {
  const section = view === "editor" ? "objects" : view;
  const available = topics.filter(topic=>!topic.view || allowed.includes(topic.view))
    .sort((a,b)=>Number(b.view===section)-Number(a.view===section));
  const [selected, select] = useState(()=>firstStep(view,available));
  const [query,setQuery] = useState("");
  const [indexOpen,setIndexOpen] = useState(false);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const ref = useDialogFocus<HTMLDivElement>(true, close);
  const search = normalize(query);
  const matches = available.flatMap(topic=>{
    const index = topic.steps.findIndex(step=>normalize([step.title,step.text,step.action,...step.fields.flat()].join(" ")).includes(search));
    if(index<0 && !normalize(topic.title+" "+(topic.tip||"")).includes(search)) return [];
    return [{topic,index:Math.max(index,0)}];
  });
  const {topic,index} = selected;
  const step = topic.steps[index];
  const target = view==="editor" ? findTarget(step) : null;

  function show(topic:Topic,index:number) {
    select({topic,index});
    setIndexOpen(false);
    requestAnimationFrame(()=>{
      if(titleRef.current?.parentElement) titleRef.current.parentElement.scrollTop=0;
      titleRef.current?.focus({preventScroll:true});
    });
  }
  function locate(element:HTMLElement) {
    close();
    requestAnimationFrame(()=>{
      element.focus({preventScroll:true});
      element.scrollIntoView({block:element.matches("section")?"start":"center"});
    });
  }
  return <div className="manual-shade" onClick={event => { if (event.target === event.currentTarget) close(); }}>
    <div role="dialog" aria-modal="true" aria-label="Инструкция по работе" ref={ref} className="team-manual">
      <header><BookOpen size={24}/><div><h2>Инструкция по работе</h2><p>{role}</p></div>
        <button type="button" aria-label="Закрыть инструкцию" onClick={close}><X size={20}/></button>
      </header>
      <button type="button" className="lesson-toggle" aria-expanded={indexOpen} aria-controls="lesson-index"
        onClick={()=>setIndexOpen(!indexOpen)}><ListBullets size={20}/>{indexOpen?"Вернуться к шагу":"Все темы и поиск"}<CaretDown/></button>
      <div className="lesson-layout" data-index={indexOpen}>
        <div id="lesson-index">
          <label><MagnifyingGlass size={18}/><input type="search" aria-label="Найти в инструкции" value={query} onChange={event => setQuery(event.target.value)} placeholder="Найти задачу или поле"/></label>
          <nav aria-label="Темы инструкции">
            {!matches.length && <p role="status">Совпадений нет. Попробуйте другое слово или очистите поиск.</p>}
            {matches.map(item=><button type="button" key={item.topic.title} aria-current={item.topic===topic?"true":undefined}
              onClick={()=>show(item.topic,item.index)}>
              <span>{item.topic.title}{search&&<small>Шаг {item.index+1} · {item.topic.steps[item.index].title}</small>}</span><CaretRight/>
            </button>)}
          </nav>
        </div>
        <div className="lesson-reader">
          <div className="lesson-body">
            <h3 ref={titleRef} tabIndex={-1}>{topic.title}</h3>
            <div className="lesson-steps" role="group" aria-label="Шаги">
              {topic.steps.map((item,i)=><button type="button" key={item.title} title={item.title} aria-label={`Шаг ${i+1}. ${item.title}`}
                aria-current={i===index?"step":undefined} onClick={()=>show(topic,i)}><span>{i+1}</span></button>)}
            </div>
            <h4 aria-live="polite">{step.title}</h4>
            <GuideExample step={step}/>
            <p>{step.text}</p>
            {topic.tip&&<p className="lesson-tip">{topic.tip}</p>}
            {target?<button className="lesson-link" type="button" onClick={()=>locate(target.element)}>Показать в форме · {target.name} <ArrowRight/></button>
              :topic.view && topic.view!==section && <button className="lesson-link" type="button" onClick={()=>navigate(topic.view)}>Перейти в раздел <ArrowRight/></button>}
          </div>
          <footer>
            <button type="button" disabled={!index} onClick={()=>show(topic,index-1)}><ArrowLeft/>Назад</button>
            <span>Шаг {index+1} из {topic.steps.length}</span>
            {index===topic.steps.length-1?<button type="button" onClick={close}>Готово</button>
              :<button type="button" onClick={()=>show(topic,index+1)}>Далее<ArrowRight/></button>}
          </footer>
        </div>
      </div>
    </div>
  </div>;
}
