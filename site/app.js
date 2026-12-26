const menu = document.querySelector(".menu-toggle");
const navigation = document.querySelector(".navigation");
function closeMenu() {
  navigation?.classList.remove("menu-open");
  menu?.setAttribute("aria-expanded", "false");
  menu?.setAttribute("aria-label", "Open navigation");
}
menu?.addEventListener("click", () => {
  const open = menu.getAttribute("aria-expanded") !== "true";
  navigation.classList.toggle("menu-open", open);
  menu.setAttribute("aria-expanded", String(open));
  menu.setAttribute(
    "aria-label",
    open ? "Close navigation" : "Open navigation",
  );
});
document
  .querySelectorAll("#nav-links a")
  .forEach((link) => link.addEventListener("click", closeMenu));
document.addEventListener("keydown", (event) => {
  if (
    event.key === "Escape" &&
    menu?.getAttribute("aria-expanded") === "true"
  ) {
    closeMenu();
    menu.focus();
  }
});

const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
if (!reducedMotion.matches && "IntersectionObserver" in window) {
  document.documentElement.classList.add("motion-on");
  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          entry.target.classList.add("visible");
          observer.unobserve(entry.target);
        }
      }
    },
    { threshold: 0.12 },
  );
  document
    .querySelectorAll(".reveal, .tagline span")
    .forEach((element, index) => {
      if (element.matches(".tagline span"))
        element.style.setProperty("--word-delay", `${(index % 8) * 60}ms`);
      observer.observe(element);
    });
}

// Obis looks at the pointer, and blinks now and then. The look is measured
// against the window's edges, so the eyes keep moving wherever the pointer is.
const EYE_REACH = 40;
const eyes = document.querySelector(".eyes");

function lookAlong(pointer, centre, edge) {
  const room = pointer < centre ? centre : edge - centre;
  return Math.max(-1, Math.min(1, (pointer - centre) / Math.max(room, 1)));
}

if (eyes && !reducedMotion.matches) {
  const face = eyes.closest("svg");
  let waiting = false;
  window.addEventListener("pointermove", ({ clientX, clientY }) => {
    if (waiting) return;
    waiting = true;
    requestAnimationFrame(() => {
      waiting = false;
      const box = face.getBoundingClientRect();
      const x = lookAlong(clientX, box.left + box.width / 2, innerWidth);
      const y = lookAlong(clientY, box.top + box.height / 2, innerHeight);
      const scale = EYE_REACH / Math.max(1, Math.hypot(x, y));
      eyes.style.translate = `${x * scale}px ${y * scale}px`;
    });
  });
}

const tour = document.querySelector("#product-tour");
const tourPanel = document.querySelector("#tour");
const tourToggle = document.querySelector("#tour-toggle");
const tourTabs = [...document.querySelectorAll('.questions [role="tab"]')];
// The clips follow each other until the visitor picks one: that one then repeats.
let picked = false;

const currentTab = () =>
  tourTabs.find((tab) => tab.getAttribute("aria-selected") === "true");

function showProgress() {
  const part = tour.duration ? tour.currentTime / tour.duration : 0;
  currentTab().style.setProperty("--progress", part);
}

function updateTourControl() {
  tourToggle.textContent = tour.paused
    ? "Play the product tour"
    : "Pause the product tour";
}

function openTab(tab, play) {
  for (const other of tourTabs) {
    const selected = other === tab;
    other.setAttribute("aria-selected", String(selected));
    other.tabIndex = selected ? 0 : -1;
    other.style.setProperty("--progress", 0);
  }
  tourPanel.setAttribute("aria-labelledby", tab.id);
  tour.setAttribute("aria-label", tab.dataset.label);
  tour.poster = `media/obis-${tab.dataset.clip}-poster.webp`;
  tour.src = `media/obis-${tab.dataset.clip}.mp4`;
  tourPanel.classList.add("loading");
  if (play) tour.play().catch(() => {});
  updateTourControl();
}

function pickTab(tab) {
  picked = true;
  openTab(tab, !reducedMotion.matches);
}

if (tour && tourToggle && tourTabs.length) {
  // With the script running, the button below the window plays and pauses.
  tour.controls = false;
  tour.addEventListener("play", updateTourControl);
  // Until the clip can play, the poster stays and the window says it is loading.
  tour.addEventListener("waiting", () => tourPanel.classList.add("loading"));
  tour.addEventListener("playing", () => tourPanel.classList.remove("loading"));
  tour.addEventListener("canplay", () => tourPanel.classList.remove("loading"));
  tour.addEventListener("pause", updateTourControl);
  tour.addEventListener("timeupdate", showProgress);
  tour.addEventListener("ended", () => {
    const next =
      tourTabs[(tourTabs.indexOf(currentTab()) + 1) % tourTabs.length];
    openTab(picked ? currentTab() : next, true);
  });
  tourToggle.addEventListener("click", () => {
    if (tour.paused) tour.play().catch(() => {});
    else tour.pause();
  });
  tourTabs.forEach((tab, index) => {
    tab.addEventListener("click", () => pickTab(tab));
    tab.addEventListener("keydown", (event) => {
      const step = { ArrowDown: 1, ArrowUp: -1, ArrowRight: 1, ArrowLeft: -1 }[
        event.key
      ];
      if (!step) return;
      event.preventDefault();
      const next = tourTabs[(index + step + tourTabs.length) % tourTabs.length];
      pickTab(next);
      next.focus();
    });
  });
  // Out of view it only costs battery. A pause by the visitor stays a pause.
  let resume = !reducedMotion.matches;
  new IntersectionObserver(
    ([entry]) => {
      if (entry.isIntersecting) {
        if (resume) tour.play().catch(() => {});
        resume = false;
      } else if (!tour.paused) {
        resume = true;
        tour.pause();
      }
    },
    { threshold: 0.2 },
  ).observe(tour);
  reducedMotion.addEventListener("change", (event) => {
    if (event.matches) tour.pause();
  });
}

// The theme pictures are fetched once the page is idle, so a click changes it at once.
const themePicture = document.querySelector("#theme-picture");
const themeChoices = [...document.querySelectorAll(".theme-picker input")];
const themeSource = (choice) => `media/obis-theme-${choice.value}.webp`;

function fetchThemes() {
  for (const choice of themeChoices) new Image().src = themeSource(choice);
}

function showTheme(choice) {
  const name = choice.closest("label").textContent.trim();
  themePicture.src = themeSource(choice);
  themePicture.alt = `A discount approval spec open in Obis with the ${name} theme`;
}

if (themePicture) {
  themeChoices.forEach((choice) =>
    choice.addEventListener("change", () => showTheme(choice)),
  );
  const idle = window.requestIdleCallback ?? ((then) => setTimeout(then, 2000));
  window.addEventListener("load", () => idle(fetchThemes), { once: true });
}

// A screenshot opens over the page, not as a file. Without the script the link still works.
const viewer = document.querySelector(".viewer");
if (viewer?.showModal) {
  const big = viewer.querySelector("img");
  document.querySelectorAll("a.zoom").forEach((link) =>
    link.addEventListener("click", (event) => {
      event.preventDefault();
      const small = link.querySelector("img");
      big.src = link.href;
      big.alt = small?.alt ?? "";
      viewer.showModal();
    }),
  );
  // A click anywhere closes it, the picture included: there is nothing to do inside.
  viewer.addEventListener("click", () => viewer.close());
}

// The answers slide open and closed. The browser's own toggle stays for reduced motion.
const SLIDE = { duration: 400, easing: "cubic-bezier(0.22, 1, 0.36, 1)" };

function slide(details) {
  const summary = details.querySelector("summary");
  const closed = summary.offsetHeight;
  const opening = !details.open;
  details.open = true;
  const open = details.scrollHeight;
  details.classList.toggle("closing", !opening);
  const frames = opening ? [closed, open] : [open, closed];
  const animation = details.animate(
    { height: frames.map((height) => `${height}px`) },
    SLIDE,
  );
  details.style.overflow = "hidden";
  animation.onfinish = () => {
    details.style.overflow = "";
    details.open = opening;
    details.classList.remove("closing");
  };
}

if (!reducedMotion.matches) {
  document.querySelectorAll(".faq-list details").forEach((details) =>
    details.querySelector("summary").addEventListener("click", (event) => {
      event.preventDefault();
      slide(details);
    }),
  );
}

async function showRelease() {
  const status = document.querySelector("#release-status");
  const detail = document.querySelector("#release-detail");
  const link = document.querySelector("#release-download");
  if (!status || !detail || !link) return;
  status.textContent = "Checking installer availability…";
  try {
    const response = await fetch(
      "https://api.github.com/repos/sudnu-odoo/obis/releases/latest",
      {
        headers: { Accept: "application/vnd.github+json" },
        signal: AbortSignal.timeout(8000),
      },
    );
    if (response.status === 404) {
      status.textContent = "First installer release pending";
      detail.textContent =
        "No public installer has been published yet. Check the release page for availability.";
      return;
    }
    if (!response.ok) throw new Error("Release check unavailable");
    const release = await response.json();
    const installer =
      Array.isArray(release.assets) &&
      release.assets.find((asset) => {
        if (
          typeof asset.name !== "string" ||
          !asset.name.endsWith("_amd64.deb")
        )
          return false;
        try {
          const url = new URL(asset.browser_download_url);
          return (
            url.protocol === "https:" &&
            url.hostname === "github.com" &&
            url.pathname.startsWith("/sudnu-odoo/obis/releases/download/")
          );
        } catch {
          return false;
        }
      });
    if (!installer) {
      status.textContent = "Ubuntu installer not attached yet";
      detail.textContent =
        "Open the release page for the latest files and notes.";
      return;
    }
    link.href = installer.browser_download_url;
    link.textContent = "Download Obis for Ubuntu";
    status.textContent =
      typeof release.tag_name === "string"
        ? `Obis ${release.tag_name}`
        : "Latest Ubuntu installer";
    const size = Number.isFinite(installer.size)
      ? ` · ${Math.round(installer.size / 1048576)} MB`
      : "";
    detail.textContent = `64 bit Ubuntu installer${size}. Open the downloaded file to install.`;
  } catch {
    status.textContent = "Check the release page for the installer";
    detail.textContent =
      "The availability check could not finish. You can still open GitHub Releases directly.";
  }
}
showRelease();
