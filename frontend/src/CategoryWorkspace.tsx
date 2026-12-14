import {FieldBuilder} from "./PassportEditor";
import type {Field} from "./territory";
import { useState } from "react";
import { Check, MagnifyingGlass, PencilSimple, Plus, Trash, X } from "@phosphor-icons/react";
import { categoryDesign, palette, symbols, type CategoryDesign } from "./categoryDesign";
import { normalizeCategoryLabel } from "./mapPresentation";
import { CategoryDialog } from "./projectSymbols";
import "./category-workspace.css";

export type CategoryUsage = CategoryDesign & { object_count: number; fields:Field[] };
type Props = {
  rows: CategoryUsage[];
  save: (style: CategoryDesign & {fields:Field[]}, current?: string) => Promise<void>;
  remove: (name: string) => void;
};

function Glyph({ path }: {path: string}) {
  return <svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" aria-hidden="true"><path d={path}/></svg>;
}

export function CategoryWorkspace({ rows, save, remove }: Props) {
  const [query, setQuery] = useState("");
  const [draft, setDraft] = useState<(CategoryDesign & {fields:Field[]}) | null>(null);
  const [original, setOriginal] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const shown = rows.filter(row => normalizeCategoryLabel(row.name).includes(normalizeCategoryLabel(query)));
  const duplicate = draft && rows.some(row => row.name !== original && normalizeCategoryLabel(row.name) === normalizeCategoryLabel(draft.name));
  const preview = categoryDesign(draft?.name || "", draft || undefined);
  const begin = (item?: CategoryUsage) => {
    const {name, icon, color} = categoryDesign(item?.name || "", item);
    setOriginal(name);
    setDraft({name, icon, fields:item?.fields||[], color: item ? color : palette[0][0]});
    setError("");
  };
  return <div className="admin-content-grid direction-workspace">
    <div className="admin-page-heading">
      <div><h1>Категории</h1><p>Значок и цвет видны на карте, в фильтрах и карточках проектов.</p></div>
      <button type="button" className="admin-primary-button" onClick={() => begin()}><Plus size={18}/> Добавить</button>
    </div>
    <section className="admin-card directions">
      <div className="direction-tools">
        <label className="direction-search"><MagnifyingGlass size={19}/>
          <input type="search" aria-label="Поиск категорий" placeholder="Найти категорию" value={query} onChange={e => setQuery(e.target.value)}/>
        </label>
        <span aria-live="polite">{query ? `${shown.length} из ${rows.length}` : `Всего ${rows.length}`}</span>
      </div>
      {shown.length === 0 && <p className="direction-empty">{query ? "Совпадений нет. Измените запрос." : "Категорий пока нет."}</p>}
      {shown.map(row => {
        const {color, path} = categoryDesign(row.name, row);
        return <div className="direction-row" key={row.name}>
          <button type="button" className="direction-edit" onClick={() => begin(row)} aria-label={`Изменить ${row.name}`}>
            <span className="direction-symbol" style={{color, backgroundColor:color+"18"}}><Glyph path={path}/></span>
            <span><strong>{row.name}</strong><small>Объектов — {row.object_count}{!!row.fields?.length&&" · Полей — "+row.fields.length}</small></span><PencilSimple size={19}/>
          </button>
          <button type="button" className="direction-delete" aria-label={`Удалить ${row.name}`}
            disabled={row.object_count > 0} title={row.object_count ? "Сначала перенесите связанные объекты" : "Удалить категорию"}
            onClick={() => remove(row.name)}><Trash size={19}/></button>
        </div>;
      })}
    </section>
    {draft && <CategoryDialog title={original ? "Изменить категорию" : "Новая категория"} close={() => !pending && setDraft(null)}>
      <form className="direction-form" onSubmit={async e => {
        e.preventDefault();
        if (duplicate || !draft.name.trim() || pending) return;
        const removed=rows.find(row=>row.name===original)?.fields?.filter(field=>!draft.fields.some(f=>f.id===field.id))||[];
        if(removed.length&&!window.confirm("Из паспортов этой категории исчезнут поля «"+removed.map(f=>f.label).join("», «")+"». Сохранить изменения?"))return;
        setPending(true);
        setError("");
        try {
          await save({name:draft.name.trim().replace(/\s+/g," "), icon:draft.icon, color:draft.color, fields:draft.fields}, original || undefined);
          setDraft(null);
          setQuery("");
        } catch (reason) { setError(reason instanceof Error ? reason.message : "Не удалось сохранить категорию"); }
        finally { setPending(false); }
      }}>
        <div className="direction-fields">
          <label>Название<input required maxLength={100} value={draft.name} placeholder="Например, транспорт"
            onChange={e => { setError(""); setDraft({...draft, name:e.target.value}); }}/></label>
          {duplicate && <p role="alert">Такая категория уже есть.</p>}
          <div className="direction-preview">
            <span className="direction-symbol" style={{background:draft.color}}><Glyph path={preview.path}/></span>
            <span><small>На карте</small><strong>{draft.name.trim() || "Название категории"}</strong></span>
          </div>
          <fieldset><legend>Значок · {symbols.find(item => item.id === draft.icon)?.title}</legend>
            <div className="direction-grid">
              {symbols.map(item => <button type="button" key={item.id} aria-label={item.title} title={item.title}
                aria-pressed={draft.icon === item.id} onClick={() => setDraft({...draft,icon:item.id})}><Glyph path={item.path}/></button>)}
            </div>
          </fieldset>
          <fieldset><legend>Цвет · {palette.find(([value]) => value === draft.color)?.[1] || draft.color}</legend>
            <div className="direction-grid swatches">
              {palette.map(([value, name]) => <button type="button" key={value} aria-label={name} title={name}
                aria-pressed={value === draft.color} onClick={() => setDraft({...draft,color:value})}>
                <span style={{background:value}}>{value === draft.color && <Check size={18} weight="bold"/>}</span>
              </button>)}
            </div>
          </fieldset>
          <FieldBuilder fields={draft.fields} change={fields=>setDraft({...draft,fields})}/>
        </div>
        {error && <p role="alert">{error}</p>}
        <footer><button type="button" className="admin-secondary-button" disabled={pending} onClick={() => setDraft(null)}><X size={15}/> Отмена</button>
          <button className="admin-primary-button" disabled={!!duplicate || !draft.name.trim() || pending}>{pending ? "Сохраняем…" : "Сохранить"}</button></footer>
      </form>
    </CategoryDialog>}
  </div>;
}
