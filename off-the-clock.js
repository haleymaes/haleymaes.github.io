/*
 * Off the clock: the folder tabs along the top pick a panel. Choosing one shows its
 * panel (title and text in the middle, picture on the right) and hides the rest.
 * Click or tap a name; with the keyboard, the arrow keys, Home and End move
 * between names. Without this script every panel shows, one after another.
 * The piano's keys press down under a mouse (CSS), a finger or a pen, and play
 * a note when clicked, tapped or dragged across (below).
 */
(() => {
  const root = document.querySelector("[data-otc]");
  if (!root) return;
  const tabs = Array.from(root.querySelectorAll('[role="tab"]'));
  const panels = tabs.map((t) => document.getElementById(t.getAttribute("aria-controls")));

  function show(i, focus) {
    tabs.forEach((t, k) => {
      const on = k === i;
      t.setAttribute("aria-selected", String(on));
      t.tabIndex = on ? 0 : -1;
      panels[k].hidden = !on;
      panels[k].classList.toggle("is-active", on);
    });
    if (focus) tabs[i].focus();
  }

  const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 };
  tabs.forEach((t, i) => {
    t.addEventListener("click", () => show(i));
    t.addEventListener("keydown", (e) => {
      let next = null;
      if (e.key in step) next = (i + step[e.key] + tabs.length) % tabs.length;
      else if (e.key === "Home") next = 0;
      else if (e.key === "End") next = tabs.length - 1;
      if (next === null) return;
      e.preventDefault();
      show(next, true);
    });
  });

  show(Math.max(0, tabs.findIndex((t) => t.getAttribute("aria-selected") === "true")));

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
