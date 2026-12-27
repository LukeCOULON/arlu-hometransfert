"use strict";

const themeToggle = document.querySelector("[data-theme-toggle]");
const themeStatus = document.querySelector("[data-theme-status]");
const themeMedia = window.matchMedia("(prefers-color-scheme: dark)");

function isDarkTheme() {
  const theme = document.documentElement.dataset.theme;
  return theme === "dark" || (theme === "system" && themeMedia.matches);
}

function updateThemeControl() {
  if (!themeToggle) {
    return;
  }
  const dark = isDarkTheme();
  themeToggle.textContent = dark ? "Mode clair" : "Mode sombre";
  themeToggle.setAttribute("aria-label", dark ? "Activer le mode clair" : "Activer le mode sombre");
  themeToggle.setAttribute("aria-pressed", String(dark));
}

if (document.documentElement.dataset.themeStorage === "unavailable" && themeStatus) {
  themeStatus.textContent = "Le thème système est utilisé ; les préférences ne peuvent pas être mémorisées.";
}

updateThemeControl();
const handleSystemThemeChange = () => {
  if (document.documentElement.dataset.theme === "system") {
    updateThemeControl();
  }
};
if (themeMedia.addEventListener) {
  themeMedia.addEventListener("change", handleSystemThemeChange);
} else {
  themeMedia.addListener(handleSystemThemeChange);
}

themeToggle?.addEventListener("click", () => {
  const nextTheme = isDarkTheme() ? "light" : "dark";
  document.documentElement.dataset.theme = nextTheme;
  updateThemeControl();
  try {
    localStorage.setItem("arlu-theme", nextTheme);
    if (themeStatus) {
      themeStatus.textContent = "";
    }
  } catch {
    if (themeStatus) {
      themeStatus.textContent = "Le thème est appliqué pour cette session, mais ne peut pas être mémorisé.";
    }
  }
});

document.querySelectorAll(".file-input").forEach((input) => {
  input.addEventListener("change", () => {
    const label = input.closest(".file-picker");
    const display = label?.querySelector(".file-name-display");
    if (display) {
      display.textContent = input.files?.[0]?.name || "Aucun fichier sélectionné";
    }
  });
});

const shareUrlInput = document.querySelector("[data-share-url]");
const shareStatus = document.querySelector("[data-share-status]");

async function copyShareUrl() {
  if (!shareUrlInput) {
    return false;
  }
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(shareUrlInput.value);
    return true;
  }
  shareUrlInput.focus();
  shareUrlInput.select();
  return document.execCommand("copy");
}

document.querySelector("[data-copy-link]")?.addEventListener("click", async () => {
  try {
    const copied = await copyShareUrl();
    if (shareStatus) {
      shareStatus.textContent = copied
        ? "Lien copié dans le presse-papiers."
        : "Lien sélectionné : copiez-le avec Ctrl+C ou ⌘C.";
    }
  } catch (error) {
    if (shareStatus) {
      shareStatus.textContent = "Copie impossible. Sélectionnez le lien pour le copier manuellement.";
    }
  }
});

document.querySelector("[data-share-link]")?.addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const shareData = {
    title: button.dataset.title || "Fichier partagé",
    text: `${button.dataset.title || "Fichier partagé"} · ${button.dataset.description || ""}`,
    url: shareUrlInput?.value || window.location.href,
  };
  if (navigator.share) {
    try {
      await navigator.share(shareData);
      if (shareStatus) {
        shareStatus.textContent = "Lien partagé.";
      }
    } catch (error) {
      if (error.name !== "AbortError" && shareStatus) {
        shareStatus.textContent = "Le partage a échoué. Vous pouvez copier le lien directement.";
      }
    }
    return;
  }
  try {
    const copied = await copyShareUrl();
    if (shareStatus) {
      shareStatus.textContent = copied
        ? "Le partage natif n’est pas disponible ici : lien copié."
        : "Le partage natif n’est pas disponible ici : copiez le lien sélectionné.";
    }
  } catch (error) {
    if (shareStatus) {
      shareStatus.textContent = "Le partage n’est pas disponible. Copiez le lien directement.";
    }
  }
});

const confirmDialog = document.querySelector("[data-confirm-dialog]");
if (confirmDialog) {
  let pendingForm = null;
  let opener = null;
  const cancelButton = confirmDialog.querySelector("[data-confirm-cancel]");
  const acceptButton = confirmDialog.querySelector("[data-confirm-accept]");

  document.querySelectorAll("[data-confirm-delete]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (pendingForm === form) {
        return;
      }
      event.preventDefault();
      pendingForm = form;
      opener = event.submitter;
      confirmDialog.hidden = false;
      acceptButton?.focus();
    });
  });

  cancelButton?.addEventListener("click", () => {
    confirmDialog.hidden = true;
    pendingForm = null;
    opener?.focus();
    opener = null;
  });

  acceptButton?.addEventListener("click", () => {
    const form = pendingForm;
    pendingForm = null;
    confirmDialog.hidden = true;
    form?.requestSubmit();
    opener = null;
  });

  confirmDialog.addEventListener("click", (event) => {
    if (event.target === confirmDialog) {
      confirmDialog.hidden = true;
      pendingForm = null;
      opener?.focus();
      opener = null;
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !confirmDialog.hidden) {
      confirmDialog.hidden = true;
      pendingForm = null;
      opener?.focus();
      opener = null;
      return;
    }
    if (event.key === "Tab" && !confirmDialog.hidden) {
      const controls = [cancelButton, acceptButton].filter(Boolean);
      if (event.shiftKey && document.activeElement === controls[0]) {
        event.preventDefault();
        controls[controls.length - 1]?.focus();
      } else if (!event.shiftKey && document.activeElement === controls[controls.length - 1]) {
        event.preventDefault();
        controls[0]?.focus();
      }
    }
  });
}
