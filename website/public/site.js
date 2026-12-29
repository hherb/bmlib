const clipboard = navigator.clipboard;
const status = document.querySelector("#copy-status");

if (clipboard?.writeText) {
  for (const button of document.querySelectorAll("[data-copy]")) {
    const command = document.getElementById(button.dataset.copy);
    button.hidden = false;
    button.addEventListener("click", async () => {
      try {
        await clipboard.writeText(command.textContent);
        status.textContent = `Copied ${command.textContent} to the clipboard.`;
        button.textContent = "Copied";
      } catch {
        const selection = window.getSelection();
        selection.selectAllChildren(command);
        status.textContent = "Automatic copying failed. The command is selected for you to copy.";
        button.textContent = "Selected";
      }
      window.setTimeout(() => {
        button.textContent = "Copy";
      }, 1800);
    });
  }
}
