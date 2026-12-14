const storageKey = "butler.reviewer-key";

function readReviewerKey() {
  if (typeof window === "undefined") return null;
  const linkKey = new URLSearchParams(window.location.hash.slice(1)).get("review");
  if (linkKey) {
    window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
  }
  try {
    if (linkKey) window.sessionStorage.setItem(storageKey, linkKey);
    return linkKey ?? window.sessionStorage.getItem(storageKey);
  } catch {
    return linkKey;
  }
}

export const reviewerKey = readReviewerKey();
