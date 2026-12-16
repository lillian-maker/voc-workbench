/** One formatter per metric so every page prints the same number the same way. */
export const fmtNps = (n: number | null) => (n === null ? '—' : `${n > 0 ? '+' : ''}${n.toFixed(1)}`);
