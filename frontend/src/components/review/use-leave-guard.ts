"use client";

import { useEffect, useRef } from "react";

const QUESTION = "You have unsaved changes. Leave without saving them?";

/** Asks before a link or a closed tab drops unsaved changes. */
export function useLeaveGuard(active: boolean, onLeave: () => void) {
  const leave = useRef(onLeave);
  useEffect(() => {
    leave.current = onLeave;
  });

  useEffect(() => {
    if (!active) return;

    function onClick(event: MouseEvent) {
      const link = event.target instanceof Element ? event.target.closest("a[href]") : null;
      if (!(link instanceof HTMLAnchorElement) || link.target === "_blank" || link.download) return;
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) return;
      if (link.getAttribute("href")?.startsWith("#")) return;
      if (window.confirm(QUESTION)) {
        leave.current();
      } else {
        event.preventDefault();
        event.stopPropagation();
      }
    }

    const onUnload = (event: BeforeUnloadEvent) => event.preventDefault();
    document.addEventListener("click", onClick, { capture: true });
    window.addEventListener("beforeunload", onUnload);
    return () => {
      document.removeEventListener("click", onClick, { capture: true });
      window.removeEventListener("beforeunload", onUnload);
    };
  }, [active]);
}
