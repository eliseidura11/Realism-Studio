// Realism Studio 4K v3 — Apple HIG Design + Resizable Split-View + Working Web OAuth2

const $ = (id) => document.getElementById(id);

const PHOTO_STYLES = [
  {
    key: "canon_portrait_85mm",
    emoji: "👤",
    title: "Portret Realist",
    desc: "Fața și ochii clari, fundal ușor estompat",
  },
  {
    key: "macro_product_100mm",
    emoji: "💎",
    title: "Produs & Reclamă",
    desc: "Detalii clare de aproape, lumină de studio",
  },
  {
    key: "canon_arch_24mm_tse",
    emoji: "🏠",
    title: "Interior & Arhitectură",
    desc: "Spațiu larg cu pereți perfect drepți",
  },
  {
    key: "arri_cinema_35mm",
    emoji: "🎬",
    title: "Cadru de Film",
    desc: "Culori și atmosferă de cinema",
  },
  {
    key: "sony_documentary_35mm",
    emoji: "📷",
    title: "Instantaneu Natural",
    desc: "Aspect autentic, spontan, neregizat",
  },
];

const LIGHT_CHOICES = [
  { key: "natural_daylight_5400k", emoji: "☀️", title: "Lumină de zi" },
  { key: "studio_softbox", emoji: "💡", title: "Studio foto" },
  { key: "overcast_editorial", emoji: "☁️", title: "Lumină difuză" },
  { key: "cinema_practical_night", emoji: "🌙", title: "Seară / Caldă" },
];

const VIDEO_MOTIONS = [
  {
    key: "gentle_dolly_in",
    emoji: "➡️",
    title: "Apropiere lină",
    desc: "Camera avansează încet spre subiect",
  },
  {
    key: "parallax_pan",
    emoji: "↔️",
    title: "Alunecare laterală",
    desc: "Mișcare lină cu profunzime 3D",
  },
  {
    key: "handheld_organic",
    emoji: "🤲",
    title: "Mișcare naturală",
    desc: "Clipit natural și senzație de filmare live",
  },
  {
    key: "orbit_hero_product",
    emoji: "🔄",
    title: "Rotire în jurul obiectului",
    desc: "Ideal pentru prezentarea produselor",
  },
];

const PHOTO_EXAMPLES = {
  portrait: {
    label: "Portret realist",
    prompt:
      "Close-up editorial portrait of a 34-year-old architect standing near a sunlit loft window, relaxed natural smile, wearing a dark charcoal merino sweater, soft natural daylight",
    camera: "canon_portrait_85mm",
    light: "natural_daylight_5400k",
  },
  product: {
    label: "Produs comercial",
    prompt:
      "Minimalist frosted amber glass skincare bottle resting on honed travertine stone with subtle water droplets and soft botanical shadows",
    camera: "macro_product_100mm",
    light: "studio_softbox",
  },
  interior: {
    label: "Design interior",
    prompt:
      "Bright modern living room with floor-to-ceiling black steel windows, natural white oak ceiling, travertine coffee table, bouclé sofa, green pine trees outside",
    camera: "canon_arch_24mm_tse",
    light: "overcast_editorial",
  },
  cafe: {
    label: "Cafenea caldă",
    prompt:
      "Artisanal specialty coffee counter with freshly poured latte art in a handmade ceramic cup, brushed steel espresso machine in soft background focus, morning light",
    camera: "macro_product_100mm",
    light: "natural_daylight_5400k",
  },
  street: {
    label: "Scenă de film",
    prompt:
      "Cinematic evening street after rain in an old European city, person in a camel coat walking past warm glowing cafe windows, wet cobblestone reflections",
    camera: "arri_cinema_35mm",
    light: "cinema_practical_night",
  },
};

const VIDEO_EXAMPLES = {
  portrait_move: {
    label: "Privire & adiere ușoară",
    prompt:
      "Subtle natural head turn toward the camera, authentic gentle smile and natural eye blink, soft breeze moving hair strands in natural daylight",
    motion: "handheld_organic",
  },
  product_shine: {
    label: "Apropiere de produs",
    prompt:
      "Slow smooth camera push-in toward the product on stone table, subtle light reflections gliding across glass and water droplets",
    motion: "gentle_dolly_in",
  },
  room_tour: {
    label: "Plimbare prin cameră",
    prompt:
      "Smooth architectural camera glide through the sunlit living room, sheer curtains moving slightly, natural daylight parallax",
    motion: "parallax_pan",
  },
};

let state = {
  photoAspect: "16:9",
  videoAspect: "16:9",
  videoSubMode: "image",
  galleryFilter: "all",
  gallery: [],
  activeItem: null,
  showingCompare: false,
  timerInterval: null,
};

// --- APPLE TOAST ---
let toastTimer = null;
function showToast(msg) {
  const el = $("toastBox");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 3600);
}

// --- THEME (APPLE LIGHT / APPLE DARK) ---
function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  $("btnThemeToggle").textContent = theme === "dark" ? "☀️" : "🌙";
  localStorage.setItem("appleStudioTheme", theme);
}

$("btnThemeToggle").addEventListener("click", () => {
  const cur = document.documentElement.getAttribute("data-theme") || "light";
  applyTheme(cur === "light" ? "dark" : "light");
});

// --- INTERACTIVE SPLIT-VIEW RESIZER & LAYOUT PRESETS ---
function setSplitPercentage(pct, presetName = null) {
  const clamped = Math.min(72, Math.max(26, Math.round(pct)));
  document.documentElement.style.setProperty("--left-width", `${clamped}%`);
  $("splitWorkspace").classList.remove("cinema-mode");
  $("btnRestoreSidebar").classList.add("hidden");
  localStorage.setItem("appleSplitPct", String(clamped));
  localStorage.setItem("appleSplitCinema", "0");

  document.querySelectorAll("#layoutSegmented .seg-item").forEach((b) => {
    b.classList.toggle("active", b.dataset.layout === presetName);
  });
}

function enableCinemaMode() {
  $("splitWorkspace").classList.add("cinema-mode");
  $("btnRestoreSidebar").classList.remove("hidden");
  localStorage.setItem("appleSplitCinema", "1");
  document.querySelectorAll("#layoutSegmented .seg-item").forEach((b) => {
    b.classList.toggle("active", b.dataset.layout === "cinema");
  });
}

(function initSplitResizer() {
  const divider = $("splitDivider");
  const workspace = $("splitWorkspace");
  const bubble = $("splitRatioBubble");
  let dragging = false;

  divider.addEventListener("pointerdown", (e) => {
    dragging = true;
    divider.classList.add("dragging");
    bubble.classList.remove("hidden");
    divider.setPointerCapture(e.pointerId);
    document.body.style.cursor = "col-resize";
    e.preventDefault();
  });

  divider.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    const rect = workspace.getBoundingClientRect();
    if (rect.width <= 0) return;
    const rawPct = ((e.clientX - rect.left) / rect.width) * 100;
    const leftPct = Math.min(72, Math.max(26, Math.round(rawPct)));
    const rightPct = 100 - leftPct;
    document.documentElement.style.setProperty("--left-width", `${leftPct}%`);
    bubble.textContent = `Stânga ${leftPct}% • Dreapta ${rightPct}%`;
    localStorage.setItem("appleSplitPct", String(leftPct));
    document.querySelectorAll("#layoutSegmented .seg-item").forEach((b) => b.classList.remove("active"));
  });

  const endDrag = () => {
    if (!dragging) return;
    dragging = false;
    divider.classList.remove("dragging");
    bubble.classList.add("hidden");
    document.body.style.cursor = "";
  };

  divider.addEventListener("pointerup", endDrag);
  divider.addEventListener("pointercancel", endDrag);

  divider.addEventListener("dblclick", () => {
    setSplitPercentage(44, "balanced");
    showToast("Panouri resetate la proporția echilibrată (44% / 56%)");
  });

  // Layout Segmented Buttons
  document.querySelectorAll("#layoutSegmented .seg-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      const mode = btn.dataset.layout;
      if (mode === "wide-left") setSplitPercentage(60, "wide-left");
      else if (mode === "balanced") setSplitPercentage(44, "balanced");
      else if (mode === "wide-right") setSplitPercentage(32, "wide-right");
      else if (mode === "cinema") enableCinemaMode();
    });
  });

  $("btnRestoreSidebar").addEventListener("click", () => {
    const saved = Number(localStorage.getItem("appleSplitPct") || 44);
    setSplitPercentage(saved, "balanced");
  });

  // Restore saved layout
  if (localStorage.getItem("appleSplitCinema") === "1") {
    enableCinemaMode();
  } else if (localStorage.getItem("appleSplitPct")) {
    const savedPct = Number(localStorage.getItem("appleSplitPct"));
    const preset = savedPct === 60 ? "wide-left" : savedPct === 32 ? "wide-right" : savedPct === 44 ? "balanced" : null;
    setSplitPercentage(savedPct, preset);
  }
})();

// --- RENDER VISUAL CARDS ---
function renderVisualChoices() {
  const styleGrid = $("photoStyleGrid");
  styleGrid.innerHTML = PHOTO_STYLES.map(
    (s, i) => `
      <button type="button" class="style-tile ${i === 0 ? "active" : ""}" data-key="${s.key}">
        <span class="tile-icon">${s.emoji}</span>
        <div>
          <strong>${s.title}</strong>
          <span>${s.desc}</span>
        </div>
      </button>
    `
  ).join("");

  styleGrid.querySelectorAll(".style-tile").forEach((btn) => {
    btn.addEventListener("click", () => {
      styleGrid.querySelectorAll(".style-tile").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      $("photoCameraVal").value = btn.dataset.key;
      updatePromptPreview();
    });
  });

  const lightGrid = $("photoLightGrid");
  lightGrid.innerHTML = LIGHT_CHOICES.map(
    (l, i) => `
      <button type="button" class="light-tile ${i === 0 ? "active" : ""}" data-key="${l.key}">
        <span>${l.emoji}</span>
        <span>${l.title}</span>
      </button>
    `
  ).join("");

  lightGrid.querySelectorAll(".light-tile").forEach((btn) => {
    btn.addEventListener("click", () => {
      lightGrid.querySelectorAll(".light-tile").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      $("photoLightVal").value = btn.dataset.key;
      updatePromptPreview();
    });
  });

  const motionGrid = $("videoMotionGrid");
  motionGrid.innerHTML = VIDEO_MOTIONS.map(
    (m, i) => `
      <button type="button" class="style-tile ${i === 0 ? "active" : ""}" data-key="${m.key}">
        <span class="tile-icon">${m.emoji}</span>
        <div>
          <strong>${m.title}</strong>
          <span>${m.desc}</span>
        </div>
      </button>
    `
  ).join("");

  motionGrid.querySelectorAll(".style-tile").forEach((btn) => {
    btn.addEventListener("click", () => {
      motionGrid.querySelectorAll(".style-tile").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      $("videoMotionVal").value = btn.dataset.key;
    });
  });
}

// --- MAIN MODE SWITCHING ---
function switchMainPanel(panelId) {
  document.querySelectorAll("#mainModeSegmented .seg-item").forEach((b) => {
    b.classList.toggle("active", b.dataset.panel === panelId);
  });
  document.querySelectorAll(".mode-panel").forEach((p) => {
    p.classList.toggle("active", p.id === panelId);
  });
  // If user was in cinema-only mode and picked a creation mode, show left pane automatically
  if ($("splitWorkspace").classList.contains("cinema-mode")) {
    setSplitPercentage(Number(localStorage.getItem("appleSplitPct") || 44), "balanced");
  }
}

document.querySelectorAll("#mainModeSegmented .seg-item").forEach((btn) => {
  btn.addEventListener("click", () => switchMainPanel(btn.dataset.panel));
});

// --- ASPECT TILES & ENGINE ROWS ---
function wireAspects(gridId, stateKey) {
  const grid = $(gridId);
  grid.querySelectorAll(".aspect-tile").forEach((tile) => {
    tile.addEventListener("click", () => {
      grid.querySelectorAll(".aspect-tile").forEach((t) => t.classList.remove("active"));
      tile.classList.add("active");
      state[stateKey] = tile.dataset.aspect;
    });
  });
}
wireAspects("photoAspectGrid", "photoAspect");
wireAspects("videoAspectGrid", "videoAspect");

function wireEngines(listId) {
  const list = $(listId);
  list.querySelectorAll("input[type='radio']").forEach((r) => {
    r.addEventListener("change", () => {
      list.querySelectorAll(".engine-row").forEach((row) => row.classList.remove("active"));
      r.closest(".engine-row")?.classList.add("active");
    });
  });
}
wireEngines("photoEngineList");
wireEngines("videoEngineList");

// --- ONE-CLICK EXAMPLES ---
document.querySelectorAll("[data-photo-ex]").forEach((chip) => {
  chip.addEventListener("click", () => {
    const ex = PHOTO_EXAMPLES[chip.dataset.photoEx];
    if (!ex) return;
    $("photoPrompt").value = ex.prompt;
    $("photoCameraVal").value = ex.camera;
    $("photoLightVal").value = ex.light;
    document.querySelectorAll("#photoStyleGrid .style-tile").forEach((t) =>
      t.classList.toggle("active", t.dataset.key === ex.camera)
    );
    document.querySelectorAll("#photoLightGrid .light-tile").forEach((t) =>
      t.classList.toggle("active", t.dataset.key === ex.light)
    );
    updatePromptPreview();
    showToast(`Exemplu încărcat: ${ex.label}`);
  });
});

document.querySelectorAll("[data-video-ex]").forEach((chip) => {
  chip.addEventListener("click", () => {
    const ex = VIDEO_EXAMPLES[chip.dataset.videoEx];
    if (!ex) return;
    $("videoPrompt").value = ex.prompt;
    $("videoMotionVal").value = ex.motion;
    document.querySelectorAll("#videoMotionGrid .style-tile").forEach((t) =>
      t.classList.toggle("active", t.dataset.key === ex.motion)
    );
    showToast(`Mișcare selectată: ${ex.label}`);
  });
});

// --- VIDEO SOURCE SEGMENTED (PHOTO vs TEXT) ---
$("btnVidModeImg").addEventListener("click", () => {
  state.videoSubMode = "image";
  $("btnVidModeImg").classList.add("active");
  $("btnVidModeTxt").classList.remove("active");
  $("videoStartSection").classList.remove("hidden");
});

$("btnVidModeTxt").addEventListener("click", () => {
  state.videoSubMode = "text";
  $("btnVidModeTxt").classList.add("active");
  $("btnVidModeImg").classList.remove("active");
  $("videoStartSection").classList.add("hidden");
  clearVideoStart();
});

// --- FILE DROPZONES ---
function wireImageDrop({ zoneId, inputId, galleryId, emptyId, previewId, thumbId, nameId, removeId }) {
  const zone = $(zoneId);
  const input = $(inputId);

  zone.addEventListener("click", (e) => {
    if (e.target.id === removeId) return;
    input.click();
  });

  input.addEventListener("change", () => {
    const f = input.files[0];
    if (!f) return;
    if (galleryId) $(galleryId).value = "";
    const reader = new FileReader();
    reader.onload = (ev) => {
      $(thumbId).src = ev.target.result;
      $(nameId).textContent = f.name;
      $(emptyId).classList.add("hidden");
      $(previewId).classList.remove("hidden");
    };
    reader.readAsDataURL(f);
  });

  $(removeId).addEventListener("click", (e) => {
    e.stopPropagation();
    input.value = "";
    if (galleryId) $(galleryId).value = "";
    $(previewId).classList.add("hidden");
    $(emptyId).classList.remove("hidden");
    document.querySelectorAll(".strip-thumb").forEach((t) => t.classList.remove("selected"));
  });
}

wireImageDrop({
  zoneId: "photoDropZone",
  inputId: "photoRefFile",
  galleryId: "photoAnchorGallery",
  emptyId: "photoRefEmpty",
  previewId: "photoRefPreviewBox",
  thumbId: "photoRefThumb",
  nameId: "photoRefName",
  removeId: "btnRemovePhotoRef",
});

wireImageDrop({
  zoneId: "videoDropZone",
  inputId: "videoStartFile",
  galleryId: "videoStartGallery",
  emptyId: "videoStartEmpty",
  previewId: "videoStartPreviewBox",
  thumbId: "videoStartThumb",
  nameId: "videoStartName",
  removeId: "btnRemoveVideoStart",
});

$("upscaleDropZone").addEventListener("click", (e) => {
  if (e.target.id === "btnRemoveUpscale") return;
  $("upscaleFile").click();
});

$("upscaleFile").addEventListener("change", () => {
  const f = $("upscaleFile").files[0];
  if (!f) return;
  $("upscaleGallery").value = "";
  $("upscaleFileName").textContent = `${f.name} (${(f.size / (1024 * 1024)).toFixed(1)} MB)`;
  $("upscaleEmpty").classList.add("hidden");
  $("upscalePreviewBox").classList.remove("hidden");
});

$("btnRemoveUpscale").addEventListener("click", (e) => {
  e.stopPropagation();
  $("upscaleFile").value = "";
  $("upscaleGallery").value = "";
  $("upscalePreviewBox").classList.add("hidden");
  $("upscaleEmpty").classList.remove("hidden");
});

function selectGalleryPhotoForVideo(item) {
  state.videoSubMode = "image";
  $("btnVidModeImg").classList.add("active");
  $("btnVidModeTxt").classList.remove("active");
  $("videoStartSection").classList.remove("hidden");

  $("videoStartFile").value = "";
  $("videoStartGallery").value = item.filename;
  $("videoStartThumb").src = item.url;
  $("videoStartName").textContent = `Fotografie 4K din Galerie (${item.specs?.resolution || "4K"})`;
  $("videoStartEmpty").classList.add("hidden");
  $("videoStartPreviewBox").classList.remove("hidden");

  document.querySelectorAll(".strip-thumb").forEach((t) =>
    t.classList.toggle("selected", t.dataset.fn === item.filename)
  );
}

function clearVideoStart() {
  $("videoStartFile").value = "";
  $("videoStartGallery").value = "";
  $("videoStartPreviewBox").classList.add("hidden");
  $("videoStartEmpty").classList.remove("hidden");
  document.querySelectorAll(".strip-thumb").forEach((t) => t.classList.remove("selected"));
}

// --- PROMPT PREVIEW ---
let promptTimer = null;
async function updatePromptPreview() {
  const p = $("photoPrompt").value.trim();
  if (!p) {
    $("photoPromptPreview").textContent = "Scrie o idee la Pasul 1...";
    return;
  }
  try {
    const res = await fetch("/api/prompt-preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        mode: "image",
        prompt: p,
        camera_key: $("photoCameraVal").value,
        lighting_key: $("photoLightVal").value,
        enforce_anti_cgi: $("photoAntiCgi").checked,
      }),
    });
    const data = await res.json();
    $("photoPromptPreview").textContent = data.final_prompt;
  } catch (_) {}
}

$("photoPrompt").addEventListener("input", () => {
  clearTimeout(promptTimer);
  promptTimer = setTimeout(updatePromptPreview, 240);
});
$("photoAntiCgi").addEventListener("change", updatePromptPreview);

// --- WELCOME BANNER ---
$("btnCloseWelcome").addEventListener("click", () => {
  $("welcomeCard").classList.add("hidden");
  localStorage.setItem("hideAppleWelcome", "1");
});

$("btnGuideToggle").addEventListener("click", () => {
  $("welcomeCard").classList.toggle("hidden");
  window.scrollTo({ top: 0, behavior: "smooth" });
});

// --- GOOGLE COLAB STATUS & 2-STEP WEB OAUTH2 ---
async function refreshColabStatus() {
  const ctrl = new AbortController();
  const timeoutId = setTimeout(() => ctrl.abort(), 7000);
  try {
    const res = await fetch("/api/colab/status", { signal: ctrl.signal });
    clearTimeout(timeoutId);
    const st = await res.json();
    const pill = $("cloudPill");

    if (st.authenticated) {
      pill.className = "cloud-pill connected";
      const who = st.email ? st.email : "Google Cloud";
      $("cloudTitle").textContent = `${who} • ${st.balance_cu} CU (~$${st.balance_usd})`;
      $("cloudSub").textContent =
        st.active_assignments === 0
          ? "0 GPU pornite în gol"
          : `${st.active_assignments} GPU activ acum`;
      $("btnConnectTop").classList.add("hidden");
      $("btnStopGpuTop").classList.toggle("hidden", st.active_assignments === 0);

      if (localStorage.getItem("hideAppleWelcome") === "1") {
        $("welcomeCard").classList.add("hidden");
      }
    } else {
      pill.className = "cloud-pill disconnected";
      $("cloudTitle").textContent = "Neconectat la Google";
      $("cloudSub").textContent = "Apasă „Conectează Google”";
      $("btnConnectTop").classList.remove("hidden");
      $("btnStopGpuTop").classList.add("hidden");
    }
  } catch (_) {
    clearTimeout(timeoutId);
    $("cloudTitle").textContent = "Neconectat la Google";
    $("cloudSub").textContent = "Apasă „Conectează Google”";
    $("btnConnectTop").classList.remove("hidden");
  }
}

async function openGoogleOauthModal() {
  $("oauthErrorMsg").classList.add("hidden");
  $("oauthCodeInput").value = "";
  try {
    const res = await fetch("/api/colab/oauth/start", { method: "POST" });
    const data = await res.json();
    if (!res.ok || !data.auth_url) {
      showToast(data.detail || "Nu s-a putut genera linkul Google OAuth.");
      return;
    }
    $("oauthGoogleLink").href = data.auth_url;
    $("oauthModal").classList.remove("hidden");
    // Open Google consent page automatically in a new tab as convenience
    window.open(data.auth_url, "_blank", "noopener,noreferrer");
    setTimeout(() => $("oauthCodeInput").focus(), 150);
  } catch (err) {
    showToast("Eroare la pornirea autentificării Google.");
  }
}

$("btnConnectTop").addEventListener("click", openGoogleOauthModal);
$("btnConnectBanner").addEventListener("click", openGoogleOauthModal);
$("btnCloseOauth").addEventListener("click", () => $("oauthModal").classList.add("hidden"));
$("btnCancelOauth").addEventListener("click", () => $("oauthModal").classList.add("hidden"));

$("formOauthCode").addEventListener("submit", async (e) => {
  e.preventDefault();
  const code = $("oauthCodeInput").value.trim();
  if (!code) return;

  const btn = $("btnSubmitOauthCode");
  btn.disabled = true;
  btn.textContent = "Se verifică...";
  $("oauthErrorMsg").classList.add("hidden");

  try {
    const res = await fetch("/api/colab/oauth/complete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code }),
    });
    const data = await res.json();
    if (!res.ok) {
      $("oauthErrorMsg").textContent = data.detail || "Codul nu a putut fi validat. Încearcă din nou.";
      $("oauthErrorMsg").classList.remove("hidden");
      return;
    }
    $("oauthModal").classList.add("hidden");
    localStorage.setItem("hideAppleWelcome", "1");
    await refreshColabStatus();
    showToast(
      `Conectat cu succes${data.email ? " ca " + data.email : ""}! Credit disponibil: ${data.balance_cu} CU (~$${data.balance_usd}).`
    );
  } catch (err) {
    $("oauthErrorMsg").textContent = "Eroare de conexiune la validarea codului.";
    $("oauthErrorMsg").classList.remove("hidden");
  } finally {
    btn.disabled = false;
    btn.textContent = "Finalizează Conectarea";
  }
});

$("btnLogoutGoogle").addEventListener("click", async () => {
  await fetch("/api/colab/logout", { method: "POST" });
  $("settingsModal").classList.add("hidden");
  await refreshColabStatus();
  showToast("Contul Google a fost deconectat.");
});

async function stopAllGpus() {
  showToast("Se închid toate sesiunile GPU din Google Cloud...");
  const res = await fetch("/api/colab/stop-all", { method: "POST" });
  const data = await res.json();
  await refreshColabStatus();
  showToast(`Gata! GPU active rămase: ${data.active_assignments}.`);
}

$("btnStopGpuTop").addEventListener("click", stopAllGpus);
$("btnStopModal").addEventListener("click", stopAllGpus);

async function runQuickBenchmark() {
  $("settingsModal").classList.add("hidden");
  const res = await fetch("/api/colab/benchmark", { method: "POST" });
  const { job_id } = await res.json();
  trackJob(job_id, "Verificare placă video Google Cloud (5 secunde)", (bench) => {
    showToast(`Verificat: ${bench.gpu_name} (${bench.vram_gb} GB) • ~${bench.speedup_x}x mai rapidă ca CPU!`);
  });
}

$("btnTestBanner").addEventListener("click", runQuickBenchmark);
$("btnTestModal").addEventListener("click", runQuickBenchmark);

// --- 4-STEP VISUAL PROGRESS TRACKER ---
function inferStep(logs) {
  if (logs.includes("Descărcare rezultat") || logs.includes("Închidere garantată") || logs.includes("Finalizat")) {
    return 4;
  }
  if (logs.includes("Stage 2") || logs.includes("STAGE-B") || logs.includes("IMAGE-4K") || logs.includes("Real-ESRGAN")) {
    return 3;
  }
  if (
    logs.includes("Pornire procesare CUDA") ||
    logs.includes("Loading") ||
    logs.includes("Rendering") ||
    logs.includes("Gemini") ||
    logs.includes("OpenAI")
  ) {
    return 2;
  }
  return 1;
}

function updateStepNodes(step, doneAll = false) {
  const copy = {
    1: "Pornim placa video dedicată din Google Cloud...",
    2: "Se generează lumina, perspectiva și detaliile reale...",
    3: "Se aplică finisajul la rezoluție 4K...",
    4: "Se salvează pe Mac și se închide automat placa video...",
  };
  $("progressSubtext").textContent = doneAll
    ? "Finalizat! Placa video din cloud a fost oprită automat."
    : copy[step] || copy[1];

  for (let i = 1; i <= 4; i++) {
    const node = $(`pStep${i}`);
    node.classList.remove("active", "done");
    if (doneAll || i < step) node.classList.add("done");
    else if (i === step) node.classList.add("active");
  }
}

function trackJob(jobId, title, onDone) {
  const sheet = $("progressCard");
  sheet.classList.remove("hidden");
  $("progressHeading").textContent = title;
  updateStepNodes(1);
  sheet.scrollIntoView({ behavior: "smooth", block: "nearest" });

  const t0 = Date.now();
  clearInterval(state.timerInterval);
  state.timerInterval = setInterval(() => {
    const s = Math.floor((Date.now() - t0) / 1000);
    $("progressTimer").textContent = s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`;
  }, 1000);

  const poll = async () => {
    try {
      const res = await fetch(`/api/jobs/${jobId}`);
      const job = await res.json();
      const logs = (job.logs || []).join("\n");
      $("consoleLogs").textContent = logs;
      $("consoleLogs").scrollTop = $("consoleLogs").scrollHeight;

      if (job.status === "running") {
        updateStepNodes(inferStep(logs));
        setTimeout(poll, 1400);
      } else {
        clearInterval(state.timerInterval);
        refreshColabStatus();
        if (job.status === "completed") {
          updateStepNodes(4, true);
          $("progressHeading").textContent = "Finalizat cu succes!";
          if (onDone && job.result) onDone(job.result);
          setTimeout(() => sheet.classList.add("hidden"), 4200);
        } else {
          $("progressHeading").textContent = "Procesarea s-a oprit";
          $("progressSubtext").textContent =
            job.error || "Verifică dacă ai conectat contul Google din butonul de sus.";
          if ((job.error || "").includes("Contul Google nu este conectat")) {
            openGoogleOauthModal();
          }
        }
      }
    } catch (_) {
      clearInterval(state.timerInterval);
      $("progressHeading").textContent = "Eroare de conexiune locală";
    }
  };
  poll();
}

// --- STAGE & GALLERY ---
function displayOnStage(item) {
  state.activeItem = item;
  state.showingCompare = false;
  $("stageTitle").textContent = item.user_prompt || item.filename;
  $("stageActionBar").classList.remove("hidden");
  $("btnDownloadStage").href = item.url;

  if (item.kind === "image") {
    $("btnAnimatePhoto").classList.remove("hidden");
    $("btnToggleCompare").classList.add("hidden");
  } else {
    $("btnAnimatePhoto").classList.add("hidden");
    if (item.comparison_url) {
      $("btnToggleCompare").classList.remove("hidden");
      $("btnToggleCompare").textContent = "🌓 Vezi Înainte / După";
    } else {
      $("btnToggleCompare").classList.add("hidden");
    }
  }

  renderStageViewport();

  const sp = item.specs || {};
  const pills = [];
  if (sp.resolution) {
    pills.push(`<span class="meta-pill">Rezoluție: <strong>${sp.resolution}</strong>${sp.fps ? ` • ${sp.fps} fps` : ""}</span>`);
  }
  if (sp.size_mb) {
    pills.push(`<span class="meta-pill">${sp.size_mb} MB</span>`);
  }
  pills.push(`<span class="meta-pill green">Cost plan Google: ~${item.colab_cost_cents ?? 0}¢</span>`);
  if (item.wall_seconds) {
    pills.push(`<span class="meta-pill">${item.wall_seconds}s</span>`);
  }

  const box = $("stageInfoPills");
  box.innerHTML = pills.join("");
  box.classList.remove("hidden");
}

function renderStageViewport() {
  const it = state.activeItem;
  if (!it) return;
  const vp = $("stageCanvas");
  if (it.kind === "image") {
    vp.innerHTML = `<img src="${it.url}" alt="Fotografie 4K" />`;
  } else {
    const src = state.showingCompare && it.comparison_url ? it.comparison_url : it.url;
    vp.innerHTML = `<video src="${src}" controls autoplay loop playsinline></video>`;
  }
}

$("btnToggleCompare").addEventListener("click", () => {
  state.showingCompare = !state.showingCompare;
  $("btnToggleCompare").textContent = state.showingCompare
    ? "🎬 Vezi Masterul 4K"
    : "🌓 Vezi Înainte / După";
  renderStageViewport();
});

$("btnAnimatePhoto").addEventListener("click", () => {
  if (!state.activeItem || state.activeItem.kind !== "image") return;
  selectGalleryPhotoForVideo(state.activeItem);
  if (!$("videoPrompt").value.trim()) {
    $("videoPrompt").value =
      "Subtle natural movement, smooth slow camera push-in, authentic lighting and realistic micro-detail";
  }
  switchMainPanel("panelVideo");
  showToast("Fotografia a fost încărcată în Modul Video!");
});

$("btnEnhanceAgain").addEventListener("click", () => {
  if (!state.activeItem) return;
  $("upscaleFile").value = "";
  $("upscaleGallery").value = state.activeItem.filename;
  $("upscaleFileName").textContent = `Din Galerie: ${state.activeItem.filename}`;
  $("upscaleEmpty").classList.add("hidden");
  $("upscalePreviewBox").classList.remove("hidden");
  switchMainPanel("panelUpscale");
  showToast("Fișier încărcat în Modul Claritate 4K.");
});

document.querySelectorAll("#galleryFilterSeg .seg-item").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#galleryFilterSeg .seg-item").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.galleryFilter = btn.dataset.filter;
    renderGallery();
  });
});

async function loadGallery() {
  try {
    const res = await fetch("/api/gallery");
    state.gallery = await res.json();
    renderGallery();
    renderRecentStrip();
  } catch (_) {}
}

function renderRecentStrip() {
  const photos = state.gallery.filter((x) => x.kind === "image").slice(0, 8);
  const wrap = $("recentPhotosStripWrap");
  const strip = $("recentPhotosStrip");
  if (!photos.length) {
    wrap.classList.add("hidden");
    return;
  }
  wrap.classList.remove("hidden");
  strip.innerHTML = photos
    .map(
      (p) => `
      <div class="strip-thumb" data-id="${p.id}" data-fn="${p.filename}">
        <img src="${p.url}" alt="" loading="lazy" />
      </div>
    `
    )
    .join("");

  strip.querySelectorAll(".strip-thumb").forEach((el) => {
    el.addEventListener("click", () => {
      const found = photos.find((x) => x.id === el.dataset.id);
      if (found) {
        selectGalleryPhotoForVideo(found);
        showToast("Fotografie selectată ca început pentru video.");
      }
    });
  });
}

function renderGallery() {
  const grid = $("galleryGrid");
  const items = state.gallery.filter((x) =>
    state.galleryFilter === "all" ? true : x.kind === state.galleryFilter
  );

  if (!items.length) {
    grid.innerHTML = `<p class="muted-text">Nicio creație salvată încă în această categorie.</p>`;
    return;
  }

  grid.innerHTML = items
    .map((it) => {
      const sp = it.specs || {};
      const badge = it.kind === "video" ? `VIDEO ${sp.resolution || "4K"}` : `FOTO ${sp.resolution || "4K"}`;
      const media =
        it.kind === "video"
          ? `<video src="${it.url}" muted preload="metadata"></video>`
          : `<img src="${it.url}" loading="lazy" alt="" />`;
      return `
        <article class="gallery-item" data-id="${it.id}">
          <div class="gallery-thumb">
            ${media}
            <span class="gallery-badge">${badge}</span>
            <button type="button" class="btn-del-card" data-del="${it.id}" title="Șterge">✕</button>
          </div>
          <div class="gallery-caption">
            <div class="gallery-title">${it.user_prompt || it.filename}</div>
            <div class="gallery-foot">
              <span>${it.created_at || ""}</span>
              <span class="gallery-cost">~${it.colab_cost_cents ?? 0}¢</span>
            </div>
          </div>
        </article>
      `;
    })
    .join("");

  grid.querySelectorAll(".gallery-item").forEach((card) => {
    card.addEventListener("click", (e) => {
      const delId = e.target.dataset?.del;
      if (delId) {
        e.stopPropagation();
        if (confirm("Ștergi acest fișier din Galerie?")) {
          fetch(`/api/gallery/${delId}`, { method: "DELETE" }).then(() => loadGallery());
        }
        return;
      }
      const found = state.gallery.find((x) => x.id === card.dataset.id);
      if (found) displayOnStage(found);
    });
  });
}

// --- FORM SUBMISSIONS ---
$("panelPhoto").addEventListener("submit", async (e) => {
  e.preventDefault();
  const prompt = $("photoPrompt").value.trim();
  if (!prompt) {
    showToast("Scrie la Pasul 1 ce vrei să apară în fotografie sau alege un exemplu!");
    $("photoPrompt").focus();
    return;
  }

  const engine = document.querySelector("input[name='photoEngineRadio']:checked")?.value || "colab_flux";
  const fd = new FormData();
  fd.append("prompt", prompt);
  fd.append("engine", engine);
  fd.append("camera_key", $("photoCameraVal").value);
  fd.append("lighting_key", $("photoLightVal").value);
  fd.append("aspect_ratio", state.photoAspect);
  fd.append("enforce_anti_cgi", $("photoAntiCgi").checked);
  fd.append("upscale_4k", $("photoUpscale4k").checked);
  fd.append("face_restore", $("photoFaceRestore").checked);
  fd.append("anchor_gallery_filename", $("photoAnchorGallery").value);
  if ($("photoRefFile").files[0]) {
    fd.append("reference_file", $("photoRefFile").files[0]);
  }

  const res = await fetch("/api/generate/image", { method: "POST", body: fd });
  if (!res.ok) {
    const err = await res.json();
    showToast(err.detail || "Eroare la pornire.");
    return;
  }
  const { job_id } = await res.json();
  trackJob(job_id, "Se creează Fotografia 4K...", (item) => {
    displayOnStage(item);
    loadGallery();
    showToast("Fotografia 4K este gata!");
  });
});

$("panelVideo").addEventListener("submit", async (e) => {
  e.preventDefault();
  const prompt = $("videoPrompt").value.trim();
  if (!prompt) {
    showToast("Descrie mișcarea dorită la Pasul 2 sau apasă pe un exemplu!");
    $("videoPrompt").focus();
    return;
  }

  const engine = document.querySelector("input[name='videoEngineRadio']:checked")?.value || "colab_ltx";
  const fd = new FormData();
  fd.append("prompt", prompt);
  fd.append("engine", engine);
  fd.append("motion_key", $("videoMotionVal").value);
  fd.append("camera_key", $("videoCameraVal").value);
  fd.append("lighting_key", $("videoLightVal").value);
  fd.append("aspect_ratio", state.videoAspect);
  fd.append("enforce_anti_cgi", true);
  fd.append("master_4k60", $("videoMaster4k60").checked);

  if (state.videoSubMode === "image") {
    fd.append("start_gallery_filename", $("videoStartGallery").value);
    if ($("videoStartFile").files[0]) {
      fd.append("start_image_file", $("videoStartFile").files[0]);
    }
  }

  const res = await fetch("/api/generate/video", { method: "POST", body: fd });
  if (!res.ok) {
    const err = await res.json();
    showToast(err.detail || "Eroare la pornirea generării video.");
    return;
  }
  const { job_id } = await res.json();
  trackJob(job_id, "Se creează Clipul Video 4K 60fps...", (item) => {
    displayOnStage(item);
    loadGallery();
    showToast("Clipul Video 4K 60fps este gata!");
  });
});

$("panelUpscale").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!$("upscaleFile").files[0] && !$("upscaleGallery").value) {
    showToast("Selectează mai întâi un video sau o fotografie la Pasul 1!");
    return;
  }

  const fd = new FormData();
  fd.append("neural_restore", $("upNeural").checked);
  fd.append("face_restore", $("upFace").checked);
  fd.append("build_comparison", $("upCompare").checked);
  fd.append("gallery_filename", $("upscaleGallery").value);
  if ($("upscaleFile").files[0]) {
    fd.append("media_file", $("upscaleFile").files[0]);
  }

  const res = await fetch("/api/upscale", { method: "POST", body: fd });
  if (!res.ok) {
    const err = await res.json();
    showToast(err.detail || "Eroare la pornirea îmbunătățirii.");
    return;
  }
  const { job_id } = await res.json();
  trackJob(job_id, "Se îmbunătățește claritatea la 4K...", (item) => {
    displayOnStage(item);
    loadGallery();
    showToast("Fișierul 4K este gata!");
  });
});

// --- SETTINGS MODAL ---
$("btnOpenSettings").addEventListener("click", async () => {
  const res = await fetch("/api/settings");
  const s = await res.json();
  $("setPreferGpu").value = s.prefer_colab_gpu || "L4";
  $("setGeminiKey").value = s.gemini_api_key_masked || "";
  $("setOpenaiKey").value = s.openai_api_key_masked || "";
  $("setHfToken").value = s.hf_token_masked || "";
  $("setOpenaiModel").value = s.openai_image_model || "gpt-image-1";
  $("setGeminiVideoModel").value = s.gemini_video_model || "veo-2.0-generate-001";
  $("settingsModal").classList.remove("hidden");
});

$("btnCloseSettings").addEventListener("click", () => $("settingsModal").classList.add("hidden"));
$("btnCancelSettings").addEventListener("click", () => $("settingsModal").classList.add("hidden"));

$("formSettings").addEventListener("submit", async (e) => {
  e.preventDefault();
  await fetch("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      prefer_colab_gpu: $("setPreferGpu").value,
      gemini_api_key: $("setGeminiKey").value,
      openai_api_key: $("setOpenaiKey").value,
      hf_token: $("setHfToken").value,
      openai_image_model: $("setOpenaiModel").value,
      gemini_video_model: $("setGeminiVideoModel").value,
    }),
  });
  $("settingsModal").classList.add("hidden");
  showToast("Preferințele au fost salvate.");
});

// --- INIT ---
(function init() {
  const savedTheme = localStorage.getItem("appleStudioTheme") || "light";
  applyTheme(savedTheme);
  renderVisualChoices();
  loadGallery().then(() => {
    if (state.gallery.length > 0) displayOnStage(state.gallery[0]);
  });
  refreshColabStatus();
})();
