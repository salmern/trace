export function Toast({ kind, message, onClose }: { kind: "ok" | "err"; message: string; onClose: () => void }) {
  return (
    <div className={`toast ${kind}`}>
      <span>{kind === "ok" ? "✓" : "✕"}</span>
      <span>{message}</span>
      <button className="btn sm" onClick={onClose}>
        close
      </button>
    </div>
  );
}
