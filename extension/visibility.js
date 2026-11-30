// 자동 재생 중에만: 다른 탭으로 가도 플레이어가 '보이는 중'으로 알게 해서 멈추지 않게 (페이지 쪽에서 실행)
(() => {
  const on = () => document.documentElement?.dataset.lnAutoplay === "1";
  const d = Document.prototype;
  const hidden = Object.getOwnPropertyDescriptor(d, "hidden");
  const state = Object.getOwnPropertyDescriptor(d, "visibilityState");
  if (hidden?.get) Object.defineProperty(document, "hidden", { get() { return on() ? false : hidden.get.call(this); }, configurable: true });
  if (state?.get) Object.defineProperty(document, "visibilityState", { get() { return on() ? "visible" : state.get.call(this); }, configurable: true });
  const add = EventTarget.prototype.addEventListener;
  EventTarget.prototype.addEventListener = function (type, fn, opts) {
    if (type === "visibilitychange" || (type === "blur" && this === window)) {
      const wrapped = function (e) { if (!on()) return fn.call(this, e); };
      return add.call(this, type, wrapped, opts);
    }
    return add.call(this, type, fn, opts);
  };
})();
