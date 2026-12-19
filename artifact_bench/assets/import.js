"use strict";
const picker = document.querySelector("#artifact-file");
if (picker) {
  const form = picker.closest("form");
  const source = form.elements.content;
  const status = document.querySelector("#import-status");
  let generation = 0;
  async function importFile(file) {
    const current = ++generation;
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
  }
  picker.addEventListener("change", () => importFile(picker.files[0]));
  const zone = document.querySelector("#import-drop");
  zone.addEventListener("dragover", event => {
    if (!event.dataTransfer.types.includes("Files")) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
    zone.classList.add("over");
  });
  zone.addEventListener("dragleave", event => {
    if (!zone.contains(event.relatedTarget)) zone.classList.remove("over");
  });
  zone.addEventListener("drop", event => {
    event.preventDefault();
    zone.classList.remove("over");
    if (event.dataTransfer.files.length !== 1) {
      status.textContent = "Drop one file at a time.";
      return;
    }
    importFile(event.dataTransfer.files[0]);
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

const quickForm = document.querySelector("#quick-capture");
if (quickForm) {
  const quickSource = document.querySelector("#quick-source");
  const fileTools = document.querySelector("#quick-file-tools");
  const quickFile = document.querySelector("#quick-file");
  const quickStatus = document.querySelector("#quick-status");
  let fileGeneration = 0;
  fileTools.hidden = false;
  async function openFile(file) {
    const current = ++fileGeneration;
    if (!file) return;
    if (file.size > 1000000) { quickStatus.textContent = "Choose a file under 1 MB."; return; }
    if (!/\.(html?|md|markdown|txt)$/i.test(file.name)) {
      quickStatus.textContent = "Choose an HTML, Markdown, or text file."; return;
    }
    const previous = quickSource.value;
    if (previous.trim() && !window.confirm("Replace the source in the paste box?")) return;
    try {
      const body = new TextDecoder("utf-8", {fatal:true}).decode(await file.arrayBuffer());
      if (current !== fileGeneration || quickSource.value !== previous) return;
      if (!body.trim()) { quickStatus.textContent = "This file is empty."; return; }
      quickSource.value = body;
      quickForm.elements.filename.value = file.name;
      quickForm.requestSubmit();
    } catch {
      quickStatus.textContent = "Could not read the file as UTF-8.";
    }
  }
  quickFile.addEventListener("change", () => {
    const file = quickFile.files[0];
    quickFile.value = "";
    openFile(file);
  });
  fileTools.addEventListener("dragover", event => {
    if (!event.dataTransfer.types.includes("Files")) return;
    event.preventDefault();
    fileTools.classList.add("over");
  });
  fileTools.addEventListener("dragleave", event => {
    if (!fileTools.contains(event.relatedTarget)) fileTools.classList.remove("over");
  });
  fileTools.addEventListener("drop", event => {
    event.preventDefault();
    fileTools.classList.remove("over");
    if (event.dataTransfer.files.length !== 1) {
      quickStatus.textContent = "Drop one file at a time."; return;
    }
    openFile(event.dataTransfer.files[0]);
  });
  quickSource.addEventListener("paste", event => {
    const incoming = event.clipboardData?.getData("text/plain");
    if (!incoming?.trim() || quickSource.value.trim()) return;
    event.preventDefault();
    ++fileGeneration;
    quickForm.elements.filename.value = "";
    quickSource.value = incoming;
    if (new TextEncoder().encode(incoming).length > 1000000) {
      document.querySelector("#quick-status").textContent = "This reply exceeds 1 MB. Trim it before opening.";
      return;
    }
    quickForm.requestSubmit();
  });
}
document.querySelector("#run-draft")?.addEventListener("click", () => {
  document.querySelector("#draft-frame").hidden = false;
  document.querySelector("#run-draft").textContent = "Run preview again";
});
