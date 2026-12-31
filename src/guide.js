// Every destination and command remains available with scripts disabled.
const contents = Array.from(document.querySelectorAll("nav a"), link => ({
  link, section: document.getElementById(link.hash.slice(1))
}));
function highlightSection() {
  let active = contents[0];
  for (const row of contents) {
    if (row.section.getBoundingClientRect().top <= 48) active = row;
  }
  for (const row of contents) {
    if (row === active) row.link.setAttribute("aria-current", "location");
    else row.link.removeAttribute("aria-current");
  }
}
highlightSection();
window.addEventListener("scroll", highlightSection, {passive: true});
window.addEventListener("resize", highlightSection);

function selectCommand(code) {
  const selection = window.getSelection();
  const range = document.createRange();
  range.selectNodeContents(code);
  selection.removeAllRanges();
  selection.addRange(range);
}
for (const code of document.querySelectorAll("pre code")) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "copy";
  button.textContent = "复制命令";
  button.setAttribute("aria-live", "polite");
  let reset;
  button.addEventListener("click", async () => {
    clearTimeout(reset);
    try {
      await navigator.clipboard.writeText(code.textContent);
      button.textContent = "已复制";
    } catch {
      selectCommand(code);
      button.textContent = "已选中，请手动复制";
    }
    reset = setTimeout(() => { button.textContent = "复制命令"; }, 2800);
  });
  code.after(button);
}
