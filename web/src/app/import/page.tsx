import { Suspense } from "react";
import { ImportPage } from "@/components/import/ImportPage";

// useSearchParams needs a Suspense boundary so the page can still be prerendered.
export default function Import() {
  return (
    <Suspense fallback={null}>
      <ImportPage />
    </Suspense>
  );
}
