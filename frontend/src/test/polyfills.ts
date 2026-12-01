/**
 * jsdom lacks AnimationEvent. Without it React listens for a vendor-prefixed
 * event instead of `animationstart`, so onAnimationStart can't be tested.
 * Must load before React (first import in setup.ts).
 */
if (typeof window !== 'undefined' && !('AnimationEvent' in window)) {
  class AnimationEventPolyfill extends Event {
    readonly animationName: string;
    readonly elapsedTime: number;
    readonly pseudoElement: string;
    constructor(type: string, init: AnimationEventInit = {}) {
      super(type, init);
      this.animationName = init.animationName ?? '';
      this.elapsedTime = init.elapsedTime ?? 0;
      this.pseudoElement = init.pseudoElement ?? '';
    }
  }
  Object.defineProperty(window, 'AnimationEvent', { value: AnimationEventPolyfill, configurable: true, writable: true });
}
