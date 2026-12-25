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
        element.style.setProperty("--word-delay", `${(index % 6) * 60}ms`);
      observer.observe(element);
    });
}

const tourToggle = document.querySelector("#tour-toggle");
const video = document.querySelector("#product-tour");
const poster = document.querySelector("#tour-poster");
function showTour() {
  video.hidden = false;
  poster.hidden = true;
  tourToggle.setAttribute("aria-expanded", "true");
}
function updateTourControl() {
  tourToggle.textContent = video.paused
    ? "▷ Play the product tour"
    : "Pause the product tour";
}
async function playTour() {
  showTour();
  try {
    await video.play();
  } catch {
    video.controls = true;
  }
  updateTourControl();
}
if (video && tourToggle && poster) {
  video.addEventListener("play", updateTourControl);
  video.addEventListener("pause", updateTourControl);
  tourToggle.addEventListener("click", () => {
    if (video.paused || video.hidden) playTour();
    else video.pause();
  });
  if (!reducedMotion.matches) playTour();
  else {
    video.autoplay = false;
    video.pause();
  }
}

const clips = document.querySelectorAll(".clip");
if ("IntersectionObserver" in window) {
  const watcher = new IntersectionObserver(
    (entries) => {
      for (const { target, isIntersecting } of entries) {
        if (!isIntersecting) target.pause();
        else if (!reducedMotion.matches) target.play().catch(() => {});
      }
    },
    { threshold: 0.5 },
  );
  clips.forEach((clip) => watcher.observe(clip));
}

reducedMotion.addEventListener("change", (event) => {
  if (!event.matches) return;
  video?.pause();
  clips.forEach((clip) => clip.pause());
});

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
    link.textContent = "Download Obis for Ubuntu ↗";
    status.textContent =
      typeof release.tag_name === "string"
        ? `Obis ${release.tag_name}`
        : "Latest Ubuntu installer";
    const size = Number.isFinite(installer.size)
      ? ` · ${Math.round(installer.size / 1048576)} MB`
      : "";
    detail.textContent = `64 bit Ubuntu installer${size}. Open the downloaded file to install.`;
    document.querySelector(".hero-platform").textContent =
      "For Ubuntu · 64 bit · Desktop installer";
  } catch {
    status.textContent = "Check the release page for the installer";
    detail.textContent =
      "The availability check could not finish. You can still open GitHub Releases directly.";
  }
}
showRelease();
