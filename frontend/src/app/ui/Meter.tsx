export function Meter({ read }: { read: number | null }) {
  return (
    <span className="meter" aria-hidden="true">
      <span style={{ width: `${(read ?? 0) * 100}%` }} />
    </span>
  );
}
