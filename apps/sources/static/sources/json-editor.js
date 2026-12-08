(() => {
  const editors = new WeakSet();

  function mountEditors(root) {
    if (!window.JSONEditor) return;

    for (const input of root.querySelectorAll("[data-json-editor]")) {
      if (editors.has(input) || input.closest(".empty-form")) continue;

      const text = input.value.trim() ? input.value : "{}";
      let mode = "tree";
      try {
        JSON.parse(text);
      } catch {
        mode = "code";
      }

      const container = document.createElement("div");
      container.className = "source-json-editor";
      input.after(container);

      let editor;
      function sync() {
        input.value = editor.getText();
      }

      try {
        editor = new window.JSONEditor(container, {
          mode,
          modes: ["tree", "code"],
          mainMenuBar: true,
          onChange: sync,
        });
        editor.setText(text);
      } catch {
        container.remove();
        continue;
      }
      editors.add(input);
      input.hidden = true;
      input.form?.addEventListener("submit", sync);
    }
  }

  document.addEventListener("DOMContentLoaded", () => mountEditors(document));
  document.addEventListener("formset:added", (event) => mountEditors(event.target));
})();