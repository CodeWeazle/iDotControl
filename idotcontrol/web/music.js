"use strict";

// Listens to the computer's microphone and feeds the scenes. The sound itself never leaves this page:
// only loudness values or finished pictures are sent to iDotControl.

let music = null;

function stopMusic() {
  if (!music) return;
  const ended = music;
  music = null;
  ended.ticker?.terminate();
  ended.stream?.getTracks().forEach((track) => track.stop());
  ended.audio?.close();
  $("music-stop").disabled = true;
  markScene(null);
}

// Buttons of patterns are replaced when patterns change, so the name counts and not the button.
const isPlaying = (pattern) => pattern !== undefined && music?.pattern === pattern;

function markScene(active) {
  const lists = ["own-scenes", "pattern-scenes", "level-scenes", "band-scenes"].map((id) => `#${id} button`).join();
  for (const button of document.querySelectorAll(lists)) {
    button.setAttribute("aria-pressed", button === active || isPlaying(button.dataset.pattern));
  }
}

async function startMusic(button, step) {
  stopMusic();
  if (!navigator.mediaDevices) {
    $("message").textContent =
      "Browsers only allow the microphone on the computer that runs iDotControl. The scenes using the microphone in the display work here too.";
    return;
  }
  const session = { started: performance.now(), peak: 0, average: 0, running: false };
  music = session;
  $("message").textContent = "";
  try {
    const wanted = value("microphone");
    // Filters made for speech would remove most of the music.
    session.stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: false, noiseSuppression: false, autoGainControl: false,
        ...(wanted && { deviceId: { exact: wanted } }),
      },
    });
  } catch (error) {
    if (music === session) stopMusic();
    $("message").textContent = `The microphone cannot be used: ${error.message}`;
    return;
  }
  if (music !== session) {
    // Something else was chosen while the browser asked for permission.
    session.stream.getTracks().forEach((track) => track.stop());
    return;
  }
  session.audio = new AudioContext();
  await session.audio.resume();
  session.analyser = new AnalyserNode(session.audio, { fftSize: 2048, smoothingTimeConstant: 0.5, minDecibels: -90, maxDecibels: -20 });
  session.audio.createMediaStreamSource(session.stream).connect(session.analyser);
  $("music-stop").disabled = false;
  markScene(button);
  listMicrophones();

  // Browsers slow down timers of hidden pages, but not those of a worker.
  session.ticker = new Worker(URL.createObjectURL(new Blob(["setInterval(() => postMessage(0), 45)"])));
  session.ticker.onmessage = async () => {
    if (session.running || music !== session) return;
    session.running = true;
    try {
      const { ok } = await step(listen(session));
      if (!ok && music === session) stopMusic();
    } finally {
      session.running = false;
    }
  };
}

// Loudness per frequency band and overall, relative to the loudest recent sound.
function listen(session) {
  const { analyser, audio } = session;
  const spectrum = new Uint8Array(analyser.frequencyBinCount);
  analyser.getByteFrequencyData(spectrum);
  const count = state.size[0];
  const hertz = audio.sampleRate / analyser.fftSize;
  const edge = (index) => (50 * (10000 / 50) ** (index / count)) / hertz;
  const raw = Array.from({ length: count }, (_, index) => {
    const from = Math.floor(edge(index));
    const to = Math.max(from + 1, Math.floor(edge(index + 1)));
    return Math.max(...spectrum.subarray(from, to)) / 255;
  });
  const loudest = Math.max(...raw);
  session.peak = Math.max(loudest, session.peak * 0.995);
  // Below this level a sound counts as silence, so that background noise is not blown up to full height.
  const floor = 0.75 - 0.65 * (number("sensitivity") / 100);
  const range = Math.max(session.peak - floor, 0.15);
  const scale = (each) => Math.min(1, Math.max(0, (each - floor) / range));
  const bands = raw.map(scale);
  const level = scale(raw.reduce((sum, each) => sum + each, 0) / count + (loudest - floor) * 0.3);
  const beat = level > 0.25 && level > session.average * 1.3;
  session.average = session.average * 0.85 + level * 0.15;
  return { level, bands, beat, time: (performance.now() - session.started) / 1000 };
}

async function listMicrophones() {
  const chosen = value("microphone");
  const inputs = (await navigator.mediaDevices.enumerateDevices()).filter((each) => each.kind === "audioinput");
  $("microphone").replaceChildren(
    new Option("Standard", ""),
    ...inputs.filter((each) => each.deviceId && each.deviceId !== "default").map((each) => new Option(each.label, each.deviceId)),
  );
  $("microphone").value = chosen;
}

function sceneButton(parent, label, onclick) {
  const button = Object.assign(document.createElement("button"), { type: "button", textContent: label });
  button.onclick = () => onclick(button);
  $(parent).append(button);
}

for (const scene of SCENES) {
  sceneButton("own-scenes", scene.name, (button) => {
    const [width, height] = state.size;
    const canvas = Object.assign(document.createElement("canvas"), { width, height });
    const pen = canvas.getContext("2d", { willReadFrequently: true });
    const memory = {};
    clearScreen(pen, width, height);
    startMusic(button, (sound) => {
      try {
        scene.draw(pen, sound, { width, height }, memory);
      } catch (error) {
        stopMusic();
        $("message").textContent = `Scene ${scene.name}: ${error.message}`;
        return { ok: true };
      }
      const { data } = pen.getImageData(0, 0, width, height);
      const pixels = new Uint8Array(width * height * 3);
      for (let i = 0; i < width * height; i++) pixels.set(data.subarray(i * 4, i * 4 + 3), i * 3);
      return send("draw", { pixels: toBase64(pixels), label: `Music scene ${scene.name}` }, true);
    });
  });
}

for (let scene = 1; scene <= 5; scene++) {
  sceneButton("level-scenes", `Level ${scene}`, (button) =>
    startMusic(button, (sound) => send("music-level", { scene, level: 1 + Math.round(sound.level * 6) }, true)));
  sceneButton("band-scenes", `Bars ${scene}`, (button) =>
    startMusic(button, (sound) => {
      const width = sound.bands.length / 8;
      const bands = Array.from({ length: 8 }, (_, index) =>
        Math.round(Math.max(...sound.bands.slice(index * width, (index + 1) * width)) * 15));
      return send("music-bands", { scene, bands }, true);
    }));
}

for (let mode = 1; mode <= 4; mode++) {
  sceneButton("music-scenes", `Scene ${mode}`, () => send("music", { mode, sensitivity: number("sensitivity") }));
}

$("music-stop").onclick = stopMusic;
$("microphone").onchange = stopMusic;
