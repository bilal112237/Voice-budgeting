/* recorder.js - Member 3
   Live mic recording + audio file upload, then POST to /api/voice/parse.
   Public API:  VoiceInput.init({ onResult(data) })
   Uses API_BASE_URL from config.js when present, otherwise the local Flask default. */
(function () {
  "use strict";

  const API = typeof API_BASE_URL !== "undefined" ? API_BASE_URL : "https://voice-budgeting.vercel.app/api";
  const MAX_SECONDS = 60;
  const MAX_UPLOAD_MB = 25;
  const $ = (id) => document.getElementById(id);

  let handlers = {};
  let recorder = null;
  let stream = null;
  let chunks = [];
  let timerId = null;
  let startedAt = 0;

  const pad = (n) => String(n).padStart(2, "0");
  const clock = (s) => pad(Math.floor(s / 60)) + ":" + pad(s % 60);
  const setStatus = (t) => { $("rec-status").textContent = t; };

  function note(text, isError) {
    const el = $("parse-msg");
    el.textContent = text || "";
    el.className = isError ? "form-error" : "hint";
  }

  function setBusy(busy) {
    $("record-btn").disabled = busy;
    $("parse-btn").disabled = busy;
    $("parse-btn").textContent = busy ? "Working..." : "Parse audio";
  }

  // Phase 3: when auth.js exists, getAccessToken() adds the Supabase JWT automatically.
  async function authHeaders() {
    if (typeof getAccessToken === "function") {
      try {
        const token = await getAccessToken();
        if (token) return { Authorization: "Bearer " + token };
      } catch (e) { /* continue without a token */ }
    }
    return {};
  }

  async function sendAudio(blob, filename, source) {
    setBusy(true);
    note("");
    setStatus("Understanding your audio...");
    const form = new FormData();
    form.append("audio", blob, filename);
    form.append("source", source);
    try {
      const res = await fetch(API + "/voice/parse", { method: "POST", body: form, headers: await authHeaders() });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || data.message || "Server error (" + res.status + ")");
      setStatus("Done. Check the details below, then save.");
      if (handlers.onResult) handlers.onResult(data);
    } catch (err) {
      setStatus("Could not process the audio.");
      note(err instanceof TypeError
        ? "Cannot reach the server. Check that Flask is running on port 5000."
        : err.message, true);
    } finally {
      setBusy(false);
    }
  }

  function pickMime() {
    const options = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"];
    return options.find((t) => window.MediaRecorder && MediaRecorder.isTypeSupported(t)) || "";
  }

  async function startRecording() {
    note("");
    if (!navigator.mediaDevices || !window.MediaRecorder) {
      note("This browser cannot record audio. Use the upload option instead.", true);
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
      note(err.name === "NotAllowedError"
        ? "Microphone access was blocked. Allow it in the browser address bar and try again."
        : "No microphone was found.", true);
      return;
    }
    const mime = pickMime();
    recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    chunks = [];
    recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    recorder.onstop = onStopped;
    recorder.start();

    startedAt = Date.now();
    $("record-btn").classList.add("recording");
    $("record-btn").setAttribute("aria-label", "Stop recording");
    setStatus("Recording... tap again to stop.");
    timerId = setInterval(() => {
      const s = Math.floor((Date.now() - startedAt) / 1000);
      $("rec-timer").textContent = clock(s);
      if (s >= MAX_SECONDS) stopRecording();
    }, 250);
  }

  function stopRecording() {
    if (recorder && recorder.state !== "inactive") recorder.stop();
    clearInterval(timerId);
    $("record-btn").classList.remove("recording");
    $("record-btn").setAttribute("aria-label", "Start recording");
  }

  function onStopped() {
    if (stream) stream.getTracks().forEach((t) => t.stop());
    const type = recorder.mimeType || "audio/webm";
    const blob = new Blob(chunks, { type });
    $("rec-timer").textContent = "00:00";
    if (blob.size < 1500) {
      setStatus("Ready. Tap to start speaking.");
      note("That recording was too short. Hold the mic for a second or two and speak clearly.", true);
      return;
    }
    const ext = type.includes("mp4") ? "m4a" : type.includes("ogg") ? "ogg" : "webm";
    sendAudio(blob, "recording." + ext, "mic");
  }

  function parseUpload() {
    const file = $("audio-file").files[0];
    if (!file) { note("Choose an audio file first.", true); return; }
    if (file.size > MAX_UPLOAD_MB * 1024 * 1024) { note("File is larger than " + MAX_UPLOAD_MB + " MB.", true); return; }
    sendAudio(file, file.name, "upload");
  }

  window.VoiceInput = {
    init(h) {
      handlers = h || {};
      $("record-btn").addEventListener("click", () => {
        if (recorder && recorder.state === "recording") stopRecording();
        else startRecording();
      });
      $("parse-btn").addEventListener("click", parseUpload);
    },
  };
})();
