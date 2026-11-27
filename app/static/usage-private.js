'use strict';
const PERSONAL_PRIVATE = true;
const Usage = Object.freeze({
  ev() {}, view() {}, results() {}, add() {}, apiFail() {}, send() {}, reset() {}, ids() { return ''; },
  stayed(fn, back) {
    if (document.visibilityState !== 'hidden') { setTimeout(fn, 1500); return; }
    if (!back) return;
    const shown = () => { if (document.visibilityState === 'visible') { document.removeEventListener('visibilitychange', shown); back(); } };
    document.addEventListener('visibilitychange', shown);
  }
});
