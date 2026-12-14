import { useState } from "react";
import { ArrowRight, ChatCircleDots, MagnifyingGlass, MapPin, X } from "@phosphor-icons/react";
import useDialogFocus from "./useDialogFocus";
import { CategoryBadge } from "./projectSymbols";

const steps = [
  { title: "Найти проект", Icon: MagnifyingGlass, tip: "Введите название, адрес или населённый пункт. Для точного поиска откройте фильтры рядом со строкой поиска.", action: "Перейти к поиску" },
  { title: "Читать метки", Icon: MapPin, tip: "Число в круге показывает, сколько проектов рядом. Размер цветного сектора зависит от числа проектов этого направления. Нажмите на круг, чтобы приблизить карту или открыть список.", action: "Посмотреть на карте" },
  { title: "Оставить отзыв", Icon: ChatCircleDots, tip: "В карточке проекта нажмите «Нравится» или «Не нравится». Для подробного отзыва откройте «Комментарии», поставьте от 1 до 5 звёзд и напишите от 10 до 2000 символов. Отзыв появится после проверки.", action: "Открыть проект" },
];

export default function MapGuide({ close, search, showMap, openProject }: {
  close: () => void;
  search: () => void;
  showMap: () => void;
  openProject?: () => void;
}) {
  const [index, setIndex] = useState(0);
  const ref = useDialogFocus<HTMLDivElement>(true, close);
  const step = steps[index];
  const action = [search, showMap, openProject][index];
  return <div className="guide-shade" onClick={event => { if (event.target === event.currentTarget) close(); }}>
    <div className="map-guide" role="dialog" aria-modal="true" aria-labelledby="guide-title" ref={ref}>
      <header><h2 id="guide-title">Как пользоваться картой</h2>
        <button type="button" aria-label="Закрыть подсказки" onClick={close}><X size={20} /></button>
      </header>
      <div className="guide-topics" role="group" aria-label="Выберите тему">
        {steps.map(({ title, Icon }, i) => <button type="button" key={title} aria-pressed={index === i} onClick={() => setIndex(i)}>
          <Icon size={22} weight="duotone" />{title}
        </button>)}
      </div>
      <section aria-live="polite">
        <p>{step.tip}</p>
        {index === 0 && <p>По умолчанию видны завершённые проекты. Выберите «Все», чтобы увидеть и остальные. Быстрый поиск с клавиатуры — <kbd>Ctrl</kbd> + <kbd>K</kbd> или <kbd>⌘</kbd> + <kbd>K</kbd>.</p>}
        {index === 1 && <>
          <div className="guide-key">{["Дороги", "Спорт", "Культура"].map(name => <span key={name}><CategoryBadge name={name}/>{name}</span>)}</div>
          <p>Нажмите на значок внизу карты, чтобы оставить одно направление. Повторное нажатие снимает выбор. Кнопка с компасом возвращает всю область в кадр.</p>
          <p>В «Слоях» выберите «Плотность», чтобы найти скопления проектов, или «Районы», чтобы сравнить их количество. Тему можно сменить там же или в меню. «Авто» следует настройкам устройства.</p>
        </>}
        {index === 2 && <p>Нажмите закладку вверху карточки, чтобы сохранить проект. В меню «Избранное» можно сравнить две записи и увидеть, какие обновились. Внизу карточки доступна печать с QR-кодом. Для обращения используйте «Сообщить о проблеме». После отправки сохраните код, чтобы проверить ответ в разделе «Участие жителей».</p>}
      </section>
      {action ? <button className="guide-action" type="button" onClick={() => { close(); action(); }}>{step.action}<ArrowRight size={18}/></button>
        : <p>В текущей выборке нет проектов с доступными отзывами.</p>}
    </div>
  </div>;
}
