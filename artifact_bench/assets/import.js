"use strict";
const picker = document.querySelector("#artifact-file");
if (picker) {
  const form = picker.closest("form");
  const source = form.elements.content;
  const status = document.querySelector("#import-status");
  let generation = 0;
  picker.addEventListener("change", async () => {
    const current = ++generation;
    const file = picker.files[0];
    if (!file) return;
    if (file.size > 1000000) { status.textContent = "Choose a file under 1 MB."; return; }
    const suffix = file.name.split(".").pop().toLowerCase();
    const kinds = { html:"html", htm:"html", md:"markdown", markdown:"markdown", txt:"text" };
    if (!Object.hasOwn(kinds, suffix)) { status.textContent = "Choose an HTML, Markdown, or text file."; return; }
    const previous = source.value;
    if (previous.trim() && !window.confirm("Replace the source currently in this form?")) {
      picker.value = ""; return;
    }
    try {
      const text = new TextDecoder("utf-8", {fatal: true}).decode(await file.arrayBuffer());
      if (current !== generation || source.value !== previous) return;
      source.value = text;
      form.elements.kind.value = kinds[suffix];
      if (!form.elements.title.value.trim()) form.elements.title.value = file.name.replace(/\.[^.]+$/, "").slice(0,120);
      status.textContent = "Source imported. Review it, then publish to save.";
    } catch {
      status.textContent = "Could not read the file as UTF-8.";
    }
  });
  document.querySelector("#unwrap-source").addEventListener("click", () => {
    const fenced = source.value.trim().match(/^(`{3,}|~{3,})(html|htm|md|markdown|text|txt)?[ \t]*\r?\n([\s\S]*?)\r?\n\1$/i);
    if (!fenced) { status.textContent = "No single outer code fence found."; return; }
    source.value = fenced[3];
    const lang = (fenced[2] || "").toLowerCase();
    if (["html","htm"].includes(lang)) form.elements.kind.value = "html";
    if (["markdown","md"].includes(lang)) form.elements.kind.value = "markdown";
    if (["txt","text"].includes(lang)) form.elements.kind.value = "text";
    status.textContent = "Outer code fence removed.";
  });
  document.querySelector("#copy-prompt").addEventListener("click", async () => {
    const prompt = document.querySelector("#artifact-prompt");
    try {
      await navigator.clipboard.writeText(prompt.value);
      status.textContent = "Prompt copied.";
    } catch {
      prompt.focus(); prompt.select();
      status.textContent = "Prompt selected. Copy it with your keyboard.";
    }
  });
}
