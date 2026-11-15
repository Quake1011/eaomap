import type { KeyboardEvent } from "react";

type TabItem<T extends string> = { id: T };

export function handleTabKeyboardNavigation<T extends string>(
  event: KeyboardEvent<HTMLButtonElement>,
  tabs: readonly TabItem<T>[],
  activeTab: T,
  selectTab: (tab: T) => void,
): void {
  let nextIndex = tabs.findIndex((tab) => tab.id === activeTab);
  if (event.key === "ArrowRight") nextIndex = (nextIndex + 1) % tabs.length;
  else if (event.key === "ArrowLeft") nextIndex = (nextIndex - 1 + tabs.length) % tabs.length;
  else if (event.key === "Home") nextIndex = 0;
  else if (event.key === "End") nextIndex = tabs.length - 1;
  else return;

  const nextButton = event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>("[role='tab']")[nextIndex];
  if (!nextButton) return;

  event.preventDefault();
  nextButton.focus();
  selectTab(tabs[nextIndex].id);
}
