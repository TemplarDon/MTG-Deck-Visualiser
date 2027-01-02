/** A divider between page sections: a thin line with a small gold four-point star in the middle (build plan step 5). */
export function StarDivider({ className }: { className?: string }) {
  return (
    <div className={className ? `star-divider ${className}` : "star-divider"} role="separator" aria-hidden="true">
      <svg width="12" height="12" viewBox="0 0 12 12">
        <path d="M6 0 7.2 4.8 12 6 7.2 7.2 6 12 4.8 7.2 0 6 4.8 4.8Z" fill="currentColor" />
      </svg>
    </div>
  );
}
