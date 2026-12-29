// barsheet: a line with no recording, read out by a voice of this PC. Never by one that the browser fetches: words read by it would be
// sent to its maker.

const LATE_S = 0.3; // a line is not begun in its middle

/** Voices that are on this PC. */
export const voicesHere = () => (window.speechSynthesis ? speechSynthesis.getVoices().filter((v) => v.localService) : []);

/** Read a line. who: everybody who speaks there, so that each keeps one voice; late: how far into the line the clock is, in s; rate: of the clock. */
export function readLine(line, who, late = 0, rate = 1) {
  const have = voicesHere();
  if (!have.length || late > LATE_S) return;
  const words = new SpeechSynthesisUtterance(line.text);
  words.voice = have[Math.max(0, [...new Set(who)].indexOf(line.who)) % have.length];
  words.lang = words.voice.lang;
  words.rate = rate;
  speechSynthesis.speak(words);
}

export const stopReading = () => { if (window.speechSynthesis) speechSynthesis.cancel(); };
