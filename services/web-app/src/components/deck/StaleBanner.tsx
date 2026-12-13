import { Button } from "@/components/ui";
import s from "./deck.module.css";

/** Shown when the analysis used older card data or rules. Re-analyse runs the same analysis again. */
export function StaleBanner({
  busy,
  error,
  onReanalyse,
}: {
  busy: boolean;
  error: string | null;
  onReanalyse: () => void;
}) {
  return (
    <div className={s.banner} role="status">
      <span>Card data has changed since this deck was analysed.</span>
      <Button onClick={onReanalyse} disabled={busy}>
        {busy ? "Re-analysing…" : "Re-analyse"}
      </Button>
      {error ? (
        <span className={s.bannerError} role="alert">
          {error}
        </span>
      ) : null}
    </div>
  );
}
