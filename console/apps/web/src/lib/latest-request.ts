/** Invalidate stale responses, including A → B → A navigation. */
export function createRequestGate() {
  let version = 0;
  return {
    begin: () => ++version,
    invalidate: () => { version++; },
    isCurrent: (request: number) => request === version,
  };
}
