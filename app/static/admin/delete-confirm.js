(function () {
  function normalize(value) {
    return String(value || "").trim().toUpperCase().replace(/\s+/g, " ");
  }

  function ensureHiddenField(form, name) {
    let input = form.querySelector(`input[name="${name}"]`);
    if (!input) {
      input = document.createElement("input");
      input.type = "hidden";
      input.name = name;
      form.appendChild(input);
    }
    return input;
  }

  function bindDeleteConfirmation(form) {
    form.addEventListener("submit", (event) => {
      if (form.dataset.deleteConfirmed === "true") {
        return;
      }

      event.preventDefault();
      const entityLabel = String(form.dataset.entityLabel || "объект").trim() || "объект";
      const entityName = String(form.dataset.entityName || form.dataset.objectName || "").trim() || entityLabel;
      const confirmWord = form.dataset.confirmWord || "УДАЛИТЬ";

      const accepted = window.confirm(
        `Действительно удалить ${entityLabel} «${entityName}»?\n\nЭто действие нельзя отменить.`,
      );
      if (!accepted) {
        return;
      }

      const enteredWord = window.prompt(
        `Для подтверждения удаления введите проверочное слово:\n${confirmWord}`,
        "",
      );
      if (enteredWord === null) {
        return;
      }
      if (normalize(enteredWord) !== normalize(confirmWord)) {
        window.alert("Проверочное слово введено неверно. Удаление отменено.");
        return;
      }

      ensureHiddenField(form, "delete_confirm_word").value = confirmWord;
      form.dataset.deleteConfirmed = "true";

      if (typeof form.requestSubmit === "function") {
        form.requestSubmit();
        return;
      }
      form.submit();
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("form[data-delete-confirm]").forEach(bindDeleteConfirmation);
  });
}());
