"use client";

import { useCallback, useEffect, useRef, useState } from "react";

// The parts of the browser's speech recognition used here (TypeScript has no types for it).
type Recognition = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
};
type SpeechWindow = Window & {
  SpeechRecognition?: new () => Recognition;
  webkitSpeechRecognition?: new () => Recognition;
};

const PROBLEMS: Record<string, string> = {
  "not-allowed":
    "The microphone is blocked. Allow it in the browser's address bar, then try again.",
  "service-not-allowed": "Voice typing is not allowed in this browser. Open the site in Chrome.",
  "audio-capture": "No microphone was found.",
  network: "Voice typing could not connect. Check the internet, or open the site in Chrome.",
  "no-speech": "Nothing was heard. Try again.",
};

/** Speech to text by the browser itself (Chrome sends the audio to Google). Adds the words after `text`. */
export function useDictation(
  text: string,
  onText: (value: string) => void,
  onProblem: (message: string) => void,
) {
  const [listening, setListening] = useState(false);
  const current = useRef<Recognition | null>(null);

  /** Stop at once and ignore words still on their way. */
  const cancel = useCallback(() => {
    const r = current.current;
    current.current = null;
    setListening(false);
    if (r) {
      r.onresult = r.onerror = r.onend = null;
      r.abort();
    }
  }, []);
  useEffect(() => cancel, [cancel]);

  function toggle() {
    if (current.current) {
      current.current.stop(); // the last words still arrive, then onend
      return;
    }
    const w = window as SpeechWindow;
    const Speech = w.SpeechRecognition ?? w.webkitSpeechRecognition;
    if (!Speech) {
      onProblem("Voice typing does not work in this browser. Open the site in Chrome.");
      return;
    }
    const before = text.trim();
    const r = new Speech();
    r.lang = "en-IN";
    r.continuous = true;
    r.interimResults = true;
    r.onresult = (e) => {
      // Every event holds everything said so far, so the text is rebuilt: guesses are replaced, not repeated.
      const said = Array.from(e.results, (x) => x[0].transcript.trim()).join(" ");
      onText([before, said].filter(Boolean).join(" "));
    };
    r.onerror = (e) => {
      if (e.error !== "aborted") onProblem(PROBLEMS[e.error] ?? "Voice typing stopped. Try again.");
    };
    r.onend = () => {
      current.current = null;
      setListening(false);
    };
    try {
      r.start();
      current.current = r;
      setListening(true);
    } catch {
      onProblem("Voice typing could not start. Try again.");
    }
  }

  return { listening, toggle, cancel };
}
