/*
 * Off the clock: a pinboard of photos beside a stack of tabbed folders. A tab, or a
 * photo, brings that folder's story to the front (arrow keys move between tabs).
 * Without this script every story shows in turn.
 * The piano's keys press down under a mouse (CSS), a finger or a pen, and play
 * a note when clicked, tapped or dragged across (below).
 */
(() => {
  const root = document.querySelector("[data-otc]");
  if (!root) return;
  const tabs = Array.from(root.querySelectorAll('[role="tab"]'));
  const snaps = Array.from(root.querySelectorAll("[data-show]"));
  const panels = Array.from(root.querySelectorAll(".otc__panel"));
  const stack = root.querySelector(".fstack");

  function show(id, { focusTab = false, reveal = false } = {}) {
    tabs.forEach((t) => {
      const on = t.getAttribute("aria-controls") === id;
      t.setAttribute("aria-selected", on);
      t.tabIndex = on ? 0 : -1;
      if (on && focusTab) t.focus();
    });
    snaps.forEach((s) => s.classList.toggle("is-active", s.dataset.show === id));
    panels.forEach((p) => p.classList.toggle("is-active", p.id === id));
    // On a phone the folder sits below the photos: bring it into view.
    if (reveal && stack) {
      const r = stack.getBoundingClientRect();
      if (r.top > innerHeight * 0.6 || r.bottom < 0) stack.scrollIntoView({ block: "start", behavior: "smooth" });
    }
  }

  tabs.forEach((tab, i) => {
    tab.addEventListener("click", (e) => { e.preventDefault(); show(tab.getAttribute("aria-controls")); });
    tab.addEventListener("keydown", (e) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
      if (!step && e.key !== "Home" && e.key !== "End") return;
      e.preventDefault();
      const n = e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : (i + step + tabs.length) % tabs.length;
      show(tabs[n].getAttribute("aria-controls"), { focusTab: true });
    });
  });
  snaps.forEach((snap) => snap.addEventListener("click", () => show(snap.dataset.show, { reveal: true })));
  panels.forEach((p) => p.tabIndex = 0);
  show(location.hash && panels.some((p) => "#" + p.id === location.hash) ? location.hash.slice(1) : panels[0].id);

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
