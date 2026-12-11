export default function Loading() {
  return (
    <div
      role="status"
      aria-busy="true"
      aria-label="Loading page"
      className="flex min-h-[40vh] w-full flex-col items-center justify-center gap-4 p-8"
    >
      <div className="h-10 w-10 animate-spin rounded-full border-4 border-stone-200 border-t-stone-800" />
      <p className="text-xs font-medium tracking-wide text-stone-500">Loading…</p>
    </div>
  );
}
