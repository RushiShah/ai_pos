/** Dates as the server takes them, on this computer's calendar. */
export const day = (d = new Date()) => new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
export const daysAgo = (n: number) => day(new Date(Date.now() - n * 86_400_000));
export const daysAhead = (n: number) => daysAgo(-n);
export const hours = (minutes: number) => `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}`;
