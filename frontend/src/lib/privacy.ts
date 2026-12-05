/**
 * Privacy mode (Trading 212 style): blurs money amounts app-wide, percentages stay readable.
 * Formatters return plain strings, so instead of touching every page an observer marks the
 * element that directly holds an amount. It never edits React's text nodes, only a class.
 */
export const PRIVACY_CLASS = "privacy-blur";

// A currency marker next to a number, or a number with thousands separators.
const AMOUNT = /(?:[€$£]\s?\d|\d\s?(?:€|\$|£|EUR|USD|GBP|CHF)(?![A-Za-z])|\d{1,3}(?:[.,   ]\d{3})+(?:[.,]\d+)?(?![\d%]))/;
const DATE = /\d{1,2}\.\d{1,2}\.\d{2,4}/;

/** True when the text shows a money amount and no percentage. */
export function isPrivateText(text: string): boolean {
  if (!text || text.length > 60 || text.includes("%")) return false;
  if (DATE.test(text)) return false;
  return AMOUNT.test(text);
}

function scan(root: Node, on: boolean) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let n: Node | null;
  while ((n = walker.nextNode())) {
    const el = n.parentElement;
    if (!el || el.closest("script,style,input,textarea,[data-privacy-skip]")) continue;
    const hit = on && isPrivateText(n.textContent ?? "");
    if (hit) el.classList.add(PRIVACY_CLASS);
    else if (el.classList.contains(PRIVACY_CLASS) && !isPrivateText(el.textContent ?? "")) {
      el.classList.remove(PRIVACY_CLASS);
    }
  }
}

let observer: MutationObserver | null = null;

export function setPrivacyMode(on: boolean) {
  document.documentElement.dataset.privacy = on ? "on" : "off";
  observer?.disconnect();
  observer = null;
  if (!on) {
    document.querySelectorAll("." + PRIVACY_CLASS).forEach((e) => e.classList.remove(PRIVACY_CLASS));
    return;
  }
  scan(document.body, true);
  let queued = false;
  const pending = new Set<Node>();
  observer = new MutationObserver((muts) => {
    for (const m of muts) {
      if (m.type === "characterData") pending.add(m.target.parentElement ?? document.body);
      else m.addedNodes.forEach((a) => pending.add(a.nodeType === 1 ? a : (a.parentElement ?? document.body)));
    }
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => {
      queued = false;
      pending.forEach((p) => p.isConnected && scan(p, true));
      pending.clear();
    });
  });
  observer.observe(document.body, { childList: true, subtree: true, characterData: true });
}
