/*
 * Off the clock: four file folders on a desk. Clicking a folder (or its "Open folder"
 * link) opens it: the folders give way to that folder's story, with "All folders" to
 * go back. Without this script the links jump down to the stories, which all show.
 * The piano's keys press down under a mouse (CSS), a finger or a pen, and play
 * a note when clicked, tapped or dragged across (below).
 */
(() => {
  const root = document.querySelector("[data-otc]");
  if (!root) return;
  const desk = root.querySelector("[data-desk]");
  const links = Array.from(root.querySelectorAll("[data-open]"));
  const panels = Array.from(root.querySelectorAll(".otc__panel"));

  function scrollToTop() {
    const top = root.getBoundingClientRect().top;
    if (top < 0 || top > innerHeight * 0.5) root.scrollIntoView({ block: "start", behavior: "smooth" });
  }
  function open(panel) {
    desk.hidden = true;
    panels.forEach((p) => {
      p.hidden = p !== panel;
      p.classList.toggle("is-active", p === panel);
    });
    const title = panel.querySelector(".otc__title");
    if (title) { title.tabIndex = -1; title.focus({ preventScroll: true }); }
    scrollToTop();
  }
  function close(panel) {
    panel.hidden = true;
    panel.classList.remove("is-active");
    desk.hidden = false;
    const link = links.find((l) => l.getAttribute("href") === "#" + panel.id);
    if (link) {
      link.focus({ preventScroll: true });
      link.closest(".dfolder").scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }

  panels.forEach((panel) => {
    panel.hidden = true;
    const back = document.createElement("button");
    back.type = "button";
    back.className = "otc__back";
    back.innerHTML = '<span aria-hidden="true">←</span> All folders';
    back.addEventListener("click", () => close(panel));
    panel.prepend(back);
  });
  links.forEach((link) => {
    const panel = document.getElementById(link.getAttribute("href").slice(1));
    if (!panel) return;
    // The whole folder opens it, photo and all; the link is the way in for keyboards.
    link.closest(".dfolder").addEventListener("click", (e) => {
      e.preventDefault();
      open(panel);
    });
  });
  root.addEventListener("keydown", (e) => {
    const panel = panels.find((p) => !p.hidden);
    if (e.key === "Escape" && panel) close(panel);
  });

  // Piano keys press down under the pointer. Mouse hover is CSS (:hover); this
  // adds touch and pen, and lets a finger slide along the keys like a glissando.
  root.querySelectorAll(".piano .key").forEach((key) => {
    const press = (on) => key.classList.toggle("is-down", on);
    key.addEventListener("pointerdown", (e) => {
      if (e.pointerType === "mouse") return;
      if (key.hasPointerCapture(e.pointerId)) key.releasePointerCapture(e.pointerId);
      press(true);
    });
    key.addEventListener("pointerenter", (e) => { if (e.pointerType !== "mouse" && e.buttons) press(true); });
    ["pointerleave", "pointerup", "pointercancel"].forEach((type) => key.addEventListener(type, () => press(false)));
  });

  // And they play: one octave, middle C to the C above, made in the browser (no audio
  // files). A click, tap or drag plays a note; hovering stays silent. The keys are in
  // the SVG's order: eight white, then five black.
  const MIDI = [60, 62, 64, 65, 67, 69, 71, 72, 61, 63, 66, 68, 70];
  let audio = null, out = null, last = { key: null, at: 0 };
  function note(midi) {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    if (!audio) {
      audio = new Ctx();
      out = audio.createGain();
      out.gain.value = 0.35;
      const tone = audio.createBiquadFilter();
      tone.type = "lowpass";
      tone.frequency.value = 2600;
      out.connect(tone).connect(audio.destination);
    }
    if (audio.state === "suspended") audio.resume();
    const f = 440 * Math.pow(2, (midi - 69) / 12), t = audio.currentTime;
    // A soft, quick strike that fades like a struck string: a triangle wave with a
    // quieter sine an octave up for brightness.
    [["triangle", f, 0.5], ["sine", f * 2, 0.12]].forEach(([type, freq, level]) => {
      const osc = audio.createOscillator(), env = audio.createGain();
      osc.type = type;
      osc.frequency.value = freq;
      env.gain.setValueAtTime(0.0001, t);
      env.gain.exponentialRampToValueAtTime(level, t + 0.008);
      env.gain.exponentialRampToValueAtTime(0.0001, t + 1.6);
      osc.connect(env).connect(out);
      osc.start(t);
      osc.stop(t + 1.65);
    });
  }
  root.querySelectorAll(".piano .key").forEach((key, i) => {
    const play = () => {
      const now = performance.now();
      if (last.key === key && now - last.at < 120) return;   // one note per press
      last = { key, at: now };
      note(MIDI[i]);
    };
    key.addEventListener("pointerdown", play);
    // Pressing a key shouldn't focus (and so scroll) the panel around it.
    key.addEventListener("mousedown", (e) => e.preventDefault());
    key.addEventListener("pointerenter", (e) => { if (e.buttons) play(); });
  });
})();
