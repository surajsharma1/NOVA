export const fmtSize = (n: number) => (n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : n < 1073741824 ? `${(n / 1048576).toFixed(1)} MB` : `${(n / 1073741824).toFixed(2)} GB`);

export const fmtDate = (unix: number) => {
  if (!unix) return "";
  const d = new Date(unix * 1000), now = new Date();
  const sameYear = d.getFullYear() === now.getFullYear();
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short", ...(sameYear ? {} : { year: "numeric" }) });
};

export const joinPath = (dir: string, name: string) => (dir ? `${dir}/${name}` : name);

/** Rough password strength for the "create vault" form: length matters most, then variety. 0 weak .. 3 strong. */
export function passwordStrength(pw: string): { score: 0 | 1 | 2 | 3; label: string } {
  if (pw.length < 8) return { score: 0, label: pw ? "Too short" : "" };
  const classes = [/[a-z]/, /[A-Z]/, /[0-9]/, /[^A-Za-z0-9]/].filter((r) => r.test(pw)).length;
  const words = pw.trim().split(/\s+/).length;
  const points = (pw.length >= 12 ? 1 : 0) + (pw.length >= 16 ? 1 : 0) + (classes >= 3 ? 1 : 0) + (words >= 4 ? 1 : 0);
  const score = Math.min(3, Math.max(0, points - (/^(.)\1+$/.test(pw) ? 3 : 0))) as 0 | 1 | 2 | 3;
  return { score, label: ["Weak", "Okay", "Good", "Strong"][score] };
}
