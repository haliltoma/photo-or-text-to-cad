/**
 * Compile-time exhaustiveness: a `switch` over a union that misses a member fails to type-check at the
 * `assertNever(value)` call. It deliberately does nothing at run time: a status from a newer daemon must
 * degrade to "nothing shown", not crash the renderer.
 */
export function assertNever(_value: never): void {}
