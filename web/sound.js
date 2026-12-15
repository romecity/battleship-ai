// sound.js - Synthesized sound effects via the Web Audio API.
// No external audio files, no dependencies, no build step. All cues are built
// from oscillators and noise buffers through short gain envelopes. A single
// AudioContext is created lazily on the first user gesture to respect the
// browser autoplay policy. Mute state is persisted to localStorage.

let ctx = null;
let muted = false;
// The AudioContext is only created/resumed from a trusted user gesture via
// arm(). Until then every cue is inert, so nothing is scheduled before the
// first gesture (which browser autoplay policy would block anyway).
let armed = false;

try {
    muted = localStorage.getItem("bs_muted") === "1";
} catch (e) {
    muted = false;
}

// Create/resume the AudioContext. Only call this from a user-gesture handler.
function ensureCtx() {
    if (ctx === null) {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return null;
        ctx = new AC();
    }
    if (ctx.state === "suspended") {
        ctx.resume();
    }
    armed = true;
    return ctx;
}

// True once a gesture has initialized a running context. play* cues no-op
// before this so none are scheduled pre-gesture.
function ready() {
    return armed && ctx !== null && ctx.state === "running";
}

// Apply an attack/decay gain envelope to a node, start it, and stop it.
function env(node, peak, dur, startAt) {
    const t0 = startAt === undefined ? ctx.currentTime : startAt;
    const gain = ctx.createGain();
    gain.gain.setValueAtTime(0.0001, t0);
    gain.gain.exponentialRampToValueAtTime(peak, t0 + 0.012);
    gain.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
    node.connect(gain);
    gain.connect(ctx.destination);
    if (node.start) node.start(t0);
    if (node.stop) node.stop(t0 + dur + 0.02);
    return gain;
}

// A short burst of filtered white noise (used for splashes and impacts).
function noiseBurst(dur, cutoff, peak) {
    const frames = Math.floor(ctx.sampleRate * dur);
    const buffer = ctx.createBuffer(1, frames, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < frames; i++) {
        data[i] = Math.random() * 2 - 1;
    }
    const src = ctx.createBufferSource();
    src.buffer = buffer;
    const lp = ctx.createBiquadFilter();
    lp.type = "lowpass";
    lp.frequency.value = cutoff;
    src.connect(lp);
    const gain = ctx.createGain();
    const t0 = ctx.currentTime;
    gain.gain.setValueAtTime(peak, t0);
    gain.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
    lp.connect(gain);
    gain.connect(ctx.destination);
    src.start(t0);
    src.stop(t0 + dur + 0.02);
}

function tone(type, freqStart, freqEnd, dur, peak, startAt) {
    const t0 = startAt === undefined ? ctx.currentTime : startAt;
    const osc = ctx.createOscillator();
    osc.type = type;
    osc.frequency.setValueAtTime(freqStart, t0);
    if (freqEnd !== freqStart) {
        osc.frequency.exponentialRampToValueAtTime(Math.max(1, freqEnd), t0 + dur);
    }
    env(osc, peak, dur, t0);
}

export const Sound = {
    ensureCtx,

    isMuted() {
        return muted;
    },

    setMuted(value) {
        muted = !!value;
        try {
            localStorage.setItem("bs_muted", muted ? "1" : "0");
        } catch (e) {
            // ignore storage failures (private mode, etc.)
        }
    },

    toggleMuted() {
        this.setMuted(!muted);
        return muted;
    },

    // Launch whoosh: a quick downward sawtooth sweep.
    playFire() {
        if (muted || !ready()) return;
        tone("sawtooth", 600, 120, 0.18, 0.18);
    },

    // Water splash: a short filtered noise burst.
    playMiss() {
        if (muted || !ready()) return;
        noiseBurst(0.22, 800, 0.35);
    },

    // Impact: a noise burst plus a low sine thump.
    playHit() {
        if (muted || !ready()) return;
        noiseBurst(0.18, 1600, 0.4);
        tone("sine", 90, 60, 0.25, 0.4);
    },

    // Deep explosion for a sunk ship: lower and longer than a hit.
    playSunk() {
        if (muted || !ready()) return;
        noiseBurst(0.5, 1200, 0.45);
        tone("sine", 70, 40, 0.5, 0.5);
    },

    // Short UI blip.
    playClick() {
        if (muted || !ready()) return;
        tone("square", 440, 440, 0.04, 0.12);
    },

    // Victory stinger: a rising three-note arpeggio.
    playWin() {
        if (muted || !ready()) return;
        const base = ctx.currentTime;
        [523.25, 659.25, 783.99].forEach((f, i) => {
            tone("sine", f, f, 0.18, 0.25, base + i * 0.14);
        });
    },

    // Defeat motif: a falling two-note phrase.
    playLose() {
        if (muted || !ready()) return;
        const base = ctx.currentTime;
        tone("triangle", 330, 330, 0.25, 0.25, base);
        tone("triangle", 196, 196, 0.4, 0.25, base + 0.22);
    },
};
